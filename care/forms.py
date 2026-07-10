import secrets
import string
from datetime import timedelta

from django import forms
from django.contrib.auth import get_user_model
from django.utils import timezone
from django.utils.dateparse import parse_date as parse_iso_date

from .models import (
    Appointment,
    AppointmentSlot,
    CareReminder,
    ClinicalRecordEntry,
    ClinicalAttachment,
    Consent,
    DoctorProfile,
    ExamOrder,
    MedicalDevice,
    Community,
    Parish,
    Patient,
    PatientCondition,
    PublicAppointmentRequest,
    Prescription,
    Referral,
    Specialty,
    Teleconsultation,
    UserProfile,
    VitalSign,
)


SEX_CHOICES = [
    ('', 'Seleccione...'),
    ('femenino', 'Femenino'),
    ('masculino', 'Masculino'),
    ('intersexual', 'Intersexual'),
    ('no_indica', 'Prefiere no indicar'),
]

BLOOD_TYPE_CHOICES = [
    ('', 'Seleccione...'),
    ('A+', 'A+'),
    ('A-', 'A-'),
    ('B+', 'B+'),
    ('B-', 'B-'),
    ('AB+', 'AB+'),
    ('AB-', 'AB-'),
    ('O+', 'O+'),
    ('O-', 'O-'),
    ('no_sabe', 'No sabe'),
]

ETHNICITY_CHOICES = [
    ('', 'Seleccione...'),
    ('mestiza', 'Mestiza'),
    ('montubia', 'Montubia'),
    ('afroecuatoriana', 'Afroecuatoriana'),
    ('indigena', 'Indigena'),
    ('blanca', 'Blanca'),
    ('otra', 'Otra'),
    ('no_indica', 'Prefiere no indicar'),
]

EDUCATION_LEVEL_CHOICES = [
    ('', 'Seleccione...'),
    ('ninguna', 'Ninguna'),
    ('alfabetizacion', 'Alfabetizacion'),
    ('primaria_incompleta', 'Primaria incompleta'),
    ('primaria_completa', 'Primaria completa'),
    ('secundaria_incompleta', 'Secundaria incompleta'),
    ('secundaria_completa', 'Secundaria completa'),
    ('tecnico_tecnologico', 'Tecnico o tecnologico'),
    ('superior', 'Superior'),
    ('posgrado', 'Posgrado'),
    ('no_indica', 'Prefiere no indicar'),
]


def apply_phone_widgets(form, *field_names):
    for field_name in field_names:
        if field_name not in form.fields:
            continue
        attrs = form.fields[field_name].widget.attrs
        classes = attrs.get('class', '').split()
        if 'js-phone-country' not in classes:
            classes.append('js-phone-country')
        attrs['class'] = ' '.join(classes).strip()
        attrs['inputmode'] = 'tel'
        attrs['autocomplete'] = 'tel'
        attrs.setdefault('placeholder', '987654321')


class CommunitySelect(forms.Select):
    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        option = super().create_option(name, value, label, selected, index, subindex=subindex, attrs=attrs)
        instance = getattr(value, 'instance', None)
        if instance is not None:
            option['attrs']['data-parish'] = str(instance.parish_id)
        return option


class PatientForm(forms.ModelForm):
    community_ref = forms.ModelChoiceField(
        label='Sitio o comunidad registrada',
        queryset=Community.objects.select_related('parish').all(),
        required=False,
        widget=CommunitySelect,
        empty_label='Seleccione primero la parroquia',
        help_text='Seleccione primero la parroquia para ver sus sitios.',
    )
    sex = forms.ChoiceField(label='Sexo', choices=SEX_CHOICES, required=False)
    blood_type = forms.ChoiceField(label='Tipo de sangre', choices=BLOOD_TYPE_CHOICES, required=False)
    ethnicity = forms.ChoiceField(label='Autoidentificacion etnica', choices=ETHNICITY_CHOICES, required=False)
    education_level = forms.ChoiceField(label='Nivel de educacion', choices=EDUCATION_LEVEL_CHOICES, required=False)

    class Meta:
        model = Patient
        fields = [
            'first_name',
            'last_name',
            'national_id',
            'birth_date',
            'phone',
            'email',
            'whatsapp_enabled',
            'parish',
            'community_ref',
            'address_reference',
            'digital_access',
            'chronic_conditions',
            'allergies',
            'current_medication',
            'sex',
            'blood_type',
            'ethnicity',
            'education_level',
            'occupation',
            'caregiver_name',
            'caregiver_phone',
            'emergency_contact',
            'emergency_phone',
        ]
        labels = {
            'first_name': 'Nombres',
            'last_name': 'Apellidos',
            'national_id': 'Cedula o identificacion',
            'birth_date': 'Fecha de nacimiento',
            'phone': 'Telefono / WhatsApp',
            'email': 'Correo electronico',
            'whatsapp_enabled': 'Usa WhatsApp',
            'parish': 'Parroquia',
            'community_ref': 'Sitio o comunidad registrada',
            'address_reference': 'Referencia de domicilio',
            'digital_access': 'Acceso digital',
            'chronic_conditions': 'Enfermedades cronicas',
            'allergies': 'Alergias',
            'current_medication': 'Medicacion actual',
            'sex': 'Sexo',
            'blood_type': 'Tipo de sangre',
            'ethnicity': 'Autoidentificacion etnica',
            'education_level': 'Nivel de educacion',
            'occupation': 'Ocupacion',
            'caregiver_name': 'Cuidador o familiar',
            'caregiver_phone': 'Telefono del cuidador',
            'emergency_contact': 'Contacto de emergencia',
            'emergency_phone': 'Telefono de emergencia',
        }
        widgets = {
            'birth_date': forms.DateInput(attrs={'type': 'date'}),
            'chronic_conditions': forms.Textarea(attrs={'rows': 3}),
            'allergies': forms.Textarea(attrs={'rows': 2}),
            'current_medication': forms.Textarea(attrs={'rows': 2}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['parish'].empty_label = 'Seleccione parroquia'
        self.fields['community_ref'].queryset = Community.objects.select_related('parish').all()
        apply_phone_widgets(self, 'phone', 'caregiver_phone', 'emergency_phone')

    def clean_national_id(self):
        national_id = self.cleaned_data['national_id']
        User = get_user_model()
        if User.objects.filter(username=national_id).exists():
            raise forms.ValidationError('Ya existe un usuario con esta cedula. Revise si el paciente ya tiene acceso.')
        return national_id

    def clean(self):
        cleaned_data = super().clean()
        parish = cleaned_data.get('parish')
        community_ref = cleaned_data.get('community_ref')
        if parish and community_ref and community_ref.parish_id != parish.id:
            self.add_error('community_ref', 'Seleccione un sitio que pertenezca a la parroquia elegida.')
        return cleaned_data

    def save(self, commit=True):
        patient = super().save(commit=False)
        if patient.community_ref_id:
            patient.community = patient.community_ref.name
        if commit:
            patient.save()
            self.save_m2m()
        return patient


class PatientConditionForm(forms.ModelForm):
    class Meta:
        model = PatientCondition
        fields = ['patient', 'condition_type', 'status', 'notes']
        labels = {
            'patient': 'Paciente',
            'condition_type': 'Enfermedad preexistente',
            'status': 'Estado actual',
            'notes': 'Observaciones',
        }
        widgets = {
            'notes': forms.TextInput(attrs={'placeholder': 'Ej. controlada con medicacion, alergia a penicilina'}),
        }


class AppointmentForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        User = get_user_model()
        doctor_ids = DoctorProfile.objects.filter(active=True).values_list('user_id', flat=True)
        queryset = User.objects.filter(id__in=doctor_ids)
        if not queryset.exists():
            queryset = User.objects.filter(is_staff=True, is_active=True)
        self.fields['doctor'].queryset = queryset
        self.fields['doctor'].label_from_instance = lambda user: user.doctor_profile.__str__() if hasattr(user, 'doctor_profile') else (user.get_full_name() or user.username)
        self.fields['status'].initial = Appointment.Status.REQUESTED

    class Meta:
        model = Appointment
        fields = [
            'patient',
            'scheduled_for',
            'reason',
            'symptoms',
            'priority',
            'specialty',
            'doctor',
            'status',
            'readiness_status',
            'readiness_notes',
            'requires_board_review',
            'video_url',
            'connectivity_notes',
        ]
        labels = {
            'patient': 'Paciente',
            'scheduled_for': 'Fecha y hora',
            'reason': 'Motivo de consulta',
            'symptoms': 'Sintomas o detalle',
            'priority': 'Prioridad',
            'specialty': 'Especialidad',
            'doctor': 'Medico',
            'status': 'Estado',
            'readiness_status': 'Preparacion de la cita',
            'readiness_notes': 'Notas de preparacion',
            'requires_board_review': 'Requiere revision con otros medicos',
            'video_url': 'Enlace de videollamada',
            'connectivity_notes': 'Notas de conectividad',
        }
        widgets = {
            'scheduled_for': forms.DateTimeInput(attrs={'type': 'datetime-local'}),
            'symptoms': forms.Textarea(attrs={'rows': 3}),
        }


class VitalSignForm(forms.ModelForm):
    class Meta:
        model = VitalSign
        fields = [
            'patient',
            'appointment',
            'systolic',
            'diastolic',
            'heart_rate',
            'oxygen_saturation',
            'temperature',
            'glucose',
            'weight_kg',
            'source',
            'device_id',
            'notes',
        ]
        labels = {
            'patient': 'Paciente',
            'appointment': 'Cita relacionada',
            'systolic': 'Presion sistolica',
            'diastolic': 'Presion diastolica',
            'heart_rate': 'Frecuencia cardiaca',
            'oxygen_saturation': 'Saturacion de oxigeno',
            'temperature': 'Temperatura',
            'glucose': 'Glucosa',
            'weight_kg': 'Peso en kg',
            'source': 'Origen del dato',
            'device_id': 'Codigo del dispositivo',
            'notes': 'Notas',
        }


class AppointmentSlotForm(forms.ModelForm):
    class Meta:
        model = AppointmentSlot
        fields = ['specialty', 'doctor', 'starts_at', 'duration_minutes', 'status', 'notes']
        labels = {
            'specialty': 'Especialidad',
            'doctor': 'Medico',
            'starts_at': 'Fecha y hora',
            'duration_minutes': 'Duracion en minutos',
            'status': 'Estado',
            'notes': 'Notas',
        }
        widgets = {
            'starts_at': forms.DateTimeInput(attrs={'type': 'datetime-local'}),
        }


class PatientAppointmentBookingForm(forms.Form):
    CONTACT_METHOD_CHOICES = [
        ('videollamada_app', 'Videollamada desde la app'),
        ('whatsapp_video', 'Videollamada por WhatsApp'),
        ('whatsapp_mensaje', 'Mensaje por WhatsApp'),
        ('llamada_telefonica', 'Llamada telefonica'),
    ]

    specialty = forms.ModelChoiceField(label='Especialidad', queryset=Specialty.objects.filter(active=True), required=False)
    doctor = forms.ModelChoiceField(label='Medico preferido', queryset=get_user_model().objects.none(), required=False)
    date = forms.DateField(label='Fecha preferida', required=False, widget=forms.DateInput(attrs={'type': 'date'}))
    slot = forms.ModelChoiceField(label='Turno disponible', queryset=AppointmentSlot.objects.none(), required=False, widget=forms.HiddenInput)
    contact_method = forms.ChoiceField(label='Medio de atencion', choices=CONTACT_METHOD_CHOICES, initial='videollamada_app')
    reason = forms.CharField(label='Motivo de consulta', max_length=220)
    symptoms = forms.CharField(label='Sintomas o detalle', required=False, widget=forms.Textarea(attrs={'rows': 3}))

    def __init__(self, *args, patient=None, **kwargs):
        super().__init__(*args, **kwargs)
        User = get_user_model()
        doctor_ids = DoctorProfile.objects.filter(active=True).values_list('user_id', flat=True)
        self.fields['doctor'].queryset = User.objects.filter(id__in=doctor_ids).order_by('last_name', 'first_name')
        self.fields['doctor'].label_from_instance = lambda user: user.doctor_profile.__str__() if hasattr(user, 'doctor_profile') else (user.get_full_name() or user.username)

        queryset = AppointmentSlot.objects.filter(
            status=AppointmentSlot.Status.AVAILABLE,
            starts_at__gte=timezone.now(),
        ).select_related('doctor', 'specialty')
        specialty = self.data.get('specialty') if self.is_bound else None
        doctor = self.data.get('doctor') if self.is_bound else None
        date = self.data.get('date') if self.is_bound else None
        if specialty:
            queryset = queryset.filter(specialty_id=specialty)
        if doctor:
            queryset = queryset.filter(doctor_id=doctor)
        if date:
            selected_date = parse_iso_date(date)
            if selected_date:
                queryset = queryset.filter(
                    starts_at__date__gte=selected_date,
                    starts_at__date__lte=selected_date + timedelta(days=6),
                )
        self.fields['slot'].queryset = queryset.order_by('starts_at')
        self.fields['slot'].label_from_instance = lambda slot: f'{slot.specialty.name} - {slot.doctor.get_full_name() or slot.doctor.username} - {slot.starts_at:%d/%m/%Y %H:%M}'

    def contact_channel_label(self):
        return dict(self.CONTACT_METHOD_CHOICES).get(
            self.cleaned_data.get('contact_method'),
            'Videollamada desde la app',
        )


class PublicAppointmentRequestForm(forms.ModelForm):
    community_ref = forms.ModelChoiceField(
        label='Sitio o comunidad',
        queryset=Community.objects.select_related('parish').all(),
        required=False,
        widget=CommunitySelect,
        empty_label='Seleccione primero la parroquia',
        help_text='Seleccione primero la parroquia para ver sus sitios.',
    )

    class Meta:
        model = PublicAppointmentRequest
        fields = ['first_name', 'last_name', 'national_id', 'phone', 'parish', 'community_ref', 'reason', 'symptoms']
        labels = {
            'first_name': 'Nombres',
            'last_name': 'Apellidos',
            'national_id': 'Cedula o identificacion',
            'phone': 'Telefono / WhatsApp',
            'parish': 'Parroquia',
            'community_ref': 'Sitio o comunidad',
            'reason': 'Motivo de consulta',
            'symptoms': 'Sintomas o detalle',
        }
        widgets = {
            'symptoms': forms.Textarea(attrs={'rows': 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['parish'].empty_label = 'Seleccione parroquia'
        self.fields['community_ref'].queryset = Community.objects.select_related('parish').all()
        apply_phone_widgets(self, 'phone')

    def clean(self):
        cleaned_data = super().clean()
        parish = cleaned_data.get('parish')
        community_ref = cleaned_data.get('community_ref')
        if parish and community_ref and community_ref.parish_id != parish.id:
            self.add_error('community_ref', 'Seleccione un sitio que pertenezca a la parroquia elegida.')
        return cleaned_data

    def save(self, commit=True):
        request_obj = super().save(commit=False)
        community_ref = self.cleaned_data.get('community_ref')
        request_obj.community = community_ref.name if community_ref else ''
        if commit:
            request_obj.save()
            self.save_m2m()
        return request_obj


class AccountUpdateForm(forms.Form):
    national_id = forms.CharField(label='Cedula / usuario', max_length=20, required=False, disabled=True)
    first_name = forms.CharField(label='Nombres', max_length=80)
    last_name = forms.CharField(label='Apellidos', max_length=80)
    email = forms.EmailField(label='Correo', required=False)
    phone = forms.CharField(label='Telefono / WhatsApp', max_length=30, required=False)
    parish = forms.ModelChoiceField(label='Parroquia', queryset=Parish.objects.all(), required=False)
    community_ref = forms.ModelChoiceField(
        label='Sitio o comunidad registrada',
        queryset=Community.objects.none(),
        required=False,
        widget=CommunitySelect,
        empty_label='Seleccione primero la parroquia',
        help_text='Seleccione primero la parroquia para ver sus sitios.',
    )
    address_reference = forms.CharField(label='Referencia de domicilio', max_length=180, required=False)

    def __init__(self, *args, user=None, **kwargs):
        self.user = user
        initial = kwargs.pop('initial', {})
        patient = getattr(user, 'patient_record', None) if user else None
        profile = getattr(user, 'care_profile', None) if user else None
        if user:
            initial.update({
                'first_name': user.first_name,
                'last_name': user.last_name,
                'email': user.email,
                'national_id': getattr(patient, 'national_id', '') or getattr(profile, 'national_id', '') or user.username,
                'phone': getattr(profile, 'phone', '') or getattr(patient, 'phone', ''),
                'parish': getattr(patient, 'parish_id', None) or getattr(profile, 'parish_id', None),
                'community_ref': getattr(patient, 'community_ref_id', None),
                'address_reference': getattr(patient, 'address_reference', ''),
            })
        super().__init__(*args, initial=initial, **kwargs)
        self.fields['parish'].queryset = Parish.objects.all()
        self.fields['parish'].empty_label = 'Seleccione parroquia'
        if patient:
            self.fields['community_ref'].queryset = Community.objects.select_related('parish').all()
        else:
            del self.fields['community_ref']
            del self.fields['address_reference']
        apply_phone_widgets(self, 'phone')

    def clean(self):
        cleaned_data = super().clean()
        parish = cleaned_data.get('parish')
        community_ref = cleaned_data.get('community_ref')
        if parish and community_ref and community_ref.parish_id != parish.id:
            self.add_error('community_ref', 'Seleccione un sitio que pertenezca a la parroquia elegida.')
        return cleaned_data

    def save(self):
        self.user.first_name = self.cleaned_data['first_name']
        self.user.last_name = self.cleaned_data['last_name']
        self.user.email = self.cleaned_data.get('email', '')
        self.user.save(update_fields=['first_name', 'last_name', 'email'])
        if hasattr(self.user, 'care_profile'):
            self.user.care_profile.phone = self.cleaned_data.get('phone', '')
            self.user.care_profile.parish = self.cleaned_data.get('parish')
            self.user.care_profile.save(update_fields=['phone', 'parish', 'updated_at'])
        patient = getattr(self.user, 'patient_record', None)
        if patient:
            patient.phone = self.cleaned_data.get('phone', patient.phone)
            if self.cleaned_data.get('parish'):
                patient.parish = self.cleaned_data['parish']
            patient.community_ref = self.cleaned_data.get('community_ref')
            patient.community = patient.community_ref.name if patient.community_ref else ''
            patient.address_reference = self.cleaned_data.get('address_reference', '')
            patient.first_name = self.cleaned_data['first_name']
            patient.last_name = self.cleaned_data['last_name']
            patient.email = self.cleaned_data.get('email', '')
            patient.save(update_fields=[
                'phone',
                'email',
                'parish',
                'community_ref',
                'community',
                'address_reference',
                'first_name',
                'last_name',
                'updated_at',
            ])
        return self.user


class PatientAccessForm(forms.Form):
    patient = forms.ModelChoiceField(label='Paciente', queryset=Patient.objects.filter(active=True, user__isnull=True))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['patient'].queryset = Patient.objects.filter(active=True, user__isnull=True)

    def clean_patient(self):
        patient = self.cleaned_data['patient']
        User = get_user_model()
        if User.objects.filter(username=patient.national_id).exists():
            raise forms.ValidationError('Ya existe un usuario con la cedula de este paciente.')
        return patient


class MedicalDeviceForm(forms.ModelForm):
    class Meta:
        model = MedicalDevice
        fields = [
            'name',
            'device_type',
            'external_id',
            'connection_method',
            'parish',
            'patient',
            'status',
            'notes',
        ]
        labels = {
            'name': 'Nombre',
            'device_type': 'Tipo de dispositivo',
            'external_id': 'Codigo externo',
            'connection_method': 'Metodo de conexion',
            'parish': 'Parroquia',
            'patient': 'Paciente',
            'status': 'Estado',
            'notes': 'Notas',
        }


class PrescriptionForm(forms.ModelForm):
    class Meta:
        model = Prescription
        fields = ['patient', 'appointment', 'doctor', 'diagnosis', 'medications', 'indications', 'sent_whatsapp']
        labels = {
            'patient': 'Paciente',
            'appointment': 'Cita relacionada',
            'doctor': 'Medico',
            'diagnosis': 'Diagnostico',
            'medications': 'Medicamentos, dosis y frecuencia',
            'indications': 'Indicaciones',
            'sent_whatsapp': 'Enviado por WhatsApp',
        }
        widgets = {
            'medications': forms.Textarea(attrs={'rows': 5}),
            'indications': forms.Textarea(attrs={'rows': 4}),
        }


class ExamOrderForm(forms.ModelForm):
    class Meta:
        model = ExamOrder
        fields = ['patient', 'appointment', 'doctor', 'exams', 'clinical_reason', 'status', 'sent_whatsapp']
        labels = {
            'patient': 'Paciente',
            'appointment': 'Cita relacionada',
            'doctor': 'Medico',
            'exams': 'Examenes solicitados',
            'clinical_reason': 'Motivo clinico',
            'status': 'Estado',
            'sent_whatsapp': 'Enviado por WhatsApp',
        }
        widgets = {
            'exams': forms.Textarea(attrs={'rows': 5}),
            'clinical_reason': forms.Textarea(attrs={'rows': 4}),
        }


class ReferralForm(forms.ModelForm):
    class Meta:
        model = Referral
        fields = ['patient', 'appointment', 'from_doctor', 'to_specialty', 'to_doctor', 'reason', 'priority', 'status', 'notes']
        labels = {
            'patient': 'Paciente',
            'appointment': 'Cita relacionada',
            'from_doctor': 'Medico que deriva',
            'to_specialty': 'Especialidad destino',
            'to_doctor': 'Medico destino',
            'reason': 'Motivo',
            'priority': 'Prioridad',
            'status': 'Estado',
            'notes': 'Notas',
        }
        widgets = {
            'reason': forms.Textarea(attrs={'rows': 4}),
        }


class ClinicalAttachmentForm(forms.ModelForm):
    class Meta:
        model = ClinicalAttachment
        fields = [
            'patient',
            'appointment',
            'exam_order',
            'attachment_type',
            'source_channel',
            'file',
            'description',
            'patient_note',
            'consent_confirmed',
        ]
        labels = {
            'patient': 'Paciente',
            'appointment': 'Cita relacionada',
            'exam_order': 'Orden de examenes relacionada',
            'attachment_type': 'Tipo de archivo',
            'source_channel': 'Canal de origen',
            'file': 'Archivo',
            'description': 'Descripcion',
            'patient_note': 'Informacion indicada por el paciente',
            'consent_confirmed': 'Consentimiento confirmado',
        }
        widgets = {
            'patient_note': forms.Textarea(attrs={'rows': 3}),
        }

    def clean_file(self):
        return validate_clinical_file(self.cleaned_data['file'])

    def clean(self):
        cleaned_data = super().clean()
        patient = cleaned_data.get('patient')
        appointment = cleaned_data.get('appointment')
        exam_order = cleaned_data.get('exam_order')
        if patient and appointment and appointment.patient_id != patient.pk:
            self.add_error('appointment', 'La cita seleccionada no pertenece al paciente.')
        if patient and exam_order and exam_order.patient_id != patient.pk:
            self.add_error('exam_order', 'La orden seleccionada no pertenece al paciente.')
        return cleaned_data


def validate_clinical_file(uploaded_file):
    allowed_extensions = {
        'pdf', 'jpg', 'jpeg', 'png', 'webp', 'heic', 'heif',
        'mp3', 'm4a', 'wav', 'ogg', 'webm',
    }
    allowed_types = {
        'application/pdf',
        'image/jpeg',
        'image/png',
        'image/webp',
        'image/heic',
        'image/heif',
        'audio/mpeg',
        'audio/mp4',
        'audio/x-m4a',
        'audio/wav',
        'audio/x-wav',
        'audio/ogg',
        'audio/webm',
        'video/webm',
    }
    extension = uploaded_file.name.rsplit('.', 1)[-1].lower() if '.' in uploaded_file.name else ''
    content_type = getattr(uploaded_file, 'content_type', '').split(';', 1)[0].lower()
    if extension not in allowed_extensions or content_type not in allowed_types:
        raise forms.ValidationError('Use una foto, PDF o audio compatible.')
    if uploaded_file.size > 10 * 1024 * 1024:
        raise forms.ValidationError('El archivo no puede superar 10 MB.')
    return uploaded_file


class PatientClinicalAttachmentForm(forms.Form):
    camera_file = forms.FileField(
        label='Tomar una foto',
        required=False,
        widget=forms.FileInput(attrs={
            'accept': 'image/*',
            'capture': 'environment',
            'class': 'patient-upload-input',
        }),
    )
    document_file = forms.FileField(
        label='Elegir foto o PDF',
        required=False,
        widget=forms.FileInput(attrs={
            'accept': '.pdf,.jpg,.jpeg,.png,.webp,.heic,.heif',
            'class': 'patient-upload-input',
        }),
    )
    audio_file = forms.FileField(
        label='Explicacion de voz',
        required=False,
        widget=forms.FileInput(attrs={
            'accept': 'audio/*,.webm',
            'class': 'patient-audio-input',
        }),
    )
    patient_note = forms.CharField(
        label='Escriba algo breve (opcional)',
        required=False,
        max_length=500,
        widget=forms.Textarea(attrs={
            'rows': 2,
            'placeholder': 'Ejemplo: me duele desde ayer o el examen fue esta semana.',
        }),
    )
    context_order_id = forms.IntegerField(required=False, widget=forms.HiddenInput)
    context_appointment_id = forms.IntegerField(required=False, widget=forms.HiddenInput)

    def __init__(self, *args, patient=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.patient = patient

    def clean(self):
        cleaned_data = super().clean()
        files = [
            cleaned_data.get('camera_file'),
            cleaned_data.get('document_file'),
            cleaned_data.get('audio_file'),
        ]
        if not any(files):
            raise forms.ValidationError('Tome una foto, elija un archivo o grabe una explicacion.')
        for field_name, uploaded_file in zip(
            ('camera_file', 'document_file', 'audio_file'),
            files,
        ):
            if not uploaded_file:
                continue
            try:
                validate_clinical_file(uploaded_file)
            except forms.ValidationError as error:
                self.add_error(field_name, error)
        if self.patient:
            order_id = cleaned_data.get('context_order_id')
            appointment_id = cleaned_data.get('context_appointment_id')
            if order_id and not self.patient.exam_orders.filter(pk=order_id).exists():
                self.add_error('context_order_id', 'La orden indicada no pertenece a su cuenta.')
            if appointment_id and not self.patient.appointments.filter(pk=appointment_id).exists():
                self.add_error('context_appointment_id', 'La cita indicada no pertenece a su cuenta.')
        return cleaned_data


class ClinicalAttachmentReviewForm(forms.ModelForm):
    class Meta:
        model = ClinicalAttachment
        fields = [
            'attachment_type',
            'appointment',
            'exam_order',
            'status',
            'priority',
            'clinical_action',
            'review_notes',
        ]
        labels = {
            'attachment_type': 'Tipo de archivo',
            'appointment': 'Cita relacionada',
            'exam_order': 'Orden relacionada',
            'status': 'Estado del archivo',
            'priority': 'Prioridad clinica',
            'clinical_action': 'Accion recomendada',
            'review_notes': 'Interpretacion u observaciones del profesional',
        }
        widgets = {
            'review_notes': forms.Textarea(attrs={'rows': 5}),
        }

    def __init__(self, *args, role=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.role = role
        patient = self.instance.patient if self.instance and self.instance.patient_id else None
        if patient:
            self.fields['appointment'].queryset = patient.appointments.order_by('-scheduled_for')
            self.fields['exam_order'].queryset = patient.exam_orders.order_by('-created_at')
        else:
            self.fields['appointment'].queryset = Appointment.objects.none()
            self.fields['exam_order'].queryset = ExamOrder.objects.none()
        if role == UserProfile.Role.NURSE:
            self.fields['status'].choices = [
                (ClinicalAttachment.Status.RECEIVED, 'Recibido'),
                (ClinicalAttachment.Status.VALIDATING, 'Validando archivo'),
                (ClinicalAttachment.Status.READY, 'Listo para revision medica'),
                (ClinicalAttachment.Status.REUPLOAD, 'Debe volver a subirlo'),
                (ClinicalAttachment.Status.PRIORITY, 'Requiere atencion prioritaria'),
            ]
            self.fields['review_notes'].label = 'Nota de validacion para el medico y el paciente'
        elif role == UserProfile.Role.DOCTOR:
            self.fields['status'].choices = [
                (ClinicalAttachment.Status.READY, 'Pendiente de revision medica'),
                (ClinicalAttachment.Status.REVIEWED, 'Revisado por el medico'),
                (ClinicalAttachment.Status.REUPLOAD, 'Debe volver a subirlo'),
                (ClinicalAttachment.Status.PRIORITY, 'Requiere atencion prioritaria'),
            ]
            self.fields['review_notes'].label = 'Interpretacion u observaciones medicas'

    def clean(self):
        cleaned_data = super().clean()
        status = cleaned_data.get('status')
        notes = cleaned_data.get('review_notes', '').strip()
        appointment = cleaned_data.get('appointment')
        exam_order = cleaned_data.get('exam_order')
        if (
            self.role == UserProfile.Role.NURSE
            and status in {ClinicalAttachment.Status.READY, ClinicalAttachment.Status.PRIORITY}
            and not appointment
            and not exam_order
        ):
            self.add_error(
                'appointment',
                'Relacione una cita u orden antes de enviarlo a revision medica.',
            )
        if status in {
            ClinicalAttachment.Status.READY,
            ClinicalAttachment.Status.REVIEWED,
            ClinicalAttachment.Status.REUPLOAD,
            ClinicalAttachment.Status.PRIORITY,
        } and not notes:
            self.add_error('review_notes', 'Registre una observacion para informar al paciente.')
        return cleaned_data


class CareReminderForm(forms.ModelForm):
    class Meta:
        model = CareReminder
        fields = ['patient', 'appointment', 'reminder_type', 'recipient', 'channel', 'remind_at', 'message', 'status']
        labels = {
            'patient': 'Paciente',
            'appointment': 'Cita relacionada',
            'reminder_type': 'Tipo de recordatorio',
            'recipient': 'Destinatario',
            'channel': 'Canal',
            'remind_at': 'Fecha y hora del recordatorio',
            'message': 'Mensaje',
            'status': 'Estado',
        }
        widgets = {
            'remind_at': forms.DateTimeInput(attrs={'type': 'datetime-local'}),
            'message': forms.Textarea(attrs={'rows': 4}),
        }


class ConsentForm(forms.ModelForm):
    class Meta:
        model = Consent
        fields = ['patient', 'accepted', 'channel', 'consent_text']
        labels = {
            'patient': 'Paciente',
            'accepted': 'Aceptado',
            'channel': 'Canal',
            'consent_text': 'Texto del consentimiento',
        }
        widgets = {
            'consent_text': forms.Textarea(attrs={'rows': 4}),
        }


class TeleconsultationForm(forms.ModelForm):
    class Meta:
        model = Teleconsultation
        fields = [
            'appointment',
            'clinical_summary',
            'diagnosis',
            'treatment_plan',
            'follow_up_required',
            'follow_up_date',
            'referred_to_facility',
            'referral_reason',
        ]
        labels = {
            'appointment': 'Cita',
            'clinical_summary': 'Resumen clinico',
            'diagnosis': 'Diagnostico',
            'treatment_plan': 'Plan de tratamiento',
            'follow_up_required': 'Requiere seguimiento',
            'follow_up_date': 'Fecha de seguimiento',
            'referred_to_facility': 'Derivado a establecimiento de salud',
            'referral_reason': 'Motivo de derivacion',
        }
        widgets = {
            'clinical_summary': forms.Textarea(attrs={'rows': 4}),
            'treatment_plan': forms.Textarea(attrs={'rows': 4}),
            'follow_up_date': forms.DateInput(attrs={'type': 'date'}),
        }


class ClinicalRecordEntryForm(forms.ModelForm):
    class Meta:
        model = ClinicalRecordEntry
        fields = [
            'patient',
            'appointment',
            'provider',
            'care_type',
            'chief_complaint',
            'current_illness',
            'personal_history',
            'family_history',
            'vital_summary',
            'physical_exam',
            'presumptive_diagnosis',
            'cie10_code',
            'plan',
            'warning_signs',
        ]
        labels = {
            'patient': 'Paciente',
            'appointment': 'Cita relacionada',
            'provider': 'Profesional',
            'care_type': 'Tipo de atencion',
            'chief_complaint': 'Motivo de consulta',
            'current_illness': 'Enfermedad actual',
            'personal_history': 'Antecedentes personales',
            'family_history': 'Antecedentes familiares',
            'vital_summary': 'Signos vitales relevantes',
            'physical_exam': 'Examen fisico',
            'presumptive_diagnosis': 'Diagnostico presuntivo',
            'cie10_code': 'Codigo CIE-10',
            'plan': 'Plan y seguimiento',
            'warning_signs': 'Signos de alarma explicados',
        }
        widgets = {
            'current_illness': forms.Textarea(attrs={'rows': 4}),
            'personal_history': forms.Textarea(attrs={'rows': 3}),
            'family_history': forms.Textarea(attrs={'rows': 3}),
            'physical_exam': forms.Textarea(attrs={'rows': 4}),
            'plan': forms.Textarea(attrs={'rows': 4}),
            'warning_signs': forms.Textarea(attrs={'rows': 3}),
        }


class SpecialtyForm(forms.ModelForm):
    class Meta:
        model = Specialty
        fields = ['name', 'description', 'active']
        labels = {
            'name': 'Nombre',
            'description': 'Descripcion',
            'active': 'Activa',
        }


class DoctorCreateForm(forms.Form):
    first_name = forms.CharField(label='Nombres', max_length=80)
    last_name = forms.CharField(label='Apellidos', max_length=80)
    national_id = forms.CharField(label='Cedula / usuario de acceso', max_length=20)
    email = forms.EmailField(label='Correo institucional o personal')
    specialty = forms.ModelChoiceField(label='Especialidad', queryset=Specialty.objects.filter(active=True))
    license_number = forms.CharField(label='Registro profesional', max_length=60, required=False)
    phone = forms.CharField(label='Telefono', max_length=30, required=False)
    consultation_mode = forms.CharField(label='Modalidad de atencion', max_length=80, initial='Teleconsulta y seguimiento')
    accepts_direct_specialty_booking = forms.BooleanField(label='Permite cita directa con especialista', required=False, initial=True)
    active = forms.BooleanField(label='Activo', required=False, initial=True)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        apply_phone_widgets(self, 'phone')

    def clean_national_id(self):
        national_id = self.cleaned_data['national_id']
        User = get_user_model()
        if User.objects.filter(username=national_id).exists():
            raise forms.ValidationError('Ya existe un usuario con esa cedula.')
        return national_id

    def _temporary_password(self):
        alphabet = string.ascii_letters + string.digits
        return 'MDV-' + ''.join(secrets.choice(alphabet) for _ in range(10))

    def save(self):
        User = get_user_model()
        self.temp_password = self._temporary_password()
        user = User.objects.create_user(
            username=self.cleaned_data['national_id'],
            password=self.temp_password,
            email=self.cleaned_data.get('email', ''),
            first_name=self.cleaned_data['first_name'],
            last_name=self.cleaned_data['last_name'],
            is_staff=True,
        )
        UserProfile.objects.create(
            user=user,
            role=UserProfile.Role.DOCTOR,
            phone=self.cleaned_data.get('phone', ''),
            national_id=self.cleaned_data['national_id'],
            must_change_password=True,
        )
        return DoctorProfile.objects.create(
            user=user,
            specialty=self.cleaned_data['specialty'],
            license_number=self.cleaned_data.get('license_number', ''),
            phone=self.cleaned_data.get('phone', ''),
            consultation_mode=self.cleaned_data.get('consultation_mode', ''),
            accepts_direct_specialty_booking=self.cleaned_data.get('accepts_direct_specialty_booking', True),
            active=self.cleaned_data.get('active', True),
        )
