import json
import re
from dataclasses import dataclass, field
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from django.conf import settings


SYSTEM_PROMPT = (
    'Eres un asistente virtual de apoyo para una plataforma de telemedicina rural en Chone, Ecuador. '
    'Tu funcion es orientar, educar, recopilar informacion preliminar y ayudar a priorizar la atencion. '
    'No eres medico, no diagnosticas, no recetas medicamentos y no reemplazas la valoracion profesional. '
    'Usa lenguaje sencillo, claro y respetuoso, adecuado para adultos mayores y comunidades rurales. '
    'Si detectas signos de alarma, recomienda acudir de inmediato a un centro de salud o contactar emergencias. '
    'Si la pregunta requiere diagnostico, tratamiento o interpretacion clinica compleja, indica que debe ser valorada '
    'por un profesional de salud. Prioriza la seguridad del paciente, la privacidad y la claridad.'
)

SAFETY_NOTICE = 'Este asistente no reemplaza la valoracion de un profesional de salud.'
EMERGENCY_NOTICE = (
    'Estos sintomas pueden requerir atencion urgente. No puedo diagnosticarle, pero se recomienda acudir '
    'inmediatamente al centro de salud mas cercano o llamar al servicio de emergencia disponible en su localidad.'
)

NURSING_QUESTIONS = [
    '1. Cual es su nombre completo y edad?',
    '2. En que comunidad o parroquia se encuentra?',
    '3. Que molestia o sintoma principal tiene?',
    '4. Desde cuando empezo?',
    '5. Tiene fiebre, dolor fuerte, falta de aire, mareo, debilidad o sangrado?',
    '6. Si tiene tensiometro, escriba su presion. Ejemplo: 130/80.',
    '7. Tiene saturacion de oxigeno, temperatura, glucosa o frecuencia cardiaca?',
    '8. Toma medicamentos o tiene hipertension, diabetes u otra enfermedad?',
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
    'Pediatria': [
        'nino',
        'nina',
        'bebe',
        'lactante',
        'menor',
    ],
    'Ginecologia': [
        'embarazo',
        'embarazada',
        'sangrado vaginal',
        'dolor pelvico',
    ],
}

HIGH_ALARM_PATTERNS = [
    ('dolor de pecho', 'Dolor de pecho.'),
    ('falta de aire', 'Dificultad para respirar.'),
    ('dificultad para respirar', 'Dificultad para respirar.'),
    ('no respira', 'Dificultad para respirar.'),
    ('perdio el conocimiento', 'Perdida de conciencia.'),
    ('perdida de conciencia', 'Perdida de conciencia.'),
    ('desmayo', 'Perdida de conciencia o desmayo.'),
    ('convulsion', 'Convulsiones.'),
    ('sangrado abundante', 'Sangrado abundante.'),
    ('hemorragia', 'Sangrado abundante.'),
    ('rostro caido', 'Posible signo neurologico de alarma.'),
    ('cara caida', 'Posible signo neurologico de alarma.'),
    ('no puede hablar', 'Dificultad para hablar.'),
    ('dificultad para hablar', 'Dificultad para hablar.'),
    ('debilidad de un lado', 'Debilidad de un lado del cuerpo.'),
    ('paralisis', 'Debilidad o paralisis.'),
    ('dolor abdominal intenso', 'Dolor abdominal intenso.'),
    ('me quiero morir', 'Idea de autolesion o suicidio.'),
    ('suicidio', 'Idea de autolesion o suicidio.'),
    ('autolesion', 'Idea de autolesion o suicidio.'),
]

MEDIUM_RISK_PATTERNS = [
    ('presion alta', 'Presion alta reportada.'),
    ('hipertension', 'Antecedente o sintoma relacionado con hipertension.'),
    ('diabetes', 'Antecedente o sintoma relacionado con diabetes.'),
    ('glucosa alta', 'Glucosa alta reportada.'),
    ('fiebre', 'Fiebre reportada.'),
    ('temperatura', 'Temperatura reportada.'),
    ('dolor fuerte', 'Dolor fuerte reportado.'),
    ('mareo', 'Mareo reportado.'),
    ('herida', 'Herida o lesion que requiere revision.'),
    ('quemadura', 'Quemadura o lesion que requiere revision.'),
    ('adulto mayor', 'Adulto mayor con sintomas.'),
]


@dataclass
class TriageResult:
    level: str = 'bajo'
    risk: str = 'bajo'
    stage: str = 'orientacion'
    escalated: bool = False
    reasons: list[str] = field(default_factory=list)
    pending_questions: list[str] = field(default_factory=list)
    vital_alerts: list[str] = field(default_factory=list)
    vitals: dict = field(default_factory=dict)


def normalize_text(text):
    return str(text or '').strip().lower()


def strip_html(text):
    return re.sub(r'<[^>]+>', '', str(text or ''))


def sanitize_for_ai(text):
    sanitized = re.sub(r'\b\d{10}\b', '[cedula]', str(text or ''))
    sanitized = re.sub(r'(\+?593|0)?9\d{8}\b', '[telefono]', sanitized)
    sanitized = re.sub(r'\b[\w\.-]+@[\w\.-]+\.\w+\b', '[correo]', sanitized)
    return sanitized[:1600]


def welcome_message():
    questions = '<br>'.join(NURSING_QUESTIONS)
    return (
        'Hola, soy <strong>Dr. Mivo</strong>, el asistente virtual de Mi Doctor Virtual. '
        'Puedo ayudarle a solicitar cita, ordenar sus sintomas y preparar una preconsulta para el personal de salud. '
        '<strong>No reemplazo al medico y no doy diagnosticos ni recetas.</strong><br><br>'
        f'{questions}<br><br>'
        'Puede responder en un solo mensaje. Si hay dolor de pecho, falta de aire, desmayo, convulsiones, '
        'sangrado abundante o ideas de hacerse dano, acuda al centro de salud mas cercano.'
    )


def extract_national_id(text):
    match = re.search(r'\b\d{10}\b', str(text or ''))
    return match.group(0) if match else ''


def extract_blood_pressure(text):
    match = re.search(r'\b(6\d|7\d|8\d|9\d|1\d{2}|2[0-5]\d|260)\s*/\s*([3-9]\d|1[0-5]\d|160)\b', str(text or ''))
    if not match:
        return None
    return int(match.group(1)), int(match.group(2))


def _extract_decimal(pattern, text):
    match = re.search(pattern, str(text or ''), re.IGNORECASE)
    if not match:
        return None
    value = match.group(1).replace(',', '.')
    try:
        return float(value)
    except ValueError:
        return None


def extract_vitals(text):
    normalized = normalize_text(text)
    systolic_diastolic = extract_blood_pressure(normalized)
    vitals = {}
    if systolic_diastolic:
        vitals['presion_arterial'] = f'{systolic_diastolic[0]}/{systolic_diastolic[1]}'
        vitals['sistolica'] = systolic_diastolic[0]
        vitals['diastolica'] = systolic_diastolic[1]

    spo2 = _extract_decimal(r'(?:spo2|saturacion|oxigeno|oxigenacion)\D{0,10}(\d{2,3})', normalized)
    if spo2 is not None:
        vitals['saturacion_oxigeno'] = int(spo2)

    temperature = _extract_decimal(r'(?:temperatura|fiebre|temp)\D{0,10}(\d{2}(?:[\.,]\d)?)', normalized)
    if temperature is not None:
        vitals['temperatura'] = temperature

    glucose = _extract_decimal(r'(?:glucosa|azucar)\D{0,10}(\d{2,3})', normalized)
    if glucose is not None:
        vitals['glucosa'] = int(glucose)

    heart_rate = _extract_decimal(r'(?:frecuencia|pulso|latidos)\D{0,10}(\d{2,3})', normalized)
    if heart_rate is not None:
        vitals['frecuencia_cardiaca'] = int(heart_rate)

    weight = _extract_decimal(r'(?:peso)\D{0,10}(\d{2,3}(?:[\.,]\d)?)', normalized)
    if weight is not None:
        vitals['peso_kg'] = weight
    return vitals


def _has_any(text, patterns):
    found = []
    for pattern, reason in patterns:
        if pattern in text:
            found.append(reason)
    return found


def _pregnancy_alarm(text):
    if 'embaraz' not in text:
        return False
    return any(term in text for term in ['dolor fuerte', 'sangrado', 'presion alta', 'dolor de cabeza fuerte', 'vision borrosa'])


def _fever_high_risk(text, vitals):
    temperature = vitals.get('temperatura')
    if temperature and temperature >= 39:
        return True
    return 'fiebre persistente' in text and any(term in text for term in ['nino', 'nina', 'bebe', 'adulto mayor', 'anciano'])


class TriageService:
    def classify(self, text, patient=None):
        normalized = normalize_text(text)
        vitals = extract_vitals(normalized)
        reasons = _has_any(normalized, HIGH_ALARM_PATTERNS)
        vital_alerts = []

        systolic = vitals.get('sistolica')
        diastolic = vitals.get('diastolica')
        if systolic and diastolic:
            if systolic >= 180 or diastolic >= 120:
                reasons.append('Presion arterial muy elevada.')
                vital_alerts.append(f'Presion arterial {systolic}/{diastolic}: requiere atencion urgente.')
            elif systolic >= 140 or diastolic >= 90:
                vital_alerts.append(f'Presion arterial {systolic}/{diastolic}: requiere revision medica.')

        spo2 = vitals.get('saturacion_oxigeno')
        if spo2 is not None:
            if spo2 < 92:
                reasons.append('Saturacion de oxigeno baja.')
                vital_alerts.append(f'Saturacion {spo2}%: valor bajo, requiere atencion urgente.')
            elif spo2 < 95:
                vital_alerts.append(f'Saturacion {spo2}%: conviene revision medica.')

        temperature = vitals.get('temperatura')
        if temperature and temperature >= 38:
            vital_alerts.append(f'Temperatura {temperature:g} C: fiebre reportada.')

        glucose = vitals.get('glucosa')
        if glucose is not None and (glucose < 70 or glucose >= 300):
            reasons.append('Glucosa fuera de rango seguro.')
            vital_alerts.append(f'Glucosa {glucose}: requiere revision urgente.')
        elif glucose is not None and glucose >= 180:
            vital_alerts.append(f'Glucosa {glucose}: valor elevado, requiere seguimiento.')

        if _pregnancy_alarm(normalized):
            reasons.append('Embarazo con posible signo de alarma.')
        if _fever_high_risk(normalized, vitals):
            reasons.append('Fiebre persistente o muy alta en persona vulnerable.')

        medium_reasons = _has_any(normalized, MEDIUM_RISK_PATTERNS)
        if patient and patient.age and patient.age >= 65 and normalized:
            medium_reasons.append('Adulto mayor con sintomas reportados.')

        if reasons:
            level = 'alto'
            risk = 'urgente'
            stage = 'escalado'
            escalated = True
        elif vital_alerts or medium_reasons:
            level = 'medio'
            risk = 'alto'
            stage = 'escalado'
            escalated = True
            reasons = medium_reasons or ['Sintomas que requieren teleconsulta prioritaria.']
        elif len(normalized) < 30:
            level = 'medio'
            risk = 'medio'
            stage = 'orientacion'
            escalated = False
            reasons = ['Informacion insuficiente para priorizar con seguridad.']
        else:
            level = 'bajo'
            risk = 'bajo'
            stage = 'orientacion'
            escalated = False
            reasons = ['Sin signos de alarma detectados en el texto enviado.']

        pending_questions = self.pending_questions(normalized, vitals)
        return TriageResult(
            level=level,
            risk=risk,
            stage=stage,
            escalated=escalated,
            reasons=reasons,
            pending_questions=pending_questions,
            vital_alerts=vital_alerts,
            vitals=vitals,
        )

    def pending_questions(self, text, vitals):
        questions = []
        if not any(term in text for term in ['desde', 'ayer', 'hoy', 'dias', 'semana', 'horas']):
            questions.append('Desde cuando empezaron los sintomas?')
        if not any(term in text for term in ['dolor', 'fiebre', 'tos', 'herida', 'mareo', 'presion', 'glucosa', 'vomito']):
            questions.append('Cual es el sintoma principal?')
        if 'presion_arterial' not in vitals:
            questions.append('Tiene presion arterial medida?')
        if 'temperatura' not in vitals:
            questions.append('Tiene temperatura medida?')
        if 'saturacion_oxigeno' not in vitals:
            questions.append('Tiene saturacion de oxigeno si cuenta con oximetro?')
        if not any(term in text for term in ['diabetes', 'hipertension', 'asma', 'alergia', 'medicamento']):
            questions.append('Tiene enfermedades previas o medicamentos actuales?')
        return questions[:5]


def classify_risk(text):
    return TriageService().classify(text).risk


def triage_payload(text, patient=None):
    triage = TriageService().classify(text, patient=patient)
    return {
        'level': triage.level,
        'risk': triage.risk,
        'stage': triage.stage,
        'escalated': triage.escalated,
        'reasons': triage.reasons,
        'pending_questions': triage.pending_questions,
        'vital_alerts': triage.vital_alerts,
        'vitals': triage.vitals,
    }


def suggested_specialty_name(text):
    normalized = normalize_text(text)
    for specialty, keywords in SPECIALTY_HINTS.items():
        if any(keyword in normalized for keyword in keywords):
            return specialty
    return 'Medicina general'


def clinical_orientation(text, triage=None):
    triage = triage or TriageService().classify(text)
    normalized = normalize_text(text)
    if triage.level == 'alto':
        return EMERGENCY_NOTICE
    if 'presion_arterial' in triage.vitals and triage.risk in {'alto', 'urgente'}:
        return 'La presion reportada necesita revision por personal de salud. No puedo diagnosticarle.'
    if any(word in normalized for word in ['fiebre', 'temperatura', 'calentura']):
        return 'La fiebre requiere vigilar temperatura, duracion y sintomas asociados.'
    if any(word in normalized for word in ['herida', 'piel', 'lesion', 'sangrado', 'quemadura']):
        return 'La herida o lesion debe revisarse con foto clara si es posible y con datos de evolucion.'
    if any(word in normalized for word in ['diabetes', 'glucosa', 'azucar']):
        return 'Conviene registrar glucosa, medicamentos actuales y sintomas para que el personal de salud revise.'
    return 'Puedo ordenar sus datos para preparar una preconsulta y ayudarle a solicitar atencion.'


def find_knowledge_match(text):
    try:
        from .models import AIKnowledgeBase
    except Exception:
        return None

    normalized = normalize_text(text)
    if not normalized:
        return None
    tokens = {token for token in re.findall(r'[a-zA-ZáéíóúÁÉÍÓÚñÑ]{4,}', normalized)}
    best = None
    best_score = 0
    for item in AIKnowledgeBase.objects.filter(active=True):
        searchable = normalize_text(f'{item.question} {item.keywords} {item.get_category_display()}')
        score = sum(1 for token in tokens if token in searchable)
        if item.category in normalized:
            score += 2
        if score > best_score:
            best = item
            best_score = score
    return best if best_score >= 1 else None


def format_vitals(vitals):
    labels = {
        'presion_arterial': 'Presion arterial',
        'saturacion_oxigeno': 'Saturacion de oxigeno',
        'temperatura': 'Temperatura',
        'glucosa': 'Glucosa',
        'frecuencia_cardiaca': 'Frecuencia cardiaca',
        'peso_kg': 'Peso',
    }
    parts = []
    for key, label in labels.items():
        if key in vitals:
            parts.append(f'{label}: {vitals[key]}')
    return '; '.join(parts) if parts else 'No reportados'


def build_preconsultation_summary(text, triage, patient=None):
    patient_context = 'Paciente no identificado'
    if patient:
        age = f'{patient.age} anos' if patient.age is not None else 'edad no registrada'
        patient_context = f'{patient.full_name} ({age})'
    pending = '; '.join(triage.pending_questions) if triage.pending_questions else 'Sin preguntas pendientes principales.'
    reasons = '; '.join(triage.reasons) if triage.reasons else 'Sin signos de alarma detectados.'
    vital_alerts = '; '.join(triage.vital_alerts) if triage.vital_alerts else 'Sin alertas de signos vitales reportadas.'
    return (
        f'Paciente: {patient_context}\n'
        f'Motivo de consulta: {strip_html(text)[:220] or "No registrado"}\n'
        f'Sintomas principales: {strip_html(text)[:500] or "No registrados"}\n'
        'Duracion: pendiente de confirmar si el paciente no la escribio.\n'
        f'Signos vitales: {format_vitals(triage.vitals)}\n'
        'Antecedentes relevantes: verificar hipertension, diabetes, alergias, embarazo, medicacion actual y enfermedades previas.\n'
        f'Nivel de prioridad sugerido: {triage.level.upper()}\n'
        f'Motivo de priorizacion: {reasons}\n'
        f'Alertas de signos vitales: {vital_alerts}\n'
        f'Preguntas pendientes recomendadas: {pending}\n'
        'Advertencia: Resumen generado por IA. Debe ser validado por un profesional de salud.'
    )


class TelemedicineAIService:
    def __init__(self):
        self.triage_service = TriageService()

    def respond(self, text, patient=None):
        triage = self.triage_service.classify(text, patient=patient)
        knowledge = find_knowledge_match(text)
        if triage.level == 'alto':
            reply = self.high_risk_reply(triage)
            source = 'reglas_triage'
        elif knowledge:
            reply = self.knowledge_reply(knowledge, triage)
            source = 'base_conocimiento'
        elif self.can_use_provider():
            reply = self.provider_reply(text, triage)
            source = getattr(settings, 'AI_PROVIDER', 'openai')
        else:
            reply = self.mock_reply(text, triage)
            source = 'mock'

        summary = build_preconsultation_summary(text, triage, patient=patient)
        return {
            'risk': triage.risk,
            'triage_level': triage.level,
            'stage': triage.stage,
            'escalated': triage.escalated,
            'reply': reply,
            'preconsultation_summary': summary,
            'triage_reason': '; '.join(triage.reasons),
            'pending_questions': '\n'.join(triage.pending_questions),
            'vital_alerts': '\n'.join(triage.vital_alerts),
            'vitals': triage.vitals,
            'knowledge_id': knowledge.pk if knowledge else None,
            'source': source,
            'safety_notice': SAFETY_NOTICE,
        }

    def can_use_provider(self):
        return (
            getattr(settings, 'AI_ENABLED', False)
            and getattr(settings, 'AI_PROVIDER', 'mock') == 'openai'
            and bool(getattr(settings, 'OPENAI_API_KEY', ''))
        )

    def high_risk_reply(self, triage):
        pending = '<br>'.join(triage.pending_questions[:3])
        extra = f'<br><br>Si puede, indique al personal: {pending}' if pending else ''
        return (
            f'{EMERGENCY_NOTICE}<br><br>'
            'Tambien puedo dejar registrada una preconsulta para que el personal de salud revise el caso, '
            'pero la atencion urgente no debe esperar al chat.'
            f'{extra}<br><br><strong>{SAFETY_NOTICE}</strong>'
        )

    def knowledge_reply(self, knowledge, triage):
        return (
            f'{knowledge.answer}<br><br>'
            'Si desea, escriba <strong>cita</strong> para solicitar una teleconsulta o cuenteme sus sintomas principales. '
            f'<strong>{SAFETY_NOTICE}</strong>'
        )

    def mock_reply(self, text, triage):
        orientation = clinical_orientation(text, triage=triage)
        questions = '<br>'.join(triage.pending_questions[:4])
        priority_label = {'bajo': 'baja', 'medio': 'media', 'alto': 'alta'}[triage.level]
        medication_warning = ''
        if any(term in normalize_text(text) for term in ['medicamento', 'medicina', 'pastilla', 'dosis', 'receta', 'antibiotico']):
            medication_warning = 'No puedo recetar medicamentos ni indicar dosis; eso debe hacerlo un profesional de salud.<br><br>'
        return (
            f'{orientation}<br><br>'
            f'{medication_warning}'
            f'Prioridad preliminar: <strong>{priority_label}</strong>. '
            'No es un diagnostico; sirve para orientar la agenda y preparar al medico.<br><br>'
            f'Para completar la preconsulta responda:<br>{questions}<br><br>'
            'Si quiere agendar, escriba <strong>cita</strong>. '
            f'<strong>{SAFETY_NOTICE}</strong>'
        )

    def provider_reply(self, text, triage):
        body = {
            'model': getattr(settings, 'AI_MODEL', 'gpt-4.1-mini'),
            'messages': [
                {'role': 'system', 'content': SYSTEM_PROMPT},
                {
                    'role': 'user',
                    'content': (
                        f'Triage por reglas: {triage.level}. Motivos: {"; ".join(triage.reasons)}. '
                        f'Consulta sanitizada: {sanitize_for_ai(text)}'
                    ),
                },
            ],
            'max_tokens': getattr(settings, 'AI_MAX_TOKENS', 320),
            'temperature': getattr(settings, 'AI_TEMPERATURE', 0.2),
        }
        request = Request(
            'https://api.openai.com/v1/chat/completions',
            data=json.dumps(body).encode('utf-8'),
            headers={
                'Authorization': f'Bearer {settings.OPENAI_API_KEY}',
                'Content-Type': 'application/json',
            },
            method='POST',
        )
        try:
            with urlopen(request, timeout=12) as response:
                payload = json.loads(response.read().decode('utf-8'))
                content = payload['choices'][0]['message']['content']
                return (
                    strip_html(content).replace('\n', '<br>')
                    + f'<br><br><strong>{SAFETY_NOTICE}</strong>'
                )
        except (HTTPError, URLError, KeyError, TimeoutError, ValueError):
            return self.mock_reply(text, triage)


def build_response(text, patient=None):
    return TelemedicineAIService().respond(text, patient=patient)
