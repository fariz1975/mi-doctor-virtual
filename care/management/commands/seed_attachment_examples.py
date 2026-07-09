from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from care.models import (
    Appointment,
    ClinicalAttachment,
    ExamOrder,
    Patient,
)


class Command(BaseCommand):
    help = 'Carga ejemplos sinteticos de archivos clinicos para probar el flujo de validacion.'

    def handle(self, *args, **options):
        User = get_user_model()
        patient = Patient.objects.filter(national_id='1300000002').first()
        nurse = User.objects.filter(username='enfermeria').first()
        doctor = User.objects.filter(username='medico').first()
        if not patient or not nurse or not doctor:
            raise CommandError('Ejecute primero: python manage.py seed_demo')

        appointment = patient.appointments.order_by('-scheduled_for').first()
        if not appointment:
            raise CommandError('El paciente demo necesita al menos una cita.')

        exam_order = patient.exam_orders.order_by('-created_at').first()
        if not exam_order:
            exam_order = ExamOrder.objects.create(
                patient=patient,
                appointment=appointment,
                doctor=doctor,
                exams='Biometria hematica, glucosa y creatinina',
                clinical_reason='Control metabolico de demostracion',
                status=ExamOrder.Status.RESULT_RECEIVED,
            )

        demo_files = [
            {
                'filename': 'herida-superficial-ejemplo.png',
                'mime_type': 'image/png',
                'attachment_type': ClinicalAttachment.AttachmentType.PHOTO,
                'source_channel': ClinicalAttachment.SourceChannel.WHATSAPP,
                'description': 'Herida superficial enviada por WhatsApp - ejemplo sintetico',
                'patient_note': 'Aparecio hace tres dias. Dolor leve, sin fiebre ni sangrado.',
                'status': ClinicalAttachment.Status.RECEIVED,
                'appointment': appointment,
                'exam_order': None,
                'validated_by': None,
                'validated_at': None,
            },
            {
                'filename': 'explicacion-herida-ejemplo.wav',
                'mime_type': 'audio/wav',
                'attachment_type': ClinicalAttachment.AttachmentType.AUDIO,
                'source_channel': ClinicalAttachment.SourceChannel.WHATSAPP,
                'description': 'Explicacion de voz sobre la herida - ejemplo sintetico',
                'patient_note': 'Nota de voz recibida junto con la fotografia.',
                'status': ClinicalAttachment.Status.RECEIVED,
                'appointment': appointment,
                'exam_order': None,
                'validated_by': None,
                'validated_at': None,
            },
            {
                'filename': 'radiografia-torax-ejemplo.png',
                'mime_type': 'image/png',
                'attachment_type': ClinicalAttachment.AttachmentType.DIAGNOSTIC_IMAGE,
                'source_channel': ClinicalAttachment.SourceChannel.STAFF,
                'description': 'Radiografia de torax - ejemplo sintetico',
                'patient_note': 'Imagen cargada para demostrar la revision medica.',
                'status': ClinicalAttachment.Status.READY,
                'appointment': appointment,
                'exam_order': None,
                'validated_by': nurse,
                'validated_at': timezone.now(),
            },
            {
                'filename': 'resultado-laboratorio-ejemplo.pdf',
                'mime_type': 'application/pdf',
                'attachment_type': ClinicalAttachment.AttachmentType.LAB_RESULT,
                'source_channel': ClinicalAttachment.SourceChannel.STAFF,
                'description': 'Resultado de laboratorio - ejemplo sintetico',
                'patient_note': 'Documento ficticio sin validez clinica.',
                'status': ClinicalAttachment.Status.READY,
                'appointment': appointment,
                'exam_order': exam_order,
                'validated_by': nurse,
                'validated_at': timezone.now(),
            },
        ]

        created_count = 0
        for demo in demo_files:
            relative_path = Path('clinical_attachments') / 'demo' / demo['filename']
            absolute_path = Path(settings.MEDIA_ROOT) / relative_path
            if not absolute_path.exists():
                raise CommandError(f'No se encontro el archivo demo: {absolute_path}')
            defaults = {
                'appointment': demo['appointment'],
                'exam_order': demo['exam_order'],
                'uploaded_by': nurse if demo['source_channel'] == ClinicalAttachment.SourceChannel.STAFF else None,
                'attachment_type': demo['attachment_type'],
                'source_channel': demo['source_channel'],
                'file': relative_path.as_posix(),
                'mime_type': demo['mime_type'],
                'file_size': absolute_path.stat().st_size,
                'description': demo['description'],
                'patient_note': demo['patient_note'],
                'consent_confirmed': True,
                'status': demo['status'],
                'priority': ClinicalAttachment.Priority.NORMAL,
                'clinical_action': ClinicalAttachment.ClinicalAction.PENDING,
                'review_notes': '',
                'validated_by': demo['validated_by'],
                'validated_at': demo['validated_at'],
                'reviewed_by': None,
                'reviewed_at': None,
            }
            _attachment, created = ClinicalAttachment.objects.update_or_create(
                patient=patient,
                original_filename=demo['filename'],
                defaults=defaults,
            )
            created_count += int(created)

        exam_order.status = ExamOrder.Status.RESULT_RECEIVED
        exam_order.save(update_fields=['status', 'updated_at'])
        appointment.readiness_status = Appointment.Readiness.PENDING_REVIEW
        appointment.readiness_notes = 'Existen archivos sinteticos listos para revision medica.'
        appointment.save(update_fields=['readiness_status', 'readiness_notes', 'updated_at'])

        self.stdout.write(self.style.SUCCESS(
            f'Cuatro ejemplos clinicos disponibles. Nuevos registros: {created_count}.'
        ))
