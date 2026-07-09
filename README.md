# Mi Doctor Virtual

Piloto Django de telemedicina para comunidades rurales de Chone, desarrollado
como parte de un proyecto de investigacion de ULEAM y RECITEIS.

## Funcionalidades

- Entornos diferenciados para administrador, medico, enfermeria y paciente.
- Pacientes, historia clinica, enfermedades preexistentes y kardex.
- Agenda por especialidad, medico y turnos disponibles.
- Teleconsultas, derivaciones, recetas y ordenes de examenes en PDF.
- Signos vitales manuales o procedentes de dispositivos IoT.
- Resultados, fotografias clinicas y audios con validacion de enfermeria y revision medica.
- Recordatorios y alertas para pacientes y personal sanitario.
- Dr. Mivo como modulo de IA: chatbot, triaje por reglas, base de conocimiento local y resumen de preconsulta supervisado.
- Integracion preparada para WhatsApp Cloud API.
- Control de acceso, consentimiento y auditoria de acciones.

## Base de datos de demostracion

El repositorio incluye `db.sqlite3` para que estudiantes y desarrolladores
puedan trabajar inmediatamente con los mismos datos ficticios.

**No introduzca datos reales de pacientes en esta base publica.** Para una
implementacion real se debe usar una base independiente, almacenamiento privado
para archivos clinicos, HTTPS, copias cifradas y credenciales secretas mediante
variables de entorno.

Los archivos reales cargados por pacientes se guardan en `media/` y no se
publican en Git. La carpeta `media/clinical_attachments/demo/` contiene
unicamente ejemplos sinteticos rastreados para las practicas: radiografia,
herida superficial, resultado de laboratorio y nota de voz.

## Usuarios de prueba

| Perfil | Usuario | Clave |
| --- | --- | --- |
| Administrador | `admin` | `AdminTelemedicina2026!` |
| Medico | `medico` | `Telemedicina2026!` |
| Enfermeria | `enfermeria` | `Telemedicina2026!` |
| Paciente | `paciente` | `Paciente2026!` |

Estas credenciales son exclusivamente para desarrollo local.

## Instalacion

```powershell
git clone https://github.com/fariz1975/mi-doctor-virtual.git
cd mi-doctor-virtual
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

Abra `http://127.0.0.1:8000/`.

Para reconstruir o completar los datos de demostracion:

```powershell
python manage.py seed_demo
python manage.py seed_attachment_examples
python manage.py seed_ai_knowledge
```

## Modulo IA: Dr. Mivo

Dr. Mivo funciona como asistente de orientacion y preconsulta. No diagnostica,
no receta medicamentos y no reemplaza al medico. El triage inicial se basa en
reglas explicitas para priorizar casos como bajo, medio o alto. Si detecta
senales de alarma, recomienda acudir al centro de salud o contactar emergencias.

Rutas principales:

- `POST /api/ai/chat`
- `POST /api/ai/triage`
- `POST /api/ai/preconsulta-summary`
- `GET /api/ai/conversations/<id>`
- `GET /api/ai/knowledge-base`
- `POST /api/ai/knowledge-base` solo administrador
- `/ia/preconsultas/` vista para medico, enfermeria y administrador

El sistema usa primero la base de conocimiento editable `AIKnowledgeBase`. Si
no hay clave de IA configurada, trabaja en modo mock seguro para poder probar
el flujo completo sin enviar datos a proveedores externos.

## Pruebas

```powershell
python manage.py check
python manage.py test care
```

## Configuracion sensible

No escriba secretos en el codigo. Configure variables de entorno:

```powershell
$env:DJANGO_SECRET_KEY='una-clave-segura'
$env:DJANGO_DEBUG='0'
$env:DJANGO_ALLOWED_HOSTS='dominio.example'
$env:WHATSAPP_CLOUD_TOKEN='token-de-meta'
$env:WHATSAPP_PHONE_NUMBER_ID='id-del-numero'
$env:WHATSAPP_WEBHOOK_VERIFY_TOKEN='token-de-verificacion'
$env:WHATSAPP_APP_SECRET='secreto-de-la-aplicacion'
$env:AI_ENABLED='0'
$env:AI_PROVIDER='mock'
$env:AI_MODEL='gpt-4.1-mini'
$env:OPENAI_API_KEY=''
$env:AI_MAX_TOKENS='320'
$env:AI_TEMPERATURE='0.2'
```

Para produccion, la configuracion admite PostgreSQL mediante `POSTGRES_DB`,
`POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_HOST` y `POSTGRES_PORT`.
