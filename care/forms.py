import secrets
import string

from django import forms
from django.contrib.auth import get_user_model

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
    Patient,
    PublicAppointmentRequest,
    Prescription,
    Referral,
    Specialty,
    Teleconsultation,
    UserProfile,
    VitalSign,
)


class PatientForm(forms.ModelForm):
    class Meta:
        model = Patient
        fields = [
            'first_name',
            'last_name',
            'national_id',
            'birth_date',
            'phone',
            'whatsapp_enabled',
            'parish',
            'community_ref',
            'community',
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
            'assigned_specialist',
            'emergency_contact',
            'emergency_phone',
        ]
        widgets = {
            'birth_date': forms.DateInput(attrs={'type': 'date'}),
            'chronic_conditions': forms.Textarea(attrs={'rows': 3}),
            'allergies': forms.Textarea(attrs={'rows': 2}),
            'current_medication': forms.Textarea(attrs={'rows': 2}),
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


class AppointmentSlotForm(forms.ModelForm):
    class Meta:
        model = AppointmentSlot
        fields = ['specialty', 'doctor', 'starts_at', 'duration_minutes', 'status', 'notes']
        widgets = {
            'starts_at': forms.DateTimeInput(attrs={'type': 'datetime-local'}),
        }


class PatientAppointmentBookingForm(forms.Form):
    slot = forms.ModelChoiceField(label='Turno disponible', queryset=AppointmentSlot.objects.none())
    reason = forms.CharField(label='Motivo de consulta', max_length=220)
    symptoms = forms.CharField(label='Sintomas o detalle', required=False, widget=forms.Textarea(attrs={'rows': 3}))

    def __init__(self, *args, patient=None, **kwargs):
        super().__init__(*args, **kwargs)
        queryset = AppointmentSlot.objects.filter(status=AppointmentSlot.Status.AVAILABLE).select_related('doctor', 'specialty')
        if patient and patient.assigned_specialist_id:
            queryset = queryset.filter(doctor=patient.assigned_specialist) | AppointmentSlot.objects.filter(
                status=AppointmentSlot.Status.AVAILABLE,
                specialty__name__icontains='Medicina general',
            )
        self.fields['slot'].queryset = queryset.order_by('starts_at')
        self.fields['slot'].label_from_instance = lambda slot: f'{slot.specialty.name} - {slot.doctor.get_full_name() or slot.doctor.username} - {slot.starts_at:%d/%m/%Y %H:%M}'


class PublicAppointmentRequestForm(forms.ModelForm):
    class Meta:
        model = PublicAppointmentRequest
        fields = ['first_name', 'last_name', 'national_id', 'phone', 'parish', 'community', 'reason', 'symptoms']
        widgets = {
            'symptoms': forms.Textarea(attrs={'rows': 3}),
        }


class AccountUpdateForm(forms.Form):
    first_name = forms.CharField(label='Nombres', max_length=80)
    last_name = forms.CharField(label='Apellidos', max_length=80)
    email = forms.EmailField(label='Correo', required=False)
    phone = forms.CharField(label='Telefono', max_length=30, required=False)

    def __init__(self, *args, user=None, **kwargs):
        self.user = user
        initial = kwargs.pop('initial', {})
        if user:
            initial.update({
                'first_name': user.first_name,
                'last_name': user.last_name,
                'email': user.email,
                'phone': getattr(getattr(user, 'care_profile', None), 'phone', ''),
            })
        super().__init__(*args, initial=initial, **kwargs)

    def save(self):
        self.user.first_name = self.cleaned_data['first_name']
        self.user.last_name = self.cleaned_data['last_name']
        self.user.email = self.cleaned_data.get('email', '')
        self.user.save(update_fields=['first_name', 'last_name', 'email'])
        if hasattr(self.user, 'care_profile'):
            self.user.care_profile.phone = self.cleaned_data.get('phone', '')
            self.user.care_profile.save(update_fields=['phone', 'updated_at'])
        patient = getattr(self.user, 'patient_record', None)
        if patient:
            patient.phone = self.cleaned_data.get('phone', patient.phone)
            patient.save(update_fields=['phone', 'updated_at'])
        return self.user


class PatientAccessForm(forms.Form):
    patient = forms.ModelChoiceField(label='Paciente', queryset=Patient.objects.filter(active=True, user__isnull=True))
    username = forms.CharField(label='Usuario de acceso', max_length=80)
    password = forms.CharField(label='Contrasena temporal', widget=forms.PasswordInput)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['patient'].queryset = Patient.objects.filter(active=True, user__isnull=True)

    def clean_username(self):
        username = self.cleaned_data['username']
        User = get_user_model()
        if User.objects.filter(username=username).exists():
            raise forms.ValidationError('Ya existe un usuario con ese nombre.')
        return username

    def save(self):
        User = get_user_model()
        patient = self.cleaned_data['patient']
        user = User.objects.create_user(
            username=self.cleaned_data['username'],
            password=self.cleaned_data['password'],
            first_name=patient.first_name,
            last_name=patient.last_name,
            is_staff=False,
        )
        UserProfile.objects.create(
            user=user,
            role=UserProfile.Role.PATIENT,
            parish=patient.parish,
            phone=patient.phone,
        )
        patient.user = user
        patient.save(update_fields=['user', 'updated_at'])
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


class PrescriptionForm(forms.ModelForm):
    class Meta:
        model = Prescription
        fields = ['patient', 'appointment', 'doctor', 'diagnosis', 'medications', 'indications', 'sent_whatsapp']
        widgets = {
            'medications': forms.Textarea(attrs={'rows': 5}),
            'indications': forms.Textarea(attrs={'rows': 4}),
        }


class ExamOrderForm(forms.ModelForm):
    class Meta:
        model = ExamOrder
        fields = ['patient', 'appointment', 'doctor', 'exams', 'clinical_reason', 'status', 'sent_whatsapp']
        widgets = {
            'exams': forms.Textarea(attrs={'rows': 5}),
            'clinical_reason': forms.Textarea(attrs={'rows': 4}),
        }


class ReferralForm(forms.ModelForm):
    class Meta:
        model = Referral
        fields = ['patient', 'appointment', 'from_doctor', 'to_specialty', 'to_doctor', 'reason', 'priority', 'status', 'notes']
        widgets = {
            'reason': forms.Textarea(attrs={'rows': 4}),
        }


class ClinicalAttachmentForm(forms.ModelForm):
    class Meta:
        model = ClinicalAttachment
        fields = ['patient', 'appointment', 'attachment_type', 'source_channel', 'file', 'description', 'requires_review', 'reviewed']


class CareReminderForm(forms.ModelForm):
    class Meta:
        model = CareReminder
        fields = ['patient', 'appointment', 'reminder_type', 'recipient', 'channel', 'remind_at', 'message', 'status']
        widgets = {
            'remind_at': forms.DateTimeInput(attrs={'type': 'datetime-local'}),
            'message': forms.Textarea(attrs={'rows': 4}),
        }


class ConsentForm(forms.ModelForm):
    class Meta:
        model = Consent
        fields = ['patient', 'accepted', 'channel', 'consent_text']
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


class DoctorCreateForm(forms.Form):
    first_name = forms.CharField(label='Nombres', max_length=80)
    last_name = forms.CharField(label='Apellidos', max_length=80)
    national_id = forms.CharField(label='Cedula / usuario de acceso', max_length=20)
    email = forms.EmailField(label='Correo institucional o personal')
    specialty = forms.ModelChoiceField(label='Especialidad', queryset=Specialty.objects.filter(active=True))
    license_number = forms.CharField(label='Registro profesional', max_length=60, required=False)
    phone = forms.CharField(label='Telefono', max_length=30, required=False)
    consultation_mode = forms.CharField(label='Modalidad', max_length=80, initial='Teleconsulta y seguimiento')
    accepts_direct_specialty_booking = forms.BooleanField(label='Permite cita directa con especialista', required=False, initial=True)
    active = forms.BooleanField(label='Activo', required=False, initial=True)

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
