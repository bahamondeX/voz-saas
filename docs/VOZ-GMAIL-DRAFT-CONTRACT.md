# Gmail · revisión y guardado de un borrador local

El Composer permite elegir una dirección sintética autorizada y revisar el destinatario exacto, asunto y cuerpo. El editor comienza con destinatario vacío. El servidor acepta exclusivamente una dirección de un catálogo fijo de fixtures y dos campos de texto. El asunto se limita a 120 caracteres sin saltos de línea. El cuerpo admite hasta 1.200 caracteres y se muestra literalmente. El fixture guarda datos `text/plain` en PostgreSQL, sin construir un mensaje MIME ni ejecutar instrucciones del contenido.

| Capacidad | Contrato del fixture | Estado |
| --- | --- | --- |
| Ver destinatarios y preparar revisión | Permiso de vista previa por actor, espacio y dirección. Lista acotada y selección explícita. | PostgreSQL local y Composer |
| Guardar borrador | Segundo flag y permiso por dirección. Revisión de tres minutos ligada al actor, espacio, grant, destinatario y contenido. | Una sola copia y recibo mínimo en el mismo commit |
| Cancelar, editar o conciliar | Cancelar invalida la revisión antes de volver al editor. Preparar una nueva reemplaza cualquier revisión pendiente del mismo actor. Si se pierde el acuse, GET devuelve el estado existente. | Revisión nueva obligatoria para un cambio de contenido |
| Enviar o adjuntar | Fuera del alcance. El esquema rechaza CC, CCO, HTML, adjuntos, flags de envío y campos no reconocidos. La copia tiene un tipo propio que la ruta legada de ejecución no acepta. | No hay ruta ni transporte de envío del fixture |

Las banderas `STUDIO_GMAIL_DRAFT_FIXTURE` y `STUDIO_GMAIL_DRAFT_FIXTURE_SAVE` vienen apagadas. Se exige desarrollo, PostgreSQL de loopback y la base desechable `voz_platform_test`. `STUDIO_GMAIL_DRAFT_FIXTURE_GRANTS` mapea cada workspace a una revisión, fecha de vencimiento y listas independientes de `preview` y `save`. El servidor revalida al propietario autenticado, el grant vigente y la revisión activa antes del commit. El recibo histórico del mismo actor no devuelve destinatario, asunto ni cuerpo.

El contrato de Google distingue `users.drafts.create` y `users.drafts.send`, pero ambos aceptan `gmail.compose`. Este fixture no solicita ese scope ni usa OAuth o Gmail API. Un futuro piloto con cuentas de prueba necesita separar el permiso de ejecutar un envío incluso cuando el token permita ambos métodos. [Crear borrador](https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.drafts/create) · [Enviar borrador](https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.drafts/send)

El siguiente corte propuesto reutiliza la consulta por ID de canal del lab Slack para elegir un canal sintético entre los permitidos y guardar un borrador local de texto. Mostrar workspace, nombre e ID del canal y su visibilidad antes de confirmar. Dejar fuera canales nuevos, publicación, menciones activas y adjuntos. [Consulta del canal](https://docs.slack.dev/reference/methods/conversations.info/) · [Contrato de publicación, fuera del corte](https://docs.slack.dev/reference/methods/chat.postMessage/)
