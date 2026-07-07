# TeleSalud Rural Chone

Piloto Django para una plataforma de telemedicina rural orientada a adultos mayores, baja conectividad y uso de WhatsApp como canal principal.

## Modulos incluidos

- Pacientes con historia clinica basica y datos de contacto.
- Parroquias/comunidades para escalar el piloto a otras zonas rurales.
- Turnos y teleconsulta.
- Consentimiento informado para atencion digital.
- Captura de signos vitales manual, por WhatsApp, por personal de salud o por dispositivo.
- Alertas simples para presion alta, fiebre o saturacion baja.
- Auditoria de accesos a fichas clinicas.
- Panel administrativo de Django.

## Seguridad del piloto

- Login obligatorio para ver informacion clinica.
- Cookies de sesion `HttpOnly`.
- Proteccion CSRF activa.
- Cabecera `X-Frame-Options: DENY`.
- Bitacora `AuditLog` para accesos y acciones.
- Identificacion del paciente enmascarada en listados.
- Configuracion lista para activar HTTPS/HSTS en produccion.

Para produccion se recomienda PostgreSQL, HTTPS obligatorio, backups cifrados, roles por perfil, cifrado de disco/base de datos, politica de retencion de datos y cumplimiento de la normativa ecuatoriana de proteccion de datos personales.

## Ejecutar localmente

Use el Python incluido por Codex:

```powershell
& 'C:\Users\LENOVO\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe' manage.py migrate
& 'C:\Users\LENOVO\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe' manage.py seed_demo
& 'C:\Users\LENOVO\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe' manage.py runserver 127.0.0.1:8000
```

Usuario demo:

- Usuario: `medico`
- Clave: `Telemedicina2026!`

## PostgreSQL para implementacion

Defina estas variables de entorno antes de migrar:

```powershell
$env:POSTGRES_DB='telesalud'
$env:POSTGRES_USER='telesalud_user'
$env:POSTGRES_PASSWORD='clave_segura'
$env:POSTGRES_HOST='localhost'
$env:POSTGRES_PORT='5432'
```

Despues ejecute migraciones. Puede mantener SQLite solo para demostracion local.
