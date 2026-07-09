from django.contrib import admin

from .models import (
    Appointment,
    AppointmentSlot,
    AuditLog,
    AIKnowledgeBase,
    CareReminder,
    ClinicalRecordEntry,
    ClinicalAttachment,
    Consent,
    Community,
    DoctorProfile,
    DoctorAssignmentAlert,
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
    UserProfile,
    WhatsAppMessage,
    VirtualDoctorMessage,
    VirtualDoctorSession,
    VitalSign,
)


@admin.register(Parish)
class ParishAdmin(admin.ModelAdmin):
    list_display = ('name', 'canton', 'province', 'rural_zone')
    search_fields = ('name', 'canton', 'province')


@admin.register(Community)
class CommunityAdmin(admin.ModelAdmin):
    list_display = ('name', 'parish', 'connectivity_level', 'has_health_post')
    list_filter = ('parish', 'has_health_post')
    search_fields = ('name', 'parish__name', 'notes')


@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
    list_display = ('user', 'role', 'parish', 'phone', 'active')
    list_filter = ('role', 'parish', 'active')
    search_fields = ('user__username', 'user__first_name', 'user__last_name', 'phone')


@admin.register(Patient)
class PatientAdmin(admin.ModelAdmin):
    list_display = ('clinical_record_number', 'full_name', 'masked_id', 'phone', 'parish', 'digital_access', 'active')
    list_filter = ('parish', 'digital_access', 'whatsapp_enabled', 'active')
    search_fields = ('clinical_record_number', 'first_name', 'last_name', 'national_id', 'phone', 'community')


@admin.register(PatientCondition)
class PatientConditionAdmin(admin.ModelAdmin):
    list_display = ('patient', 'condition_type', 'status', 'recorded_by', 'recorded_at')
    list_filter = ('condition_type', 'status', 'recorded_at')
    search_fields = ('patient__first_name', 'patient__last_name', 'patient__national_id', 'notes')


@admin.register(Specialty)
class SpecialtyAdmin(admin.ModelAdmin):
    list_display = ('name', 'active', 'updated_at')
    list_filter = ('active',)
    search_fields = ('name', 'description')


@admin.register(DoctorProfile)
class DoctorProfileAdmin(admin.ModelAdmin):
    list_display = ('user', 'specialty', 'license_number', 'phone', 'accepts_direct_specialty_booking', 'active')
    list_filter = ('specialty', 'accepts_direct_specialty_booking', 'active')
    search_fields = ('user__first_name', 'user__last_name', 'user__username', 'license_number')


@admin.register(Appointment)
class AppointmentAdmin(admin.ModelAdmin):
    list_display = ('patient', 'scheduled_for', 'specialty', 'doctor', 'status', 'priority', 'readiness_status', 'channel')
    list_filter = ('status', 'priority', 'readiness_status', 'specialty', 'channel', 'doctor')
    search_fields = ('patient__first_name', 'patient__last_name', 'reason', 'symptoms')


@admin.register(AppointmentSlot)
class AppointmentSlotAdmin(admin.ModelAdmin):
    list_display = ('starts_at', 'specialty', 'doctor', 'duration_minutes', 'status')
    list_filter = ('status', 'specialty', 'doctor')
    search_fields = ('doctor__first_name', 'doctor__last_name', 'doctor__username', 'notes')


@admin.register(DoctorAssignmentAlert)
class DoctorAssignmentAlertAdmin(admin.ModelAdmin):
    list_display = ('created_at', 'appointment', 'doctor', 'status', 'expires_at', 'responded_at')
    list_filter = ('status', 'created_at', 'doctor')
    search_fields = ('appointment__patient__first_name', 'appointment__patient__last_name', 'doctor__username', 'message', 'notes')


@admin.register(PublicAppointmentRequest)
class PublicAppointmentRequestAdmin(admin.ModelAdmin):
    list_display = ('created_at', 'full_name', 'phone', 'parish', 'status')
    list_filter = ('status', 'parish', 'created_at')
    search_fields = ('first_name', 'last_name', 'national_id', 'phone', 'reason')


@admin.register(VitalSign)
class VitalSignAdmin(admin.ModelAdmin):
    list_display = ('patient', 'created_at', 'systolic', 'diastolic', 'oxygen_saturation', 'source')
    list_filter = ('source', 'created_at')
    search_fields = ('patient__first_name', 'patient__last_name', 'device_id')


@admin.register(MedicalDevice)
class MedicalDeviceAdmin(admin.ModelAdmin):
    list_display = ('name', 'device_type', 'external_id', 'patient', 'parish', 'status', 'last_seen_at')
    list_filter = ('device_type', 'status', 'parish')
    search_fields = ('name', 'external_id', 'patient__first_name', 'patient__last_name')


@admin.register(Consent)
class ConsentAdmin(admin.ModelAdmin):
    list_display = ('patient', 'accepted', 'channel', 'accepted_at', 'recorded_by')
    list_filter = ('accepted', 'channel')


@admin.register(Teleconsultation)
class TeleconsultationAdmin(admin.ModelAdmin):
    list_display = ('appointment', 'diagnosis', 'follow_up_required', 'referred_to_facility')
    search_fields = ('appointment__patient__first_name', 'appointment__patient__last_name', 'diagnosis')


@admin.register(ClinicalRecordEntry)
class ClinicalRecordEntryAdmin(admin.ModelAdmin):
    list_display = ('created_at', 'patient', 'provider', 'care_type', 'chief_complaint', 'presumptive_diagnosis')
    list_filter = ('care_type', 'created_at', 'provider')
    search_fields = ('patient__first_name', 'patient__last_name', 'chief_complaint', 'presumptive_diagnosis', 'cie10_code')


@admin.register(Prescription)
class PrescriptionAdmin(admin.ModelAdmin):
    list_display = ('code', 'patient', 'doctor', 'created_at', 'sent_whatsapp', 'printed_count')
    list_filter = ('sent_whatsapp', 'created_at', 'doctor')
    search_fields = ('code', 'patient__first_name', 'patient__last_name', 'diagnosis', 'medications')


@admin.register(ExamOrder)
class ExamOrderAdmin(admin.ModelAdmin):
    list_display = ('code', 'patient', 'doctor', 'status', 'created_at', 'sent_whatsapp')
    list_filter = ('status', 'sent_whatsapp', 'created_at', 'doctor')
    search_fields = ('code', 'patient__first_name', 'patient__last_name', 'exams', 'clinical_reason')


@admin.register(Referral)
class ReferralAdmin(admin.ModelAdmin):
    list_display = ('patient', 'to_specialty', 'priority', 'status', 'from_doctor', 'to_doctor')
    list_filter = ('to_specialty', 'priority', 'status')
    search_fields = ('patient__first_name', 'patient__last_name', 'reason', 'notes')


@admin.register(ClinicalAttachment)
class ClinicalAttachmentAdmin(admin.ModelAdmin):
    list_display = (
        'patient',
        'attachment_type',
        'source_channel',
        'status',
        'priority',
        'reviewed_by',
        'created_at',
    )
    list_filter = ('attachment_type', 'source_channel', 'status', 'priority')
    search_fields = (
        'patient__first_name',
        'patient__last_name',
        'patient__national_id',
        'description',
        'review_notes',
    )
    readonly_fields = ('original_filename', 'mime_type', 'file_size', 'reviewed_at')


@admin.register(CareReminder)
class CareReminderAdmin(admin.ModelAdmin):
    list_display = ('remind_at', 'patient', 'reminder_type', 'recipient', 'channel', 'status')
    list_filter = ('reminder_type', 'recipient', 'channel', 'status')
    search_fields = ('patient__first_name', 'patient__last_name', 'message')


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ('created_at', 'user', 'action', 'patient', 'ip_address')
    list_filter = ('action', 'created_at')
    search_fields = ('detail', 'patient__first_name', 'patient__last_name')


@admin.register(AIKnowledgeBase)
class AIKnowledgeBaseAdmin(admin.ModelAdmin):
    list_display = ('category', 'question', 'active', 'sort_order', 'updated_at')
    list_filter = ('category', 'active')
    search_fields = ('question', 'answer', 'keywords')
    list_editable = ('active', 'sort_order')


@admin.register(VirtualDoctorSession)
class VirtualDoctorSessionAdmin(admin.ModelAdmin):
    list_display = ('created_at', 'patient', 'channel', 'stage', 'triage_level', 'risk', 'status', 'escalated')
    list_filter = ('channel', 'stage', 'triage_level', 'risk', 'status', 'escalated')
    search_fields = ('patient__first_name', 'patient__last_name', 'chief_complaint', 'summary', 'preconsultation_summary')
    readonly_fields = ('preconsultation_summary', 'triage_reason', 'pending_questions', 'vital_alerts', 'reviewed_at')


@admin.register(VirtualDoctorMessage)
class VirtualDoctorMessageAdmin(admin.ModelAdmin):
    list_display = ('created_at', 'session', 'sender')
    list_filter = ('sender', 'created_at')
    search_fields = ('text',)


@admin.register(WhatsAppMessage)
class WhatsAppMessageAdmin(admin.ModelAdmin):
    list_display = ('created_at', 'recipient_name', 'recipient_phone', 'patient', 'provider', 'status', 'created_by')
    list_filter = ('status', 'provider', 'created_at')
    search_fields = ('recipient_name', 'recipient_phone', 'message', 'external_id', 'error')
