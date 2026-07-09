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
- Dr. Mivo como asistente de preconsulta y triaje supervisado.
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
```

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
```

Para produccion, la configuracion admite PostgreSQL mediante `POSTGRES_DB`,
`POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_HOST` y `POSTGRES_PORT`.
