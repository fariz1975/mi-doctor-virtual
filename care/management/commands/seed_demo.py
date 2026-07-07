from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.utils import timezone

from care.models import Appointment, Consent, Parish, Patient, VitalSign


class Command(BaseCommand):
    help = 'Crea datos demo para el piloto de TeleSalud Rural.'

    def handle(self, *args, **options):
        User = get_user_model()
        doctor, created = User.objects.get_or_create(
            username='medico',
            defaults={
                'first_name': 'Medico',
                'last_name': 'Rural',
                'email': 'medico@example.com',
                'is_staff': True,
            },
        )
        if created:
            doctor.set_password('Telemedicina2026!')
            doctor.save()

        parishes = {}
        for name in ['Canuto', 'Chibunga', 'Convento', 'Eloy Alfaro', 'Ricaurte', 'San Antonio']:
            parishes[name], _ = Parish.objects.get_or_create(name=name)

        patients_data = [
            ('Maria', 'Zambrano', '1300000001', '0980000001', 'Canuto', 'La Esperanza', date(1954, 5, 12), 'Hipertension arterial'),
            ('Jose', 'Cedeño', '1300000002', '0980000002', 'Ricaurte', 'Sitio El Mate', date(1949, 9, 3), 'Diabetes tipo 2'),
            ('Rosa', 'Vera', '1300000003', '0980000003', 'Convento', 'La Y', date(1961, 1, 21), 'Hipertension y artrosis'),
        ]

        for first, last, national_id, phone, parish, community, birth_date, condition in patients_data:
            patient, _ = Patient.objects.get_or_create(
                national_id=national_id,
                defaults={
                    'first_name': first,
                    'last_name': last,
                    'phone': phone,
                    'parish': parishes[parish],
                    'community': community,
                    'birth_date': birth_date,
                    'digital_access': Patient.DigitalAccess.LOW,
                    'chronic_conditions': condition,
                    'current_medication': 'Por confirmar en consulta',
                    'emergency_contact': 'Familiar cuidador',
                    'emergency_phone': phone,
                },
            )
            Consent.objects.get_or_create(
                patient=patient,
                channel='WhatsApp',
                defaults={
                    'accepted': True,
                    'recorded_by': doctor,
                    'consent_text': 'Acepta teleconsulta, recordatorios y seguimiento por canales digitales.',
                },
            )

        maria = Patient.objects.get(national_id='1300000001')
        jose = Patient.objects.get(national_id='1300000002')
        rosa = Patient.objects.get(national_id='1300000003')

        Appointment.objects.get_or_create(
            patient=maria,
            scheduled_for=timezone.now() + timedelta(hours=3),
            defaults={
                'doctor': doctor,
                'reason': 'Control de presion arterial',
                'symptoms': 'Dolor de cabeza ocasional',
                'priority': Appointment.Priority.HIGH,
                'status': Appointment.Status.CONFIRMED,
                'video_url': 'https://meet.example.com/telesalud-rural',
                'connectivity_notes': 'Si falla el video, continuar por audio de WhatsApp.',
            },
        )
        Appointment.objects.get_or_create(
            patient=jose,
            scheduled_for=timezone.now() + timedelta(days=1, hours=2),
            defaults={
                'doctor': doctor,
                'reason': 'Seguimiento diabetes',
                'priority': Appointment.Priority.NORMAL,
                'status': Appointment.Status.REQUESTED,
            },
        )

        VitalSign.objects.get_or_create(
            patient=maria,
            systolic=150,
            diastolic=94,
            defaults={'heart_rate': 86, 'source': VitalSign.Source.WHATSAPP, 'recorded_by': doctor, 'notes': 'Dato enviado por hija.'},
        )
        VitalSign.objects.get_or_create(
            patient=rosa,
            systolic=128,
            diastolic=78,
            defaults={'oxygen_saturation': 96, 'source': VitalSign.Source.MANUAL_STAFF, 'recorded_by': doctor},
        )

        self.stdout.write(self.style.SUCCESS('Datos demo creados. Usuario: medico / Telemedicina2026!'))
