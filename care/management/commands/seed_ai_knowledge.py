from django.core.management.base import BaseCommand

from care.models import AIKnowledgeBase


FAQS = [
    (
        AIKnowledgeBase.Category.PLATFORM,
        'Como uso Mi Doctor Virtual?',
        'Puede solicitar una cita, revisar sus recordatorios, ver recetas y ordenes, y enviar fotos, audios o resultados. Si no sabe usar una opcion, escriba su pregunta y el personal de salud puede apoyarle.',
        'usar plataforma ayuda app paciente cita',
    ),
    (
        AIKnowledgeBase.Category.TELEMEDICINE,
        'Que es telemedicina?',
        'La telemedicina permite conversar con personal de salud a distancia usando internet o WhatsApp. Sirve para orientar, controlar enfermedades y decidir si necesita atencion presencial.',
        'telemedicina consulta distancia whatsapp rural',
    ),
    (
        AIKnowledgeBase.Category.TELEMEDICINE,
        'Como me preparo para una teleconsulta?',
        'Tenga a mano su cedula, medicamentos, examenes recientes y, si puede, sus signos vitales: presion, temperatura, saturacion, glucosa o peso. Busque un lugar tranquilo y con buena senal.',
        'preparar teleconsulta presion medicamentos examenes',
    ),
    (
        AIKnowledgeBase.Category.PRIVACY,
        'Como protegen mis datos personales?',
        'La plataforma usa acceso con usuario y clave. Sus datos de salud deben ser revisados solo por personal autorizado. No comparta su clave ni envie datos sensibles a personas no autorizadas.',
        'datos personales privacidad clave seguridad',
    ),
    (
        AIKnowledgeBase.Category.HYPERTENSION,
        'Que hago si tengo presion alta?',
        'Registre el valor de su presion y avise al personal de salud. Si la presion es muy alta, hay dolor de pecho, falta de aire, desmayo, debilidad o dolor de cabeza fuerte, acuda al centro de salud.',
        'hipertension presion alta tension',
    ),
    (
        AIKnowledgeBase.Category.DIABETES,
        'Que hago si tengo diabetes?',
        'Mantenga sus controles, registre glucosa si tiene glucometro y avise si presenta mucha sed, debilidad, vomitos, confusion o valores muy altos o bajos. El medico definira el tratamiento.',
        'diabetes glucosa azucar control',
    ),
    (
        AIKnowledgeBase.Category.MATERNAL,
        'Cuando una embarazada debe buscar atencion urgente?',
        'Si esta embarazada y tiene sangrado, dolor fuerte, presion alta, dolor de cabeza intenso, vision borrosa, hinchazon importante o no siente movimientos del bebe, busque atencion urgente.',
        'embarazo embarazada sangrado presion alta',
    ),
    (
        AIKnowledgeBase.Category.CHILD,
        'Cuando un nino con fiebre debe ser revisado?',
        'Un nino o bebe con fiebre persistente, decaimiento, dificultad para respirar, convulsiones, vomitos repetidos o rechazo de alimentos debe ser revisado por personal de salud.',
        'nino nina bebe fiebre infantil',
    ),
    (
        AIKnowledgeBase.Category.ALARM,
        'Cuales son signos de alarma?',
        'Dolor de pecho, falta de aire, desmayo, convulsiones, sangrado abundante, debilidad de un lado del cuerpo, dificultad para hablar, dolor abdominal intenso o ideas de hacerse dano requieren ayuda urgente.',
        'alarma emergencia dolor pecho falta aire convulsion sangrado',
    ),
    (
        AIKnowledgeBase.Category.SELF_CARE,
        'Como puedo cuidarme en casa antes de la cita?',
        'Descanse, mantenga sus controles indicados, no se automedique y tenga listos sus datos para la consulta. Si aparece un signo de alarma, no espere la cita y acuda al centro de salud.',
        'autocuidado prevencion casa cita',
    ),
]


class Command(BaseCommand):
    help = 'Crea preguntas frecuentes para Dr. Mivo y la base de conocimiento IA.'

    def handle(self, *args, **options):
        created = 0
        updated = 0
        for index, (category, question, answer, keywords) in enumerate(FAQS, start=1):
            item, was_created = AIKnowledgeBase.objects.update_or_create(
                question=question,
                defaults={
                    'category': category,
                    'answer': answer,
                    'keywords': keywords,
                    'active': True,
                    'sort_order': index,
                },
            )
            if was_created:
                created += 1
            else:
                updated += 1
        self.stdout.write(self.style.SUCCESS(f'Base de conocimiento IA lista: {created} creadas, {updated} actualizadas.'))
