from io import BytesIO
import hashlib
import hmac
import json
import re
import secrets
import string
from datetime import datetime, timedelta
from urllib.error import HTTPError, URLError

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordChangeForm
from django.core.mail import send_mail
from django.core.files.base import ContentFile
from django.conf import settings
from django.http import FileResponse
from django.db import transaction
from django.http import HttpResponse, JsonResponse
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt

from .forms import (
    AppointmentForm,
    AppointmentSlotForm,
    ConsentForm,
    DoctorCreateForm,
    AccountUpdateForm,
    CareReminderForm,
    ClinicalRecordEntryForm,
    ClinicalAttachmentForm,
    ClinicalAttachmentReviewForm,
    ExamOrderForm,
    MedicalDeviceForm,
    PatientAppointmentBookingForm,
    PatientAccessForm,
    PatientClinicalAttachmentForm,
    PatientConditionForm,
    PatientForm,
    PrescriptionForm,
    PublicAppointmentRequestForm,
    ReferralForm,
    SpecialtyForm,
    TeleconsultationForm,
    VitalSignForm,
)
from .models import (
    Appointment,
    AppointmentSlot,
    AuditLog,
    AIKnowledgeBase,
    Consent,
    CareReminder,
    ClinicalRecordEntry,
    ClinicalAttachment,
    DoctorAssignmentAlert,
    DoctorProfile,
    ExamOrder,
    MedicalDevice,
    Parish,
    Patient,
    PatientCondition,
    Prescription,
    PublicAppointmentRequest,
    Referral,
    Specialty,
    Teleconsultation,
    VirtualDoctorMessage,
    VirtualDoctorSession,
    VitalSign,
    UserProfile,
    WhatsAppMessage,
)
from .virtual_doctor import build_response, classify_risk, extract_national_id, suggested_specialty_name, triage_payload, welcome_message
from .whatsapp import download_whatsapp_media, normalize_phone, send_whatsapp_text, whatsapp_web_url


COMMON_CONDITIONS = [
    (PatientCondition.ConditionType.DIABETES, 'Diabetes', ('diabetes', 'glucosa', 'azucar')),
    (PatientCondition.ConditionType.HYPERTENSION, 'Hipertension', ('hipertension', 'presion alta', 'tension alta')),
    (PatientCondition.ConditionType.HEART_DISEASE, 'Cardiopatia', ('cardiopatia', 'corazon', 'cardiaca')),
    (PatientCondition.ConditionType.ASTHMA, 'Asma / EPOC', ('asma', 'epoc', 'bronquial')),
    (PatientCondition.ConditionType.KIDNEY_DISEASE, 'Enfermedad renal', ('renal', 'rinon')),
    (PatientCondition.ConditionType.ALLERGY, 'Alergia importante', ('alergia', 'alergico')),
    (PatientCondition.ConditionType.DISABILITY, 'Discapacidad', ('discapacidad',)),
]


def log_action(request, action, patient=None, detail=''):
    AuditLog.objects.create(
        user=request.user if request.user.is_authenticated else None,
        action=action,
        patient=patient,
        detail=detail,
        ip_address=request.META.get('REMOTE_ADDR'),
    )


def current_role(user):
    profile = getattr(user, 'care_profile', None)
    if profile:
        return profile.role
    if user.is_superuser:
        return UserProfile.Role.ADMIN
    return UserProfile.Role.NURSE


def patient_role_redirect(request):
    if current_role(request.user) == UserProfile.Role.PATIENT:
        messages.warning(request, 'Esta opcion es solo para personal de salud autorizado.')
        return redirect('patient_portal')
    return None


def patient_owner_redirect(request, patient):
    if current_role(request.user) != UserProfile.Role.PATIENT:
        return None
    own_patient = getattr(request.user, 'patient_record', None)
    if own_patient and own_patient.pk == patient.pk:
        return None
    messages.warning(request, 'No tiene permiso para ver informacion de otro paciente.')
    return redirect('patient_portal')


def condition_cards_for(patient):
    registered = {condition.condition_type: condition for condition in patient.conditions.all()}
    free_text = ' '.join([
        patient.chronic_conditions or '',
        patient.allergies or '',
        patient.current_medication or '',
    ]).lower()
    cards = []
    for key, label, keywords in COMMON_CONDITIONS:
        condition = registered.get(key)
        inferred = not condition and any(keyword in free_text for keyword in keywords)
        cards.append({
            'label': label,
            'checked': bool(condition) or inferred,
            'status': condition.get_status_display() if condition else ('Registrada en texto inicial' if inferred else 'Sin registro'),
            'notes': condition.notes if condition else '',
        })
    extras = patient.conditions.exclude(condition_type__in=[key for key, _label, _keywords in COMMON_CONDITIONS])
    for condition in extras:
        cards.append({
            'label': condition.get_condition_type_display(),
            'checked': True,
            'status': condition.get_status_display(),
            'notes': condition.notes,
        })
    return cards


def vital_summary_for(vitals):
    parts = []
    for vital in vitals:
        values = []
        if vital.systolic or vital.diastolic:
            values.append(f'PA {vital.systolic or "-"}/{vital.diastolic or "-"}')
        if vital.heart_rate:
            values.append(f'FC {vital.heart_rate}')
        if vital.oxygen_saturation:
            values.append(f'SpO2 {vital.oxygen_saturation}%')
        if vital.temperature:
            values.append(f'Temp {vital.temperature}')
        if vital.glucose:
            values.append(f'Glucosa {vital.glucose}')
        if values:
            parts.append(' - '.join(values))
    return ' | '.join(parts) if parts else 'Sin signos vitales vinculados'


def clinical_detail_for(entry):
    sections = [
        ('Enfermedad actual', entry.current_illness),
        ('Antecedentes', entry.personal_history),
        ('Examen fisico', entry.physical_exam),
        ('Diagnostico presuntivo', entry.presumptive_diagnosis),
        ('Plan y seguimiento', entry.plan),
        ('Signos de alarma', entry.warning_signs),
    ]
    return [section for section in sections if section[1]]


def patient_creation_detail(patient):
    details = []
    if patient.chronic_conditions:
        details.append(('Enfermedades cronicas iniciales', patient.chronic_conditions))
    if patient.allergies:
        details.append(('Alergias', patient.allergies))
    if patient.current_medication:
        details.append(('Medicacion actual', patient.current_medication))
    if not details:
        details.append(('Registro inicial', 'Historia clinica abierta para seguimiento por telemedicina rural.'))
    return details


def documents_for_appointment(appointment):
    documents = []
    details = []
    prescription_ids = set()
    order_ids = set()
    for prescription in appointment.prescriptions.all():
        prescription_ids.add(prescription.pk)
        documents.append({
            'kind': 'Receta',
            'code': prescription.code,
            'summary': prescription.diagnosis or 'Medicacion indicada',
            'content': prescription.medications,
            'instructions': prescription.indications or 'Seguir las indicaciones del profesional de salud.',
            'url': reverse('prescription_pdf', args=[prescription.pk]),
        })
        prescription_text = prescription.medications
        if prescription.indications:
            prescription_text += f'\nIndicaciones: {prescription.indications}'
        details.append((f'Receta {prescription.code}', prescription_text))
    for order in appointment.exam_orders.all():
        order_ids.add(order.pk)
        documents.append({
            'kind': 'Orden',
            'code': order.code,
            'summary': order.get_status_display(),
            'content': order.exams,
            'instructions': order.clinical_reason or 'Sin motivo clinico adicional registrado.',
            'url': reverse('exam_order_pdf', args=[order.pk]),
        })
        order_text = order.exams
        if order.clinical_reason:
            order_text += f'\nMotivo clinico: {order.clinical_reason}'
        details.append((f'Orden de examenes {order.code}', order_text))
    return documents, details, prescription_ids, order_ids


def split_document_groups(documents):
    return {
        'prescriptions': [document for document in documents if document['kind'] == 'Receta'],
        'orders': [document for document in documents if document['kind'] == 'Orden'],
    }


def clinical_file_data(attachment):
    reviewer = ''
    if attachment.reviewed_by:
        reviewer = attachment.reviewed_by.get_full_name() or attachment.reviewed_by.username
    return {
        'kind': attachment.get_attachment_type_display(),
        'status': attachment.get_status_display(),
        'status_code': attachment.status,
        'priority': attachment.get_priority_display(),
        'description': attachment.description or attachment.original_filename,
        'patient_note': attachment.patient_note,
        'review_notes': attachment.review_notes,
        'clinical_action': attachment.get_clinical_action_display(),
        'reviewer': reviewer,
        'date': attachment.created_at,
        'url': reverse('attachment_download', args=[attachment.pk]),
    }


def build_patient_kardex(patient):
    entries = [{
        'date': patient.created_at,
        'title': 'Creacion de historia clinica',
        'appointment_code': 'Apertura',
        'contact': 'Plataforma',
        'summary': f'Ficha inicial {patient.clinical_record_number}',
        'diagnosis': 'No aplica',
        'vitals': 'Pendiente de primer registro',
        'provider': 'Sistema / personal autorizado',
        'detail': patient_creation_detail(patient),
        'documents': [],
        'prescriptions': [],
        'orders': [],
    }]
    linked_appointments = set()
    linked_prescriptions = set()
    linked_orders = set()
    clinical_entries = list(
        patient.clinical_entries.select_related('provider', 'appointment').prefetch_related(
            'appointment__vital_signs',
            'appointment__prescriptions',
            'appointment__exam_orders',
        )
    )
    for entry in clinical_entries:
        appointment = entry.appointment
        documents = []
        document_details = []
        if appointment:
            linked_appointments.add(appointment.pk)
            documents, document_details, prescription_ids, order_ids = documents_for_appointment(appointment)
            linked_prescriptions.update(prescription_ids)
            linked_orders.update(order_ids)
        detail = clinical_detail_for(entry) + document_details
        document_groups = split_document_groups(documents)
        entries.append({
            'date': entry.created_at,
            'title': entry.get_care_type_display(),
            'appointment_code': f'{appointment.pk:06d}' if appointment else 'Registro',
            'contact': appointment.channel if appointment else 'Registro clinico',
            'summary': entry.chief_complaint,
            'diagnosis': entry.presumptive_diagnosis or 'No registrado',
            'vitals': entry.vital_summary or (vital_summary_for(list(appointment.vital_signs.all())) if appointment else 'Sin signos vitales vinculados'),
            'provider': entry.provider.get_full_name() or entry.provider.username,
            'detail': detail,
            'documents': documents,
            'prescriptions': document_groups['prescriptions'],
            'orders': document_groups['orders'],
        })
    appointments = patient.appointments.select_related('doctor', 'specialty').prefetch_related(
        'vital_signs',
        'prescriptions',
        'exam_orders',
    )[:60]
    for appointment in appointments:
        if appointment.pk in linked_appointments:
            continue
        documents, document_details, prescription_ids, order_ids = documents_for_appointment(appointment)
        linked_prescriptions.update(prescription_ids)
        linked_orders.update(order_ids)
        teleconsultation = getattr(appointment, 'teleconsultation', None)
        diagnosis = 'No registrado'
        detail = []
        if appointment.symptoms:
            detail.append(('Sintomas reportados', appointment.symptoms))
        if teleconsultation:
            diagnosis = teleconsultation.diagnosis or diagnosis
            detail.extend([
                ('Resumen clinico', teleconsultation.clinical_summary),
                ('Diagnostico', teleconsultation.diagnosis),
                ('Plan', teleconsultation.treatment_plan),
            ])
        if appointment.readiness_notes:
            detail.append(('Observacion de preparacion', appointment.readiness_notes))
        detail.extend(document_details)
        detail = [item for item in detail if item[1]]
        if not detail:
            detail = [('Registro de cita', appointment.get_status_display())]
        document_groups = split_document_groups(documents)
        entries.append({
            'date': appointment.scheduled_for,
            'title': appointment.specialty.name if appointment.specialty else 'Medicina general',
            'appointment_code': f'{appointment.pk:06d}',
            'contact': appointment.channel,
            'summary': appointment.reason,
            'diagnosis': diagnosis,
            'vitals': vital_summary_for(list(appointment.vital_signs.all())),
            'provider': appointment.doctor.get_full_name() or appointment.doctor.username,
            'detail': detail,
            'documents': documents,
            'prescriptions': document_groups['prescriptions'],
            'orders': document_groups['orders'],
        })
    for prescription in patient.prescriptions.select_related('doctor', 'appointment')[:80]:
        if prescription.pk in linked_prescriptions:
            continue
        entries.append({
            'date': prescription.created_at,
            'title': 'Receta emitida',
            'appointment_code': f'{prescription.appointment_id:06d}' if prescription.appointment_id else 'Documento',
            'contact': prescription.appointment.channel if prescription.appointment else 'Documento clinico',
            'summary': prescription.diagnosis or 'Medicacion indicada',
            'diagnosis': prescription.diagnosis or 'No registrado',
            'vitals': 'No aplica',
            'provider': prescription.doctor.get_full_name() or prescription.doctor.username,
            'detail': [(f'Receta {prescription.code}', prescription.medications)],
            'documents': [{
                'kind': 'Receta',
                'code': prescription.code,
                'summary': prescription.diagnosis or 'Medicacion indicada',
                'content': prescription.medications,
                'instructions': prescription.indications or 'Seguir las indicaciones del profesional de salud.',
                'url': reverse('prescription_pdf', args=[prescription.pk]),
            }],
            'prescriptions': [{
                'kind': 'Receta',
                'code': prescription.code,
                'summary': prescription.diagnosis or 'Medicacion indicada',
                'content': prescription.medications,
                'instructions': prescription.indications or 'Seguir las indicaciones del profesional de salud.',
                'url': reverse('prescription_pdf', args=[prescription.pk]),
            }],
            'orders': [],
        })
    for order in patient.exam_orders.select_related('doctor', 'appointment')[:80]:
        if order.pk in linked_orders:
            continue
        entries.append({
            'date': order.created_at,
            'title': 'Orden de examenes emitida',
            'appointment_code': f'{order.appointment_id:06d}' if order.appointment_id else 'Documento',
            'contact': order.appointment.channel if order.appointment else 'Documento clinico',
            'summary': order.clinical_reason or order.get_status_display(),
            'diagnosis': order.clinical_reason or 'No registrado',
            'vitals': 'No aplica',
            'provider': order.doctor.get_full_name() or order.doctor.username,
            'detail': [(f'Orden {order.code}', order.exams)],
            'documents': [{
                'kind': 'Orden',
                'code': order.code,
                'summary': order.get_status_display(),
                'content': order.exams,
                'instructions': order.clinical_reason or 'Sin motivo clinico adicional registrado.',
                'url': reverse('exam_order_pdf', args=[order.pk]),
            }],
            'prescriptions': [],
            'orders': [{
                'kind': 'Orden',
                'code': order.code,
                'summary': order.get_status_display(),
                'content': order.exams,
                'instructions': order.clinical_reason or 'Sin motivo clinico adicional registrado.',
                'url': reverse('exam_order_pdf', args=[order.pk]),
            }],
        })
    for item in entries:
        item['clinical_files'] = []
    entries_by_appointment = {}
    for item in entries:
        code = str(item['appointment_code'])
        if code.isdigit():
            entries_by_appointment[int(code)] = item
    for attachment in patient.attachments.select_related(
        'appointment',
        'exam_order',
        'exam_order__appointment',
        'reviewed_by',
    )[:120]:
        file_data = clinical_file_data(attachment)
        appointment_id = attachment.appointment_id
        if not appointment_id and attachment.exam_order_id:
            appointment_id = attachment.exam_order.appointment_id
        target = entries_by_appointment.get(appointment_id)
        if target:
            target['clinical_files'].append(file_data)
            continue
        entries.append({
            'date': attachment.created_at,
            'title': 'Archivo clinico recibido',
            'appointment_code': attachment.exam_order.code if attachment.exam_order_id else 'Archivo',
            'contact': attachment.get_source_channel_display(),
            'summary': attachment.description or attachment.get_attachment_type_display(),
            'diagnosis': 'Pendiente de consulta medica',
            'vitals': 'No aplica',
            'provider': file_data['reviewer'] or 'Pendiente de revision',
            'detail': [
                ('Estado del archivo', file_data['status']),
                ('Accion clinica', file_data['clinical_action']),
                ('Observacion profesional', file_data['review_notes'] or 'Pendiente de revision'),
            ],
            'documents': [],
            'prescriptions': [],
            'orders': [],
            'clinical_files': [file_data],
        })
    return sorted(entries, key=lambda item: item['date'], reverse=True)


def must_change_password(user):
    profile = getattr(user, 'care_profile', None)
    return bool(profile and profile.must_change_password)


def temporary_password():
    alphabet = string.ascii_letters + string.digits
    return 'MDV-' + ''.join(secrets.choice(alphabet) for _ in range(10))


def patient_access_message(patient, password):
    return (
        'Mi Doctor Virtual\n'
        f'Paciente: {patient.full_name}\n'
        f'Usuario: {patient.national_id}\n'
        f'Clave temporal: {password}\n\n'
        'Al ingresar por primera vez debe cambiar esta clave. '
        'No comparta sus credenciales con otras personas.'
    )


def register_whatsapp_message(request, patient, text):
    result = send_whatsapp_text(patient.phone, text)
    return WhatsAppMessage.objects.create(
        patient=patient,
        recipient_phone=patient.phone,
        recipient_name=patient.full_name,
        message=text,
        provider=result['provider'],
        status=result['status'],
        external_id=result.get('external_id', ''),
        error=result.get('error', ''),
        sent_at=timezone.now() if result['status'] == WhatsAppMessage.Status.SENT else None,
        created_by=request.user if request.user.is_authenticated else None,
    )


def create_patient_access(request, patient):
    User = get_user_model()
    password = temporary_password()
    user = User.objects.create_user(
        username=patient.national_id,
        password=password,
        email=patient.email,
        first_name=patient.first_name,
        last_name=patient.last_name,
        is_staff=False,
    )
    UserProfile.objects.create(
        user=user,
        role=UserProfile.Role.PATIENT,
        parish=patient.parish,
        phone=patient.phone,
        national_id=patient.national_id,
        must_change_password=True,
    )
    patient.user = user
    patient.save(update_fields=['user', 'updated_at'])

    access_text = patient_access_message(patient, password)
    if patient.email:
        send_mail(
            subject='Acceso temporal a Mi Doctor Virtual',
            message=access_text,
            from_email='no-reply@midoctorvirtual.local',
            recipient_list=[patient.email],
            fail_silently=True,
        )

    whatsapp_message = None
    if patient.whatsapp_enabled and patient.phone:
        whatsapp_message = register_whatsapp_message(request, patient, access_text)
    return whatsapp_message


def reset_patient_access(request, patient):
    if not patient.user:
        return create_patient_access(request, patient)
    password = temporary_password()
    patient.user.set_password(password)
    patient.user.email = patient.email
    patient.user.first_name = patient.first_name
    patient.user.last_name = patient.last_name
    patient.user.save(update_fields=['password', 'email', 'first_name', 'last_name'])
    profile, _ = UserProfile.objects.get_or_create(
        user=patient.user,
        defaults={'role': UserProfile.Role.PATIENT},
    )
    profile.role = UserProfile.Role.PATIENT
    profile.parish = patient.parish
    profile.phone = patient.phone
    profile.national_id = patient.national_id
    profile.must_change_password = True
    profile.save(update_fields=['role', 'parish', 'phone', 'national_id', 'must_change_password', 'updated_at'])
    access_text = patient_access_message(patient, password)
    if patient.email:
        send_mail(
            subject='Nueva clave temporal de Mi Doctor Virtual',
            message=access_text,
            from_email='no-reply@midoctorvirtual.local',
            recipient_list=[patient.email],
            fail_silently=True,
        )
    return register_whatsapp_message(request, patient, access_text)


def parse_int(value):
    try:
        return int(value) if value else None
    except (TypeError, ValueError):
        return None


def parse_date(value):
    if not value:
        return timezone.localdate()
    try:
        return datetime.strptime(value, '%Y-%m-%d').date()
    except (TypeError, ValueError):
        return timezone.localdate()


def patient_allowed_slots(patient):
    return AppointmentSlot.objects.filter(
        starts_at__gte=timezone.now(),
        status=AppointmentSlot.Status.AVAILABLE,
    ).select_related('doctor', 'specialty')


def find_general_specialty():
    return (
        Specialty.objects.filter(active=True, name__icontains='Medicina general').first()
        or Specialty.objects.filter(active=True).order_by('name').first()
    )


def find_specialty_for_text(text):
    suggested_name = suggested_specialty_name(text)
    return (
        Specialty.objects.filter(active=True, name__icontains=suggested_name).first()
        or find_general_specialty()
    )


def resolve_specialty_input(text):
    normalized = str(text or '').strip().lower()
    if not normalized:
        return find_general_specialty()
    for specialty in Specialty.objects.filter(active=True):
        name = specialty.name.lower()
        if name in normalized or normalized in name:
            return specialty
    return find_specialty_for_text(text)


def risk_to_priority(text):
    risk = classify_risk(text)
    if risk == 'urgente':
        return Appointment.Priority.URGENT
    if risk == 'alto':
        return Appointment.Priority.HIGH
    return Appointment.Priority.NORMAL


def doctor_display(user):
    return user.get_full_name() or user.username


def doctor_phone(user):
    doctor_profile = getattr(user, 'doctor_profile', None)
    care_profile = getattr(user, 'care_profile', None)
    return getattr(doctor_profile, 'phone', '') or getattr(care_profile, 'phone', '')


def select_best_slot(patient=None, specialty=None, preferred_doctor=None, start_date=None):
    slots = patient_allowed_slots(patient)
    if specialty:
        slots = slots.filter(specialty=specialty)
    if start_date:
        slots = slots.filter(starts_at__date__gte=start_date)

    fastest_slot = slots.order_by('starts_at').first()
    if preferred_doctor:
        preferred_slot = slots.filter(doctor=preferred_doctor).order_by('starts_at').first()
        if preferred_slot and (
            not fastest_slot
            or preferred_slot.starts_at <= fastest_slot.starts_at + timedelta(hours=24)
        ):
            return preferred_slot, 'medico_preferido'
    return fastest_slot, 'primer_disponible'


def create_doctor_assignment_alert(request, appointment, note=''):
    message = (
        'Alerta Mi Doctor Virtual\n'
        f'Paciente: {appointment.patient.full_name}\n'
        f'Prioridad: {appointment.get_priority_display()}\n'
        f'Cita: {timezone.localtime(appointment.scheduled_for):%d/%m/%Y %H:%M}\n'
        f'Motivo: {appointment.reason}\n'
        'Debe revisar o aceptar la atencion en menos de 5 minutos.'
    )
    alert = DoctorAssignmentAlert.objects.create(
        appointment=appointment,
        doctor=appointment.doctor,
        expires_at=timezone.now() + timedelta(minutes=5),
        message=message[:240],
        notes=note[:240],
    )
    if appointment.doctor.email:
        send_mail(
            subject='Alerta urgente - Mi Doctor Virtual',
            message=message,
            from_email='no-reply@midoctorvirtual.local',
            recipient_list=[appointment.doctor.email],
            fail_silently=True,
        )
    phone = doctor_phone(appointment.doctor)
    if phone:
        result = send_whatsapp_text(phone, message)
        WhatsAppMessage.objects.create(
            patient=appointment.patient,
            recipient_phone=phone,
            recipient_name=doctor_display(appointment.doctor),
            message=message,
            provider=result['provider'],
            status=result['status'],
            external_id=result.get('external_id', ''),
            error=result.get('error', ''),
            sent_at=timezone.now() if result['status'] == WhatsAppMessage.Status.SENT else None,
            created_by=request.user if request and request.user.is_authenticated else None,
        )
    return alert


def create_appointment_from_slot(request, patient, slot, reason, symptoms='', priority=None, channel='Plataforma paciente'):
    if not slot:
        raise ValueError('No hay turnos disponibles para la seleccion.')
    locked_slot = AppointmentSlot.objects.select_for_update().select_related('doctor', 'specialty').get(pk=slot.pk)
    if locked_slot.status != AppointmentSlot.Status.AVAILABLE:
        raise ValueError('El turno seleccionado ya no esta disponible.')

    appointment = Appointment.objects.create(
        patient=patient,
        scheduled_for=locked_slot.starts_at,
        reason=reason,
        symptoms=symptoms,
        status=Appointment.Status.REQUESTED,
        priority=priority or Appointment.Priority.NORMAL,
        doctor=locked_slot.doctor,
        specialty=locked_slot.specialty,
        channel=channel,
        readiness_status=Appointment.Readiness.PENDING_REVIEW,
    )
    locked_slot.status = AppointmentSlot.Status.RESERVED
    locked_slot.save(update_fields=['status', 'updated_at'])
    CareReminder.objects.create(
        patient=patient,
        appointment=appointment,
        reminder_type=CareReminder.ReminderType.APPOINTMENT,
        recipient=CareReminder.Recipient.PATIENT,
        remind_at=max(timezone.now(), appointment.scheduled_for - timedelta(days=1)),
        message=f'Recordatorio: tiene cita de {locked_slot.specialty.name} el {appointment.scheduled_for:%d/%m/%Y %H:%M}.',
    )
    CareReminder.objects.create(
        patient=patient,
        appointment=appointment,
        reminder_type=CareReminder.ReminderType.APPOINTMENT,
        recipient=CareReminder.Recipient.DOCTOR,
        remind_at=max(timezone.now(), appointment.scheduled_for - timedelta(hours=2)),
        message=f'Recordatorio medico: cita con {patient.full_name} el {appointment.scheduled_for:%d/%m/%Y %H:%M}.',
    )
    if appointment.priority == Appointment.Priority.URGENT:
        create_doctor_assignment_alert(request, appointment, 'Asignacion automatica por prioridad urgente.')
    return appointment


def configure_appointment_connection(request, appointment, contact_method):
    contact_labels = dict(PatientAppointmentBookingForm.CONTACT_METHOD_CHOICES)
    appointment.channel = contact_labels.get(contact_method, 'Videollamada desde la app')
    appointment.video_url = request.build_absolute_uri(
        reverse('patient_appointment_join', args=[appointment.pk])
    )
    if contact_method == 'videollamada_app':
        appointment.connectivity_notes = 'El paciente se conectara desde la sala de la app.'
    elif contact_method == 'whatsapp_video':
        appointment.connectivity_notes = 'El medico debe iniciar o coordinar videollamada por WhatsApp.'
    elif contact_method == 'whatsapp_mensaje':
        appointment.connectivity_notes = 'Atencion por mensajes de WhatsApp y seguimiento asincronico.'
    elif contact_method == 'llamada_telefonica':
        appointment.connectivity_notes = 'Atencion por llamada telefonica al numero registrado del paciente.'
    else:
        appointment.connectivity_notes = 'Medio de atencion definido por el paciente.'
    appointment.save(update_fields=['channel', 'video_url', 'connectivity_notes', 'updated_at'])


AI_CONSENT_TEXT = (
    'Acepto usar Dr. Mivo como asistente virtual de orientacion y preconsulta. '
    'Entiendo que no reemplaza al medico, no diagnostica y no receta medicamentos.'
)


def persist_ai_result(session, result, text='', patient=None, user=None):
    if patient and not session.patient_id:
        session.patient = patient
    session.risk = result.get('risk', session.risk)
    session.triage_level = result.get('triage_level', session.triage_level)
    session.stage = result.get('stage', session.stage)
    session.escalated = bool(result.get('escalated', session.escalated))
    session.summary = text or session.summary
    session.preconsultation_summary = result.get('preconsultation_summary', session.preconsultation_summary)
    session.triage_reason = result.get('triage_reason', session.triage_reason)
    session.pending_questions = result.get('pending_questions', session.pending_questions)
    session.vital_alerts = result.get('vital_alerts', session.vital_alerts)
    session.knowledge_used_id = result.get('knowledge_id') or session.knowledge_used_id
    session.consent_accepted = True
    if not session.chief_complaint and text:
        session.chief_complaint = text[:220]
    session.save(update_fields=[
        'patient',
        'risk',
        'triage_level',
        'stage',
        'escalated',
        'summary',
        'preconsultation_summary',
        'triage_reason',
        'pending_questions',
        'vital_alerts',
        'knowledge_used',
        'consent_accepted',
        'chief_complaint',
        'updated_at',
    ])
    if patient:
        Consent.objects.update_or_create(
            patient=patient,
            channel='Dr. Mivo IA',
            consent_text=AI_CONSENT_TEXT,
            defaults={
                'accepted': True,
                'recorded_by': user if user and user.is_authenticated else None,
            },
        )


def serialize_ai_session(session):
    patient = session.patient
    return {
        'id': session.pk,
        'patient': patient.full_name if patient else 'Paciente no identificado',
        'channel': session.get_channel_display(),
        'stage': session.get_stage_display(),
        'risk': session.risk,
        'triage_level': session.triage_level,
        'status': session.get_status_display(),
        'chief_complaint': session.chief_complaint,
        'summary': session.preconsultation_summary,
        'triage_reason': session.triage_reason,
        'pending_questions': session.pending_questions,
        'vital_alerts': session.vital_alerts,
        'created_at': timezone.localtime(session.created_at).isoformat(),
        'updated_at': timezone.localtime(session.updated_at).isoformat(),
    }


def build_calendar_days(slots, appointments, start_day, days=7, include_patient=False):
    calendar = []
    end_day = start_day + timedelta(days=days - 1)
    slots = slots.filter(starts_at__date__gte=start_day, starts_at__date__lte=end_day)
    appointments = appointments.filter(scheduled_for__date__gte=start_day, scheduled_for__date__lte=end_day)
    for offset in range(days):
        current_day = start_day + timedelta(days=offset)
        events = []
        for slot in slots.filter(starts_at__date=current_day):
            events.append({
                'time': slot.starts_at,
                'kind': 'free',
                'slot': slot,
                'label': 'Libre',
                'doctor': slot.doctor.get_full_name() or slot.doctor.username,
                'specialty': slot.specialty.name,
            })
        for appointment in appointments.filter(scheduled_for__date=current_day):
            events.append({
                'time': appointment.scheduled_for,
                'kind': 'busy',
                'appointment': appointment,
                'label': 'Ocupado',
                'doctor': appointment.doctor.get_full_name() or appointment.doctor.username,
                'specialty': appointment.specialty.name if appointment.specialty else 'Medicina general',
                'patient': appointment.patient.full_name if include_patient else '',
            })
        events.sort(key=lambda item: item['time'])
        calendar.append({'date': current_day, 'events': events})
    return calendar


def build_clinical_pdf(title, metadata, sections, filename):
    from reportlab.lib.pagesizes import A4
    from reportlab.lib import colors
    from reportlab.pdfgen import canvas
    import textwrap

    buffer = BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    width, height = A4

    def new_page():
        pdf.showPage()
        pdf.setFont('Helvetica', 9)
        pdf.setFillColor(colors.HexColor('#667085'))
        pdf.drawRightString(width - 42, 28, 'Mi Doctor Virtual - documento clinico protegido')

    def ensure_space(y_pos, needed=70):
        if y_pos < needed:
            new_page()
            return height - 54
        return y_pos

    def wrapped(text, max_chars=92):
        lines = []
        for paragraph in str(text or '').splitlines() or ['']:
            lines.extend(textwrap.wrap(paragraph, width=max_chars) or [''])
        return lines

    y = height - 46
    pdf.setFillColor(colors.HexColor('#123b68'))
    pdf.rect(0, height - 92, width, 92, fill=True, stroke=False)
    pdf.setFillColor(colors.white)
    pdf.setFont('Helvetica-Bold', 18)
    pdf.drawString(42, y, 'Mi Doctor Virtual')
    pdf.setFont('Helvetica', 9)
    pdf.drawString(42, y - 18, 'Telemedicina al servicio de nuestras comunidades rurales')
    pdf.setFont('Helvetica-Bold', 14)
    pdf.drawRightString(width - 42, y - 8, title)

    y = height - 122
    pdf.setFillColor(colors.HexColor('#101828'))
    pdf.setFont('Helvetica-Bold', 10)
    pdf.drawString(42, y, 'Datos del documento')
    y -= 16
    pdf.setFont('Helvetica', 9)
    col_width = (width - 84) / 2
    left_x = 42
    right_x = 42 + col_width + 18
    for index, (label, value) in enumerate(metadata):
        x = left_x if index % 2 == 0 else right_x
        if index % 2 == 0 and index:
            y -= 18
        pdf.setFillColor(colors.HexColor('#667085'))
        pdf.drawString(x, y, f'{label}:')
        pdf.setFillColor(colors.HexColor('#101828'))
        pdf.drawString(x + 88, y, str(value or 'No registrado')[:44])
    y -= 30

    for heading, body in sections:
        y = ensure_space(y, 100)
        pdf.setFillColor(colors.HexColor('#eef6ff'))
        pdf.roundRect(42, y - 22, width - 84, 24, 6, fill=True, stroke=False)
        pdf.setFillColor(colors.HexColor('#123b68'))
        pdf.setFont('Helvetica-Bold', 10)
        pdf.drawString(54, y - 15, heading)
        y -= 40
        pdf.setFillColor(colors.HexColor('#101828'))
        pdf.setFont('Helvetica', 10)
        for line in wrapped(body):
            y = ensure_space(y, 58)
            pdf.drawString(54, y, line)
            y -= 14
        y -= 8

    y = ensure_space(y, 90)
    pdf.setStrokeColor(colors.HexColor('#cbd5e1'))
    pdf.line(42, y - 18, 260, y - 18)
    pdf.setFillColor(colors.HexColor('#667085'))
    pdf.setFont('Helvetica', 8)
    pdf.drawString(42, y - 32, 'Firma y sello del profesional de salud')
    pdf.drawRightString(width - 42, y - 32, timezone.localtime().strftime('%d/%m/%Y %H:%M'))
    pdf.showPage()
    pdf.save()
    response = HttpResponse(buffer.getvalue(), content_type='application/pdf')
    response['Content-Disposition'] = f'inline; filename="{filename}"'
    return response


@login_required
def dashboard(request):
    if must_change_password(request.user):
        messages.warning(request, 'Debe cambiar la contrasena temporal antes de continuar.')
        return redirect('account_password_change')

    if hasattr(request.user, 'care_profile') and request.user.care_profile.role == UserProfile.Role.PATIENT:
        return redirect('patient_portal')

    role = current_role(request.user)
    if role == UserProfile.Role.DOCTOR:
        return doctor_dashboard(request)
    if role == UserProfile.Role.NURSE:
        return nurse_dashboard(request)

    today = timezone.localdate()
    upcoming = Appointment.objects.select_related('patient', 'doctor').filter(
        scheduled_for__date__gte=today
    ).order_by('scheduled_for')[:8]
    alerts = [v for v in VitalSign.objects.select_related('patient').all()[:40] if v.is_alert][:8]
    context = {
        'patients_count': Patient.objects.filter(active=True).count(),
        'appointments_today': Appointment.objects.filter(scheduled_for__date=today).count(),
        'pending_appointments': Appointment.objects.filter(status__in=[
            Appointment.Status.REQUESTED,
            Appointment.Status.CONFIRMED,
        ]).count(),
        'parishes_count': Parish.objects.count(),
        'doctors_count': DoctorProfile.objects.filter(active=True).count(),
        'specialties_count': Specialty.objects.filter(active=True).count(),
        'virtual_pending': VirtualDoctorSession.objects.filter(status=VirtualDoctorSession.Status.PENDING).exclude(chief_complaint='').count(),
        'devices_count': MedicalDevice.objects.count(),
        'devices_alert': MedicalDevice.objects.filter(status__in=[MedicalDevice.Status.ERROR, MedicalDevice.Status.MAINTENANCE]).count(),
        'orders_pending': ExamOrder.objects.filter(status__in=[ExamOrder.Status.PENDING, ExamOrder.Status.RESULT_RECEIVED]).count(),
        'referrals_pending': Referral.objects.exclude(status__in=[Referral.Status.COMPLETED, Referral.Status.RETURNED]).count(),
        'reminders_pending': CareReminder.objects.filter(status=CareReminder.Status.PENDING).count(),
        'upcoming': upcoming,
        'alerts': alerts,
        'by_parish': Parish.objects.annotate(total=Count('patients')).order_by('-total')[:6],
        'specialties': Specialty.objects.filter(active=True).annotate(total=Count('doctors')).order_by('name')[:8],
    }
    return render(request, 'care/dashboard.html', context)


@login_required
def doctor_dashboard(request):
    today = timezone.localdate()
    appointments = Appointment.objects.select_related('patient', 'specialty').filter(
        doctor=request.user,
        scheduled_for__date__gte=today,
    )[:10]
    pending_alerts = DoctorAssignmentAlert.objects.select_related('appointment', 'appointment__patient').filter(
        doctor=request.user,
        status=DoctorAssignmentAlert.Status.PENDING,
    )[:5]
    context = {
        'appointments': appointments,
        'pending_alerts': pending_alerts,
        'pending_review': Appointment.objects.filter(doctor=request.user, readiness_status__in=[
            Appointment.Readiness.PENDING_REVIEW,
            Appointment.Readiness.PENDING_RESULTS,
            Appointment.Readiness.PENDING_BOARD,
        ]).count(),
        'urgent_referrals': Referral.objects.filter(to_doctor=request.user, priority=Appointment.Priority.URGENT).count(),
        'attachments_pending': ClinicalAttachment.objects.filter(status__in=[
            ClinicalAttachment.Status.READY,
            ClinicalAttachment.Status.PRIORITY,
        ]).count(),
        'orders_pending': ExamOrder.objects.filter(doctor=request.user, status=ExamOrder.Status.RESULT_RECEIVED).count(),
        'virtual_pending': VirtualDoctorSession.objects.filter(status=VirtualDoctorSession.Status.PENDING).exclude(chief_complaint='').count(),
    }
    return render(request, 'care/doctor_dashboard.html', context)


@login_required
def doctor_alert_accept(request, pk):
    alert = get_object_or_404(
        DoctorAssignmentAlert.objects.select_related('appointment', 'appointment__patient'),
        pk=pk,
    )
    if request.user != alert.doctor and not request.user.is_superuser:
        messages.error(request, 'No puede aceptar una alerta asignada a otro medico.')
        return redirect('dashboard')
    if request.method == 'POST':
        alert.status = DoctorAssignmentAlert.Status.ACCEPTED
        alert.responded_at = timezone.now()
        alert.notes = 'Aceptada desde el panel medico.'
        alert.save(update_fields=['status', 'responded_at', 'notes', 'updated_at'])
        log_action(request, 'aceptar_alerta_medica', alert.appointment.patient, str(alert.appointment))
        messages.success(request, 'Alerta aceptada. Revise la cita del paciente.')
        return redirect('appointment_update', pk=alert.appointment.pk)
    return redirect('dashboard')


@login_required
def nurse_dashboard(request):
    today = timezone.localdate()
    context = {
        'public_requests': PublicAppointmentRequest.objects.filter(status=PublicAppointmentRequest.Status.NEW)[:8],
        'appointments_today': Appointment.objects.filter(scheduled_for__date=today)[:8],
        'alerts': [v for v in VitalSign.objects.select_related('patient').all()[:40] if v.is_alert][:8],
        'reminders': CareReminder.objects.filter(status=CareReminder.Status.PENDING)[:8],
        'virtual_pending': VirtualDoctorSession.objects.filter(status=VirtualDoctorSession.Status.PENDING).exclude(chief_complaint='').count(),
    }
    return render(request, 'care/nurse_dashboard.html', context)


@login_required
def patient_portal(request):
    patient = getattr(request.user, 'patient_record', None)
    if not patient:
        messages.warning(request, 'Su usuario todavia no esta vinculado a una ficha de paciente.')
        return redirect('dashboard')
    log_action(request, 'portal_paciente', patient, 'Acceso del paciente a su informacion')
    return render(request, 'care/patient_portal.html', {
        'patient': patient,
        'appointments': patient.appointments.select_related('doctor', 'specialty').filter(
            scheduled_for__date__gte=timezone.localdate()
        )[:3],
        'reminders': patient.reminders.filter(remind_at__gte=timezone.now())[:4],
    })


@login_required
def patient_history(request):
    patient = getattr(request.user, 'patient_record', None)
    if not patient:
        messages.warning(request, 'Su usuario todavia no esta vinculado a una ficha de paciente.')
        return redirect('dashboard')
    log_action(request, 'historia_paciente', patient, 'Paciente revisa historia clinica')
    return render(request, 'care/patient_history.html', {
        'patient': patient,
        'condition_cards': condition_cards_for(patient),
        'kardex_entries': build_patient_kardex(patient),
    })


@login_required
def patient_documents(request):
    patient = getattr(request.user, 'patient_record', None)
    if not patient:
        messages.warning(request, 'Su usuario todavia no esta vinculado a una ficha de paciente.')
        return redirect('dashboard')
    log_action(request, 'documentos_paciente', patient, 'Paciente revisa recetas y ordenes')
    return render(request, 'care/patient_documents.html', {
        'patient': patient,
        'prescriptions': patient.prescriptions.select_related('doctor', 'appointment')[:20],
        'exam_orders': patient.exam_orders.select_related('doctor', 'appointment')[:20],
    })


def update_attachment_context(attachment):
    if attachment.exam_order_id:
        if attachment.status == ClinicalAttachment.Status.REVIEWED:
            attachment.exam_order.status = ExamOrder.Status.REVIEWED
        else:
            attachment.exam_order.status = ExamOrder.Status.RESULT_RECEIVED
        attachment.exam_order.save(update_fields=['status', 'updated_at'])
    appointment = attachment.appointment
    if not appointment and attachment.exam_order_id:
        appointment = attachment.exam_order.appointment
    if appointment:
        if attachment.status == ClinicalAttachment.Status.REUPLOAD:
            appointment.readiness_status = Appointment.Readiness.PENDING_RESULTS
        elif attachment.status == ClinicalAttachment.Status.REVIEWED:
            has_pending_files = appointment.attachments.exclude(pk=attachment.pk).exclude(
                status=ClinicalAttachment.Status.REVIEWED,
            ).exists()
            appointment.readiness_status = (
                Appointment.Readiness.PENDING_REVIEW
                if has_pending_files else Appointment.Readiness.READY
            )
        else:
            appointment.readiness_status = Appointment.Readiness.PENDING_REVIEW
        if (
            attachment.status == ClinicalAttachment.Status.PRIORITY
            or attachment.priority == ClinicalAttachment.Priority.URGENT
        ):
            appointment.priority = Appointment.Priority.URGENT
        appointment.readiness_notes = (
            f'{attachment.get_attachment_type_display()} recibido: {attachment.get_status_display()}.'
        )
        appointment.save(update_fields=['readiness_status', 'readiness_notes', 'priority', 'updated_at'])


def set_attachment_file_metadata(attachment, uploaded_file):
    attachment.original_filename = uploaded_file.name[:220]
    attachment.mime_type = getattr(uploaded_file, 'content_type', '')[:100]
    attachment.file_size = uploaded_file.size


PATIENT_FILE_CONSENT = (
    'Autorizo incorporar los archivos, fotografias y audios que envio a mi historia clinica '
    'para que sean revisados por el personal de salud.'
)


def patient_attachment_context(patient, order_id=None, appointment_id=None):
    order = patient.exam_orders.filter(pk=order_id).first() if order_id else None
    appointment = patient.appointments.filter(pk=appointment_id).first() if appointment_id else None
    if order and not appointment:
        appointment = order.appointment
    if not appointment:
        appointment = patient.appointments.filter(
            scheduled_for__gte=timezone.now(),
        ).exclude(
            status__in=[Appointment.Status.CANCELLED, Appointment.Status.NO_SHOW],
        ).order_by('scheduled_for').first()
    return order, appointment


def save_patient_attachment(patient, user, uploaded_file, attachment_type, description, note, order, appointment):
    attachment = ClinicalAttachment(
        patient=patient,
        appointment=appointment,
        exam_order=order,
        uploaded_by=user,
        attachment_type=attachment_type,
        source_channel=ClinicalAttachment.SourceChannel.PLATFORM,
        description=description,
        patient_note=note,
        consent_confirmed=True,
        status=ClinicalAttachment.Status.RECEIVED,
    )
    set_attachment_file_metadata(attachment, uploaded_file)
    attachment.file = uploaded_file
    attachment.save()
    update_attachment_context(attachment)
    return attachment


@login_required
def patient_attachments(request):
    patient = getattr(request.user, 'patient_record', None)
    if not patient:
        messages.warning(request, 'Su usuario todavia no esta vinculado a una ficha de paciente.')
        return redirect('dashboard')
    initial = {}
    order_id = request.GET.get('orden')
    appointment_id = request.GET.get('cita')
    if order_id and patient.exam_orders.filter(pk=order_id).exists():
        initial['context_order_id'] = order_id
    if appointment_id and patient.appointments.filter(pk=appointment_id).exists():
        initial['context_appointment_id'] = appointment_id
    form = PatientClinicalAttachmentForm(
        request.POST or None,
        request.FILES or None,
        patient=patient,
        initial=initial,
    )
    if form.is_valid():
        context_order_id = form.cleaned_data.get('context_order_id')
        context_appointment_id = form.cleaned_data.get('context_appointment_id')
        order, appointment = patient_attachment_context(
            patient,
            context_order_id,
            context_appointment_id,
        )
        document_file = form.cleaned_data.get('document_file')
        if document_file and not order and document_file.content_type == 'application/pdf':
            pending_orders = list(
                patient.exam_orders.exclude(status=ExamOrder.Status.REVIEWED).order_by('-created_at')[:2]
            )
            if len(pending_orders) == 1:
                order = pending_orders[0]
                appointment = order.appointment or appointment
        note = form.cleaned_data.get('patient_note', '').strip()
        saved_attachments = []
        with transaction.atomic():
            if not patient.consents.filter(accepted=True, consent_text=PATIENT_FILE_CONSENT).exists():
                Consent.objects.create(
                    patient=patient,
                    accepted=True,
                    channel='Plataforma',
                    consent_text=PATIENT_FILE_CONSENT,
                    recorded_by=request.user,
                )
            camera_file = form.cleaned_data.get('camera_file')
            if camera_file:
                saved_attachments.append(save_patient_attachment(
                    patient,
                    request.user,
                    camera_file,
                    ClinicalAttachment.AttachmentType.PHOTO,
                    'Fotografia enviada por el paciente',
                    note,
                    None,
                    appointment,
                ))
            if document_file:
                is_image = document_file.content_type.startswith('image/')
                attachment_type = (
                    ClinicalAttachment.AttachmentType.PHOTO
                    if is_image else (
                        ClinicalAttachment.AttachmentType.LAB_RESULT
                        if order else ClinicalAttachment.AttachmentType.DOCUMENT
                    )
                )
                saved_attachments.append(save_patient_attachment(
                    patient,
                    request.user,
                    document_file,
                    attachment_type,
                    'Fotografia enviada por el paciente' if is_image else 'Documento enviado por el paciente',
                    note,
                    order if not is_image else None,
                    appointment,
                ))
            audio_file = form.cleaned_data.get('audio_file')
            if audio_file:
                saved_attachments.append(save_patient_attachment(
                    patient,
                    request.user,
                    audio_file,
                    ClinicalAttachment.AttachmentType.AUDIO,
                    'Explicacion de voz del paciente',
                    note,
                    None,
                    appointment,
                ))
        log_action(
            request,
            'subir_archivo_clinico_paciente',
            patient,
            f'{len(saved_attachments)} archivo(s) enviado(s) para revision',
        )
        messages.success(request, 'Informacion recibida. Enfermeria la organizara y la enviara al medico.')
        return redirect('patient_attachments')
    attachments = patient.attachments.select_related(
        'appointment',
        'exam_order',
        'reviewed_by',
    )[:40]
    return render(request, 'care/patient_attachments.html', {
        'patient': patient,
        'form': form,
        'attachments': attachments,
    })


@login_required
def attachment_list(request):
    blocked = patient_role_redirect(request)
    if blocked:
        return blocked
    role = current_role(request.user)
    status = request.GET.get('estado', '').strip()
    attachments = ClinicalAttachment.objects.select_related(
        'patient',
        'appointment',
        'exam_order',
        'uploaded_by',
        'reviewed_by',
        'validated_by',
    )
    if role == UserProfile.Role.NURSE:
        default_statuses = [
            ClinicalAttachment.Status.RECEIVED,
            ClinicalAttachment.Status.VALIDATING,
        ]
        status_choices = [
            (ClinicalAttachment.Status.RECEIVED, 'Recibidos'),
            (ClinicalAttachment.Status.VALIDATING, 'En validacion'),
            (ClinicalAttachment.Status.REUPLOAD, 'Solicitados nuevamente'),
        ]
        queue_title = 'Archivos por validar'
        queue_description = 'Compruebe la calidad y vincule cada archivo con su cita u orden.'
    elif role == UserProfile.Role.DOCTOR:
        default_statuses = [
            ClinicalAttachment.Status.READY,
            ClinicalAttachment.Status.PRIORITY,
        ]
        status_choices = [
            (ClinicalAttachment.Status.READY, 'Por revisar'),
            (ClinicalAttachment.Status.PRIORITY, 'Prioritarios'),
            (ClinicalAttachment.Status.REVIEWED, 'Revisados'),
        ]
        queue_title = 'Archivos por revisar'
        queue_description = 'Analice los archivos que enfermeria ya valido y relaciono.'
    else:
        default_statuses = None
        status_choices = ClinicalAttachment.Status.choices
        queue_title = 'Archivos clinicos'
        queue_description = 'Supervise la validacion y revision de los archivos clinicos.'
    allowed_statuses = {value for value, _label in status_choices}
    if status and status in allowed_statuses:
        attachments = attachments.filter(status=status)
    elif default_statuses:
        attachments = attachments.filter(status__in=default_statuses)
    pending_query = ClinicalAttachment.objects.all()
    if default_statuses:
        pending_query = pending_query.filter(status__in=default_statuses)
    return render(request, 'care/attachment_list.html', {
        'attachments': attachments[:100],
        'status_filter': status,
        'status_choices': status_choices,
        'pending_count': pending_query.count(),
        'queue_title': queue_title,
        'queue_description': queue_description,
        'role': role,
    })


@login_required
def attachment_review(request, pk):
    blocked = patient_role_redirect(request)
    if blocked:
        return blocked
    role = current_role(request.user)
    attachment = get_object_or_404(
        ClinicalAttachment.objects.select_related(
            'patient',
            'appointment',
            'exam_order',
            'uploaded_by',
            'reviewed_by',
        ),
        pk=pk,
    )
    if role == UserProfile.Role.DOCTOR and attachment.status not in {
        ClinicalAttachment.Status.READY,
        ClinicalAttachment.Status.PRIORITY,
        ClinicalAttachment.Status.REVIEWED,
    }:
        messages.warning(request, 'Enfermeria todavia no ha validado este archivo.')
        return redirect('attachment_list')
    form = ClinicalAttachmentReviewForm(request.POST or None, instance=attachment, role=role)
    if form.is_valid():
        attachment = form.save(commit=False)
        if role == UserProfile.Role.NURSE and attachment.status in {
            ClinicalAttachment.Status.READY,
            ClinicalAttachment.Status.REUPLOAD,
            ClinicalAttachment.Status.PRIORITY,
        }:
            attachment.validated_by = request.user
            attachment.validated_at = timezone.now()
        if role == UserProfile.Role.DOCTOR and attachment.status == ClinicalAttachment.Status.REVIEWED:
            attachment.reviewed_by = request.user
            attachment.reviewed_at = timezone.now()
        attachment.save()
        update_attachment_context(attachment)
        log_action(
            request,
            'revisar_archivo_clinico',
            attachment.patient,
            f'{attachment.get_status_display()} - {attachment.get_clinical_action_display()}',
        )
        if attachment.status == ClinicalAttachment.Status.PRIORITY:
            messages.warning(request, 'Archivo marcado para atencion prioritaria.')
        else:
            messages.success(request, 'Revision clinica guardada y visible para el paciente.')
        return redirect('attachment_review', pk=attachment.pk)
    log_action(request, 'abrir_archivo_clinico', attachment.patient, attachment.get_attachment_type_display())
    return render(request, 'care/attachment_review.html', {
        'attachment': attachment,
        'form': form,
        'role': role,
    })


@login_required
def attachment_download(request, pk):
    attachment = get_object_or_404(ClinicalAttachment.objects.select_related('patient'), pk=pk)
    blocked = patient_owner_redirect(request, attachment.patient)
    if blocked:
        return blocked
    log_action(request, 'descargar_archivo_clinico', attachment.patient, attachment.original_filename)
    attachment.file.open('rb')
    return FileResponse(
        attachment.file,
        as_attachment=False,
        filename=attachment.original_filename or f'archivo-clinico-{attachment.pk}',
        content_type=attachment.mime_type or 'application/octet-stream',
    )


@login_required
def account_settings(request):
    form = AccountUpdateForm(request.POST or None, user=request.user)
    if form.is_valid():
        form.save()
        messages.success(request, 'Datos de cuenta actualizados.')
        return redirect('account_settings')
    return render(request, 'care/account_settings.html', {'form': form})


@login_required
def account_password_change(request):
    form = PasswordChangeForm(request.user, request.POST or None)
    if form.is_valid():
        user = form.save()
        if hasattr(user, 'care_profile'):
            user.care_profile.must_change_password = False
            user.care_profile.save(update_fields=['must_change_password', 'updated_at'])
        update_session_auth_hash(request, user)
        messages.success(request, 'Clave actualizada correctamente.')
        return redirect('dashboard')
    return render(request, 'care/account_password.html', {'form': form})


@login_required
def patient_list(request):
    blocked = patient_role_redirect(request)
    if blocked:
        return blocked
    query = request.GET.get('q', '').strip()
    patients = Patient.objects.select_related('parish').filter(active=True)
    if query:
        patients = patients.filter(
            Q(first_name__icontains=query)
            | Q(last_name__icontains=query)
            | Q(national_id__icontains=query)
            | Q(phone__icontains=query)
            | Q(community__icontains=query)
        )
    return render(request, 'care/patient_list.html', {'patients': patients[:80], 'query': query})


@login_required
def patient_detail(request, pk):
    blocked = patient_role_redirect(request)
    if blocked:
        return blocked
    patient = get_object_or_404(Patient.objects.select_related('parish', 'community_ref'), pk=pk)
    log_action(request, 'ver_paciente', patient, 'Consulta de ficha clinica')
    return render(request, 'care/patient_detail.html', {
        'patient': patient,
        'condition_cards': condition_cards_for(patient),
        'appointments': patient.appointments.select_related('doctor')[:8],
        'vitals': patient.vital_signs.all()[:8],
        'consents': patient.consents.all()[:4],
        'prescriptions': patient.prescriptions.all()[:5],
        'exam_orders': patient.exam_orders.all()[:5],
        'referrals': patient.referrals.all()[:5],
        'attachments': patient.attachments.all()[:5],
        'clinical_entries': patient.clinical_entries.select_related('provider')[:6],
    })


@login_required
def patient_condition_create(request):
    blocked = patient_role_redirect(request)
    if blocked:
        return blocked
    initial = {}
    patient_id = request.GET.get('patient')
    if patient_id:
        initial['patient'] = patient_id
    form = PatientConditionForm(request.POST or None, initial=initial)
    if form.is_valid():
        patient = form.cleaned_data['patient']
        condition, created = PatientCondition.objects.update_or_create(
            patient=patient,
            condition_type=form.cleaned_data['condition_type'],
            defaults={
                'status': form.cleaned_data['status'],
                'notes': form.cleaned_data['notes'],
                'recorded_by': request.user,
                'recorded_at': timezone.now(),
            },
        )
        action = 'registrada' if created else 'actualizada'
        log_action(request, 'enfermedad_preexistente', patient, f'Condicion {condition.get_condition_type_display()} {action}')
        messages.success(request, f'Enfermedad preexistente {action} correctamente.')
        return redirect(patient)
    return render(request, 'care/form.html', {'form': form, 'title': 'Registrar enfermedad preexistente'})


@login_required
def patient_access_resend(request, pk):
    blocked = patient_role_redirect(request)
    if blocked:
        return blocked
    patient = get_object_or_404(Patient.objects.select_related('parish'), pk=pk)
    if request.method != 'POST':
        return redirect(patient)
    whatsapp_message = reset_patient_access(request, patient)
    log_action(request, 'reenviar_acceso_paciente', patient, 'Clave temporal regenerada')
    messages.success(request, 'Se genero una nueva clave temporal para el paciente.')
    if patient.email:
        messages.info(request, 'La nueva clave temporal fue enviada al correo registrado.')
    if whatsapp_message.status == WhatsAppMessage.Status.SENT:
        messages.info(request, 'La nueva clave temporal fue enviada por WhatsApp.')
        return redirect(patient)
    messages.info(request, 'WhatsApp esta en modo prueba: abra el mensaje preparado para enviarlo.')
    return redirect('whatsapp_message_detail', pk=whatsapp_message.pk)


@login_required
def patient_create(request):
    blocked = patient_role_redirect(request)
    if blocked:
        return blocked
    form = PatientForm(request.POST or None)
    if form.is_valid():
        with transaction.atomic():
            patient = form.save()
            whatsapp_message = create_patient_access(request, patient)
        log_action(request, 'crear_paciente', patient, 'Registro desde panel web')
        messages.success(request, 'Paciente registrado con acceso a la plataforma. Usuario: cedula del paciente. Se genero una clave temporal.')
        if patient.email:
            messages.info(request, 'La clave temporal fue enviada al correo registrado.')
        if whatsapp_message:
            if whatsapp_message.status == WhatsAppMessage.Status.SENT:
                messages.info(request, 'La clave temporal fue enviada por WhatsApp.')
            else:
                messages.info(request, 'WhatsApp esta en modo prueba: abra el mensaje preparado para enviarlo.')
                return redirect('whatsapp_message_detail', pk=whatsapp_message.pk)
        return redirect(patient)
    return render(request, 'care/form.html', {'form': form, 'title': 'Registrar paciente'})


@login_required
def patient_access_create(request):
    blocked = patient_role_redirect(request)
    if blocked:
        return blocked
    form = PatientAccessForm(request.POST or None)
    if form.is_valid():
        patient = form.cleaned_data['patient']
        with transaction.atomic():
            whatsapp_message = create_patient_access(request, patient)
        log_action(request, 'crear_acceso_paciente', patient, 'Usuario web para paciente')
        messages.success(request, 'Acceso del paciente creado correctamente. Usuario: cedula del paciente. Se genero una clave temporal.')
        if patient.email:
            messages.info(request, 'La clave temporal fue enviada al correo registrado.')
        if whatsapp_message:
            if whatsapp_message.status == WhatsAppMessage.Status.SENT:
                messages.info(request, 'La clave temporal fue enviada por WhatsApp.')
            else:
                messages.info(request, 'WhatsApp esta en modo prueba: abra el mensaje preparado para enviarlo.')
                return redirect('whatsapp_message_detail', pk=whatsapp_message.pk)
        return redirect(patient)
    return render(request, 'care/form.html', {'form': form, 'title': 'Crear acceso de paciente'})


@login_required
def doctor_list(request):
    blocked = patient_role_redirect(request)
    if blocked:
        return blocked
    doctors = DoctorProfile.objects.select_related('user', 'specialty').all()
    return render(request, 'care/doctor_list.html', {'doctors': doctors})


@login_required
def doctor_create(request):
    blocked = patient_role_redirect(request)
    if blocked:
        return blocked
    form = DoctorCreateForm(request.POST or None)
    if form.is_valid():
        doctor = form.save()
        send_mail(
            subject='Acceso temporal a Mi Doctor Virtual',
            message=(
                f'Usuario: {doctor.user.username}\n'
                f'Clave temporal: {form.temp_password}\n'
                'Debe cambiarla al ingresar por primera vez.'
            ),
            from_email='no-reply@midoctorvirtual.local',
            recipient_list=[doctor.user.email],
            fail_silently=True,
        )
        log_action(request, 'crear_medico', detail=str(doctor))
        messages.success(request, f'Medico creado. Usuario: {doctor.user.username}. Clave temporal: {form.temp_password}. En produccion se enviaria solo al correo.')
        return redirect('doctor_list')
    return render(request, 'care/form.html', {'form': form, 'title': 'Crear medico'})


@login_required
def specialty_list(request):
    blocked = patient_role_redirect(request)
    if blocked:
        return blocked
    specialties = Specialty.objects.annotate(total=Count('doctors')).order_by('name')
    return render(request, 'care/specialty_list.html', {'specialties': specialties})


@login_required
def specialty_create(request):
    blocked = patient_role_redirect(request)
    if blocked:
        return blocked
    form = SpecialtyForm(request.POST or None)
    if form.is_valid():
        specialty = form.save()
        log_action(request, 'crear_especialidad', detail=specialty.name)
        messages.success(request, 'Especialidad creada correctamente.')
        return redirect('specialty_list')
    return render(request, 'care/form.html', {'form': form, 'title': 'Crear especialidad'})


@login_required
def device_list(request):
    blocked = patient_role_redirect(request)
    if blocked:
        return blocked
    devices = MedicalDevice.objects.select_related('patient', 'parish').all()
    return render(request, 'care/device_list.html', {'devices': devices})


@login_required
def device_create(request):
    blocked = patient_role_redirect(request)
    if blocked:
        return blocked
    form = MedicalDeviceForm(request.POST or None)
    if form.is_valid():
        device = form.save()
        log_action(request, 'registrar_dispositivo_conectado', device.patient, device.external_id)
        messages.success(request, 'Dispositivo conectado registrado correctamente.')
        return redirect('device_list')
    return render(request, 'care/form.html', {'form': form, 'title': 'Registrar dispositivo conectado'})


@login_required
def appointment_list(request):
    blocked = patient_role_redirect(request)
    if blocked:
        return blocked
    appointments = Appointment.objects.select_related('patient', 'doctor', 'specialty').all()[:200]
    return render(request, 'care/appointment_list.html', {'appointments': appointments})


@login_required
def appointment_update(request, pk):
    blocked = patient_role_redirect(request)
    if blocked:
        return blocked
    appointment = get_object_or_404(Appointment, pk=pk)
    form = AppointmentForm(request.POST or None, instance=appointment)
    if form.is_valid():
        appointment = form.save()
        log_action(request, 'actualizar_turno', appointment.patient, appointment.reason)
        messages.success(request, 'Turno actualizado.')
        return redirect('appointment_list')
    return render(request, 'care/form.html', {'form': form, 'title': 'Editar turno'})


@login_required
def appointment_delete(request, pk):
    blocked = patient_role_redirect(request)
    if blocked:
        return blocked
    appointment = get_object_or_404(Appointment, pk=pk)
    patient = appointment.patient
    if request.method == 'POST':
        log_action(request, 'eliminar_turno', patient, str(appointment))
        appointment.delete()
        messages.success(request, 'Turno eliminado.')
        return redirect('appointment_list')
    return render(request, 'care/confirm_delete.html', {'object': appointment, 'title': 'Eliminar turno'})


@login_required
def slot_list(request):
    blocked = patient_role_redirect(request)
    if blocked:
        return blocked
    selected_specialty = parse_int(request.GET.get('specialty'))
    selected_doctor = parse_int(request.GET.get('doctor'))
    calendar_start = parse_date(request.GET.get('date'))
    slots = AppointmentSlot.objects.select_related('doctor', 'specialty').all()
    appointments = Appointment.objects.exclude(
        status__in=[Appointment.Status.CANCELLED, Appointment.Status.NO_SHOW]
    ).select_related('doctor', 'specialty', 'patient')
    if selected_specialty:
        slots = slots.filter(specialty_id=selected_specialty)
        appointments = appointments.filter(specialty_id=selected_specialty)
    if selected_doctor:
        slots = slots.filter(doctor_id=selected_doctor)
        appointments = appointments.filter(doctor_id=selected_doctor)
    doctor_profiles = DoctorProfile.objects.select_related('user', 'specialty').filter(active=True)
    if selected_specialty:
        doctor_profiles = doctor_profiles.filter(specialty_id=selected_specialty)
    calendar_days = build_calendar_days(slots.filter(status=AppointmentSlot.Status.AVAILABLE), appointments, calendar_start, include_patient=True)
    return render(request, 'care/slot_list.html', {
        'slots': slots[:200],
        'specialties': Specialty.objects.filter(active=True),
        'doctor_profiles': doctor_profiles,
        'selected_specialty': selected_specialty,
        'selected_doctor': selected_doctor,
        'calendar_start': calendar_start,
        'calendar_days': calendar_days,
    })


@login_required
def slot_create(request):
    blocked = patient_role_redirect(request)
    if blocked:
        return blocked
    form = AppointmentSlotForm(request.POST or None)
    if form.is_valid():
        slot = form.save()
        messages.success(request, 'Turno disponible creado.')
        return redirect('slot_list')
    return render(request, 'care/form.html', {'form': form, 'title': 'Crear turno disponible'})


@login_required
def patient_book_appointment(request):
    patient = getattr(request.user, 'patient_record', None)
    if not patient:
        messages.warning(request, 'Su usuario no esta vinculado a una ficha de paciente.')
        return redirect('dashboard')
    form = PatientAppointmentBookingForm(request.POST or None, patient=patient)
    if form.is_valid():
        reason = form.cleaned_data['reason']
        symptoms = form.cleaned_data.get('symptoms', '')
        priority = risk_to_priority(f'{reason} {symptoms}')
        assignment_mode = request.POST.get('assignment_mode', 'manual')
        contact_method = form.cleaned_data.get('contact_method', 'videollamada_app')
        contact_channel = form.contact_channel_label()

        try:
            with transaction.atomic():
                if assignment_mode == 'auto':
                    preferred_doctor = form.cleaned_data.get('doctor') or patient.assigned_specialist
                    slot, assignment_reason = select_best_slot(
                        patient=patient,
                        specialty=form.cleaned_data.get('specialty'),
                        preferred_doctor=preferred_doctor,
                        start_date=form.cleaned_data.get('date'),
                    )
                else:
                    slot = form.cleaned_data.get('slot')
                    assignment_reason = 'turno_elegido'
                    if not slot:
                        form.add_error('slot', 'Marque un turno libre o use la asignacion automatica.')
                        raise ValueError('Sin turno seleccionado')
                appointment = create_appointment_from_slot(
                    request,
                    patient,
                    slot,
                    reason,
                    symptoms,
                    priority=priority,
                    channel=contact_channel,
                )
                configure_appointment_connection(request, appointment, contact_method)
        except ValueError as error:
            if not form.errors.get('slot'):
                form.add_error('slot', str(error))
        else:
            log_action(request, 'solicitar_cita_paciente', patient, assignment_reason)
            if priority == Appointment.Priority.URGENT:
                messages.warning(request, 'Cita urgente solicitada. Se envio alerta al medico asignado; si hay signos graves acuda al centro de salud.')
            else:
                messages.success(request, 'Cita solicitada. Se asigno el medico disponible mas oportuno.')
            messages.info(
                request,
                f'Asignado a {doctor_display(appointment.doctor)} para el {appointment.scheduled_for:%d/%m/%Y %H:%M}.',
            )
            return redirect('patient_portal')

    selected_specialty = parse_int(request.GET.get('specialty') or request.POST.get('specialty'))
    selected_doctor = parse_int(request.GET.get('doctor') or request.POST.get('doctor'))
    selected_date_raw = request.GET.get('date') or request.POST.get('date')
    calendar_start = parse_date(selected_date_raw)
    slots = patient_allowed_slots(patient)
    if selected_specialty:
        slots = slots.filter(specialty_id=selected_specialty)
    if selected_doctor:
        slots = slots.filter(doctor_id=selected_doctor)

    appointments = Appointment.objects.exclude(
        status__in=[Appointment.Status.CANCELLED, Appointment.Status.NO_SHOW]
    ).select_related('doctor', 'specialty', 'patient')
    if selected_specialty:
        appointments = appointments.filter(specialty_id=selected_specialty)
    if selected_doctor:
        appointments = appointments.filter(doctor_id=selected_doctor)

    doctor_profiles = DoctorProfile.objects.select_related('user', 'specialty').filter(active=True)
    if selected_specialty:
        doctor_profiles = doctor_profiles.filter(specialty_id=selected_specialty)
    available_doctors = doctor_profiles.filter(
        user__availability_slots__in=slots.filter(starts_at__date=calendar_start)
    ).distinct()
    calendar_days = build_calendar_days(slots, appointments, calendar_start, include_patient=False)
    return render(request, 'care/patient_book.html', {
        'form': form,
        'patient': patient,
        'specialties': Specialty.objects.filter(active=True),
        'doctor_profiles': doctor_profiles,
        'available_doctors': available_doctors,
        'selected_specialty': selected_specialty,
        'selected_doctor': selected_doctor,
        'calendar_start': calendar_start,
        'calendar_days': calendar_days,
        'free_count': slots.filter(starts_at__date__gte=calendar_start, starts_at__date__lte=calendar_start + timedelta(days=6)).count(),
        'busy_count': appointments.filter(scheduled_for__date__gte=calendar_start, scheduled_for__date__lte=calendar_start + timedelta(days=6)).count(),
    })


@login_required
def patient_appointment_join(request, pk):
    appointment = get_object_or_404(
        Appointment.objects.select_related('patient', 'doctor', 'specialty'),
        pk=pk,
    )
    blocked = patient_owner_redirect(request, appointment.patient)
    if blocked:
        return blocked
    doctor_phone_number = doctor_phone(appointment.doctor)
    whatsapp_url = ''
    if doctor_phone_number:
        whatsapp_url = whatsapp_web_url(
            doctor_phone_number,
            (
                'Hola doctor/a. Soy paciente de Mi Doctor Virtual y tengo una cita '
                f'el {appointment.scheduled_for:%d/%m/%Y %H:%M}.'
            ),
        )
    log_action(request, 'abrir_sala_cita', appointment.patient, f'Cita {appointment.pk} - {appointment.channel}')
    return render(request, 'care/patient_appointment_join.html', {
        'appointment': appointment,
        'doctor_phone': doctor_phone_number,
        'whatsapp_url': whatsapp_url,
    })


def public_appointment_request(request):
    form = PublicAppointmentRequestForm(request.POST or None)
    if form.is_valid():
        form.save()
        messages.success(request, 'Solicitud enviada. El equipo de salud le contactara por WhatsApp o telefono.')
        return redirect('public_appointment_request')
    return render(request, 'care/public_appointment.html', {'form': form})


@login_required
def prescription_list(request):
    blocked = patient_role_redirect(request)
    if blocked:
        return blocked
    prescriptions = Prescription.objects.select_related('patient', 'doctor').all()
    return render(request, 'care/prescription_list.html', {'prescriptions': prescriptions})


@login_required
def prescription_create(request):
    blocked = patient_role_redirect(request)
    if blocked:
        return blocked
    form = PrescriptionForm(request.POST or None)
    if form.is_valid():
        prescription = form.save()
        log_action(request, 'crear_receta', prescription.patient, prescription.code)
        messages.success(request, 'Receta creada. Puede imprimir, generar PDF o enviar resumen por WhatsApp.')
        return redirect('prescription_list')
    return render(request, 'care/form.html', {'form': form, 'title': 'Crear receta medica'})


@login_required
def prescription_pdf(request, pk):
    prescription = get_object_or_404(Prescription.objects.select_related('patient', 'doctor'), pk=pk)
    blocked = patient_owner_redirect(request, prescription.patient)
    if blocked:
        return blocked
    prescription.printed_count += 1
    prescription.save(update_fields=['printed_count', 'updated_at'])
    log_action(request, 'pdf_receta', prescription.patient, prescription.code)
    patient = prescription.patient
    metadata = [
        ('Codigo', prescription.code),
        ('Fecha', timezone.localtime(prescription.created_at).strftime('%d/%m/%Y')),
        ('Paciente', patient.full_name),
        ('Historia clinica', patient.clinical_record_number),
        ('Identificacion', patient.masked_id),
        ('Medico', prescription.doctor.get_full_name() or prescription.doctor.username),
    ]
    sections = [
        ('Diagnostico', prescription.diagnosis or 'No registrado'),
        ('Medicamentos, dosis y frecuencia', prescription.medications),
        ('Indicaciones para el paciente', prescription.indications or 'Seguir las indicaciones del profesional de salud.'),
        ('Nota de seguridad', 'Este documento debe ser validado por el medico tratante. No automedicarse ni compartir medicamentos.'),
    ]
    return build_clinical_pdf('Receta medica', metadata, sections, f'{prescription.code}.pdf')


@login_required
def prescription_whatsapp(request, pk):
    prescription = get_object_or_404(Prescription.objects.select_related('patient'), pk=pk)
    blocked = patient_owner_redirect(request, prescription.patient)
    if blocked:
        return blocked
    return render(request, 'care/whatsapp_text.html', {'title': 'Texto para WhatsApp - Receta', 'text': prescription.whatsapp_text()})


@login_required
def exam_order_list(request):
    blocked = patient_role_redirect(request)
    if blocked:
        return blocked
    orders = ExamOrder.objects.select_related('patient', 'doctor').all()
    return render(request, 'care/exam_order_list.html', {'orders': orders})


@login_required
def exam_order_create(request):
    blocked = patient_role_redirect(request)
    if blocked:
        return blocked
    form = ExamOrderForm(request.POST or None)
    if form.is_valid():
        order = form.save()
        log_action(request, 'crear_orden_examen', order.patient, order.code)
        messages.success(request, 'Orden creada. Puede imprimir, generar PDF o enviar resumen por WhatsApp.')
        return redirect('exam_order_list')
    return render(request, 'care/form.html', {'form': form, 'title': 'Crear orden de examenes'})


@login_required
def exam_order_pdf(request, pk):
    order = get_object_or_404(ExamOrder.objects.select_related('patient', 'doctor'), pk=pk)
    blocked = patient_owner_redirect(request, order.patient)
    if blocked:
        return blocked
    order.printed_count += 1
    order.save(update_fields=['printed_count', 'updated_at'])
    log_action(request, 'pdf_orden_examen', order.patient, order.code)
    patient = order.patient
    metadata = [
        ('Codigo', order.code),
        ('Fecha', timezone.localtime(order.created_at).strftime('%d/%m/%Y')),
        ('Paciente', patient.full_name),
        ('Historia clinica', patient.clinical_record_number),
        ('Identificacion', patient.masked_id),
        ('Medico', order.doctor.get_full_name() or order.doctor.username),
    ]
    sections = [
        ('Examenes solicitados', order.exams),
        ('Motivo clinico', order.clinical_reason or 'No registrado'),
        ('Estado de la orden', order.get_status_display()),
        ('Indicacion para laboratorio', 'Presentar este documento y registrar resultados para revision del medico solicitante.'),
    ]
    return build_clinical_pdf('Orden de examenes', metadata, sections, f'{order.code}.pdf')


@login_required
def exam_order_whatsapp(request, pk):
    order = get_object_or_404(ExamOrder.objects.select_related('patient'), pk=pk)
    blocked = patient_owner_redirect(request, order.patient)
    if blocked:
        return blocked
    return render(request, 'care/whatsapp_text.html', {'title': 'Texto para WhatsApp - Orden', 'text': order.whatsapp_text()})


@login_required
def referral_list(request):
    blocked = patient_role_redirect(request)
    if blocked:
        return blocked
    referrals = Referral.objects.select_related('patient', 'from_doctor', 'to_specialty', 'to_doctor').all()
    return render(request, 'care/referral_list.html', {'referrals': referrals})


@login_required
def referral_create(request):
    blocked = patient_role_redirect(request)
    if blocked:
        return blocked
    form = ReferralForm(request.POST or None)
    if form.is_valid():
        referral = form.save()
        log_action(request, 'crear_derivacion', referral.patient, referral.to_specialty.name)
        messages.success(request, 'Derivacion registrada para seguimiento por especialidad.')
        return redirect('referral_list')
    return render(request, 'care/form.html', {'form': form, 'title': 'Crear derivacion'})


@login_required
def attachment_create(request):
    blocked = patient_role_redirect(request)
    if blocked:
        return blocked
    form = ClinicalAttachmentForm(request.POST or None, request.FILES or None)
    if form.is_valid():
        attachment = form.save(commit=False)
        attachment.uploaded_by = request.user
        if attachment.source_channel == ClinicalAttachment.SourceChannel.STAFF:
            attachment.consent_confirmed = True
        attachment.status = ClinicalAttachment.Status.RECEIVED
        set_attachment_file_metadata(attachment, form.cleaned_data['file'])
        attachment.save()
        update_attachment_context(attachment)
        log_action(request, 'subir_archivo_clinico', attachment.patient, attachment.get_attachment_type_display())
        messages.success(request, 'Archivo clinico guardado en la historia del paciente.')
        return redirect('attachment_review', pk=attachment.pk)
    return render(request, 'care/form.html', {'form': form, 'title': 'Subir foto o archivo clinico'})


@login_required
def reminder_list(request):
    blocked = patient_role_redirect(request)
    if blocked:
        return blocked
    reminders = CareReminder.objects.select_related('patient', 'appointment').all()[:100]
    return render(request, 'care/reminder_list.html', {'reminders': reminders})


@login_required
def reminder_create(request):
    blocked = patient_role_redirect(request)
    if blocked:
        return blocked
    form = CareReminderForm(request.POST or None)
    if form.is_valid():
        reminder = form.save()
        log_action(request, 'crear_recordatorio', reminder.patient, reminder.message[:120])
        messages.success(request, 'Recordatorio creado para WhatsApp/plataforma.')
        return redirect('reminder_list')
    return render(request, 'care/form.html', {'form': form, 'title': 'Crear recordatorio'})


@login_required
def appointment_create(request):
    blocked = patient_role_redirect(request)
    if blocked:
        return blocked
    form = AppointmentForm(request.POST or None)
    if form.is_valid():
        appointment = form.save(commit=False)
        appointment.channel = 'WhatsApp'
        appointment.status = Appointment.Status.REQUESTED
        appointment.save()
        log_action(request, 'crear_turno', appointment.patient, appointment.reason)
        messages.success(request, 'Turno creado y listo para confirmarse por WhatsApp.')
        return redirect('dashboard')
    return render(request, 'care/form.html', {'form': form, 'title': 'Crear turno'})


@login_required
def vital_create(request):
    blocked = patient_role_redirect(request)
    if blocked:
        return blocked
    form = VitalSignForm(request.POST or None)
    if form.is_valid():
        vital = form.save(commit=False)
        vital.recorded_by = request.user
        vital.save()
        log_action(request, 'registrar_signos', vital.patient, f'Fuente: {vital.source}')
        if vital.is_alert:
            messages.warning(request, 'Signos registrados con alerta clinica. Revise al paciente.')
        else:
            messages.success(request, 'Signos vitales registrados.')
        return redirect(vital.patient)
    return render(request, 'care/form.html', {'form': form, 'title': 'Registrar signos vitales'})


@login_required
def consent_create(request):
    blocked = patient_role_redirect(request)
    if blocked:
        return blocked
    initial = {
        'consent_text': 'Acepto recibir orientacion y teleconsulta por canales digitales. Entiendo que en emergencias debo acudir al establecimiento de salud mas cercano.',
    }
    form = ConsentForm(request.POST or None, initial=initial)
    if form.is_valid():
        consent = form.save(commit=False)
        consent.recorded_by = request.user
        consent.save()
        log_action(request, 'registrar_consentimiento', consent.patient, consent.channel)
        messages.success(request, 'Consentimiento registrado.')
        return redirect(consent.patient)
    return render(request, 'care/form.html', {'form': form, 'title': 'Registrar consentimiento'})


@login_required
def teleconsultation_create(request):
    blocked = patient_role_redirect(request)
    if blocked:
        return blocked
    form = TeleconsultationForm(request.POST or None)
    if form.is_valid():
        teleconsultation = form.save()
        appointment = teleconsultation.appointment
        appointment.status = Appointment.Status.COMPLETED
        appointment.save(update_fields=['status', 'updated_at'])
        log_action(request, 'cerrar_teleconsulta', appointment.patient, teleconsultation.diagnosis)
        messages.success(request, 'Teleconsulta guardada en la historia del paciente.')
        return redirect(appointment.patient)
    return render(request, 'care/form.html', {'form': form, 'title': 'Registrar teleconsulta'})


@login_required
def clinical_entry_create(request):
    blocked = patient_role_redirect(request)
    if blocked:
        return blocked
    form = ClinicalRecordEntryForm(request.POST or None, initial={'provider': request.user})
    if form.is_valid():
        entry = form.save()
        log_action(request, 'registrar_historia_clinica', entry.patient, entry.chief_complaint)
        messages.success(request, 'Entrada de historia clinica guardada.')
        return redirect(entry.patient)
    return render(request, 'care/form.html', {'form': form, 'title': 'Registrar historia clinica'})


@login_required
def whatsapp_flow(request):
    recent_messages = WhatsAppMessage.objects.select_related('patient', 'created_by')[:8]
    return render(request, 'care/whatsapp_flow.html', {'recent_messages': recent_messages})


@login_required
def whatsapp_test_send(request):
    if request.method != 'POST':
        return redirect('whatsapp_flow')
    phone = request.POST.get('phone', '').strip()
    recipient_name = request.POST.get('recipient_name', '').strip() or 'Prueba WhatsApp'
    text = request.POST.get('message', '').strip()
    if not phone or not text:
        messages.error(request, 'Ingrese telefono y mensaje para probar WhatsApp.')
        return redirect('whatsapp_flow')
    result = send_whatsapp_text(phone, text)
    whatsapp_message = WhatsAppMessage.objects.create(
        recipient_phone=phone,
        recipient_name=recipient_name,
        message=text,
        provider=result['provider'],
        status=result['status'],
        external_id=result.get('external_id', ''),
        error=result.get('error', ''),
        sent_at=timezone.now() if result['status'] == WhatsAppMessage.Status.SENT else None,
        created_by=request.user,
    )
    log_action(request, 'probar_whatsapp', detail=f'{phone} - {whatsapp_message.status}')
    if whatsapp_message.status == WhatsAppMessage.Status.SENT:
        messages.success(request, 'Mensaje enviado por WhatsApp Cloud API.')
    elif whatsapp_message.status == WhatsAppMessage.Status.FAILED:
        messages.error(request, 'No se pudo enviar por WhatsApp Cloud API. Revise la configuracion.')
    else:
        messages.info(request, 'Mensaje preparado. Abra WhatsApp para enviarlo en modo prueba.')
    return redirect('whatsapp_message_detail', pk=whatsapp_message.pk)


@login_required
def whatsapp_message_detail(request, pk):
    whatsapp_message = get_object_or_404(WhatsAppMessage.objects.select_related('patient', 'created_by'), pk=pk)
    web_url = whatsapp_message.external_id
    if not web_url.startswith('https://wa.me/'):
        web_url = whatsapp_web_url(whatsapp_message.recipient_phone, whatsapp_message.message)
    return render(request, 'care/whatsapp_message.html', {
        'whatsapp_message': whatsapp_message,
        'whatsapp_url': web_url,
    })


def patient_for_whatsapp(phone):
    normalized = normalize_phone(phone)
    for patient in Patient.objects.filter(whatsapp_enabled=True).select_related('user'):
        if normalize_phone(patient.phone) == normalized:
            return patient
    return None


def whatsapp_attachment_context(patient, message, caption):
    order = None
    appointment = None
    order_match = re.search(r'ORD-[A-Z0-9-]+', caption.upper())
    if order_match:
        order = patient.exam_orders.filter(code__iexact=order_match.group(0)).first()
    if not order and any(word in caption.lower() for word in ('resultado', 'examen', 'laboratorio')):
        order = patient.exam_orders.exclude(status=ExamOrder.Status.REVIEWED).order_by('-created_at').first()
    if order:
        appointment = order.appointment
    elif message.get('type') in {'image', 'audio'}:
        appointment = patient.appointments.filter(
            scheduled_for__gte=timezone.now(),
        ).exclude(
            status__in=[Appointment.Status.CANCELLED, Appointment.Status.NO_SHOW],
        ).order_by('scheduled_for').first()
    return order, appointment


def valid_whatsapp_signature(request):
    app_secret = getattr(settings, 'WHATSAPP_APP_SECRET', '')
    signature = request.headers.get('X-Hub-Signature-256', '')
    if not app_secret or not signature.startswith('sha256='):
        return False
    expected = hmac.new(
        app_secret.encode('utf-8'),
        request.body,
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(signature[7:], expected)


@csrf_exempt
def whatsapp_webhook(request):
    verify_token = getattr(settings, 'WHATSAPP_WEBHOOK_VERIFY_TOKEN', '')
    if request.method == 'GET':
        if (
            verify_token
            and request.GET.get('hub.mode') == 'subscribe'
            and hmac.compare_digest(request.GET.get('hub.verify_token', ''), verify_token)
        ):
            return HttpResponse(request.GET.get('hub.challenge', ''))
        return HttpResponse('Webhook no configurado o token invalido.', status=403)
    if request.method != 'POST':
        return HttpResponse(status=405)
    if not valid_whatsapp_signature(request):
        return HttpResponse('Firma invalida.', status=403)
    try:
        payload = json.loads(request.body.decode('utf-8'))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return HttpResponse('Contenido invalido.', status=400)
    received = 0
    for entry in payload.get('entry', []):
        for change in entry.get('changes', []):
            value = change.get('value', {})
            for message in value.get('messages', []):
                message_type = message.get('type')
                if message_type not in {'image', 'document', 'audio'}:
                    continue
                patient = patient_for_whatsapp(message.get('from', ''))
                if not patient:
                    continue
                media_payload = message.get(message_type, {})
                media_id = media_payload.get('id')
                if not media_id:
                    continue
                caption = (media_payload.get('caption') or '').strip()
                try:
                    downloaded = download_whatsapp_media(media_id)
                except (ValueError, HTTPError, URLError, TimeoutError):
                    continue
                if downloaded['mime_type'] not in {
                    'application/pdf',
                    'image/jpeg',
                    'image/png',
                    'audio/aac',
                    'audio/amr',
                    'audio/mpeg',
                    'audio/mp4',
                    'audio/ogg',
                    'audio/opus',
                    'audio/webm',
                }:
                    continue
                order, appointment = whatsapp_attachment_context(patient, message, caption)
                if message_type == 'image':
                    attachment_type = ClinicalAttachment.AttachmentType.PHOTO
                    if any(word in caption.lower() for word in ('radiografia', 'ecografia', 'imagen diagnostica')):
                        attachment_type = ClinicalAttachment.AttachmentType.DIAGNOSTIC_IMAGE
                elif message_type == 'audio':
                    attachment_type = ClinicalAttachment.AttachmentType.AUDIO
                else:
                    attachment_type = (
                        ClinicalAttachment.AttachmentType.LAB_RESULT
                        if order else ClinicalAttachment.AttachmentType.DOCUMENT
                    )
                original_filename = (
                    media_payload.get('filename')
                    or downloaded['filename']
                )[:220]
                consent_confirmed = patient.consents.filter(accepted=True).exists()
                attachment = ClinicalAttachment(
                    patient=patient,
                    appointment=appointment,
                    exam_order=order,
                    uploaded_by=patient.user,
                    attachment_type=attachment_type,
                    source_channel=ClinicalAttachment.SourceChannel.WHATSAPP,
                    original_filename=original_filename,
                    mime_type=downloaded['mime_type'],
                    file_size=len(downloaded['content']),
                    description=caption[:220] or (
                        'Explicacion de voz recibida por WhatsApp'
                        if message_type == 'audio' else 'Archivo recibido por WhatsApp'
                    ),
                    patient_note=caption,
                    consent_confirmed=consent_confirmed,
                    status=(
                        ClinicalAttachment.Status.RECEIVED
                        if consent_confirmed else ClinicalAttachment.Status.VALIDATING
                    ),
                )
                attachment.file.save(
                    original_filename,
                    ContentFile(downloaded['content']),
                    save=False,
                )
                attachment.save()
                update_attachment_context(attachment)
                AuditLog.objects.create(
                    user=patient.user,
                    action='archivo_whatsapp_recibido',
                    patient=patient,
                    detail=f'{attachment.get_attachment_type_display()} - {attachment.get_status_display()}',
                )
                acknowledgment = (
                    'Mi Doctor Virtual recibio su archivo. '
                    'El personal de salud lo revisara y el estado aparecera en Resultados y archivos.'
                )
                result = send_whatsapp_text(patient.phone, acknowledgment)
                WhatsAppMessage.objects.create(
                    patient=patient,
                    recipient_phone=patient.phone,
                    recipient_name=patient.full_name,
                    message=acknowledgment,
                    provider=result['provider'],
                    status=result['status'],
                    external_id=result.get('external_id', ''),
                    error=result.get('error', ''),
                    sent_at=timezone.now() if result['status'] == WhatsAppMessage.Status.SENT else None,
                    created_by=patient.user,
                )
                received += 1
    return JsonResponse({'received': received})


@login_required
def virtual_doctor(request):
    session_id = request.session.get('virtual_doctor_session_id')
    session = None
    if session_id:
        session = VirtualDoctorSession.objects.filter(pk=session_id).first()

    if not session or request.GET.get('nuevo') == '1':
        session = VirtualDoctorSession.objects.create(channel=VirtualDoctorSession.Channel.WEB)
        VirtualDoctorMessage.objects.create(
            session=session,
            sender=VirtualDoctorMessage.Sender.BOT,
            text=welcome_message(),
        )
        request.session['virtual_doctor_session_id'] = session.pk
        log_action(request, 'iniciar_dr_virtual', detail='Nueva preconsulta por web')

    if request.method == 'POST':
        text = request.POST.get('message', '').strip()
        patient_id = request.POST.get('patient')
        if patient_id and not session.patient_id:
            session.patient = Patient.objects.filter(pk=patient_id).first()
        if text:
            patient = session.patient
            VirtualDoctorMessage.objects.create(
                session=session,
                sender=VirtualDoctorMessage.Sender.PATIENT,
                text=text,
            )
            result = build_response(text, patient=patient)
            persist_ai_result(session, result, text=text, patient=patient, user=request.user)
            VirtualDoctorMessage.objects.create(
                session=session,
                sender=VirtualDoctorMessage.Sender.BOT,
                text=result['reply'],
            )
            log_action(request, 'mensaje_dr_virtual', session.patient, f'Riesgo: {session.risk}')
        return redirect('virtual_doctor')

    patients = Patient.objects.filter(active=True).select_related('parish')[:100]
    return render(request, 'care/virtual_doctor.html', {
        'session': session,
        'messages_chat': session.messages.all(),
        'patients': patients,
    })


def mivo_widget_message(request):
    if request.method != 'POST':
        return JsonResponse({'reply': welcome_message()})
    text = request.POST.get('message', '').strip()
    intent = request.POST.get('intent', '').strip()
    normalized = text.lower()

    session_id = request.session.get('mivo_widget_session_id')
    session = VirtualDoctorSession.objects.filter(pk=session_id).first() if session_id else None
    if not session:
        patient = getattr(request.user, 'patient_record', None) if request.user.is_authenticated else None
        session = VirtualDoctorSession.objects.create(channel=VirtualDoctorSession.Channel.WEB, patient=patient)
        request.session['mivo_widget_session_id'] = session.pk
        VirtualDoctorMessage.objects.create(session=session, sender=VirtualDoctorMessage.Sender.BOT, text=welcome_message())

    flow = request.session.get('mivo_flow') or {}

    def save_flow(updated_flow):
        request.session['mivo_flow'] = updated_flow
        request.session.modified = True

    def bot_reply(reply, **extra):
        VirtualDoctorMessage.objects.create(session=session, sender=VirtualDoctorMessage.Sender.BOT, text=reply)
        payload = {'reply': reply}
        payload.update(extra)
        return JsonResponse(payload)

    def current_patient():
        if flow.get('patient_id'):
            patient_obj = Patient.objects.filter(pk=flow['patient_id'], active=True).first()
            if patient_obj:
                return patient_obj
        if session.patient_id:
            return session.patient
        if request.user.is_authenticated:
            return getattr(request.user, 'patient_record', None)
        return None

    if text:
        VirtualDoctorMessage.objects.create(session=session, sender=VirtualDoctorMessage.Sender.PATIENT, text=text)

    if intent == 'cita':
        patient = current_patient()
        flow = {'stage': 'especialidad'}
        if patient:
            flow['patient_id'] = patient.pk
            session.patient = patient
            session.save(update_fields=['patient', 'updated_at'])
            save_flow(flow)
            return bot_reply(
                f'Perfecto, {patient.first_name}. Indique la especialidad que necesita '
                'o escriba <strong>medicina general</strong>. Si tiene un medico preferido lo tomare como preferencia, '
                'pero priorizare el turno mas cercano.'
            )
        flow['stage'] = 'cedula'
        save_flow(flow)
        return bot_reply('Para agendar necesito buscar su ficha. Escriba su cedula de 10 digitos.')

    if intent == 'recordatorios':
        reply = 'Puedo recordar citas, presion diaria, medicacion y controles. El personal de salud registra el recordatorio y usted lo ve en la app o por WhatsApp.'
        return bot_reply(reply, action='reminders')
    if not text:
        return JsonResponse({'reply': welcome_message()})

    if 'cancelar' in normalized or 'reiniciar' in normalized:
        save_flow({})
        return bot_reply('Listo, reinicie la conversacion. Puede escribir <strong>cita</strong>, <strong>urgencia</strong> o contarme sus sintomas.')

    if not flow and any(word in normalized for word in ['cita', 'turno', 'agendar', 'consulta']):
        patient = current_patient()
        flow = {'stage': 'especialidad'}
        if patient:
            flow['patient_id'] = patient.pk
            session.patient = patient
            session.save(update_fields=['patient', 'updated_at'])
            save_flow(flow)
            return bot_reply('Indique especialidad: medicina general, cardiologia, dermatologia u otra disponible.')
        flow['stage'] = 'cedula'
        save_flow(flow)
        return bot_reply('Claro. Para buscar sus datos y crear la cita, escriba su cedula de 10 digitos.')

    if flow.get('stage') == 'cedula':
        national_id = extract_national_id(text)
        patient = Patient.objects.filter(national_id=national_id, active=True).first() if national_id else None
        if not patient:
            return bot_reply(
                'No encontre una ficha con esa cedula. Revise el numero o solicite cita sin registro desde la opcion publica; '
                'enfermeria la convertira en ficha cuando confirme sus datos.'
            )
        session.patient = patient
        session.save(update_fields=['patient', 'updated_at'])
        flow['patient_id'] = patient.pk
        if flow.get('urgent_symptoms'):
            symptoms = flow['urgent_symptoms']
            specialty = find_specialty_for_text(symptoms)
            slot, assignment_reason = select_best_slot(patient=patient, specialty=specialty, preferred_doctor=patient.assigned_specialist)
            if not slot:
                save_flow({})
                return bot_reply('Ya identifique su ficha, pero no hay cupos disponibles. He dejado la informacion para revision del equipo de salud.')
            with transaction.atomic():
                appointment = create_appointment_from_slot(
                    request,
                    patient,
                    slot,
                    'Urgencia reportada por Dr. Mivo',
                    symptoms,
                    priority=Appointment.Priority.URGENT,
                    channel='Dr. Mivo web',
                )
            result = build_response(symptoms, patient=patient)
            persist_ai_result(session, result, text=symptoms, patient=patient, user=request.user)
            save_flow({})
            return bot_reply(
                f'Ya alerte al medico y solicite cita prioritaria para el {appointment.scheduled_for:%d/%m/%Y %H:%M} '
                f'con {doctor_display(appointment.doctor)}. Si los sintomas son graves, acuda al centro de salud mas cercano.',
                action='appointment_created',
            )
        flow['stage'] = 'especialidad'
        save_flow(flow)
        return bot_reply(f'Ficha encontrada: {patient.full_name}. Ahora escriba la especialidad que necesita o medicina general.')

    if flow.get('stage') == 'especialidad':
        patient = current_patient()
        if not patient:
            flow['stage'] = 'cedula'
            save_flow(flow)
            return bot_reply('Antes de elegir especialidad necesito su cedula para buscar la ficha.')
        specialty = resolve_specialty_input(text)
        flow['specialty_id'] = specialty.pk if specialty else None
        flow['stage'] = 'sintomas'
        save_flow(flow)
        return bot_reply(
            f'Usare <strong>{specialty.name if specialty else "Medicina general"}</strong>. '
            'Ahora describa sus sintomas: desde cuando, intensidad, fiebre, presion/temperatura si la tiene y medicamentos actuales.'
        )

    if flow.get('stage') == 'sintomas':
        patient = current_patient()
        if not patient:
            flow['stage'] = 'cedula'
            save_flow(flow)
            return bot_reply('Necesito su cedula para enlazar la cita con su historia clinica.')
        specialty = Specialty.objects.filter(pk=flow.get('specialty_id'), active=True).first() or find_specialty_for_text(text)
        priority = risk_to_priority(text)
        preferred_doctor = patient.assigned_specialist
        slot, assignment_reason = select_best_slot(patient=patient, specialty=specialty, preferred_doctor=preferred_doctor)
        if not slot:
            save_flow({})
            return bot_reply(
                'No encontre cupos libres para esa especialidad. El equipo de salud debe crear agenda o contactarlo por WhatsApp.'
            )
        with transaction.atomic():
            appointment = create_appointment_from_slot(
                request,
                patient,
                slot,
                f'Preconsulta Dr. Mivo - {specialty.name}',
                text,
                priority=priority,
                channel='Dr. Mivo web',
            )
        result = build_response(text, patient=patient)
        persist_ai_result(session, result, text=text, patient=patient, user=request.user)
        save_flow({})
        urgency_note = ' Tambien envie alerta al medico asignado.' if priority == Appointment.Priority.URGENT else ''
        return bot_reply(
            f'Cita solicitada para el {appointment.scheduled_for:%d/%m/%Y %H:%M} con {doctor_display(appointment.doctor)} '
            f'en {appointment.specialty.name}. Estado: Solicitada.{urgency_note}<br><br>'
            'Orientacion preliminar: el medico real revisara la informacion y confirmara diagnostico e indicaciones.',
            action='appointment_created',
        )

    if (classify_risk(text) == 'urgente') or 'urgencia' in normalized:
        patient = current_patient()
        if not patient:
            flow = {'stage': 'cedula', 'urgent_symptoms': text}
            save_flow(flow)
            result = build_response(text)
            persist_ai_result(session, result, text=text, user=request.user)
            return bot_reply(result['reply'] + '<br><br>Para avisar al medico y crear prioridad, escriba su cedula.')
        specialty = find_specialty_for_text(text)
        slot, assignment_reason = select_best_slot(patient=patient, specialty=specialty, preferred_doctor=patient.assigned_specialist)
        if slot:
            with transaction.atomic():
                appointment = create_appointment_from_slot(
                    request,
                    patient,
                    slot,
                    'Urgencia reportada por Dr. Mivo',
                    text,
                    priority=Appointment.Priority.URGENT,
                    channel='Dr. Mivo web',
                )
            result = build_response(text, patient=patient)
            persist_ai_result(session, result, text=text, patient=patient, user=request.user)
            return bot_reply(
                f'Identifico signos de alarma. Solicite cita urgente para el {appointment.scheduled_for:%d/%m/%Y %H:%M} '
                f'con {doctor_display(appointment.doctor)} y envie alerta al medico. Si empeora, acuda al centro de salud.',
                action='urgent_created',
            )

    patient = current_patient()
    result = build_response(text, patient=patient)
    persist_ai_result(session, result, text=text, patient=patient, user=request.user)
    return bot_reply(
        result['reply'],
        risk=result['risk'],
        triage_level=result['triage_level'],
        stage=result['stage'],
        escalated=result['escalated'],
    )


def json_or_form_payload(request):
    if request.content_type and 'application/json' in request.content_type:
        try:
            return json.loads(request.body.decode('utf-8') or '{}')
        except (json.JSONDecodeError, UnicodeDecodeError):
            return {}
    return request.POST


def patient_from_payload_or_user(request, payload):
    if request.user.is_authenticated:
        patient = getattr(request.user, 'patient_record', None)
        if patient:
            return patient
    patient_id = payload.get('patient_id') or payload.get('patient')
    national_id = extract_national_id(payload.get('national_id') or payload.get('cedula') or payload.get('message') or '')
    if patient_id:
        return Patient.objects.filter(pk=patient_id, active=True).first()
    if national_id:
        return Patient.objects.filter(national_id=national_id, active=True).first()
    return None


def api_ai_chat(request):
    if request.method != 'POST':
        return JsonResponse({'error': 'Use POST.'}, status=405)
    payload = json_or_form_payload(request)
    text = str(payload.get('message') or payload.get('text') or '').strip()
    if not text:
        return JsonResponse({'reply': welcome_message(), 'warning': 'Mensaje vacio.'})

    patient = patient_from_payload_or_user(request, payload)
    session_id = payload.get('conversation_id') or request.session.get('api_ai_session_id')
    session = VirtualDoctorSession.objects.filter(pk=session_id).first() if session_id else None
    if not session:
        session = VirtualDoctorSession.objects.create(
            channel=VirtualDoctorSession.Channel.WEB,
            patient=patient,
        )
        request.session['api_ai_session_id'] = session.pk
    elif patient and not session.patient_id:
        session.patient = patient
        session.save(update_fields=['patient', 'updated_at'])

    VirtualDoctorMessage.objects.create(session=session, sender=VirtualDoctorMessage.Sender.PATIENT, text=text)
    result = build_response(text, patient=patient or session.patient)
    persist_ai_result(session, result, text=text, patient=patient or session.patient, user=request.user)
    VirtualDoctorMessage.objects.create(session=session, sender=VirtualDoctorMessage.Sender.BOT, text=result['reply'])
    AuditLog.objects.create(
        user=request.user if request.user.is_authenticated else None,
        action='api_ai_chat',
        patient=session.patient,
        detail=f'Triage {result["triage_level"]} - {result["source"]}',
        ip_address=request.META.get('REMOTE_ADDR'),
    )
    return JsonResponse({
        'conversation_id': session.pk,
        'reply': result['reply'],
        'risk': result['risk'],
        'triage_level': result['triage_level'],
        'stage': result['stage'],
        'escalated': result['escalated'],
        'preconsultation_summary': result['preconsultation_summary'],
        'safety_notice': result['safety_notice'],
    })


def api_ai_triage(request):
    if request.method != 'POST':
        return JsonResponse({'error': 'Use POST.'}, status=405)
    payload = json_or_form_payload(request)
    text = str(payload.get('message') or payload.get('text') or '').strip()
    patient = patient_from_payload_or_user(request, payload)
    return JsonResponse(triage_payload(text, patient=patient))


def api_ai_preconsultation_summary(request):
    if request.method != 'POST':
        return JsonResponse({'error': 'Use POST.'}, status=405)
    payload = json_or_form_payload(request)
    text = str(payload.get('message') or payload.get('text') or '').strip()
    patient = patient_from_payload_or_user(request, payload)
    result = build_response(text, patient=patient)
    return JsonResponse({
        'triage_level': result['triage_level'],
        'risk': result['risk'],
        'summary': result['preconsultation_summary'],
        'warning': result['safety_notice'],
    })


@login_required
def api_ai_conversation(request, pk):
    session = get_object_or_404(VirtualDoctorSession.objects.select_related('patient'), pk=pk)
    role = current_role(request.user)
    if role == UserProfile.Role.PATIENT and getattr(request.user, 'patient_record', None) != session.patient:
        return JsonResponse({'error': 'No autorizado.'}, status=403)
    messages_qs = session.messages.order_by('created_at')
    return JsonResponse({
        'conversation': serialize_ai_session(session),
        'messages': [
            {
                'sender': message.get_sender_display(),
                'text': message.text,
                'created_at': timezone.localtime(message.created_at).isoformat(),
            }
            for message in messages_qs
        ],
    })


def api_ai_knowledge_base(request):
    if request.method == 'GET':
        items = AIKnowledgeBase.objects.filter(active=True)
        return JsonResponse({
            'items': [
                {
                    'id': item.pk,
                    'category': item.get_category_display(),
                    'question': item.question,
                    'answer': item.answer,
                }
                for item in items
            ]
        })
    if request.method != 'POST':
        return JsonResponse({'error': 'Use GET o POST.'}, status=405)
    if not request.user.is_authenticated or current_role(request.user) != UserProfile.Role.ADMIN:
        return JsonResponse({'error': 'Solo administrador.'}, status=403)
    payload = json_or_form_payload(request)
    item = AIKnowledgeBase.objects.create(
        category=payload.get('category') or AIKnowledgeBase.Category.PLATFORM,
        question=str(payload.get('question') or '').strip()[:220],
        answer=str(payload.get('answer') or '').strip(),
        keywords=str(payload.get('keywords') or '').strip()[:300],
        created_by=request.user,
    )
    return JsonResponse({'id': item.pk, 'question': item.question}, status=201)


@login_required
def ai_preconsultation_list(request):
    redirect_response = patient_role_redirect(request)
    if redirect_response:
        return redirect_response

    if request.method == 'POST':
        session = get_object_or_404(VirtualDoctorSession, pk=request.POST.get('session_id'))
        status = request.POST.get('status')
        if status in dict(VirtualDoctorSession.Status.choices):
            session.status = status
            session.review_notes = request.POST.get('review_notes', '')[:1000]
            session.reviewed_by = request.user
            session.reviewed_at = timezone.now()
            session.save(update_fields=['status', 'review_notes', 'reviewed_by', 'reviewed_at', 'updated_at'])
            messages.success(request, 'Preconsulta IA actualizada.')
            log_action(request, 'revisar_preconsulta_ia', session.patient, f'{session.get_status_display()}')
        return redirect('ai_preconsultation_list')

    status_filter = request.GET.get('estado') or VirtualDoctorSession.Status.PENDING
    sessions = VirtualDoctorSession.objects.select_related('patient', 'reviewed_by').prefetch_related('messages')
    if status_filter != 'todos':
        sessions = sessions.filter(status=status_filter)
    sessions = sessions.exclude(chief_complaint='')[:80]
    return render(request, 'care/ai_preconsultation_list.html', {
        'sessions': sessions,
        'status_filter': status_filter,
        'status_choices': VirtualDoctorSession.Status.choices,
    })
