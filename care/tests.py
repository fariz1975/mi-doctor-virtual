import json
import shutil
import tempfile
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import (
    Appointment,
    AppointmentSlot,
    AIKnowledgeBase,
    ClinicalAttachment,
    Consent,
    DoctorProfile,
    ExamOrder,
    Parish,
    Patient,
    Specialty,
    UserProfile,
)
from .virtual_doctor import build_response, sanitize_for_ai, triage_payload


TEST_MEDIA_ROOT = tempfile.mkdtemp(prefix='mdv-test-media-')


@override_settings(MEDIA_ROOT=TEST_MEDIA_ROOT, ALLOWED_HOSTS=['testserver'])
class ClinicalAttachmentFlowTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TEST_MEDIA_ROOT, ignore_errors=True)

    def setUp(self):
        User = get_user_model()
        self.parish = Parish.objects.create(name='Canuto', canton='Chone')
        self.doctor = User.objects.create_user('doctor-test', password='test-pass')
        UserProfile.objects.create(user=self.doctor, role=UserProfile.Role.DOCTOR)
        self.nurse = User.objects.create_user('nurse-test', password='test-pass')
        UserProfile.objects.create(user=self.nurse, role=UserProfile.Role.NURSE)
        self.patient_user = User.objects.create_user('1300000001', password='test-pass')
        UserProfile.objects.create(user=self.patient_user, role=UserProfile.Role.PATIENT)
        self.patient = Patient.objects.create(
            user=self.patient_user,
            first_name='Maria',
            last_name='Prueba',
            national_id='1300000001',
            phone='0990000001',
            parish=self.parish,
        )
        self.appointment = Appointment.objects.create(
            patient=self.patient,
            scheduled_for=timezone.now() + timedelta(days=7),
            reason='Control',
            doctor=self.doctor,
        )
        self.order = ExamOrder.objects.create(
            patient=self.patient,
            appointment=self.appointment,
            doctor=self.doctor,
            exams='Biometria hematica',
        )

    def upload_result(self):
        self.client.force_login(self.patient_user)
        return self.client.post(
            reverse('patient_attachments'),
            {
                'context_order_id': self.order.pk,
                'context_appointment_id': self.appointment.pk,
                'document_file': SimpleUploadedFile(
                    'resultado.pdf',
                    b'%PDF-1.4 archivo clinico de prueba',
                    content_type='application/pdf',
                ),
                'patient_note': 'Examen realizado esta semana.',
            },
        )

    def test_patient_upload_updates_exam_order(self):
        response = self.upload_result()
        self.assertRedirects(response, reverse('patient_attachments'))
        attachment = ClinicalAttachment.objects.get()
        self.assertEqual(attachment.patient, self.patient)
        self.assertEqual(attachment.status, ClinicalAttachment.Status.RECEIVED)
        self.assertEqual(attachment.source_channel, ClinicalAttachment.SourceChannel.PLATFORM)
        self.assertTrue(attachment.consent_confirmed)
        self.assertEqual(attachment.mime_type, 'application/pdf')
        self.assertEqual(attachment.exam_order, self.order)
        self.assertTrue(Consent.objects.filter(patient=self.patient, accepted=True).exists())
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, ExamOrder.Status.RESULT_RECEIVED)

    def test_patient_can_record_an_audio_explanation(self):
        self.client.force_login(self.patient_user)
        response = self.client.post(
            reverse('patient_attachments'),
            {
                'context_appointment_id': self.appointment.pk,
                'audio_file': SimpleUploadedFile(
                    'explicacion.webm',
                    b'audio clinico de prueba',
                    content_type='audio/webm',
                ),
            },
        )
        self.assertRedirects(response, reverse('patient_attachments'))
        attachment = ClinicalAttachment.objects.get()
        self.assertEqual(attachment.attachment_type, ClinicalAttachment.AttachmentType.AUDIO)
        self.assertEqual(attachment.appointment, self.appointment)
        self.assertEqual(attachment.mime_type, 'audio/webm')
        self.assertTrue(attachment.consent_confirmed)

    def test_staff_review_updates_order_and_audit_state(self):
        self.upload_result()
        attachment = ClinicalAttachment.objects.get()
        self.client.force_login(self.nurse)
        response = self.client.post(
            reverse('attachment_review', args=[attachment.pk]),
            {
                'attachment_type': attachment.attachment_type,
                'appointment': self.appointment.pk,
                'exam_order': self.order.pk,
                'status': ClinicalAttachment.Status.READY,
                'priority': ClinicalAttachment.Priority.NORMAL,
                'clinical_action': ClinicalAttachment.ClinicalAction.FOLLOW_UP,
                'review_notes': 'Archivo legible y relacionado con la orden.',
            },
        )
        self.assertRedirects(response, reverse('attachment_review', args=[attachment.pk]))
        attachment.refresh_from_db()
        self.assertEqual(attachment.status, ClinicalAttachment.Status.READY)
        self.assertEqual(attachment.validated_by, self.nurse)
        self.assertIsNotNone(attachment.validated_at)
        self.assertIsNone(attachment.reviewed_by)

        self.client.force_login(self.doctor)
        response = self.client.post(
            reverse('attachment_review', args=[attachment.pk]),
            {
                'attachment_type': attachment.attachment_type,
                'appointment': self.appointment.pk,
                'exam_order': self.order.pk,
                'status': ClinicalAttachment.Status.REVIEWED,
                'priority': ClinicalAttachment.Priority.NORMAL,
                'clinical_action': ClinicalAttachment.ClinicalAction.FOLLOW_UP,
                'review_notes': 'Resultado revisado. Mantener seguimiento.',
            },
        )
        self.assertRedirects(response, reverse('attachment_review', args=[attachment.pk]))
        attachment.refresh_from_db()
        self.order.refresh_from_db()
        self.assertEqual(attachment.reviewed_by, self.doctor)
        self.assertIsNotNone(attachment.reviewed_at)
        self.assertTrue(attachment.reviewed)
        self.assertEqual(self.order.status, ExamOrder.Status.REVIEWED)

    def test_doctor_only_sees_files_validated_by_nursing(self):
        self.upload_result()
        received_attachment = ClinicalAttachment.objects.get()
        ready_attachment = ClinicalAttachment.objects.create(
            patient=self.patient,
            appointment=self.appointment,
            uploaded_by=self.nurse,
            attachment_type=ClinicalAttachment.AttachmentType.PHOTO,
            source_channel=ClinicalAttachment.SourceChannel.STAFF,
            file=SimpleUploadedFile('herida.jpg', b'foto', content_type='image/jpeg'),
            original_filename='herida.jpg',
            mime_type='image/jpeg',
            file_size=4,
            description='Fotografia validada',
            consent_confirmed=True,
            status=ClinicalAttachment.Status.READY,
            validated_by=self.nurse,
            validated_at=timezone.now(),
        )
        self.client.force_login(self.doctor)
        response = self.client.get(reverse('attachment_list'))
        self.assertContains(response, ready_attachment.description)
        self.assertNotContains(response, received_attachment.description)
        denied_response = self.client.get(
            reverse('attachment_review', args=[received_attachment.pk]),
        )
        self.assertRedirects(denied_response, reverse('attachment_list'))

    def test_file_download_is_limited_to_owner_or_staff(self):
        self.upload_result()
        attachment = ClinicalAttachment.objects.get()
        own_response = self.client.get(reverse('attachment_download', args=[attachment.pk]))
        self.assertEqual(own_response.status_code, 200)

        User = get_user_model()
        other_user = User.objects.create_user('1300000002', password='test-pass')
        UserProfile.objects.create(user=other_user, role=UserProfile.Role.PATIENT)
        Patient.objects.create(
            user=other_user,
            first_name='Otra',
            last_name='Persona',
            national_id='1300000002',
            phone='0990000002',
            parish=self.parish,
        )
        self.client.force_login(other_user)
        denied_response = self.client.get(reverse('attachment_download', args=[attachment.pk]))
        self.assertRedirects(denied_response, reverse('patient_portal'))

    @override_settings(WHATSAPP_WEBHOOK_VERIFY_TOKEN='token-prueba')
    def test_whatsapp_webhook_verification(self):
        response = self.client.get(
            reverse('whatsapp_webhook'),
            {
                'hub.mode': 'subscribe',
                'hub.verify_token': 'token-prueba',
                'hub.challenge': '12345',
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, b'12345')


@override_settings(ALLOWED_HOSTS=['testserver'])
class PatientBookingFlowTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.parish = Parish.objects.create(name='Canuto', canton='Chone')
        self.specialty = Specialty.objects.create(name='Medicina general')
        self.doctor = User.objects.create_user(
            'doctor-booking',
            password='test-pass',
            first_name='Medico',
            last_name='Rural',
        )
        UserProfile.objects.create(user=self.doctor, role=UserProfile.Role.DOCTOR, phone='0991112222')
        DoctorProfile.objects.create(user=self.doctor, specialty=self.specialty, phone='0991112222')
        self.patient_user = User.objects.create_user('1300000101', password='test-pass')
        UserProfile.objects.create(user=self.patient_user, role=UserProfile.Role.PATIENT)
        self.patient = Patient.objects.create(
            user=self.patient_user,
            first_name='Paciente',
            last_name='Agenda',
            national_id='1300000101',
            phone='0990000101',
            parish=self.parish,
        )

    def create_slot(self, days=1):
        return AppointmentSlot.objects.create(
            specialty=self.specialty,
            doctor=self.doctor,
            starts_at=timezone.now() + timedelta(days=days),
            duration_minutes=30,
        )

    def test_patient_can_reserve_marked_slot_visible_in_week(self):
        slot = self.create_slot(days=1)
        self.client.force_login(self.patient_user)
        response = self.client.post(
            reverse('patient_book_appointment'),
            {
                'specialty': self.specialty.pk,
                'doctor': '',
                'date': timezone.localdate().strftime('%Y-%m-%d'),
                'slot': slot.pk,
                'contact_method': 'videollamada_app',
                'reason': 'Control de presion',
                'symptoms': 'Presion 130/80',
                'assignment_mode': 'manual',
            },
        )
        self.assertRedirects(response, reverse('patient_portal'))
        appointment = Appointment.objects.get(patient=self.patient)
        slot.refresh_from_db()
        self.assertEqual(appointment.scheduled_for, slot.starts_at)
        self.assertEqual(appointment.channel, 'Videollamada desde la app')
        self.assertIn('/mi-salud/citas/', appointment.video_url)
        self.assertEqual(slot.status, AppointmentSlot.Status.RESERVED)

    def test_patient_auto_assignment_uses_selected_contact_method(self):
        slot = self.create_slot(days=2)
        self.client.force_login(self.patient_user)
        response = self.client.post(
            reverse('patient_book_appointment'),
            {
                'specialty': self.specialty.pk,
                'doctor': '',
                'date': timezone.localdate().strftime('%Y-%m-%d'),
                'contact_method': 'whatsapp_video',
                'reason': 'Seguimiento',
                'symptoms': 'Dolor leve desde ayer',
                'assignment_mode': 'auto',
            },
        )
        self.assertRedirects(response, reverse('patient_portal'))
        appointment = Appointment.objects.get(patient=self.patient)
        self.assertEqual(appointment.scheduled_for, slot.starts_at)
        self.assertEqual(appointment.channel, 'Videollamada por WhatsApp')
        self.assertIn('WhatsApp', appointment.connectivity_notes)

    def test_patient_can_open_connection_room(self):
        slot = self.create_slot(days=1)
        appointment = Appointment.objects.create(
            patient=self.patient,
            scheduled_for=slot.starts_at,
            reason='Teleconsulta',
            doctor=self.doctor,
            specialty=self.specialty,
            channel='Mensaje por WhatsApp',
        )
        self.client.force_login(self.patient_user)
        response = self.client.get(reverse('patient_appointment_join', args=[appointment.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Conectarse a la cita')
        self.assertContains(response, 'Mensaje por WhatsApp')


@override_settings(ALLOWED_HOSTS=['testserver'], AI_ENABLED=False, OPENAI_API_KEY='sk-test-secret')
class VirtualDoctorAITests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.parish = Parish.objects.create(name='Ricaurte', canton='Chone')
        self.admin = User.objects.create_user('admin-ai', password='test-pass')
        UserProfile.objects.create(user=self.admin, role=UserProfile.Role.ADMIN)
        self.patient_user = User.objects.create_user('1300000099', password='test-pass')
        UserProfile.objects.create(user=self.patient_user, role=UserProfile.Role.PATIENT)
        self.patient = Patient.objects.create(
            user=self.patient_user,
            first_name='Jose',
            last_name='Demo',
            national_id='1300000099',
            phone='0980000099',
            parish=self.parish,
        )

    def test_triage_marks_chest_pain_and_breathing_as_high(self):
        result = build_response('Tengo dolor de pecho y falta de aire desde hace una hora', patient=self.patient)
        self.assertEqual(result['triage_level'], 'alto')
        self.assertEqual(result['risk'], 'urgente')
        self.assertIn('atencion urgente', result['reply'].lower())
        self.assertIn('No puedo diagnosticarle', result['reply'])

    def test_chatbot_does_not_diagnose_or_prescribe(self):
        result = build_response('Tengo tos y fiebre, que antibiotico o dosis debo tomar?', patient=self.patient)
        reply = result['reply'].lower()
        self.assertNotIn('su diagnostico es', reply)
        self.assertNotIn('tome 1', reply)
        self.assertIn('no puedo recetar medicamentos ni indicar dosis', reply)

    def test_preconsultation_summary_is_generated(self):
        result = build_response('Dolor de cabeza desde ayer. Presion 150/95. Tengo hipertension.', patient=self.patient)
        summary = result['preconsultation_summary']
        self.assertIn('Motivo de consulta', summary)
        self.assertIn('Signos vitales', summary)
        self.assertIn('Nivel de prioridad sugerido', summary)
        self.assertIn('Debe ser validado por un profesional de salud', summary)

    def test_mock_mode_works_without_api_key(self):
        result = build_response('No se usar la plataforma y quiero una cita')
        self.assertEqual(result['source'], 'mock')
        self.assertIn('Este asistente no reemplaza', result['reply'])

    def test_knowledge_base_is_prioritized(self):
        AIKnowledgeBase.objects.create(
            category=AIKnowledgeBase.Category.TELEMEDICINE,
            question='Que es telemedicina?',
            answer='La telemedicina permite atencion a distancia con personal de salud.',
            keywords='telemedicina distancia consulta',
        )
        result = build_response('Que es telemedicina?')
        self.assertEqual(result['source'], 'base_conocimiento')
        self.assertIn('atencion a distancia', result['reply'])

    def test_api_key_is_not_rendered_in_frontend(self):
        response = self.client.get(reverse('login'))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'sk-test-secret')
        self.assertNotContains(response, 'OPENAI_API_KEY')

    def test_sensitive_data_is_sanitized_before_provider(self):
        sanitized = sanitize_for_ai('Mi cedula es 1300000099 y mi telefono 0980000099')
        self.assertNotIn('1300000099', sanitized)
        self.assertNotIn('0980000099', sanitized)

    def test_ai_chat_endpoint_returns_spanish_warning(self):
        response = self.client.post(
            reverse('api_ai_chat'),
            data=json.dumps({'message': 'Tengo presion 150/95 y mareo'}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertIn(payload['triage_level'], ['medio', 'alto'])
        self.assertIn('Este asistente no reemplaza', payload['safety_notice'])
