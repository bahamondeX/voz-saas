# Voz Studio · retorno a la cuenta y aceptación

El CTA de la conversación conserva el turno y el borrador en la pestaña durante 30 minutos. El retorno de OB Auth conserva el marcador; el panel solo reclama el borrador en el espacio autenticado y exige confirmación antes de aplicar saludo, instrucciones e idioma al perfil revisionado. Otras opciones del perfil, incluida la voz elegida en el catálogo del espacio, se preservan. La selección de Calendar se usa como recomendación; la conexión y sus permisos se gestionan en Ajustes.

La prueba web usa el transporte existente. Al cerrar una sesión iniciada se consulta su ID en el historial del servidor, sin iniciar otra sesión. La duración definitiva aparece al llegar la conciliación. El saldo, separado de esa duración, se vuelve a consultar en el servidor. El coste de la reserva interna de voz no representa por sí mismo un cargo de cartera al usuario.

## Evidencia local

- Chromium, escritorio y móvil con PostgreSQL 14 desechable: descripción del taller, regreso voluntario desde login, acceso con credenciales de fixture, borrador aplicado una vez, recarga sin un segundo guardado, elección de voz, prueba del mismo espacio con transporte interceptado, cierre de pistas, recibo tardío y saldo confirmado. El recorrido también ejercita rechazo de micrófono y pérdida de conexión en el SDK.
- Typecheck, build y empaquetado local de Sites. 18 pruebas Node. Lint de Python focalizado.
- 79 pruebas PostgreSQL de presupuesto, Calendar, inventario, Notion y ServiceDesk. Segunda tanda de 153 aprobadas y 58 omitidas en variantes de comercio y conectores. Las variantes omitidas quedan fuera de la evidencia nueva.
- En WhatsApp, la suite retail confirmó lectura de fixture, borrador local sin envío, aislamiento y reintento idempotente. No se añadieron permisos ni transporte de mensajería.

## Matriz y control de publicación

La [matriz por conector, acción y superficie](VOZ-CONNECTOR-COVERAGE.md) registra **131/136** funciones con evidencia PostgreSQL acumulada: Composer 27/29, Ajustes 83/83, Voz 21/24. Cada fila indica si la evidencia proviene de un fixture o de una ruta registrada. Las columnas Staging y Real siguen en cero.

Las cinco filas bloqueadas por despacho ausente en su superficie son enviar Gmail y publicar Slack desde Composer, y reagendar Calendar, crear subpágina Notion y añadir nota interna Zendesk desde voz. La ruta Gmail de otra superficie no acredita envío desde Composer. La evidencia WhatsApp acredita solo las operaciones de laboratorio citadas. No hay cobertura nueva de callback OAuth externo ni envío real.

La producción observada en el recibo del cambio de host parte de la API 681a2f3 y Sites v37. Esta rama deriva de f556eea e incluye los contratos backend de esa línea. El delta frente al backend activo afecta 76 archivos, por lo que un despliegue solo de Sites requiere acreditar compatibilidad con la API activa. El criterio de matriz completa y aceptación del par exacto no se ha alcanzado. La rama se entrega para revisión sin promoverla; el entorno activo permanece como punto de reversión.


## Entrega simulada de Composer y frontera de publicación

La confirmación existente de Gmail/Slack ahora reserva la operación antes de generar la solicitud de laboratorio y registra por separado el recibo observado. Si se pierde la respuesta, GET concilia la evidencia existente. Sin evidencia persiste el estado incierto. Un segundo POST no vuelve a ejecutar la solicitud. La API y el navegador mantienen «Simulación: no enviado». El cliente HTTP de este laboratorio solo admite MockTransport y sigue condicionado a las guardas de fixture. No se añadió consentimiento ni transporte activo en producción.

El contrato de Gmail usa MIME y Base64 URL-safe con el adjunto aprobado. Slack usa el ID exacto de canal, texto literal y vistas previas de enlaces deshabilitadas. Fuentes: [Gmail send](https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.messages/send), [Slack chat.postMessage](https://docs.slack.dev/reference/methods/chat.postMessage/).

La comparación local de OpenAPI entre 681a2f3 y esta candidata identifica 95 y 158 rutas HTTP, respectivamente. Ambas revisiones conservan la autenticación, estado, perfil, historial de prueba y admisión WebSocket. La API activa no registra GET/PUT studio/onboarding/intake, GET studio/onboarding/availability ni las rutas de revisión y confirmación delivery-rehearsal. Los módulos dependientes deben viajar con su API candidata; el Worker solo no satisface esos contratos.

Worker para el ensayo local, SHA-256: 1ecd41378518330b8f3ce3b5d8b106fa5020a679e2865e3f4d8c819673a7f729. El backend candidato se identifica por el mismo commit Git. Este recibo no identifica una imagen publicada ni una revisión de Sites promovida.

Despacho de voz aún pendiente de implementación: Calendar solo registra la consulta de disponibilidad en el relay, sin un evento seleccionado y una aprobación de cambio vinculados a la sesión. Las revisiones de subpágina Notion y nota Zendesk existen en Composer, con selecciones de recurso autorizadas propias, y el relay no consume esas selecciones. No hay evidencia de que esos tres cambios se puedan ejecutar desde Voz.

Verificaciones de esta tanda: 26 casos PostgreSQL de entrega, cambios de revisión, doble intento y recuperación, dos recorridos Chromium de Composer (390 y 1280 px), siete pruebas de inventario, build, typecheck, tests Node y Ruff focalizado. El denominador funcional conserva 131/136 con evidencia: el despacho interceptado se registra por separado.


### Zendesk en la prueba web de voz

La matriz queda en **132/136** con evidencia PostgreSQL (Voz 22/24). Solo en laboratorio se puede elegir un ticket autorizado antes de abrir la conversación. El relay sintético prepara una nota privada para el ticket seleccionado y no acepta un ID en el payload de la herramienta. La interfaz recupera la propuesta por sesión y la confirma o cancela por la ruta de revisión existente. Se comprueban propietario, espacio, versión del borrador, selección y revisión del ticket en servidor. El test PostgreSQL cubre relay, aislamiento, propuesta única, revisión obsoleta, confirmación, recibo y cero tráfico de proveedor. Queda pendiente la pasada de navegador de este flujo y siguen pendientes reagendar Calendar y crear subpágina Notion desde Voz.

Publicar la interfaz con el recorrido Zendesk requiere el nuevo contrato de `GET /api/v1/state` (`voiceZendeskFixture`), `POST /api/v1/agent/preview` (`previewZendesk`), el relay y `GET /api/v1/agent/preview/{session_id}/zendesk-review`. HTML de revisión y confirmación reutilizan las rutas Zendesk existentes. El frontend oculta el recorrido cuando una API anterior omite la capacidad. La prueba se limita al par local con transportes sintéticos.


### Reprogramación de Calendar desde Voz

La matriz llega a **133/136** con evidencia PostgreSQL (Voz 23/24). El laboratorio exige PostgreSQL desechable y un permiso explícito `reschedule` por calendario. Antes de conectar la voz, la interfaz elige una cita ficticia por ID y revisión. El relay prepara un nuevo horario con zona IANA para la cita elegida, sin modificarla. La confirmación separada liga el cambio al actor, al espacio, a la sesión y a la revisión; conserva duración, identidad y título. El PATCH interceptado modifica solo inicio y fin con `If-Match` y `sendUpdates=none`. PostgreSQL conserva el recibo de la reserva inicial y guarda el resultado del traslado. Ante un timeout, bloquea la cita original y el horario propuesto para evitar otro intento sin conciliación. La prueba focalizada cubre confirmación, repetición, aislamiento, cancelación, revocación y timeout sin tráfico de Calendar.

La API nueva anuncia `voiceCalendarMoveFixture` en `GET /api/v1/state` y admite `previewCalendarMove` para iniciar la prueba. El panel usa `/api/v1/agent/preview/calendar-events` y `/api/v1/agent/preview/{session_id}/calendar-move`, con rutas separadas de confirmar y cancelar. Una API anterior omite la capacidad y la interfaz no ofrece el flujo. Quedan pendientes la subpágina Notion en Voz y un recorrido Chromium para los nuevos flujos de Voz. Gmail y Slack Composer conservan el despacho interceptado y carecen de transporte vivo aprobado.


### Subpágina de Notion desde Voz y verificación en Chromium

La matriz alcanza **134/136** con evidencia PostgreSQL (Voz 24/24). El panel toma un ticket firmado de la página padre antes de iniciar la voz. Solo ofrece la selección con permiso `createChild` y revisión vigente. El relay recibe el título y el contenido inicial, sin un campo para cambiar el padre. La propuesta se guarda una vez por sesión y el panel muestra el destino, la revisión y el contenido antes de confirmar. La API vuelve a comprobar el actor, el espacio, el borrador, el permiso y la revisión del padre. El cambio se guarda en la copia de PostgreSQL y genera un recibo consultable sin repetir la creación.

Un recorrido Chromium con navegador, panel compilado, API, SDK y PostgreSQL desechable verificó las tres propuestas en una conversación sintética: reagendar Calendar, crear la subpágina de Notion y confirmar una nota interna de Zendesk. Se probó a 1280 px con transportes simulados. La suite focalizada de PostgreSQL cubre cancelación, revocación, aislamiento y confirmación repetida. El frontend requiere `voiceNotionFixture`, `previewNotion` y la lectura `/api/v1/agent/preview/{session_id}/notion-review`; una API anterior omite la capacidad y el cliente oculta el recorrido.

Los dos huecos funcionales son Gmail send y Slack publish en Composer. `studio_delivery_rehearsal.py` solo admite el laboratorio habilitado y `studio_delivery_transport.py` crea un cliente con `httpx.MockTransport` fijo. La aprobación y el recibo están implementados para simulación. Falta el transporte real autorizado en la API de Composer; activar la bandera de ensayo o programar un canario no habilita entregas.

### Entrega de Composer para Gmail y Slack

La matriz alcanza **136/136** funciones con evidencia PostgreSQL. Gmail send y Slack publish cuentan por la ruta de entrega probada con HTTP interceptado. Los acuses de proveedor de esas pruebas son sintéticos. Staging y Real permanecen en cero.

La revisión fija actor, espacio, conexión, remitente Gmail o equipo Slack, destino, contenido, revisión y caducidad. La confirmación requiere permiso vigente y reserva en PostgreSQL antes del único POST. El recibo se consulta con GET incluso durante una pausa. `accepted` acredita un acuse del proveedor, `rejected` una negativa conocida, y `uncertain` una respuesta que no permite decidir. El estado incierto bloquea nuevos intentos al destino; la conciliación local nunca infiere éxito ni contacta al proveedor para reenviar. Slack admite texto plano en un canal fijado, sin menciones de difusión ni vistas previas. Gmail admite un destinatario fijado y texto plano. La primera versión excluye adjuntos, CC, CCO, hilos y canales directos.

Para revisión de release, construir y fijar API y frontend desde el mismo SHA aprobado y verificar `GET /api/v1/state` y la UI con `STUDIO_COMPOSER_DELIVERY=false`. Si se aprueba un rollout posterior, subir primero la API y después el frontend. El cliente antiguo ignora `composerDelivery`; el nuevo oculta el panel si la API no lo anuncia. Las rutas compatibles son `GET /api/v1/studio/delivery/capabilities`, `POST /{provider}/reviews`, `POST /{provider}/reviews/{id}/confirm` o `/cancel`, y `GET /{provider}/reviews/{id}` o `/{provider}/receipts/latest` bajo el mismo prefijo. El cambio reutiliza las tablas `connections` y `operations`. Para rollback, apagar la bandera o activar la pausa existente antes de volver al par anterior y preservar operaciones, acuses y bloqueos. Las confirmaciones ya reservadas pueden terminar y actualizar su recibo mientras se drena la API.

La activación futura exige autorización separada, una entrada temporal en `STUDIO_COMPOSER_DELIVERY_GRANTS` por espacio y proveedor, y una conexión bajo el mismo espacio. Gmail requiere volver a autorizar mediante el flujo existente para que Composer pueda verificar y guardar el remitente desde el ID token. La ruta de entrega exige un token vigente con `gmail.send` y permisos de identidad, y pide reautorizar al vencer. Slack requiere una instalación administrada y una conexión cifrada con `chat:write` exacto y `team_id` verificado por el proceso autorizado de provisión; esta rama no añade OAuth Slack de autoservicio. El bot debe pertenecer al canal. No usar el token de lectura del laboratorio ni habilitar `chat:write.public`. Cualquier canario debe acordar previamente identidad, destinatario o canal y contenido. No hubo canario en este tramo.

Contratos oficiales: [Gmail users.messages.send](https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.messages/send) y [Slack chat.postMessage](https://docs.slack.dev/reference/methods/chat.postMessage/).
