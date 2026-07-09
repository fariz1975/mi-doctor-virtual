import uuid

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.urls import reverse
from django.utils import timezone


class TimeStampedModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class Parish(TimeStampedModel):
    name = models.CharField(max_length=120, unique=True)
    canton = models.CharField(max_length=120, default='Chone')
    province = models.CharField(max_length=120, default='Manabi')
    rural_zone = models.BooleanField(default=True)

    class Meta:
        ordering = ['name']
        verbose_name = 'parroquia'
        verbose_name_plural = 'parroquias'

    def __str__(self):
        return f'{self.name}, {self.canton}'


class Specialty(TimeStampedModel):
    name = models.CharField(max_length=120, unique=True)
    description = models.CharField(max_length=220, blank=True)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ['name']
        verbose_name = 'especialidad'
        verbose_name_plural = 'especialidades'

    def __str__(self):
        return self.name


class UserProfile(TimeStampedModel):
    class Role(models.TextChoices):
        ADMIN = 'administrador', 'Administrador'
        DOCTOR = 'medico', 'Medico'
        NURSE = 'enfermero', 'Enfermero/Promotor'
        PATIENT = 'paciente', 'Paciente'
        RESEARCHER = 'investigador', 'Investigador'
        COORDINATOR = 'coordinador', 'Coordinador rural'

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='care_profile')
    role = models.CharField(max_length=24, choices=Role.choices, default=Role.NURSE)
    parish = models.ForeignKey(Parish, on_delete=models.SET_NULL, null=True, blank=True, related_name='user_profiles')
    phone = models.CharField(max_length=30, blank=True)
    national_id = models.CharField('cedula', max_length=20, blank=True)
    must_change_password = models.BooleanField(default=False)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ['role', 'user__last_name', 'user__first_name']
        verbose_name = 'perfil de usuario'
        verbose_name_plural = 'perfiles de usuario'

    def __str__(self):
        return f'{self.user.get_full_name() or self.user.username} - {self.get_role_display()}'


class DoctorProfile(TimeStampedModel):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='doctor_profile')
    specialty = models.ForeignKey(Specialty, on_delete=models.PROTECT, related_name='doctors')
    license_number = models.CharField('registro profesional', max_length=60, blank=True)
    phone = models.CharField(max_length=30, blank=True)
    consultation_mode = models.CharField(max_length=80, default='Teleconsulta y seguimiento')
    accepts_direct_specialty_booking = models.BooleanField(default=True)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ['user__last_name', 'user__first_name']
        verbose_name = 'doctor'
        verbose_name_plural = 'doctores'

    def __str__(self):
        name = self.user.get_full_name() or self.user.username
        return f'{name} - {self.specialty.name}'


class Community(TimeStampedModel):
    parish = models.ForeignKey(Parish, on_delete=models.PROTECT, related_name='communities')
    name = models.CharField(max_length=120)
    connectivity_level = models.CharField(max_length=80, default='Intermitente')
    has_health_post = models.BooleanField(default=False)
    notes = models.CharField(max_length=180, blank=True)

    class Meta:
        ordering = ['parish__name', 'name']
        unique_together = [('parish', 'name')]
        verbose_name = 'comunidad o sitio'
        verbose_name_plural = 'comunidades o sitios'

    def __str__(self):
        return f'{self.name} - {self.parish.name}'


class Patient(TimeStampedModel):
    class DigitalAccess(models.TextChoices):
        LOW = 'bajo', 'Bajo'
        MEDIUM = 'medio', 'Medio'
        HIGH = 'alto', 'Alto'

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='patient_record')
    clinical_record_number = models.CharField('numero de historia clinica', max_length=40, unique=True, null=True, blank=True)
    first_name = models.CharField(max_length=80)
    last_name = models.CharField(max_length=80)
    national_id = models.CharField('cedula o identificacion', max_length=20, unique=True)
    birth_date = models.DateField(null=True, blank=True)
    phone = models.CharField(max_length=30)
    email = models.EmailField(blank=True)
    whatsapp_enabled = models.BooleanField(default=True)
    parish = models.ForeignKey(Parish, on_delete=models.PROTECT, related_name='patients')
    community_ref = models.ForeignKey(Community, on_delete=models.SET_NULL, null=True, blank=True, related_name='patients')
    community = models.CharField(max_length=120, blank=True)
    address_reference = models.CharField(max_length=180, blank=True)
    digital_access = models.CharField(max_length=12, choices=DigitalAccess.choices, default=DigitalAccess.LOW)
    chronic_conditions = models.TextField(blank=True)
    allergies = models.TextField(blank=True)
    current_medication = models.TextField(blank=True)
    sex = models.CharField(max_length=20, blank=True)
    blood_type = models.CharField(max_length=8, blank=True)
    ethnicity = models.CharField(max_length=80, blank=True)
    education_level = models.CharField(max_length=80, blank=True)
    occupation = models.CharField(max_length=120, blank=True)
    caregiver_name = models.CharField(max_length=120, blank=True)
    caregiver_phone = models.CharField(max_length=30, blank=True)
    assigned_specialist = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='assigned_patients')
    emergency_contact = models.CharField(max_length=120, blank=True)
    emergency_phone = models.CharField(max_length=30, blank=True)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ['last_name', 'first_name']
        permissions = [
            ('view_sensitive_patient_data', 'Puede ver datos sensibles del paciente'),
        ]

    def __str__(self):
        return self.full_name

    @property
    def full_name(self):
        return f'{self.first_name} {self.last_name}'

    @property
    def age(self):
        if not self.birth_date:
            return None
        today = timezone.localdate()
        return today.year - self.birth_date.year - ((today.month, today.day) < (self.birth_date.month, self.birth_date.day))

    @property
    def masked_id(self):
        return f'***{self.national_id[-4:]}' if len(self.national_id) >= 4 else '***'

    def get_absolute_url(self):
        return reverse('patient_detail', args=[self.pk])

    def save(self, *args, **kwargs):
        if not self.clinical_record_number:
            year = timezone.localdate().year
            prefix = f'MDV-{self.parish.canton.upper()[:5]}-{year}'
            next_number = 1
            existing_numbers = Patient.objects.filter(
                clinical_record_number__startswith=prefix,
            ).values_list('clinical_record_number', flat=True)
            for clinical_record_number in existing_numbers:
                try:
                    next_number = max(next_number, int(clinical_record_number.rsplit('-', 1)[1]) + 1)
                except (IndexError, ValueError):
                    continue
            self.clinical_record_number = f'{prefix}-{next_number:06d}'
            while Patient.objects.filter(clinical_record_number=self.clinical_record_number).exists():
                next_number += 1
                self.clinical_record_number = f'{prefix}-{next_number:06d}'
        super().save(*args, **kwargs)


class PatientCondition(TimeStampedModel):
    class ConditionType(models.TextChoices):
        DIABETES = 'diabetes', 'Diabetes'
        HYPERTENSION = 'hipertension', 'Hipertension'
        HEART_DISEASE = 'cardiopatia', 'Cardiopatia'
        ASTHMA = 'asma_epoc', 'Asma / EPOC'
        KIDNEY_DISEASE = 'renal', 'Enfermedad renal'
        ALLERGY = 'alergia', 'Alergia importante'
        DISABILITY = 'discapacidad', 'Discapacidad'
        OTHER = 'otra', 'Otra'

    class Status(models.TextChoices):
        ACTIVE = 'activa', 'Activa'
        CONTROLLED = 'controlada', 'Controlada'
        RESOLVED = 'resuelta', 'Resuelta'
        OBSERVATION = 'observacion', 'En observacion'

    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name='conditions')
    condition_type = models.CharField(max_length=24, choices=ConditionType.choices)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.ACTIVE)
    notes = models.CharField(max_length=220, blank=True)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    recorded_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['condition_type']
        unique_together = [('patient', 'condition_type')]
        verbose_name = 'enfermedad preexistente'
        verbose_name_plural = 'enfermedades preexistentes'

    def __str__(self):
        return f'{self.patient.full_name} - {self.get_condition_type_display()}'


class Consent(TimeStampedModel):
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name='consents')
    accepted = models.BooleanField(default=False)
    channel = models.CharField(max_length=40, default='WhatsApp')
    consent_text = models.TextField()
    accepted_at = models.DateTimeField(default=timezone.now)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True)

    class Meta:
        ordering = ['-accepted_at']

    def __str__(self):
        return f'Consentimiento {self.patient} - {self.accepted_at:%Y-%m-%d}'


class Appointment(TimeStampedModel):
    class Status(models.TextChoices):
        REQUESTED = 'solicitado', 'Solicitado'
        CONFIRMED = 'confirmado', 'Confirmado'
        IN_PROGRESS = 'en_atencion', 'En atencion'
        COMPLETED = 'atendido', 'Atendido'
        CANCELLED = 'cancelado', 'Cancelado'
        NO_SHOW = 'no_asistio', 'No asistio'

    class Readiness(models.TextChoices):
        PENDING_REVIEW = 'pendiente_revision', 'Pendiente de revision medica'
        PENDING_RESULTS = 'pendiente_resultados', 'Pendiente de examenes/resultados'
        PENDING_BOARD = 'pendiente_junta', 'Pendiente de junta medica'
        READY = 'lista', 'Lista para atencion'
        RESCHEDULE = 'reagendar', 'Reagendar antes de viajar/conectarse'

    class Priority(models.TextChoices):
        LOW = 'baja', 'Baja'
        NORMAL = 'normal', 'Normal'
        HIGH = 'alta', 'Alta'
        URGENT = 'urgente', 'Urgente'

    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name='appointments')
    scheduled_for = models.DateTimeField()
    reason = models.CharField(max_length=220)
    symptoms = models.TextField(blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.REQUESTED)
    priority = models.CharField(max_length=12, choices=Priority.choices, default=Priority.NORMAL)
    doctor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='medical_appointments')
    specialty = models.ForeignKey(Specialty, on_delete=models.SET_NULL, null=True, blank=True, related_name='appointments')
    channel = models.CharField(max_length=40, default='WhatsApp')
    video_url = models.URLField(blank=True)
    connectivity_notes = models.CharField(max_length=180, blank=True)
    readiness_status = models.CharField(max_length=28, choices=Readiness.choices, default=Readiness.PENDING_REVIEW)
    readiness_notes = models.CharField(max_length=240, blank=True)
    requires_board_review = models.BooleanField(default=False)

    class Meta:
        ordering = ['scheduled_for']

    def __str__(self):
        return f'{self.patient} - {self.scheduled_for:%Y-%m-%d %H:%M}'


class AppointmentSlot(TimeStampedModel):
    class Status(models.TextChoices):
        AVAILABLE = 'disponible', 'Disponible'
        RESERVED = 'reservado', 'Reservado'
        BLOCKED = 'bloqueado', 'Bloqueado'

    specialty = models.ForeignKey(Specialty, on_delete=models.PROTECT, related_name='slots')
    doctor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='availability_slots')
    starts_at = models.DateTimeField()
    duration_minutes = models.PositiveSmallIntegerField(default=30)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.AVAILABLE)
    notes = models.CharField(max_length=180, blank=True)

    class Meta:
        ordering = ['starts_at']
        unique_together = [('doctor', 'starts_at')]
        verbose_name = 'turno disponible'
        verbose_name_plural = 'turnos disponibles'

    def __str__(self):
        return f'{self.specialty.name} - {self.doctor.get_full_name() or self.doctor.username} - {self.starts_at:%Y-%m-%d %H:%M}'


class DoctorAssignmentAlert(TimeStampedModel):
    class Status(models.TextChoices):
        PENDING = 'pendiente', 'Pendiente'
        ACCEPTED = 'aceptada', 'Aceptada'
        ESCALATED = 'escalada', 'Escalada'
        EXPIRED = 'vencida', 'Vencida'

    appointment = models.ForeignKey(Appointment, on_delete=models.CASCADE, related_name='doctor_alerts')
    doctor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='doctor_assignment_alerts')
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    expires_at = models.DateTimeField()
    responded_at = models.DateTimeField(null=True, blank=True)
    message = models.CharField(max_length=240, blank=True)
    notes = models.CharField(max_length=240, blank=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'alerta de asignacion medica'
        verbose_name_plural = 'alertas de asignacion medica'

    def __str__(self):
        doctor_name = self.doctor.get_full_name() or self.doctor.username
        return f'{doctor_name} - {self.appointment.patient.full_name} - {self.get_status_display()}'


class PublicAppointmentRequest(TimeStampedModel):
    class Status(models.TextChoices):
        NEW = 'nueva', 'Nueva'
        CONTACTED = 'contactado', 'Contactado'
        SCHEDULED = 'agendada', 'Agendada'
        CANCELLED = 'cancelada', 'Cancelada'

    first_name = models.CharField(max_length=80)
    last_name = models.CharField(max_length=80)
    national_id = models.CharField('cedula o identificacion', max_length=20, blank=True)
    phone = models.CharField(max_length=30)
    parish = models.ForeignKey(Parish, on_delete=models.PROTECT, related_name='public_requests')
    community = models.CharField(max_length=120, blank=True)
    reason = models.CharField(max_length=220)
    symptoms = models.TextField(blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.NEW)
    converted_patient = models.ForeignKey(Patient, on_delete=models.SET_NULL, null=True, blank=True, related_name='public_requests')

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'solicitud publica de cita'
        verbose_name_plural = 'solicitudes publicas de citas'

    @property
    def full_name(self):
        return f'{self.first_name} {self.last_name}'

    def __str__(self):
        return f'{self.full_name} - {self.phone}'


class VitalSign(TimeStampedModel):
    class Source(models.TextChoices):
        MANUAL_PATIENT = 'manual_paciente', 'Manual por paciente'
        MANUAL_STAFF = 'manual_personal', 'Manual por personal'
        DEVICE = 'dispositivo', 'Dispositivo conectado'
        WHATSAPP = 'whatsapp', 'WhatsApp'

    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name='vital_signs')
    appointment = models.ForeignKey(Appointment, on_delete=models.SET_NULL, null=True, blank=True, related_name='vital_signs')
    systolic = models.PositiveSmallIntegerField(null=True, blank=True, validators=[MinValueValidator(60), MaxValueValidator(260)])
    diastolic = models.PositiveSmallIntegerField(null=True, blank=True, validators=[MinValueValidator(30), MaxValueValidator(160)])
    heart_rate = models.PositiveSmallIntegerField(null=True, blank=True, validators=[MinValueValidator(30), MaxValueValidator(220)])
    oxygen_saturation = models.PositiveSmallIntegerField(null=True, blank=True, validators=[MinValueValidator(50), MaxValueValidator(100)])
    temperature = models.DecimalField(max_digits=4, decimal_places=1, null=True, blank=True)
    glucose = models.PositiveSmallIntegerField(null=True, blank=True)
    weight_kg = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    source = models.CharField(max_length=24, choices=Source.choices, default=Source.MANUAL_PATIENT)
    device_id = models.CharField(max_length=80, blank=True)
    notes = models.CharField(max_length=200, blank=True)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True)

    class Meta:
        ordering = ['-created_at']

    @property
    def is_alert(self):
        return (
            (self.systolic and self.systolic >= 140)
            or (self.diastolic and self.diastolic >= 90)
            or (self.oxygen_saturation and self.oxygen_saturation < 92)
            or (self.temperature and self.temperature >= 38)
        )

    def __str__(self):
        return f'Signos de {self.patient} - {self.created_at:%Y-%m-%d %H:%M}'


class MedicalDevice(TimeStampedModel):
    class DeviceType(models.TextChoices):
        BLOOD_PRESSURE = 'presion', 'Tensiometro'
        THERMOMETER = 'temperatura', 'Termometro'
        OXIMETER = 'oximetro', 'Oximetro'
        GLUCOMETER = 'glucometro', 'Glucometro'
        SCALE = 'balanza', 'Balanza'
        MULTIPARAMETER = 'multiparametro', 'Multiparametro'

    class Status(models.TextChoices):
        ACTIVE = 'activo', 'Activo'
        INACTIVE = 'inactivo', 'Inactivo'
        MAINTENANCE = 'mantenimiento', 'Mantenimiento'
        ERROR = 'error', 'Con error'

    patient = models.ForeignKey(Patient, on_delete=models.SET_NULL, null=True, blank=True, related_name='devices')
    parish = models.ForeignKey(Parish, on_delete=models.PROTECT, related_name='devices')
    device_type = models.CharField(max_length=24, choices=DeviceType.choices)
    name = models.CharField(max_length=120)
    external_id = models.CharField(max_length=80, unique=True)
    connection_method = models.CharField(max_length=60, default='Manual o integracion')
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.ACTIVE)
    last_seen_at = models.DateTimeField(null=True, blank=True)
    notes = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ['parish__name', 'device_type', 'name']
        verbose_name = 'dispositivo medico conectado'
        verbose_name_plural = 'dispositivos medicos conectados'

    def __str__(self):
        return f'{self.name} ({self.get_device_type_display()})'


class Teleconsultation(TimeStampedModel):
    appointment = models.OneToOneField(Appointment, on_delete=models.CASCADE, related_name='teleconsultation')
    clinical_summary = models.TextField()
    diagnosis = models.CharField(max_length=220, blank=True)
    treatment_plan = models.TextField(blank=True)
    follow_up_required = models.BooleanField(default=True)
    follow_up_date = models.DateField(null=True, blank=True)
    referred_to_facility = models.BooleanField(default=False)
    referral_reason = models.CharField(max_length=220, blank=True)

    def __str__(self):
        return f'Teleconsulta {self.appointment}'


class ClinicalRecordEntry(TimeStampedModel):
    class CareType(models.TextChoices):
        FIRST_VISIT = 'primera', 'Primera consulta'
        FOLLOW_UP = 'control', 'Control'
        TELECONSULTATION = 'teleconsulta', 'Teleconsulta'
        NURSING = 'enfermeria', 'Valoracion de enfermeria'

    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name='clinical_entries')
    appointment = models.ForeignKey(Appointment, on_delete=models.SET_NULL, null=True, blank=True, related_name='clinical_entries')
    provider = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='clinical_entries')
    care_type = models.CharField(max_length=20, choices=CareType.choices, default=CareType.TELECONSULTATION)
    chief_complaint = models.CharField('motivo de consulta', max_length=220)
    current_illness = models.TextField('enfermedad actual', blank=True)
    personal_history = models.TextField('antecedentes personales', blank=True)
    family_history = models.TextField('antecedentes familiares', blank=True)
    vital_summary = models.CharField('signos vitales relevantes', max_length=180, blank=True)
    physical_exam = models.TextField('examen fisico', blank=True)
    presumptive_diagnosis = models.CharField('diagnostico presuntivo', max_length=220, blank=True)
    cie10_code = models.CharField('CIE-10', max_length=16, blank=True)
    plan = models.TextField('plan terapeutico y seguimiento', blank=True)
    warning_signs = models.TextField('signos de alarma explicados', blank=True)
    privacy_note = models.CharField(max_length=180, default='Registro interno protegido por control de acceso y auditoria.')

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'entrada de historia clinica'
        verbose_name_plural = 'entradas de historia clinica'

    def __str__(self):
        return f'{self.patient.full_name} - {self.get_care_type_display()} - {self.created_at:%Y-%m-%d}'


class Prescription(TimeStampedModel):
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name='prescriptions')
    appointment = models.ForeignKey(Appointment, on_delete=models.SET_NULL, null=True, blank=True, related_name='prescriptions')
    doctor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='prescriptions')
    code = models.CharField(max_length=40, unique=True, blank=True)
    diagnosis = models.CharField(max_length=220, blank=True)
    medications = models.TextField('medicamentos, dosis y frecuencia')
    indications = models.TextField('indicaciones generales', blank=True)
    sent_whatsapp = models.BooleanField(default=False)
    printed_count = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'receta medica'
        verbose_name_plural = 'recetas medicas'

    def save(self, *args, **kwargs):
        if not self.code:
            self.code = f'RX-{timezone.localdate():%Y%m%d}-{Prescription.objects.count() + 1:06d}'
        super().save(*args, **kwargs)

    def whatsapp_text(self):
        return (
            f'Mi Doctor Virtual - Receta {self.code}\n'
            f'Paciente: {self.patient.full_name}\n'
            f'Diagnostico: {self.diagnosis or "No registrado"}\n'
            f'Medicamentos:\n{self.medications}\n'
            f'Indicaciones:\n{self.indications or "Seguir indicaciones del medico."}'
        )

    def __str__(self):
        return f'{self.code} - {self.patient.full_name}'


class ExamOrder(TimeStampedModel):
    class Status(models.TextChoices):
        PENDING = 'pendiente', 'Pendiente'
        DONE = 'realizada', 'Realizada'
        RESULT_RECEIVED = 'resultado_recibido', 'Resultado recibido'
        REVIEWED = 'revisada', 'Revisada por medico'

    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name='exam_orders')
    appointment = models.ForeignKey(Appointment, on_delete=models.SET_NULL, null=True, blank=True, related_name='exam_orders')
    doctor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='exam_orders')
    code = models.CharField(max_length=40, unique=True, blank=True)
    exams = models.TextField('examenes solicitados')
    clinical_reason = models.TextField('motivo clinico', blank=True)
    status = models.CharField(max_length=24, choices=Status.choices, default=Status.PENDING)
    sent_whatsapp = models.BooleanField(default=False)
    printed_count = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'orden de examen'
        verbose_name_plural = 'ordenes de examenes'

    def save(self, *args, **kwargs):
        if not self.code:
            self.code = f'ORD-{timezone.localdate():%Y%m%d}-{ExamOrder.objects.count() + 1:06d}'
        super().save(*args, **kwargs)

    def whatsapp_text(self):
        return (
            f'Mi Doctor Virtual - Orden {self.code}\n'
            f'Paciente: {self.patient.full_name}\n'
            f'Examenes solicitados:\n{self.exams}\n'
            f'Motivo: {self.clinical_reason or "No registrado"}'
        )

    def __str__(self):
        return f'{self.code} - {self.patient.full_name}'


class Referral(TimeStampedModel):
    class Status(models.TextChoices):
        REQUESTED = 'solicitada', 'Solicitada'
        SCHEDULED = 'agendada', 'Agendada'
        PENDING_BOARD = 'pendiente_junta', 'Pendiente de junta medica'
        PENDING_RESULTS = 'pendiente_resultados', 'Pendiente de resultados'
        COMPLETED = 'atendida', 'Atendida'
        RETURNED = 'retornada_general', 'Retornada a medico general'
        URGENT_PUBLIC = 'urgencia_publica', 'Urgencia a servicio publico'

    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name='referrals')
    appointment = models.ForeignKey(Appointment, on_delete=models.SET_NULL, null=True, blank=True, related_name='referrals')
    from_doctor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='referrals_made')
    to_specialty = models.ForeignKey(Specialty, on_delete=models.PROTECT, related_name='referrals')
    to_doctor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='referrals_received')
    reason = models.TextField()
    status = models.CharField(max_length=28, choices=Status.choices, default=Status.REQUESTED)
    priority = models.CharField(max_length=12, choices=Appointment.Priority.choices, default=Appointment.Priority.NORMAL)
    notes = models.CharField(max_length=240, blank=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'derivacion'
        verbose_name_plural = 'derivaciones'

    def __str__(self):
        return f'{self.patient.full_name} -> {self.to_specialty.name}'


def clinical_attachment_upload_path(instance, filename):
    extension = filename.rsplit('.', 1)[-1].lower() if '.' in filename else 'bin'
    return f'clinical_attachments/{timezone.localdate():%Y/%m}/{uuid.uuid4().hex}.{extension}'


class ClinicalAttachment(TimeStampedModel):
    class AttachmentType(models.TextChoices):
        PHOTO = 'foto', 'Foto clinica'
        AUDIO = 'audio', 'Explicacion de voz'
        LAB_RESULT = 'resultado_laboratorio', 'Resultado de laboratorio'
        DIAGNOSTIC_IMAGE = 'imagen_diagnostica', 'Imagen diagnostica'
        DOCUMENT = 'documento', 'Documento'
        OTHER = 'otro', 'Otro'

    class SourceChannel(models.TextChoices):
        PLATFORM = 'plataforma', 'Plataforma'
        WHATSAPP = 'whatsapp', 'WhatsApp'
        STAFF = 'personal_salud', 'Personal de salud'

    class Status(models.TextChoices):
        RECEIVED = 'recibido', 'Recibido'
        VALIDATING = 'validando', 'Validando archivo'
        READY = 'listo_revision', 'Listo para revision medica'
        REVIEWED = 'revisado', 'Revisado'
        REUPLOAD = 'volver_subir', 'Debe volver a subirlo'
        PRIORITY = 'atencion_prioritaria', 'Requiere atencion prioritaria'

    class Priority(models.TextChoices):
        NORMAL = 'normal', 'Normal'
        HIGH = 'alta', 'Alta'
        URGENT = 'urgente', 'Urgente'

    class ClinicalAction(models.TextChoices):
        PENDING = 'pendiente', 'Pendiente de decision'
        NO_FINDINGS = 'sin_novedad', 'Sin novedad relevante'
        FOLLOW_UP = 'seguimiento', 'Requiere seguimiento'
        NEW_APPOINTMENT = 'nueva_cita', 'Programar nueva cita'
        IN_PERSON = 'presencial', 'Valoracion presencial'
        URGENT = 'urgente', 'Atencion urgente'
        REPEAT = 'repetir_archivo', 'Solicitar archivo nuevamente'

    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name='attachments')
    appointment = models.ForeignKey(Appointment, on_delete=models.SET_NULL, null=True, blank=True, related_name='attachments')
    exam_order = models.ForeignKey(ExamOrder, on_delete=models.SET_NULL, null=True, blank=True, related_name='result_attachments')
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    attachment_type = models.CharField(max_length=24, choices=AttachmentType.choices, default=AttachmentType.PHOTO)
    source_channel = models.CharField(max_length=40, choices=SourceChannel.choices, default=SourceChannel.PLATFORM)
    file = models.FileField(upload_to=clinical_attachment_upload_path)
    original_filename = models.CharField(max_length=220, blank=True)
    mime_type = models.CharField(max_length=100, blank=True)
    file_size = models.PositiveBigIntegerField(default=0)
    description = models.CharField(max_length=220, blank=True)
    patient_note = models.TextField(blank=True)
    consent_confirmed = models.BooleanField(default=False)
    status = models.CharField(max_length=28, choices=Status.choices, default=Status.RECEIVED)
    priority = models.CharField(max_length=12, choices=Priority.choices, default=Priority.NORMAL)
    clinical_action = models.CharField(max_length=24, choices=ClinicalAction.choices, default=ClinicalAction.PENDING)
    review_notes = models.TextField(blank=True)
    validated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='validated_clinical_attachments',
    )
    validated_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='reviewed_clinical_attachments',
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    requires_review = models.BooleanField(default=True)
    reviewed = models.BooleanField(default=False)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'archivo clinico'
        verbose_name_plural = 'archivos clinicos'
        indexes = [
            models.Index(fields=['status', 'priority']),
            models.Index(fields=['patient', '-created_at']),
        ]

    def __str__(self):
        return f'{self.get_attachment_type_display()} - {self.patient.full_name}'

    def save(self, *args, **kwargs):
        self.reviewed = self.status == self.Status.REVIEWED
        self.requires_review = self.status not in {self.Status.REVIEWED, self.Status.REUPLOAD}
        super().save(*args, **kwargs)

    @property
    def patient_status_label(self):
        if self.status in {self.Status.RECEIVED, self.Status.VALIDATING, self.Status.READY}:
            return 'En revisión'
        if self.status == self.Status.REVIEWED:
            return 'Revisado'
        if self.status == self.Status.REUPLOAD:
            return 'Volver a enviar'
        return 'Atención prioritaria'


class CareReminder(TimeStampedModel):
    class Recipient(models.TextChoices):
        PATIENT = 'paciente', 'Paciente'
        DOCTOR = 'medico', 'Medico'
        NURSE = 'enfermero', 'Enfermero/Promotor'
        CAREGIVER = 'cuidador', 'Familiar/cuidador'

    class Status(models.TextChoices):
        PENDING = 'pendiente', 'Pendiente'
        SENT = 'enviado', 'Enviado'
        CANCELLED = 'cancelado', 'Cancelado'

    class ReminderType(models.TextChoices):
        APPOINTMENT = 'cita', 'Cita'
        MEDICATION = 'medicacion', 'Medicacion'
        BLOOD_PRESSURE = 'presion', 'Control de presion'
        EXAM = 'examen', 'Examen/control'
        GENERAL = 'general', 'General'

    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name='reminders')
    appointment = models.ForeignKey(Appointment, on_delete=models.SET_NULL, null=True, blank=True, related_name='reminders')
    reminder_type = models.CharField(max_length=20, choices=ReminderType.choices, default=ReminderType.GENERAL)
    recipient = models.CharField(max_length=20, choices=Recipient.choices, default=Recipient.PATIENT)
    channel = models.CharField(max_length=40, default='WhatsApp')
    remind_at = models.DateTimeField()
    message = models.TextField()
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)

    class Meta:
        ordering = ['remind_at']
        verbose_name = 'recordatorio'
        verbose_name_plural = 'recordatorios'

    def __str__(self):
        return f'{self.get_recipient_display()} - {self.patient.full_name} - {self.remind_at:%Y-%m-%d %H:%M}'


class AIKnowledgeBase(TimeStampedModel):
    class Category(models.TextChoices):
        PLATFORM = 'plataforma', 'Uso de la plataforma'
        TELEMEDICINE = 'telemedicina', 'Telemedicina'
        PRIVACY = 'privacidad', 'Datos personales'
        HYPERTENSION = 'hipertension', 'Hipertension'
        DIABETES = 'diabetes', 'Diabetes'
        MATERNAL = 'materna', 'Salud materna'
        CHILD = 'infantil', 'Salud infantil'
        ALARM = 'alarma', 'Signos de alarma'
        SELF_CARE = 'autocuidado', 'Prevencion y autocuidado'

    category = models.CharField(max_length=24, choices=Category.choices, default=Category.PLATFORM)
    question = models.CharField(max_length=220)
    answer = models.TextField()
    keywords = models.CharField(max_length=300, blank=True)
    active = models.BooleanField(default=True)
    sort_order = models.PositiveSmallIntegerField(default=0)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)

    class Meta:
        ordering = ['category', 'sort_order', 'question']
        verbose_name = 'base de conocimiento IA'
        verbose_name_plural = 'base de conocimiento IA'

    def __str__(self):
        return f'{self.get_category_display()} - {self.question}'


class VirtualDoctorSession(TimeStampedModel):
    class Channel(models.TextChoices):
        WEB = 'web', 'Web'
        WHATSAPP = 'whatsapp', 'WhatsApp'

    class Stage(models.TextChoices):
        NURSING = 'enfermeria', 'Enfermeria virtual'
        ORIENTATION = 'orientacion', 'Orientacion virtual'
        ESCALATED = 'escalado', 'Escalado a medico'
        CLOSED = 'cerrado', 'Cerrado'

    class Risk(models.TextChoices):
        LOW = 'bajo', 'Bajo'
        MEDIUM = 'medio', 'Medio'
        HIGH = 'alto', 'Alto'
        URGENT = 'urgente', 'Urgente'

    class Status(models.TextChoices):
        PENDING = 'pendiente', 'Pendiente'
        REVIEWED = 'revisado', 'Revisado'
        ATTENDED = 'atendido', 'Atendido'
        DERIVED = 'derivado', 'Derivado'

    class TriageLevel(models.TextChoices):
        LOW = 'bajo', 'Bajo'
        MEDIUM = 'medio', 'Medio'
        HIGH = 'alto', 'Alto'

    patient = models.ForeignKey(Patient, on_delete=models.SET_NULL, null=True, blank=True, related_name='virtual_sessions')
    channel = models.CharField(max_length=20, choices=Channel.choices, default=Channel.WEB)
    stage = models.CharField(max_length=20, choices=Stage.choices, default=Stage.NURSING)
    risk = models.CharField(max_length=20, choices=Risk.choices, default=Risk.LOW)
    triage_level = models.CharField(max_length=12, choices=TriageLevel.choices, default=TriageLevel.LOW)
    chief_complaint = models.CharField(max_length=220, blank=True)
    summary = models.TextField(blank=True)
    preconsultation_summary = models.TextField(blank=True)
    triage_reason = models.TextField(blank=True)
    pending_questions = models.TextField(blank=True)
    vital_alerts = models.TextField(blank=True)
    knowledge_used = models.ForeignKey(AIKnowledgeBase, on_delete=models.SET_NULL, null=True, blank=True, related_name='virtual_sessions')
    consent_accepted = models.BooleanField(default=False)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING)
    review_notes = models.TextField(blank=True)
    escalated = models.BooleanField(default=False)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='reviewed_virtual_sessions')
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['status', 'triage_level', 'risk']),
            models.Index(fields=['patient', '-created_at']),
        ]

    def __str__(self):
        patient = self.patient.full_name if self.patient else 'Paciente no identificado'
        return f'Dr Virtual - {patient} - {self.created_at:%Y-%m-%d %H:%M}'


class VirtualDoctorMessage(models.Model):
    class Sender(models.TextChoices):
        PATIENT = 'paciente', 'Paciente'
        BOT = 'bot', 'Dr Virtual'
        STAFF = 'personal', 'Personal de salud'

    session = models.ForeignKey(VirtualDoctorSession, on_delete=models.CASCADE, related_name='messages')
    sender = models.CharField(max_length=20, choices=Sender.choices)
    text = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at']

    def __str__(self):
        return f'{self.get_sender_display()} - {self.created_at:%H:%M}'


class WhatsAppMessage(TimeStampedModel):
    class Status(models.TextChoices):
        PREPARED = 'preparado', 'Preparado para envio manual'
        SENT = 'enviado', 'Enviado'
        FAILED = 'fallido', 'Fallido'

    patient = models.ForeignKey(Patient, on_delete=models.SET_NULL, null=True, blank=True, related_name='whatsapp_messages')
    recipient_phone = models.CharField(max_length=30)
    recipient_name = models.CharField(max_length=120, blank=True)
    message = models.TextField()
    provider = models.CharField(max_length=40, default='WhatsApp Web')
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PREPARED)
    external_id = models.CharField(max_length=220, blank=True)
    error = models.CharField(max_length=240, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'mensaje WhatsApp'
        verbose_name_plural = 'mensajes WhatsApp'

    def __str__(self):
        return f'{self.recipient_name or self.recipient_phone} - {self.get_status_display()}'


class AuditLog(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    action = models.CharField(max_length=120)
    patient = models.ForeignKey(Patient, on_delete=models.SET_NULL, null=True, blank=True)
    detail = models.CharField(max_length=240, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.created_at:%Y-%m-%d %H:%M} - {self.action}'
