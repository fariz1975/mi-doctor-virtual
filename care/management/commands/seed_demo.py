from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.utils import timezone

from care.models import (
    Appointment,
    AppointmentSlot,
    CareReminder,
    Consent,
    Community,
    DoctorProfile,
    Parish,
    Patient,
    Specialty,
    UserProfile,
    VitalSign,
)


class Command(BaseCommand):
    help = 'Crea datos demo para el piloto de Mi Doctor Virtual.'

    def handle(self, *args, **options):
        User = get_user_model()

        admin, created = User.objects.get_or_create(
            username='admin',
            defaults={
                'first_name': 'Administracion',
                'last_name': 'Telemedicina',
                'email': 'admin@midoctorvirtual.local',
                'is_staff': True,
                'is_superuser': True,
            },
        )
        if created:
            admin.set_password('AdminTelemedicina2026!')
            admin.save()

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

        nurse, created = User.objects.get_or_create(
            username='enfermeria',
            defaults={
                'first_name': 'Enfermeria',
                'last_name': 'Rural',
                'email': 'enfermeria@example.com',
                'is_staff': True,
            },
        )
        if created:
            nurse.set_password('Telemedicina2026!')
            nurse.save()

        parishes = {}
        for name in ['Canuto', 'Chibunga', 'Convento', 'Eloy Alfaro', 'Ricaurte', 'San Antonio']:
            parishes[name], _ = Parish.objects.get_or_create(name=name)

        community_names = {
            'Canuto': ['Cabecera parroquial', 'La Esperanza', 'Humedales La Segua', 'Simbocal'],
            'Chibunga': ['Cabecera parroquial', 'Chibunga centro'],
            'Convento': ['Cabecera parroquial', 'La Y', 'Boyaca'],
            'Eloy Alfaro': ['Cabecera parroquial', 'Eloy Alfaro centro'],
            'Ricaurte': ['Cabecera parroquial', 'Sitio El Mate', 'Pavon', 'La Dibujada', 'Pueblito de Bejuco', 'Sesme'],
            'San Antonio': ['Cabecera parroquial', 'San Antonio centro'],
        }
        communities = {}
        for parish_name, names in community_names.items():
            for community_name in names:
                community, _ = Community.objects.get_or_create(
                    parish=parishes[parish_name],
                    name=community_name,
                    defaults={'connectivity_level': 'Intermitente'},
                )
                communities[(parish_name, community_name)] = community

        general, _ = Specialty.objects.get_or_create(
            name='Medicina general',
            defaults={'description': 'Primer nivel, control rural y derivaciones.'},
        )
        Specialty.objects.get_or_create(
            name='Cardiologia',
            defaults={'description': 'Seguimiento de hipertension y riesgo cardiovascular.'},
        )
        Specialty.objects.get_or_create(
            name='Dermatologia',
            defaults={'description': 'Revision de heridas, lesiones y fotos clinicas.'},
        )

        UserProfile.objects.get_or_create(
            user=admin,
            defaults={'role': UserProfile.Role.ADMIN, 'phone': '0999999999'},
        )
        UserProfile.objects.get_or_create(
            user=doctor,
            defaults={'role': UserProfile.Role.DOCTOR, 'phone': '0987654321'},
        )
        UserProfile.objects.get_or_create(
            user=nurse,
            defaults={'role': UserProfile.Role.NURSE, 'phone': '0981111111', 'parish': parishes['Canuto']},
        )
        DoctorProfile.objects.get_or_create(
            user=doctor,
            defaults={
                'specialty': general,
                'license_number': 'MSP-DEMO-001',
                'phone': '0987654321',
                'accepts_direct_specialty_booking': True,
            },
        )

        patients_data = [
            ('Maria', 'Zambrano', '1300000001', '0980000001', 'Canuto', 'La Esperanza', date(1954, 5, 12), 'Hipertension arterial'),
            ('Jose', 'Cedeno', '1300000002', '0980000002', 'Ricaurte', 'Sitio El Mate', date(1949, 9, 3), 'Diabetes tipo 2'),
            ('Rosa', 'Vera', '1300000003', '0980000003', 'Convento', 'La Y', date(1961, 1, 21), 'Hipertension y artrosis'),
        ]

        for first, last, national_id, phone, parish, community, birth_date, condition in patients_data:
            community_ref = communities.get((parish, community))
            patient, _ = Patient.objects.get_or_create(
                national_id=national_id,
                defaults={
                    'first_name': first,
                    'last_name': last,
                    'phone': phone,
                    'email': f'{national_id}@paciente.local',
                    'parish': parishes[parish],
                    'community_ref': community_ref,
                    'community': community,
                    'birth_date': birth_date,
                    'digital_access': Patient.DigitalAccess.LOW,
                    'chronic_conditions': condition,
                    'current_medication': 'Por confirmar en consulta',
                    'emergency_contact': 'Familiar cuidador',
                    'emergency_phone': phone,
                    'assigned_specialist': doctor,
                },
            )
            patient.parish = parishes[parish]
            patient.community_ref = community_ref
            patient.community = community_ref.name if community_ref else community
            if not patient.email:
                patient.email = f'{national_id}@paciente.local'
            patient.save(update_fields=['email', 'parish', 'community_ref', 'community', 'updated_at'])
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

        patient_user, created = User.objects.get_or_create(
            username='paciente',
            defaults={
                'first_name': maria.first_name,
                'last_name': maria.last_name,
                'email': 'paciente@example.com',
            },
        )
        if created:
            patient_user.set_password('Paciente2026!')
            patient_user.save()
        UserProfile.objects.get_or_create(
            user=patient_user,
            defaults={'role': UserProfile.Role.PATIENT, 'phone': maria.phone, 'parish': maria.parish},
        )
        linked_patient = Patient.objects.filter(user=patient_user).first()
        if not linked_patient:
            maria.user = patient_user
            maria.assigned_specialist = doctor
            maria.save(update_fields=['user', 'assigned_specialist', 'updated_at'])
        elif not linked_patient.assigned_specialist_id:
            linked_patient.assigned_specialist = doctor
            linked_patient.save(update_fields=['assigned_specialist', 'updated_at'])

        Appointment.objects.get_or_create(
            patient=maria,
            scheduled_for=timezone.now() + timedelta(hours=3),
            defaults={
                'doctor': doctor,
                'specialty': general,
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
                'specialty': general,
                'reason': 'Seguimiento diabetes',
                'priority': Appointment.Priority.NORMAL,
                'status': Appointment.Status.REQUESTED,
            },
        )

        VitalSign.objects.get_or_create(
            patient=maria,
            systolic=150,
            diastolic=94,
            defaults={
                'heart_rate': 86,
                'source': VitalSign.Source.WHATSAPP,
                'recorded_by': doctor,
                'notes': 'Dato enviado por hija.',
            },
        )
        VitalSign.objects.get_or_create(
            patient=rosa,
            systolic=128,
            diastolic=78,
            defaults={'oxygen_saturation': 96, 'source': VitalSign.Source.MANUAL_STAFF, 'recorded_by': doctor},
        )

        for day_offset, hour in [(1, 9), (1, 10), (2, 9), (3, 11)]:
            AppointmentSlot.objects.get_or_create(
                doctor=doctor,
                starts_at=timezone.now().replace(hour=hour, minute=0, second=0, microsecond=0) + timedelta(days=day_offset),
                defaults={
                    'specialty': general,
                    'duration_minutes': 30,
                    'status': AppointmentSlot.Status.AVAILABLE,
                    'notes': 'Cupo demo para teleconsulta rural',
                },
            )

        CareReminder.objects.get_or_create(
            patient=maria,
            reminder_type=CareReminder.ReminderType.BLOOD_PRESSURE,
            remind_at=timezone.now() + timedelta(hours=18),
            defaults={
                'recipient': CareReminder.Recipient.PATIENT,
                'message': 'Recordatorio: registre su presion arterial y envie el valor por WhatsApp o plataforma.',
            },
        )
        CareReminder.objects.get_or_create(
            patient=jose,
            reminder_type=CareReminder.ReminderType.MEDICATION,
            remind_at=timezone.now() + timedelta(hours=8),
            defaults={
                'recipient': CareReminder.Recipient.PATIENT,
                'message': 'Recordatorio: tome su medicacion diaria segun indicacion medica.',
            },
        )

        self.stdout.write(self.style.SUCCESS(
            'Datos demo creados. admin/AdminTelemedicina2026!, medico/Telemedicina2026!, '
            'enfermeria/Telemedicina2026!, paciente/Paciente2026!'
        ))
