from datetime import timedelta

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from care.models import (
    AppointmentSlot,
    DoctorAssignmentAlert,
    WhatsAppMessage,
)
from care.whatsapp import send_whatsapp_text


def doctor_display(user):
    return user.get_full_name() or user.username


def doctor_phone(user):
    doctor_profile = getattr(user, 'doctor_profile', None)
    care_profile = getattr(user, 'care_profile', None)
    return getattr(doctor_profile, 'phone', '') or getattr(care_profile, 'phone', '')


class Command(BaseCommand):
    help = 'Escala alertas urgentes no respondidas a otro medico disponible.'

    def handle(self, *args, **options):
        now = timezone.now()
        pending_alerts = DoctorAssignmentAlert.objects.select_related(
            'appointment',
            'appointment__patient',
            'appointment__specialty',
            'doctor',
        ).filter(
            status=DoctorAssignmentAlert.Status.PENDING,
            expires_at__lte=now,
        )
        escalated = 0
        expired = 0

        for alert in pending_alerts:
            with transaction.atomic():
                appointment = alert.appointment
                old_doctor = appointment.doctor
                old_time = appointment.scheduled_for
                next_slot = AppointmentSlot.objects.select_for_update().select_related('doctor', 'specialty').filter(
                    status=AppointmentSlot.Status.AVAILABLE,
                    starts_at__gte=now,
                    specialty=appointment.specialty,
                ).exclude(doctor=alert.doctor).order_by('starts_at').first()

                if not next_slot:
                    alert.status = DoctorAssignmentAlert.Status.EXPIRED
                    alert.notes = 'Vencio sin otro medico disponible. Requiere revision manual.'
                    alert.save(update_fields=['status', 'notes', 'updated_at'])
                    expired += 1
                    continue

                AppointmentSlot.objects.filter(
                    doctor=old_doctor,
                    starts_at=old_time,
                    status=AppointmentSlot.Status.RESERVED,
                ).update(status=AppointmentSlot.Status.AVAILABLE, updated_at=now)

                appointment.doctor = next_slot.doctor
                appointment.scheduled_for = next_slot.starts_at
                appointment.save(update_fields=['doctor', 'scheduled_for', 'updated_at'])
                next_slot.status = AppointmentSlot.Status.RESERVED
                next_slot.save(update_fields=['status', 'updated_at'])

                alert.status = DoctorAssignmentAlert.Status.ESCALATED
                alert.notes = f'Escalada a {doctor_display(next_slot.doctor)}.'
                alert.save(update_fields=['status', 'notes', 'updated_at'])

                message = (
                    'Alerta escalada - Mi Doctor Virtual\n'
                    f'Paciente: {appointment.patient.full_name}\n'
                    f'Cita urgente: {timezone.localtime(appointment.scheduled_for):%d/%m/%Y %H:%M}\n'
                    f'Motivo: {appointment.reason}\n'
                    'Por favor revise la atencion prioritaria.'
                )
                DoctorAssignmentAlert.objects.create(
                    appointment=appointment,
                    doctor=next_slot.doctor,
                    expires_at=now + timedelta(minutes=5),
                    message=message[:240],
                    notes='Escalada automatica por falta de respuesta.',
                )
                phone = doctor_phone(next_slot.doctor)
                if phone:
                    result = send_whatsapp_text(phone, message)
                    WhatsAppMessage.objects.create(
                        patient=appointment.patient,
                        recipient_phone=phone,
                        recipient_name=doctor_display(next_slot.doctor),
                        message=message,
                        provider=result['provider'],
                        status=result['status'],
                        external_id=result.get('external_id', ''),
                        error=result.get('error', ''),
                        sent_at=now if result['status'] == WhatsAppMessage.Status.SENT else None,
                    )
                escalated += 1

        self.stdout.write(self.style.SUCCESS(
            f'Alertas escaladas: {escalated}. Alertas vencidas sin cupo: {expired}.'
        ))
