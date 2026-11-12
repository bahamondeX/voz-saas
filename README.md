# VOZ · SaaS de asistentes de voz

Vue 3 / Nuxt 4 + FastAPI + PostgreSQL. Telefonía gestionada por la plataforma con Twilio y ElevenLabs. El cliente no introduce claves de esos proveedores.

**Estado:** implementación de piloto por invitación. Compila y tiene pruebas locales; el nuevo backend todavía no está desplegado en AWS. El checkout de Mercado Pago está implementado, desactivado hasta configurar la cuenta y las tarifas y validado con respuestas simuladas. Las suscripciones, renovaciones y medición/corte de minutos no están listos para venta pública. Las pruebas de proveedores usan respuestas simuladas y no generan cargos.

## Estructura

- `frontend/`: interfaz Vue/Nuxt en español, diseño verde e ivory, acceso, panel, asistente, conocimientos, números, conexiones, conversaciones y contactos.
- `backend/voz/`: API, sesiones, aislamiento de clientes, aprovisionamiento y herramientas.
- `worker/index.js`: puente de mismo origen entre Sites y FastAPI. No almacena las claves de telefonía/voz.
- [Cobros y aislamiento por cliente](docs/pagos.md): configuración de Mercado Pago y límites del piloto.
- `deploy/`: contenedores para Lightsail con PostgreSQL, FastAPI y Caddy/HTTPS.
- `docs/`: arquitectura, puesta en marcha y límites de la versión.

## Qué implementa

- Sesiones HttpOnly, contraseñas Argon2, comprobación de origen y CSRF; registro desactivado por defecto.
- Acceso con Google y vinculación explícita de Google desde una sesión existente. Requiere registrar la aplicación OAuth de VOZ.
- OAuth de Google Calendar/Gmail, Microsoft 365 y HubSpot. Tokens cifrados y renovados en el servidor.
- Un espacio por cliente. Ningún endpoint acepta un agente o cuenta de Twilio arbitrarios del navegador.
- Catálogo de voces aprobadas por el administrador; creación/actualización de agente y base de conocimientos en ElevenLabs.
- Búsqueda de números locales de EE.UU., precio actual de Twilio, cotización de cinco minutos, margen configurable y confirmación del primer mes.
- Una subcuenta de Twilio por cliente, compra del número y asociación al agente mediante la integración nativa de ElevenLabs.
- Operaciones persistidas antes de aprovisionar: una respuesta incierta queda bloqueada para revisión; nunca se reintenta una compra automáticamente.
- Herramienta del agente con autorización exclusiva de su espacio: consulta de disponibilidad y preparación de citas, correos y contactos. Las escrituras requieren aprobación del propietario en el panel.
- Webhook firmado de final de llamada para resumen y leads, con deduplicación.
- Punto MCP de solo lectura preparado para una futura ChatGPT App, **desactivado** hasta configurar un emisor OAuth 2.1 externo. No supone publicación o aprobación en el directorio de ChatGPT.

## Desarrollo local

Node >=22.13 y Python >=3.12 con `uv`.

```sh
npm ci
npm run install:ci
cd backend
uv sync --frozen
cp .env.example .env
uv run python -m voz.admin init-db
uv run python -m voz.admin create-user --email tu@negocio.com --name 'Tu negocio'
uv run uvicorn voz.main:app --host 127.0.0.1 --port 8000
```

En otra terminal, desde la raíz:

```sh
npm run dev
```

Abre `http://localhost:3000`. SQLite sirve solo para desarrollo. Los conectores permanecen deshabilitados sin configuración del administrador. No se utilizan servicios simulados dentro del producto.

Si macOS alcanza el límite de archivos observados al iniciar Nuxt, ejecuta `npm run build` y `npm run preview` en lugar de `npm run dev`. Esta vista usa la interfaz compilada y la misma API local, sin recarga automática del código.

## Verificación

```sh
npm run typecheck
npm run build
npm run test:worker
cd backend
uv run pytest -q
uv run ruff check voz
```

Las pruebas cubren sesiones, CSRF, separación entre clientes, compra con saldo, aislamiento de cotizaciones, deduplicación y errores inciertos, OAuth de un solo uso, webhooks firmados, credenciales de herramientas y aprobación de correos. No sustituyen una llamada real ni una prueba del consentimiento OAuth de las aplicaciones registradas.

## Publicación

Consulta [el procedimiento de despliegue](docs/despliegue.md) y [la arquitectura y los límites](docs/arquitectura.md).

Las claves que se introdujeron en el prototipo anterior no se han migrado automáticamente. La base D1 anterior se conserva en el servicio y no es la base PostgreSQL del nuevo sistema. No debe copiarse un secreto a GitHub, al frontend, al chat ni a una captura de pantalla.
