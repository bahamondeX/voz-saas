# Arquitectura de VOZ

```mermaid
flowchart LR
  U[Cliente] --> N[Vue / Nuxt en Sites]
  N --> P[Proxy de mismo origen]
  P --> F[FastAPI en AWS Lightsail]
  F --> DB[(PostgreSQL)]
  F --> T[Cuenta principal Twilio]
  T --> S[Subcuenta por cliente y número]
  F --> E[ElevenLabs: agente por cliente]
  S --> E
  E --> H[Herramienta con credencial de un solo espacio]
  H --> F
  F --> O[OAuth: Google / Microsoft / HubSpot]
  F --> A[Solicitudes para aprobación]
  U --> A
```

El frontend usa `/api/v1/` en su propio dominio. El Worker envía las solicitudes a la API HTTPS con un secreto de proxy; las cookies siguen siendo del dominio del frontend. El navegador nunca recibe los secretos de plataforma o tokens OAuth. FastAPI determina el espacio por la sesión del usuario.

La cuenta principal de Twilio paga las subcuentas. Las subcuentas separan recursos; no eliminan la responsabilidad del propietario por consumo y cumplimiento. La integración nativa de ElevenLabs importa las credenciales de cada subcuenta y configura el número. No se usa Amazon Connect ni su integración Enterprise.

Las herramientas reciben una credencial por espacio desde el almacén de secretos de ElevenLabs. Los tokens Google/Microsoft/HubSpot permanecen cifrados en PostgreSQL. La disponibilidad devuelve solo si el horario está ocupado; no transmite títulos de eventos al agente. Las citas, correos y contactos se preparan para aprobación en el panel. Un resultado incierto al ejecutar no se repite automáticamente.

## Alcance del piloto

- Números locales de EE.UU. La marcación desde Perú es internacional y su costo depende del operador. Esta versión no ofrece un móvil peruano ni inventario +51.
- Un número por espacio. Altas y saldo se activan por administración del servidor.
- Precio mostrado: alquiler inicial del número más margen configurado. No es una suscripción integral de minutos ni una factura.
- Duración máxima de conversación configurada: 600 segundos. No equivale a un límite mensual de consumo.
- Renovaciones y consumo los siguen cobrando Twilio/ElevenLabs a Oscar. Antes de autoservicio público hay que añadir suscripciones, medición, cuotas, suspensión, bajas y recuperación de operaciones inciertas.
- No hay lectura de bandeja de Gmail ni acciones sobre cualquier URL. Gmail solo solicita permiso de envío. Microsoft pide correo de envío y calendario; HubSpot contactos.
- Google/Microsoft/HubSpot requieren aplicación propia, URLs de retorno, consentimiento y los requisitos de verificación correspondientes. Los botones se habilitan al configurarlas.
- Telegram y WhatsApp aparecen como pendientes. WhatsApp requiere alta de negocio con Meta; Telegram se vinculará con un bot de plataforma. No todos los proveedores usan OAuth de la misma manera.
- La clonación de voz no está expuesta en este MVP. Solo voces aprobadas; añadir consentimiento verificable y derechos de uso antes de habilitar clones para clientes.
- Sin recuperación de contraseña automática ni verificación de correo para registro abierto: usar invitaciones y mantener el registro cerrado.
- PostgreSQL y API comparten una instancia para el piloto: punto único de fallo. Respaldos fuera de la máquina y restauración probada son necesarios antes de usar datos de clientes.
- El MCP incluido es una base de solo lectura; falta el proveedor OAuth 2.1/PKCE y la revisión/publicación de ChatGPT Apps.

## Fuentes oficiales revisadas

- [Twilio subaccounts](https://www.twilio.com/docs/iam/api/subaccounts): recursos separados y facturación desde la cuenta principal.
- [ElevenLabs: integración nativa con Twilio](https://elevenlabs.io/docs/eleven-agents/phone-numbers/twilio-integration/native-integration/).
- [ElevenLabs: importar número](https://elevenlabs.io/docs/eleven-agents/api-reference/phone-numbers/create).
- [ElevenLabs: herramientas webhook](https://elevenlabs.io/docs/eleven-agents/customization/tools/server-tools).
- [ElevenLabs: crear secretos](https://elevenlabs.io/docs/eleven-agents/api-reference/workspace/secrets/create).
- [ElevenLabs: webhooks de final de llamada](https://elevenlabs.io/docs/eleven-agents/workflows/post-call-webhooks).
- [Google: OAuth para aplicaciones web](https://developers.google.com/identity/protocols/oauth2/web-server).
- [OpenAI: autenticación de Apps](https://developers.openai.com/plugins/build/auth).
- [AWS Lightsail: precios](https://aws.amazon.com/lightsail/pricing/).

Revisión: 12 de noviembre de 2026. El comportamiento de las cuentas de producción queda sujeto a sus permisos y planes, y requiere verificación real.
