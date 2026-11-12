# VOZ: del primer teléfono a un SaaS

Investigación y propuesta de Oscar Bahamonde. Documentación consultada el 12 de noviembre de 2026. Las decisiones de producto y precios propuestos son hipótesis para validar, no cifras de mercado.

## Decisión para empezar hoy

Usar Twilio y la integración nativa de ElevenLabs. Amazon Connect no es necesario en esta ruta. La guía oficial de Twilio describe números comprados con llamadas entrantes y salientes, importación y asignación a agentes; también admite API Key SID y Secret. Los Caller IDs verificados sirven únicamente para salientes. No son un reemplazo de un número comprado para recibir llamadas. [Integración nativa](https://elevenlabs.io/docs/eleven-agents/phone-numbers/twilio-integration/native-integration).

La implementación actual es un SaaS gestionado: VOZ mantiene sus cuentas de Twilio y ElevenLabs en el backend y crea una subcuenta telefónica por cliente. El usuario configura su asistente y autoriza sus herramientas mediante OAuth, sin introducir claves de telefonía o voz. Durante el piloto, VOZ activa los espacios. El checkout de Mercado Pago con saldo verificado está implementado y debe configurarse y probarse con la cuenta real; las suscripciones, renovaciones y límites de consumo siguen pendientes antes de la venta pública. El piloto utiliza números +1, que pueden exigir marcación LDI desde Perú; no resuelve todavía un móvil peruano +51 9.

## Qué permite ElevenLabs

| Función | Aplicación en VOZ | Límite relevante |
|---|---|---|
| Agentes por API | Crear un asistente, configurar español, saludo, instrucciones y voz | Una clave con permisos suficientes; comprobar acceso y límites de la cuenta |
| Base de conocimiento | Servicios, condiciones y preguntas frecuentes | Documentos de archivo, texto o URL; tamaño y RAG sujetos al plan |
| Herramientas HTTP y MCP | Consultar sistemas y realizar acciones controladas durante una llamada | La integración externa necesita sus propias credenciales y permisos |
| Variables y personalización | Contexto del negocio o del cliente | No usar texto del interlocutor como autorización para otras cuentas |
| Datos estructurados | Nombre, motivo, contacto, interés y solicitud de devolución de llamada | La extracción puede fallar; validar datos antes de usarlos |
| Webhooks post-llamada | Guardar resumen y avisar al propietario | Verificar HMAC, timestamp y duplicados; la respuesta exitosa debe ser HTTP 200 |
| Historial | Revisar conversaciones, duración y resultados | Acceso aislado por cuenta y agente |
| Google Calendar | Disponibilidad y creación de citas | No conceder edición o borrado general a un agente público |

Fuentes: [API de agentes](https://elevenlabs.io/docs/eleven-agents/api-reference/agents/create), [conocimiento](https://elevenlabs.io/docs/eleven-agents/customization/knowledge-base), [documentos](https://elevenlabs.io/docs/eleven-agents/customization/knowledge-base/manage-documents), [herramientas HTTP](https://elevenlabs.io/docs/eleven-agents/customization/tools/webhook-tools), [MCP](https://elevenlabs.io/docs/eleven-agents/customization/tools/mcp/), [extracción](https://elevenlabs.io/docs/eleven-agents/customization/agent-analysis/data-collection), [webhooks](https://elevenlabs.io/docs/eleven-agents/workflows/post-call-webhooks), [Google Calendar](https://elevenlabs.io/docs/eleven-agents/customization/integrations/google_calendar).

La documentación de extracción permite hasta 25 campos por agente en los planes distintos de Trial y Enterprise. Esa extracción es análisis posterior a la conversación; no equivale a validar un correo, verificar la identidad de quien llama o confirmar que una cita existe. Reception.ai y ElevenAgents son productos distintos: una integración listada para Reception.ai no demuestra su disponibilidad directa en ElevenAgents.

## Herramientas adicionales: prioridad por utilidad

| Orden | Herramienta | Resultado que venderíamos | Primera restricción |
|---|---|---|---|
| 1 | Telegram | Resumen de llamada y aviso de oportunidad | Chat autorizado por el propietario; evitar datos sensibles innecesarios |
| 2 | Google Calendar / Microsoft 365 | Consultar horas libres, proponer y confirmar una cita | Volver a verificar disponibilidad al reservar; zona America/Lima; deduplicación |
| 3 | Mini CRM / HubSpot | Crear lead, motivo y siguiente acción | Resolver duplicados por contacto y registrar consentimiento |
| 4 | Gmail / Outlook | Borrador o confirmación posterior a la llamada | Empezar por enviar confirmaciones o borradores; no acceso general al buzón |
| 5 | WhatsApp Business | Confirmación y recordatorio | Opt-in, plantillas y políticas aplicables; un DID de voz no garantiza WhatsApp |
| 6 | Catálogo y cotizador | Cotización preliminar con servicios y precios aprobados | Cálculo en servidor; el modelo no inventa descuentos ni importes |
| 7 | Pedidos y tickets | Consultar un pedido o abrir un caso | Verificar la identidad antes de revelar datos de clientes |
| 8 | Transferencia a una persona | Escalar llamadas importantes a un teléfono del equipo | Horarios, disponibilidad y costo de la segunda llamada |
| 9 | n8n / Make | Automatizar tareas particulares de una empresa | Rutas permitidas y claves diferentes por cliente; no proxy abierto |
| 10 | Cobro por enlace | Enviar un enlace de pago emitido por el comercio | No solicitar datos de tarjeta por voz ni dar por pagado sin evento del proveedor |

Esta tabla es una propuesta, no una lista de conectores ya implementados. Gmail, Outlook, Calendar, CRM y WhatsApp aparecen en la interfaz como próximos conectores. Las integraciones por OAuth requieren registrar aplicaciones y completar los requisitos de Google o Microsoft; no basta con tener estas apps conectadas a nuestro chat de Codex.

## Qué está implementado en este checkout

- Landing comercial y panel adaptable a móvil, en español.
- Identidad mediante el inicio de sesión de Sites con ChatGPT; un espacio y un asistente por usuario en el piloto.
- Persistencia de perfil, instrucciones y conocimientos en D1. No depende de localStorage.
- Bóveda AES-GCM en servidor, con datos asociados al propietario; la clave maestra se configura como secreto de runtime, fuera del repositorio.
- Verificación y guardado de credenciales de ElevenLabs y Twilio; token de Telegram y secreto del webhook.
- Rutas para listar e importar un agente existente, crear o actualizar el asistente y listar voces.
- Publicación de un documento de texto en la base de conocimiento.
- Listado de números propios, búsqueda de inventario de voz estadounidense y cotización del alquiler consultadas a Twilio.
- Compra en la cuenta Twilio del cliente con confirmación del cargo recurrente, cotización que vence, verificación de precio e intento registrado para bloquear compras repetidas con la misma cotización.
- Importación y asignación de un número a ElevenLabs, verificando previamente que pertenezca a la cuenta Twilio conectada.
- Consulta de historial; recepción de resúmenes por webhook firmado y deduplicación por conversación; notificación a Telegram cuando está activada.
- Calculadora de supuestos editables. No hay cobro automatizado de VOZ.

Las rutas de proveedores están programadas siguiendo las APIs oficiales. Sin introducir las credenciales en este nuevo servicio y hacer una prueba telefónica, no se consideran validadas de extremo a extremo. No se ha comprado ningún número durante la construcción. El número que el usuario ya tiene no está migrado automáticamente a esta nueva app.

## Arquitectura actual y evolución

```mermaid
flowchart LR
  C[Cliente del negocio] --> T[Número Twilio]
  T --> E[Agente ElevenLabs]
  U[Propietario autenticado] --> W[Panel VOZ]
  W --> D[Perfil y recursos por usuario · D1]
  W --> V[Bóveda cifrada]
  W --> T
  W --> E
  E --> H[Webhook firmado · VOZ]
  H --> D
  H --> N[Aviso Telegram]
  E -. siguiente etapa .-> G[Herramientas con OAuth · agenda, correo, CRM]
```

Hoy el backend web corre como Worker en Sites, con D1. Se eligió para publicar la prueba rápidamente. FastAPI, Postgres y AWS siguen siendo una posible evolución cuando existan requisitos que lo justifiquen; no se han desplegado esos servicios ni es necesario pagar Connect para esta ruta.

## Cómo pasar a números gestionados por VOZ

Twilio tiene APIs para crear subcuentas, buscar inventario y provisionar números. Propuesta: una subcuenta por negocio, un registro interno del número y agente, verificación de identidad/documentos cuando aplique y cobro anticipado antes de provisionar. El saldo de las subcuentas depende de la cuenta maestra; una suspensión de esta afecta a los clientes. El límite predeterminado documentado de subcuentas es 1,000 y puede requerirse soporte para ampliarlo. [Subcuentas](https://www.twilio.com/docs/iam/api/subaccounts), [compra por API](https://help.twilio.com/articles/223182728-Using-the-API-to-search-for-and-buy-Twilio-phone-numbers), [API de precios](https://www.twilio.com/docs/phone-numbers/pricing).

Twilio permite incorporar sus servicios en una aplicación para usuarios finales; sus términos distinguen esto de revender el servicio por separado. Por eso el producto sería el asistente y sus herramientas con telefonía incluida, con revisión del modelo comercial antes de ofrecer reventa de números aislados. Los clientes finales y su uso siguen siendo responsabilidad de quien contrata Twilio. [Términos, secciones 2.1–2.2](https://www.twilio.com/en-us/legal/tos).

Flujo propuesto: registro → negocio → plantilla → herramientas y permisos → presupuesto/plan → checkout → evento de pago verificado → subcuenta y número → agente → asignación → llamada de validación → activación comercial. Si la provisión se interrumpe, el sistema debe reconciliar recursos antes de reintentar; no comprar otro número automáticamente.

## Modelo de ingresos propuesto

**Primera prueba comercial:** suscripción de software con cuentas Twilio/ElevenLabs del cliente. Hipótesis: S/149 por mes y S/199 de puesta en marcha, con alcance acotado y facturación de proveedores separada. Son precios para entrevistar clientes, no una oferta publicada ni una conclusión de mercado. Cobrar únicamente cuando el flujo acordado funcione y el cliente conozca el alcance.

**SaaS gestionado posterior:** suscripción por asistente + número + bolsa de minutos + excedente, con saldo anticipado y topes. Extras: calendarios adicionales, CRM, sucursales, soporte y configuración personalizada. La bolsa y el excedente se definen después de medir costo completo y duración real de llamadas.

Costo completo = plan asignado de voz + excedentes + LLM + alquiler del número + telefonía por trayecto + mensajería + herramientas + hosting + soporte + impuestos/pagos. Margen bruto = ingresos menos estos costos directos. No usar el costo anterior de AWS Connect de US$100–103 como costo de esta arquitectura: corresponde a otra ruta y además no incluía necesariamente todos los componentes de IA.

La página pública de Agents consultada indica para Starter 75 minutos y 6 llamadas concurrentes; Creator 275/10; Pro 1,238/20. El precio publicado de minutos adicionales es US$0.08/min, con LLM aparte. Confirmar condiciones en la cuenta y no confundir esta tabla con límites de síntesis TTS. La concurrencia de un workspace gestionado es compartida entre todos sus clientes, no una cuota completa para cada negocio. Twilio cobra el número y las llamadas por separado. [Precios y FAQ Agents](https://elevenlabs.io/pricing/agents), [concurrencia](https://elevenlabs.io/docs/help-center/product/eleven-agents/how-many-eleven-agents-requests-can-i-make-and-can-i-increase-it), [Twilio EE.UU.](https://www.twilio.com/en-us/voice/pricing/us).

## Secuencia de ejecución

1. Publicar esta aplicación y validar el dominio. Introducir las claves en el panel, no en el chat.
2. Importar el agente existente del propietario y el número que ya compró; evitar otra compra para la primera prueba.
3. Guardar servicios, revisar el saludo y aplicar únicamente los cambios deseados.
4. Llamar desde Perú con el acceso LDI que corresponda; registrar si se escuchó al agente, duración y costo real.
5. Activar webhook de transcripción por agente y Telegram; confirmar una única recepción por conversación.
6. Configurar extracción de nombre, contacto, motivo y siguiente acción en ElevenLabs; todavía no se configura desde este panel.
7. Añadir Calendar, disponibilidad y reserva como primer conector OAuth. Después correo con permisos limitados y CRM.
8. Abrir un piloto de pocos clientes; medir errores, citas, leads y costo por conversación útil.
9. Implementar pagos, cuotas, subcuentas, límites por cliente, alertas, equipos, auditoría y recuperación operativa antes del autoservicio gestionado.

## Límites concretos de esta versión

No incluye pagos recurrentes, subcuentas Twilio automáticas, planes con cuotas aplicadas, varios miembros por negocio, provisión de +51 móviles, carga PDF, clonación desde VOZ, correo/agenda OAuth ni CRM completo. Tampoco incorpora herramientas de ejecución durante la llamada: Telegram funciona después de la llamada vía webhook. El historial no prueba que el cliente haya recibido un correo o una cita.

Antes de escalar: protección de abuso y límites de gasto, revisión de aislamiento con dos usuarios reales, política de privacidad y retención, eliminación/desconexión de cuenta, control de invitaciones del equipo y recuperación de operaciones con resultado incierto. Mantener este estado visible evita vender una automatización que todavía no se ha probado.
