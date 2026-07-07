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


def welcome_message():
    questions = '<br>'.join(NURSING_QUESTIONS)
    return (
        'Hola, soy <strong>Dr. Mivo</strong>, el asistente virtual de Mi Doctor Virtual. Primero actuare como enfermero virtual '
        'para recoger datos basicos antes de la teleconsulta.<br><br>'
        f'{questions}<br><br>'
        'Puede responder en un solo mensaje. Si hay una emergencia, acuda al centro de salud mas cercano.'
    )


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


def build_response(text):
    risk = classify_risk(text)
    bp = extract_blood_pressure(text)

    if risk == 'urgente':
        reply = (
            'Identifico posibles signos de alarma. Esta orientacion no reemplaza al medico. '
            'Por seguridad, acuda al centro de salud mas cercano o contacte emergencias. '
            'Tambien enviare esta informacion para revision prioritaria del personal de salud.'
        )
        stage = 'escalado'
        escalated = True
    elif risk == 'alto':
        reply = (
            'Sus datos requieren revision por personal de salud. Voy a priorizar esta solicitud '
            'para teleconsulta o contacto de enfermeria. Mientras espera, evite automedicarse y '
            'tenga a mano sus medicamentos y ultimos signos vitales.'
        )
        stage = 'escalado'
        escalated = True
    else:
        reply = (
            'Gracias. Con esta informacion puedo preparar su preconsulta. '
            'El medico revisara los datos y dara el diagnostico e indicaciones finales. '
            'Si aparece dolor fuerte, falta de aire, desmayo o empeora, acuda al centro de salud.'
        )
        stage = 'orientacion'
        escalated = False

    if bp:
        reply += f'<br><br>Presion detectada: <strong>{bp[0]}/{bp[1]}</strong>.'

    return {
        'risk': risk,
        'stage': stage,
        'escalated': escalated,
        'reply': reply,
    }
