from io import BytesIO
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordChangeForm
from django.core.mail import send_mail
from django.http import HttpResponse, JsonResponse
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from .forms import (
    AppointmentForm,
    AppointmentSlotForm,
    ConsentForm,
    DoctorCreateForm,
    AccountUpdateForm,
    CareReminderForm,
    ClinicalRecordEntryForm,
    ClinicalAttachmentForm,
    ExamOrderForm,
    MedicalDeviceForm,
    PatientAppointmentBookingForm,
    PatientAccessForm,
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
    Consent,
    CareReminder,
    ClinicalRecordEntry,
    ClinicalAttachment,
    DoctorProfile,
    ExamOrder,
    MedicalDevice,
    Parish,
    Patient,
    Prescription,
    PublicAppointmentRequest,
    Referral,
    Specialty,
    Teleconsultation,
    VirtualDoctorMessage,
    VirtualDoctorSession,
    VitalSign,
    UserProfile,
)
from .virtual_doctor import build_response, welcome_message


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


def must_change_password(user):
    profile = getattr(user, 'care_profile', None)
    return bool(profile and profile.must_change_password)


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
        'virtual_pending': VirtualDoctorSession.objects.filter(escalated=True, stage=VirtualDoctorSession.Stage.ESCALATED).count(),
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
    context = {
        'appointments': appointments,
        'pending_review': Appointment.objects.filter(doctor=request.user, readiness_status__in=[
            Appointment.Readiness.PENDING_REVIEW,
            Appointment.Readiness.PENDING_RESULTS,
            Appointment.Readiness.PENDING_BOARD,
        ]).count(),
        'urgent_referrals': Referral.objects.filter(to_doctor=request.user, priority=Appointment.Priority.URGENT).count(),
        'attachments_pending': ClinicalAttachment.objects.filter(reviewed=False, requires_review=True).count(),
        'orders_pending': ExamOrder.objects.filter(doctor=request.user, status=ExamOrder.Status.RESULT_RECEIVED).count(),
    }
    return render(request, 'care/doctor_dashboard.html', context)


@login_required
def nurse_dashboard(request):
    today = timezone.localdate()
    context = {
        'public_requests': PublicAppointmentRequest.objects.filter(status=PublicAppointmentRequest.Status.NEW)[:8],
        'appointments_today': Appointment.objects.filter(scheduled_for__date=today)[:8],
        'alerts': [v for v in VitalSign.objects.select_related('patient').all()[:40] if v.is_alert][:8],
        'reminders': CareReminder.objects.filter(status=CareReminder.Status.PENDING)[:8],
    }
    return render(request, 'care/nurse_dashboard.html', context)


@login_required
def patient_portal(request):
    patient = getattr(request.user, 'patient_record', None)
    if not patient:
        messages.warning(request, 'Su usuario todavia no esta vinculado a una ficha de paciente.')
        return redirect('dashboard')
    log_action(request, 'portal_paciente', patient, 'Acceso del paciente a su informacion')
    prescriptions = patient.prescriptions.all()[:5]
    exam_orders = patient.exam_orders.all()[:5]
    return render(request, 'care/patient_portal.html', {
        'patient': patient,
        'appointments': patient.appointments.select_related('doctor', 'specialty').filter(
            scheduled_for__date__gte=timezone.localdate()
        )[:5],
        'past_appointments': patient.appointments.select_related('doctor', 'specialty').filter(
            scheduled_for__date__lt=timezone.localdate()
        ).order_by('-scheduled_for')[:8],
        'vitals': patient.vital_signs.all()[:6],
        'consents': patient.consents.all()[:3],
        'devices': patient.devices.all()[:5],
        'prescriptions': prescriptions,
        'exam_orders': exam_orders,
        'documents_count': len(prescriptions) + len(exam_orders),
        'referrals': patient.referrals.all()[:5],
        'reminders': patient.reminders.all()[:5],
    })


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
        messages.success(request, 'Contrasena actualizada correctamente.')
        return redirect('dashboard')
    return render(request, 'care/account_password.html', {'form': form})


@login_required
def patient_list(request):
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
    patient = get_object_or_404(Patient.objects.select_related('parish'), pk=pk)
    log_action(request, 'ver_paciente', patient, 'Consulta de ficha clinica')
    return render(request, 'care/patient_detail.html', {
        'patient': patient,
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
def patient_create(request):
    form = PatientForm(request.POST or None)
    if form.is_valid():
        patient = form.save()
        log_action(request, 'crear_paciente', patient, 'Registro desde panel web')
        messages.success(request, 'Paciente registrado correctamente.')
        return redirect(patient)
    return render(request, 'care/form.html', {'form': form, 'title': 'Registrar paciente'})


@login_required
def patient_access_create(request):
    form = PatientAccessForm(request.POST or None)
    if form.is_valid():
        patient = form.save()
        log_action(request, 'crear_acceso_paciente', patient, 'Usuario web para paciente')
        messages.success(request, 'Acceso del paciente creado correctamente.')
        return redirect(patient)
    return render(request, 'care/form.html', {'form': form, 'title': 'Crear acceso de paciente'})


@login_required
def doctor_list(request):
    doctors = DoctorProfile.objects.select_related('user', 'specialty').all()
    return render(request, 'care/doctor_list.html', {'doctors': doctors})


@login_required
def doctor_create(request):
    form = DoctorCreateForm(request.POST or None)
    if form.is_valid():
        doctor = form.save()
        send_mail(
            subject='Acceso temporal a Mi Doctor Virtual',
            message=(
                f'Usuario: {doctor.user.username}\n'
                f'Contrasena temporal: {form.temp_password}\n'
                'Debe cambiarla al ingresar por primera vez.'
            ),
            from_email='no-reply@midoctorvirtual.local',
            recipient_list=[doctor.user.email],
            fail_silently=True,
        )
        log_action(request, 'crear_doctor', detail=str(doctor))
        messages.success(request, f'Doctor creado. Usuario: {doctor.user.username}. Contrasena temporal: {form.temp_password}. En produccion se enviaria solo al correo.')
        return redirect('doctor_list')
    return render(request, 'care/form.html', {'form': form, 'title': 'Crear doctor'})


@login_required
def specialty_list(request):
    specialties = Specialty.objects.annotate(total=Count('doctors')).order_by('name')
    return render(request, 'care/specialty_list.html', {'specialties': specialties})


@login_required
def specialty_create(request):
    form = SpecialtyForm(request.POST or None)
    if form.is_valid():
        specialty = form.save()
        log_action(request, 'crear_especialidad', detail=specialty.name)
        messages.success(request, 'Especialidad creada correctamente.')
        return redirect('specialty_list')
    return render(request, 'care/form.html', {'form': form, 'title': 'Crear especialidad'})


@login_required
def device_list(request):
    devices = MedicalDevice.objects.select_related('patient', 'parish').all()
    return render(request, 'care/device_list.html', {'devices': devices})


@login_required
def device_create(request):
    form = MedicalDeviceForm(request.POST or None)
    if form.is_valid():
        device = form.save()
        log_action(request, 'registrar_dispositivo_iot', device.patient, device.external_id)
        messages.success(request, 'Dispositivo IoT registrado correctamente.')
        return redirect('device_list')
    return render(request, 'care/form.html', {'form': form, 'title': 'Registrar dispositivo IoT'})


@login_required
def appointment_list(request):
    appointments = Appointment.objects.select_related('patient', 'doctor', 'specialty').all()[:200]
    return render(request, 'care/appointment_list.html', {'appointments': appointments})


@login_required
def appointment_update(request, pk):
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
    slots = AppointmentSlot.objects.select_related('doctor', 'specialty').all()[:200]
    return render(request, 'care/slot_list.html', {'slots': slots})


@login_required
def slot_create(request):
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
        slot = form.cleaned_data['slot']
        appointment = Appointment.objects.create(
            patient=patient,
            scheduled_for=slot.starts_at,
            reason=form.cleaned_data['reason'],
            symptoms=form.cleaned_data.get('symptoms', ''),
            status=Appointment.Status.REQUESTED,
            priority=Appointment.Priority.NORMAL,
            doctor=slot.doctor,
            specialty=slot.specialty,
            channel='Plataforma paciente',
            readiness_status=Appointment.Readiness.PENDING_REVIEW,
        )
        slot.status = AppointmentSlot.Status.RESERVED
        slot.save(update_fields=['status', 'updated_at'])
        CareReminder.objects.create(
            patient=patient,
            appointment=appointment,
            reminder_type=CareReminder.ReminderType.APPOINTMENT,
            recipient=CareReminder.Recipient.PATIENT,
            remind_at=max(timezone.now(), appointment.scheduled_for - timedelta(days=1)),
            message=f'Recordatorio: tiene cita de {slot.specialty.name} el {appointment.scheduled_for:%d/%m/%Y %H:%M}.',
        )
        messages.success(request, 'Cita solicitada. El equipo medico la confirmara.')
        return redirect('patient_portal')
    return render(request, 'care/patient_book.html', {'form': form, 'patient': patient})


def public_appointment_request(request):
    form = PublicAppointmentRequestForm(request.POST or None)
    if form.is_valid():
        form.save()
        messages.success(request, 'Solicitud enviada. El equipo de salud le contactara por WhatsApp o telefono.')
        return redirect('public_appointment_request')
    return render(request, 'care/public_appointment.html', {'form': form})


@login_required
def prescription_list(request):
    prescriptions = Prescription.objects.select_related('patient', 'doctor').all()
    return render(request, 'care/prescription_list.html', {'prescriptions': prescriptions})


@login_required
def prescription_create(request):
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
    prescription.printed_count += 1
    prescription.save(update_fields=['printed_count', 'updated_at'])
    log_action(request, 'pdf_receta', prescription.patient, prescription.code)
    patient = prescription.patient
    metadata = [
        ('Codigo', prescription.code),
        ('Fecha', timezone.localtime(prescription.created_at).strftime('%d/%m/%Y')),
        ('Paciente', patient.full_name),
        ('Historia clinica', patient.clinical_record_number),
        ('Cedula/ID', patient.masked_id),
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
    prescription = get_object_or_404(Prescription, pk=pk)
    return render(request, 'care/whatsapp_text.html', {'title': 'Texto para WhatsApp - Receta', 'text': prescription.whatsapp_text()})


@login_required
def exam_order_list(request):
    orders = ExamOrder.objects.select_related('patient', 'doctor').all()
    return render(request, 'care/exam_order_list.html', {'orders': orders})


@login_required
def exam_order_create(request):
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
    order.printed_count += 1
    order.save(update_fields=['printed_count', 'updated_at'])
    log_action(request, 'pdf_orden_examen', order.patient, order.code)
    patient = order.patient
    metadata = [
        ('Codigo', order.code),
        ('Fecha', timezone.localtime(order.created_at).strftime('%d/%m/%Y')),
        ('Paciente', patient.full_name),
        ('Historia clinica', patient.clinical_record_number),
        ('Cedula/ID', patient.masked_id),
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
    order = get_object_or_404(ExamOrder, pk=pk)
    return render(request, 'care/whatsapp_text.html', {'title': 'Texto para WhatsApp - Orden', 'text': order.whatsapp_text()})


@login_required
def referral_list(request):
    referrals = Referral.objects.select_related('patient', 'from_doctor', 'to_specialty', 'to_doctor').all()
    return render(request, 'care/referral_list.html', {'referrals': referrals})


@login_required
def referral_create(request):
    form = ReferralForm(request.POST or None)
    if form.is_valid():
        referral = form.save()
        log_action(request, 'crear_derivacion', referral.patient, referral.to_specialty.name)
        messages.success(request, 'Derivacion registrada para seguimiento por especialidad.')
        return redirect('referral_list')
    return render(request, 'care/form.html', {'form': form, 'title': 'Crear derivacion'})


@login_required
def attachment_create(request):
    form = ClinicalAttachmentForm(request.POST or None, request.FILES or None)
    if form.is_valid():
        attachment = form.save(commit=False)
        attachment.uploaded_by = request.user
        attachment.save()
        log_action(request, 'subir_archivo_clinico', attachment.patient, attachment.get_attachment_type_display())
        messages.success(request, 'Archivo clinico guardado en la historia del paciente.')
        return redirect(attachment.patient)
    return render(request, 'care/form.html', {'form': form, 'title': 'Subir foto o archivo clinico'})


@login_required
def reminder_list(request):
    reminders = CareReminder.objects.select_related('patient', 'appointment').all()[:100]
    return render(request, 'care/reminder_list.html', {'reminders': reminders})


@login_required
def reminder_create(request):
    form = CareReminderForm(request.POST or None)
    if form.is_valid():
        reminder = form.save()
        log_action(request, 'crear_recordatorio', reminder.patient, reminder.message[:120])
        messages.success(request, 'Recordatorio creado para WhatsApp/plataforma.')
        return redirect('reminder_list')
    return render(request, 'care/form.html', {'form': form, 'title': 'Crear recordatorio'})


@login_required
def appointment_create(request):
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
    form = ClinicalRecordEntryForm(request.POST or None, initial={'provider': request.user})
    if form.is_valid():
        entry = form.save()
        log_action(request, 'registrar_historia_clinica', entry.patient, entry.chief_complaint)
        messages.success(request, 'Entrada de historia clinica guardada.')
        return redirect(entry.patient)
    return render(request, 'care/form.html', {'form': form, 'title': 'Registrar historia clinica'})


@login_required
def whatsapp_flow(request):
    return render(request, 'care/whatsapp_flow.html')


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
            VirtualDoctorMessage.objects.create(
                session=session,
                sender=VirtualDoctorMessage.Sender.PATIENT,
                text=text,
            )
            result = build_response(text)
            session.risk = result['risk']
            session.stage = result['stage']
            session.escalated = result['escalated']
            session.summary = text
            if not session.chief_complaint:
                session.chief_complaint = text[:220]
            session.save()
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

    session_id = request.session.get('mivo_widget_session_id')
    session = VirtualDoctorSession.objects.filter(pk=session_id).first() if session_id else None
    if not session:
        patient = getattr(request.user, 'patient_record', None) if request.user.is_authenticated else None
        session = VirtualDoctorSession.objects.create(channel=VirtualDoctorSession.Channel.WEB, patient=patient)
        request.session['mivo_widget_session_id'] = session.pk
        VirtualDoctorMessage.objects.create(session=session, sender=VirtualDoctorMessage.Sender.BOT, text=welcome_message())

    if intent == 'cita':
        reply = 'Para citas: si ya tiene usuario, abra Mi salud y Solicitar cita. Si no esta registrado, use Solicitar cita sin estar registrado; enfermeria lo contactara por WhatsApp.'
        VirtualDoctorMessage.objects.create(session=session, sender=VirtualDoctorMessage.Sender.BOT, text=reply)
        return JsonResponse({'reply': reply, 'action': 'appointment'})
    if intent == 'recordatorios':
        reply = 'Puedo recordar citas, presion diaria, medicacion y controles. El personal de salud registra el recordatorio y usted lo ve en la app o por WhatsApp.'
        VirtualDoctorMessage.objects.create(session=session, sender=VirtualDoctorMessage.Sender.BOT, text=reply)
        return JsonResponse({'reply': reply, 'action': 'reminders'})
    if not text:
        return JsonResponse({'reply': welcome_message()})
    VirtualDoctorMessage.objects.create(session=session, sender=VirtualDoctorMessage.Sender.PATIENT, text=text)
    result = build_response(text)
    session.risk = result['risk']
    session.stage = result['stage']
    session.escalated = result['escalated']
    session.summary = text
    if not session.chief_complaint:
        session.chief_complaint = text[:220]
    session.save(update_fields=['risk', 'stage', 'escalated', 'summary', 'chief_complaint', 'updated_at'])
    VirtualDoctorMessage.objects.create(session=session, sender=VirtualDoctorMessage.Sender.BOT, text=result['reply'])
    return JsonResponse({'reply': result['reply'], 'risk': result['risk'], 'stage': result['stage'], 'escalated': result['escalated']})
