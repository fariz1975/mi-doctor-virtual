import re


NURSING_QUESTIONS = [
    '1. Cual es su nombre completo y edad?',
    '2. En que comunidad o parroquia se encuentra?',
    '3. Que molestia o sintoma principal tiene?',
    '4. Desde cuando empezo?',
    '5. Tiene fiebre, dolor fuerte, falta de aire, mareo, debilidad o sangrado?',
    '6. Si tiene tensiometro, escriba su presion. Ejemplo: 130/80.',
    '7. Toma medicamentos o tiene hipertension, diabetes u otra enfermedad?',
]

URGENT_KEYWORDS = [
    'dolor de pecho',
    'pecho',
    'falta de aire',
    'no respira',
    'desmayo',
    'convulsion',
    'sangrado',
    'debilidad',
    'paralisis',
    'confusion',
    'embarazada',
    'no puede hablar',
    'vision borrosa',
]

HIGH_KEYWORDS = [
    'dolor fuerte',
    'fiebre',
    'vomito',
    'diabetes',
    'hipertension',
    'presion alta',
    'mareo',
    'adulto mayor',
]

SPECIALTY_HINTS = {
    'Cardiologia': [
        'presion',
        'hipertension',
        'palpitaciones',
        'corazon',
        'dolor de pecho',
        'pecho',
    ],
    'Dermatologia': [
        'herida',
        'piel',
        'roncha',
        'mancha',
        'lesion',
        'picazon',
        'quemadura',
    ],
}


def welcome_message():
    questions = '<br>'.join(NURSING_QUESTIONS)
    return (
        'Hola, soy <strong>Dr. Mivo</strong>, el asistente virtual de Mi Doctor Virtual. Primero actuare como enfermero virtual '
        'para recoger datos basicos antes de la teleconsulta.<br><br>'
        f'{questions}<br><br>'
        'Puede responder en un solo mensaje. Si hay una emergencia, acuda al centro de salud mas cercano.'
    )


def extract_national_id(text):
    match = re.search(r'\b\d{10}\b', str(text or ''))
    return match.group(0) if match else ''


def extract_blood_pressure(text):
    match = re.search(r'\b(6\d|7\d|8\d|9\d|1\d{2}|2[0-5]\d|260)\s*/\s*([3-9]\d|1[0-5]\d|160)\b', text)
    if not match:
        return None
    return int(match.group(1)), int(match.group(2))


def classify_risk(text):
    normalized = text.lower()
    bp = extract_blood_pressure(normalized)
    if any(keyword in normalized for keyword in URGENT_KEYWORDS):
        return 'urgente'
    if bp and (bp[0] >= 180 or bp[1] >= 120):
        return 'urgente'
    if bp and (bp[0] >= 140 or bp[1] >= 90):
        return 'alto'
    if any(keyword in normalized for keyword in HIGH_KEYWORDS):
        return 'alto'
    if len(normalized.strip()) < 30:
        return 'medio'
    return 'medio'


def suggested_specialty_name(text):
    normalized = str(text or '').lower()
    for specialty, keywords in SPECIALTY_HINTS.items():
        if any(keyword in normalized for keyword in keywords):
            return specialty
    return 'Medicina general'


def clinical_orientation(text):
    normalized = str(text or '').lower()
    bp = extract_blood_pressure(normalized)
    if 'dolor de pecho' in normalized or 'falta de aire' in normalized:
        return 'Hay signos que pueden ser de alarma y requieren valoracion prioritaria.'
    if bp and (bp[0] >= 180 or bp[1] >= 120):
        return 'La presion reportada esta en rango de alarma y debe revisarse de forma urgente.'
    if bp and (bp[0] >= 140 or bp[1] >= 90):
        return 'La presion reportada esta elevada y conviene control medico oportuno.'
    if any(word in normalized for word in ['fiebre', 'temperatura', 'calentura']):
        return 'Puede existir un proceso infeccioso o inflamatorio; se necesitan mas datos.'
    if any(word in normalized for word in ['herida', 'piel', 'lesion', 'sangrado']):
        return 'La descripcion requiere revisar evolucion, dolor, secrecion y, si es posible, foto clinica.'
    if any(word in normalized for word in ['diabetes', 'glucosa', 'azucar']):
        return 'Conviene revisar controles de glucosa, medicacion y sintomas asociados.'
    return 'Se requiere completar la preconsulta para orientar la prioridad y preparar al medico.'


def build_response(text):
    risk = classify_risk(text)
    bp = extract_blood_pressure(text)
    orientation = clinical_orientation(text)

    if risk == 'urgente':
        reply = (
            f'{orientation} Esta orientacion preliminar no reemplaza al medico. '
            'Por seguridad, acuda al centro de salud mas cercano o contacte emergencias. '
            'Tambien puedo preparar una cita prioritaria si me indica su cedula y sintomas.'
        )
        stage = 'escalado'
        escalated = True
    elif risk == 'alto':
        reply = (
            f'{orientation} Sus datos requieren revision por personal de salud. '
            'Para priorizar la teleconsulta necesito: desde cuando empezo, intensidad del dolor de 1 a 10, '
            'temperatura, presion si la tiene, medicamentos actuales y si hay falta de aire, desmayo o sangrado.'
        )
        stage = 'escalado'
        escalated = True
    else:
        reply = (
            f'{orientation} Para preparar bien su preconsulta necesito un poco mas de detalle: '
            'desde cuando empezo, que tan fuerte es, si tiene fiebre, presion/temperatura si la conoce, '
            'enfermedades como hipertension o diabetes, y que medicamentos toma. '
            'El diagnostico e indicaciones finales los dara el medico real.'
        )
        stage = 'orientacion'
        escalated = False

    if bp:
        reply += f'<br><br>Presion detectada: <strong>{bp[0]}/{bp[1]}</strong>.'
    reply += '<br><br>Si desea agendar, escriba <strong>cita</strong> y le ayudare paso a paso.'

    return {
        'risk': risk,
        'stage': stage,
        'escalated': escalated,
        'reply': reply,
    }
