from django.contrib import admin

from .models import (
    Appointment,
    AuditLog,
    CareReminder,
    ClinicalAttachment,
    Consent,
    Community,
    DoctorProfile,
    ExamOrder,
    MedicalDevice,
    Parish,
    Patient,
    Prescription,
    Referral,
    Specialty,
    Teleconsultation,
    UserProfile,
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


@admin.register(Specialty)
class SpecialtyAdmin(admin.ModelAdmin):
    list_display = ('name', 'active', 'updated_at')
    list_filter = ('active',)
    search_fields = ('name', 'description')


@admin.register(DoctorProfile)
class DoctorProfileAdmin(admin.ModelAdmin):
    list_display = ('user', 'specialty', 'license_number', 'phone', 'active')
    list_filter = ('specialty', 'active')
    search_fields = ('user__first_name', 'user__last_name', 'user__username', 'license_number')


@admin.register(Appointment)
class AppointmentAdmin(admin.ModelAdmin):
    list_display = ('patient', 'scheduled_for', 'doctor', 'status', 'priority', 'channel')
    list_filter = ('status', 'priority', 'channel', 'doctor')
    search_fields = ('patient__first_name', 'patient__last_name', 'reason', 'symptoms')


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
    list_display = ('patient', 'attachment_type', 'source_channel', 'requires_review', 'reviewed', 'created_at')
    list_filter = ('attachment_type', 'source_channel', 'requires_review', 'reviewed')
    search_fields = ('patient__first_name', 'patient__last_name', 'description')


@admin.register(CareReminder)
class CareReminderAdmin(admin.ModelAdmin):
    list_display = ('remind_at', 'patient', 'recipient', 'channel', 'status')
    list_filter = ('recipient', 'channel', 'status')
    search_fields = ('patient__first_name', 'patient__last_name', 'message')


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ('created_at', 'user', 'action', 'patient', 'ip_address')
    list_filter = ('action', 'created_at')
    search_fields = ('detail', 'patient__first_name', 'patient__last_name')


@admin.register(VirtualDoctorSession)
class VirtualDoctorSessionAdmin(admin.ModelAdmin):
    list_display = ('created_at', 'patient', 'channel', 'stage', 'risk', 'escalated')
    list_filter = ('channel', 'stage', 'risk', 'escalated')
    search_fields = ('patient__first_name', 'patient__last_name', 'chief_complaint', 'summary')


@admin.register(VirtualDoctorMessage)
class VirtualDoctorMessageAdmin(admin.ModelAdmin):
    list_display = ('created_at', 'session', 'sender')
    list_filter = ('sender', 'created_at')
    search_fields = ('text',)
