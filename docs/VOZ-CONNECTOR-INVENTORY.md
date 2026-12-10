# Inventario de operaciones por superficie

Versión 1. Generado con `python -m voz.connector_inventory` desde `backend`. Cada fila representa un registro, un despacho o un hueco identificado. La cobertura de inventario y la aceptación del proveedor se miden por separado.

## Inventario reproducible

| Conector | Superficie | Operación | Destino | Estado en el código | Puerta |
| --- | --- | --- | --- | --- | --- |
| airtable | Asignación Composer | approval | Base y registros de prueba | approval; asignación guardada como borrador | Recurso y recibo de verificación |
| airtable | Asignación Composer | read | Base y registros de prueba | read; asignación guardada como borrador | Recurso y recibo de verificación |
| airtable | Lab CRM | prepare | Solicitud consultada | Actualizar su estado a En revisión tras aprobación; borrador local | STUDIO_CRM_LAB y aceptación |
| airtable | Lab CRM | prepare | Tabla de solicitudes del caso | Proponer un nuevo registro de revisión del inventario; borrador local | STUDIO_CRM_LAB y aceptación |
| airtable | Lab CRM | read | Referencia del caso y recurso configurado | Fixture o lectura sandbox | STUDIO_CRM_LAB y aceptación |
| asana | Apps | listing | Consentimiento de Asana y proyecto seleccionado. | Registro de producto; no acredita operaciones | Registro del producto |
| asana | Asignación Composer | approval | Proyecto y tarea autorizados | approval; asignación guardada como borrador | Recurso y recibo de verificación |
| asana | Asignación Composer | read | Proyecto y tarea autorizados | read; asignación guardada como borrador | Recurso y recibo de verificación |
| asana | Lab CRM | prepare | Proyecto del caso | Crear la tarea Revisar solicitud. Responsable propuesto: Operador de laboratorio. Fecha propuesta: 2026-12-02; borrador local | STUDIO_CRM_LAB y aceptación |
| asana | Lab CRM | read | Referencia del caso y recurso configurado | Fixture o lectura sandbox | STUDIO_CRM_LAB y aceptación |
| bookings | Apps | listing | Reserva compartida compatible, licencia y consentimiento de la organización. | Registro de producto; no acredita operaciones | Registro del producto |
| calendar | Voz /request | availability | Conexión del workspace | Consulta | Credencial de herramienta, conexión y política del agente |
| calendar | Voz /request | meeting | Conexión del workspace | Borrador para aprobación del propietario | Credencial de herramienta, conexión y política del agente |
| calendly | Apps | listing | OAuth y plan compatible con consulta y creación de reservas. | Registro de producto; no acredita operaciones | Registro del producto |
| calendly | Asignación Composer | approval | Tipo de evento y cita | approval; asignación guardada como borrador | Recurso y recibo de verificación |
| calendly | Asignación Composer | read | Tipo de evento y cita | read; asignación guardada como borrador | Recurso y recibo de verificación |
| calendly | Lab CRM | prepare | Cita del caso | Ofrecer la reprogramación como alternativa a la reserva; borrador local | STUDIO_CRM_LAB y aceptación |
| calendly | Lab CRM | prepare | Horario del tipo de evento consultado | Proponer una reserva en el horario disponible; borrador local | STUDIO_CRM_LAB y aceptación |
| calendly | Lab CRM | read | Referencia del caso y recurso configurado | Fixture o lectura sandbox | STUDIO_CRM_LAB y aceptación |
| clickup | Apps | listing | Autorización de ClickUp y lista seleccionada. | Registro de producto; no acredita operaciones | Registro del producto |
| commerce | Voz comercial | availability | Agenda seleccionada | Por política comercial y receta; mutaciones en flujo de revisión | MICROSOFT_COMMERCE_ENABLED y política de piloto |
| commerce | Voz comercial | contact_create | Contacto por correo | Por política comercial y receta; mutaciones en flujo de revisión | MICROSOFT_COMMERCE_ENABLED y política de piloto |
| commerce | Voz comercial | contact_find | Contacto por correo | Por política comercial y receta; mutaciones en flujo de revisión | MICROSOFT_COMMERCE_ENABLED y política de piloto |
| commerce | Voz comercial | lead | Tabla de seguimiento | Por política comercial y receta; mutaciones en flujo de revisión | MICROSOFT_COMMERCE_ENABLED y política de piloto |
| commerce | Voz comercial | mail | Buzón y documento VOZ | Por política comercial y receta; mutaciones en flujo de revisión | MICROSOFT_COMMERCE_ENABLED y política de piloto |
| commerce | Voz comercial | meeting_cancel | Cita VOZ | Por política comercial y receta; mutaciones en flujo de revisión | MICROSOFT_COMMERCE_ENABLED y política de piloto |
| commerce | Voz comercial | meeting_create | Agenda seleccionada | Por política comercial y receta; mutaciones en flujo de revisión | MICROSOFT_COMMERCE_ENABLED y política de piloto |
| commerce | Voz comercial | meeting_update | Cita VOZ | Por política comercial y receta; mutaciones en flujo de revisión | MICROSOFT_COMMERCE_ENABLED y política de piloto |
| commerce | Voz comercial | price | Comercio (SKU) | Por política comercial y receta; mutaciones en flujo de revisión | MICROSOFT_COMMERCE_ENABLED y política de piloto |
| commerce | Voz comercial | quote | Comercio (trabajo local y documentos) | Por política comercial y receta; mutaciones en flujo de revisión | MICROSOFT_COMMERCE_ENABLED y política de piloto |
| commerce | Voz comercial | status | Trabajo de la llamada | Por política comercial y receta; mutaciones en flujo de revisión | MICROSOFT_COMMERCE_ENABLED y política de piloto |
| commerce | Voz comercial | stock | Comercio (SKU) | Por política comercial y receta; mutaciones en flujo de revisión | MICROSOFT_COMMERCE_ENABLED y política de piloto |
| docusign | Catálogo | listing | Sin asignación publicada | Anunciado | Registro anunciado |
| docusign | Lab CRM | prepare | Plantilla del caso | Preparar el sobre de revisión con la plantilla consultada. Destinatarios pendientes de aprobación; borrador local | STUDIO_CRM_LAB y aceptación |
| docusign | Lab CRM | read | Referencia del caso y recurso configurado | Fixture o lectura sandbox | STUDIO_CRM_LAB y aceptación |
| dropbox | Apps | listing | Aplicación Dropbox, alcance de archivos y carpeta autorizada. | Registro de producto; no acredita operaciones | Registro del producto |
| excel | Apps | listing | Piloto comercial y libro compatible con sesiones de Graph. | Registro de producto; no acredita operaciones | Registro del producto |
| excel | Graph comercial | create-lead-row | Libro, tabla y columnas de seguimiento configuradas | Trabajo comercial con revisión; Files.ReadWrite | MICROSOFT_COMMERCE_ENABLED y política de piloto |
| excel | Graph comercial | list-tables-columns | Cuenta de trabajo, drive y libro; tabla para columnas | El código usa Files.ReadWrite; libro personal excluido | MICROSOFT_COMMERCE_ENABLED y política de piloto |
| freshdesk | Asignación Composer | approval | Ticket de prueba | approval; asignación guardada como borrador | Recurso y recibo de verificación |
| freshdesk | Asignación Composer | read | Ticket de prueba | read; asignación guardada como borrador | Recurso y recibo de verificación |
| freshdesk | Lab CRM | prepare | Clasificación | Asignar la categoría Consulta de laboratorio; borrador local | STUDIO_CRM_LAB y aceptación |
| freshdesk | Lab CRM | prepare | Equipo | Proponer la asignación al equipo de soporte de laboratorio; borrador local | STUDIO_CRM_LAB y aceptación |
| freshdesk | Lab CRM | prepare | Nuevo ticket | Proponer un ticket de seguimiento del caso; borrador local | STUDIO_CRM_LAB y aceptación |
| freshdesk | Lab CRM | read | Referencia del caso y recurso configurado | Fixture o lectura sandbox | STUDIO_CRM_LAB y aceptación |
| gmail | Apps | listing | Enviar seguimiento tras tu aprobación. | Registro de producto; no acredita operaciones | Registro del producto |
| gmail | Asignación Composer | approval | Hilo sintético autorizado | approval; asignación guardada como borrador | Recurso y recibo de verificación |
| gmail | Asignación Composer | read | Hilo sintético autorizado | read; asignación guardada como borrador | Recurso y recibo de verificación |
| gmail | Lab Google | draft | recipient: Preparar borrador | Revisión antes de ejecutar; scope gmail.compose | Configuración de lab, consentimiento y modo |
| gmail | Lab Google | followup | recipient: Consultar seguimiento | Consulta; scope gmail.compose | Configuración de lab, consentimiento y modo |
| gmail | Lab Google | mail_reply | recipient: Preparar respuesta sin enviar | Revisión antes de ejecutar; scope gmail.compose | Configuración de lab, consentimiento y modo |
| gmail | Lab Google | mail_thread | recipient: Buscar y leer hilo de prueba | Consulta; scope gmail.readonly | Configuración de lab, consentimiento y modo |
| gmail | Voz /request | email | Conexión del workspace | Borrador para aprobación del propietario | Credencial de herramienta, conexión y política del agente |
| google-calendar | Apps | listing | Consultar disponibilidad y gestionar citas. | Registro de producto; no acredita operaciones | Registro del producto |
| google-calendar | Asignación Composer | book | Calendario de prueba | approval; asignación guardada como borrador | Recurso y recibo de verificación |
| google-calendar | Asignación Composer | cleanup | Calendario de prueba | approval; asignación guardada como borrador | Recurso y recibo de verificación |
| google-calendar | Asignación Composer | read | Calendario de prueba | read; asignación guardada como borrador | Recurso y recibo de verificación |
| google-calendar | Asignación Composer | reschedule | Calendario de prueba | approval; asignación guardada como borrador | Recurso y recibo de verificación |
| google-calendar | Fixture Composer | GET /availability | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_CALENDAR_FIXTURE |
| google-calendar | Fixture Composer | GET /calendars | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_CALENDAR_FIXTURE |
| google-calendar | Fixture Composer | GET /proposals/{proposal_id} | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_CALENDAR_FIXTURE |
| google-calendar | Fixture Composer | POST /proposals | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_CALENDAR_FIXTURE |
| google-calendar | Fixture Composer | POST /proposals/{proposal_id}/cancel | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_CALENDAR_FIXTURE |
| google-calendar | Fixture Composer | POST /proposals/{proposal_id}/confirm | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_CALENDAR_FIXTURE |
| google-calendar | Lab Google | availability | calendar: Consultar horario | Consulta; scope calendar.freebusy | Configuración de lab, consentimiento y modo |
| google-calendar | Lab Google | book | calendar: Reservar sin invitados | Revisión antes de ejecutar; scope calendar.events | Configuración de lab, consentimiento y modo |
| google-calendar | Lab Google | cleanup | calendar: Eliminar reserva de prueba | Revisión antes de ejecutar; scope calendar.events | Configuración de lab, consentimiento y modo |
| google-calendar | Lab Google | reschedule | calendar: Reprogramar reserva de prueba | Revisión antes de ejecutar; scope calendar.events | Configuración de lab, consentimiento y modo |
| google-calendar | Voz en Preview | consultar_disponibilidad | Calendario vinculado, intervalo RFC3339 | Solo lectura; permiso de disponibilidad | Opcional por sesión y capacidad autorizada |
| google-chat | Apps | listing | Consentimiento de Chat y acceso al espacio elegido. | Registro de producto; no acredita operaciones | Registro del producto |
| google-contacts | Apps | listing | People API y revisión de permisos de contactos. | Registro de producto; no acredita operaciones | Registro del producto |
| google-docs | Apps | listing | Selección de documentos y permisos para crearlos o editarlos. | Registro de producto; no acredita operaciones | Registro del producto |
| google-docs | Asignación Composer | read | Documento autorizado | read; asignación guardada como borrador | Recurso y recibo de verificación |
| google-docs | Fixture Composer | POST /diffs | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_DRIVE_FIXTURE |
| google-docs | Lab Google | note | doc: Editar resumen | Revisión antes de ejecutar; scope drive.file | Configuración de lab, consentimiento y modo |
| google-docs | Lab Google | read-doc | doc: Verificar referencia del documento | Consulta; scope drive.file | Configuración de lab, consentimiento y modo |
| google-drive | Apps | listing | Selección por archivo con Google Picker y permiso drive.file. | Registro de producto; no acredita operaciones | Registro del producto |
| google-drive | Asignación Composer | read | Carpeta autorizada | read; asignación guardada como borrador | Recurso y recibo de verificación |
| google-drive | Fixture Composer | GET /picker | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_DRIVE_FIXTURE |
| google-drive | Fixture Composer | GET /state | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_DRIVE_FIXTURE |
| google-drive | Fixture Composer | POST /choose | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_DRIVE_FIXTURE |
| google-drive | Fixture Composer | POST /connect | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_DRIVE_FIXTURE |
| google-drive | Fixture Composer | POST /read | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_DRIVE_FIXTURE |
| google-drive | Fixture Composer | POST /search | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_DRIVE_FIXTURE |
| google-drive | Fixture Composer | PUT /selection | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_DRIVE_FIXTURE |
| google-drive | Lab Google | create | folder: Crear ficha | Revisión antes de ejecutar; scope drive.file | Configuración de lab, consentimiento y modo |
| google-drive | Lab Google | find | folder: Buscar fichas | Consulta; scope drive.file | Configuración de lab, consentimiento y modo |
| google-forms | Apps | listing | Acceso a respuestas y formulario seleccionado. | Registro de producto; no acredita operaciones | Registro del producto |
| google-meet | Apps | listing | Aplicación habilitada para crear espacios de Google Meet. | Registro de producto; no acredita operaciones | Registro del producto |
| google-meet | Asignación Composer | approval | Espacio de prueba del workspace | approval; asignación guardada como borrador | Recurso y recibo de verificación |
| google-meet | Lab Google | meet-create | meet: Crear espacio de prueba | Revisión antes de ejecutar; scope meetings.space.created | Configuración de lab, consentimiento y modo |
| google-sheets | Apps | listing | Selección de hoja y rango, y permiso de lectura o escritura correspondiente. | Registro de producto; no acredita operaciones | Registro del producto |
| google-sheets | Asignación Composer | approval | Hoja y pestaña autorizadas | approval; asignación guardada como borrador | Recurso y recibo de verificación |
| google-sheets | Asignación Composer | read | Hoja y pestaña autorizadas | read; asignación guardada como borrador | Recurso y recibo de verificación |
| google-sheets | Fixture Composer | GET /sheets/fixture-receipts/{operation} | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_DRIVE_FIXTURE + STUDIO_DRIVE_FIXTURE_SHEET_CONFIRM |
| google-sheets | Fixture Composer | POST /sheets | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_DRIVE_FIXTURE |
| google-sheets | Fixture Composer | POST /sheets/diffs | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_DRIVE_FIXTURE |
| google-sheets | Fixture Composer | POST /sheets/fixture-confirm | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_DRIVE_FIXTURE + STUDIO_DRIVE_FIXTURE_SHEET_CONFIRM |
| google-sheets | Fixture Composer | POST /sheets/preview | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_DRIVE_FIXTURE |
| google-sheets | Lab Google | read-row | sheet: Verificar fila de recepción | Consulta; scope drive.file | Configuración de lab, consentimiento y modo |
| google-sheets | Lab Google | row | sheet: Anexar fila | Revisión antes de ejecutar; scope drive.file | Configuración de lab, consentimiento y modo |
| google-slides | Apps | listing | Consentimiento de Slides y almacenamiento en Drive. | Registro de producto; no acredita operaciones | Registro del producto |
| google-slides | Asignación Composer | approval | Presentación autorizada | approval; asignación guardada como borrador | Recurso y recibo de verificación |
| google-slides | Lab Google | slide | slides: Generar diapositiva | Revisión antes de ejecutar; scope drive.file | Configuración de lab, consentimiento y modo |
| google-tasks | Apps | listing | Consentimiento de Tasks y selección de lista. | Registro de producto; no acredita operaciones | Registro del producto |
| google-tasks | Asignación Composer | read | Lista autorizada | read; asignación guardada como borrador | Recurso y recibo de verificación |
| google-tasks | Lab Google | tasks-read | tasks: Consultar lista de tareas | Consulta; scope tasks.readonly | Configuración de lab, consentimiento y modo |
| hubspot | Apps | listing | El conector existente trabaja con contactos. Oportunidades y actividades están pendientes. | Registro de producto; no acredita operaciones | Registro del producto |
| hubspot | Asignación Composer | approval | Contacto de prueba | approval; asignación guardada como borrador | Recurso y recibo de verificación |
| hubspot | Asignación Composer | read | Contacto de prueba | read; asignación guardada como borrador | Recurso y recibo de verificación |
| hubspot | Lab B2B | prepare | Recibo de lectura del caso | Borrador local | STUDIO_B2B_LAB y aceptación |
| hubspot | Lab B2B | read | Inventario exacto del workspace | Simulación/sandbox | STUDIO_B2B_LAB y aceptación |
| hubspot | Voz /request | contact | Conexión del workspace | Borrador para aprobación del propietario | Credencial de herramienta, conexión y política del agente |
| intercom | Asignación Composer | approval | Contacto y conversación | approval; asignación guardada como borrador | Recurso y recibo de verificación |
| intercom | Asignación Composer | read | Contacto y conversación | read; asignación guardada como borrador | Recurso y recibo de verificación |
| intercom | Lab CRM | prepare | Derivación | Proponer la transferencia de la conversación a soporte de segundo nivel; borrador local | STUDIO_CRM_LAB y aceptación |
| intercom | Lab CRM | prepare | Nota interna | Resumir el caso para el equipo de soporte; borrador local | STUDIO_CRM_LAB y aceptación |
| intercom | Lab CRM | read | Referencia del caso y recurso configurado | Fixture o lectura sandbox | STUDIO_CRM_LAB y aceptación |
| jira | Apps | listing | OAuth de Atlassian, sitio y proyecto con permisos. | Registro de producto; no acredita operaciones | Registro del producto |
| linear | Asignación Composer | approval | Incidencia del equipo | approval; asignación guardada como borrador | Recurso y recibo de verificación |
| linear | Asignación Composer | read | Incidencia del equipo | read; asignación guardada como borrador | Recurso y recibo de verificación |
| linear | Lab CRM | prepare | Equipo del caso | Revisar las coincidencias y escalar la incidencia existente; borrador local | STUDIO_CRM_LAB y aceptación |
| linear | Lab CRM | read | Referencia del caso y recurso configurado | Fixture o lectura sandbox | STUDIO_CRM_LAB y aceptación |
| mercado-libre | Apps | listing | OAuth del vendedor y autorización de pedidos en el sitio correspondiente. | Registro de producto; no acredita operaciones | Registro del producto |
| mercado-pago-negocio | Apps | listing | Aplicación OAuth independiente de las recargas y consentimiento del comerciante. | Registro de producto; no acredita operaciones | Registro del producto |
| microsoft | Voz /request | availability | Conexión del workspace | Consulta | Credencial de herramienta, conexión y política del agente |
| microsoft | Voz /request | email | Conexión del workspace | Borrador para aprobación del propietario | Credencial de herramienta, conexión y política del agente |
| microsoft | Voz /request | meeting | Conexión del workspace | Borrador para aprobación del propietario | Credencial de herramienta, conexión y política del agente |
| microsoft-lists | Apps | listing | Lista seleccionada, campos admitidos y permisos de escritura. | Registro de producto; no acredita operaciones | Registro del producto |
| microsoft-todo | Apps | listing | Permisos de Tasks y lista seleccionada. | Registro de producto; no acredita operaciones | Registro del producto |
| monday | Apps | listing | Instalación de la aplicación y tablero autorizado. | Registro de producto; no acredita operaciones | Registro del producto |
| notion | Apps | listing | Aplicación pública de Notion y selección de páginas durante el consentimiento. | Registro de producto; no acredita operaciones | Registro del producto |
| notion | Asignación Composer | approval | Página autorizada | approval; asignación guardada como borrador | Recurso y recibo de verificación |
| notion | Asignación Composer | read | Página autorizada | read; asignación guardada como borrador | Recurso y recibo de verificación |
| notion | Fixture Composer | GET /{operation} | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_NOTION_FIXTURE |
| notion | Fixture Composer | POST /child-proposal | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_NOTION_FIXTURE |
| notion | Fixture Composer | POST /children | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_NOTION_FIXTURE |
| notion | Fixture Composer | POST /choose | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_NOTION_FIXTURE |
| notion | Fixture Composer | POST /copy/view | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_NOTION_FIXTURE |
| notion | Fixture Composer | POST /read | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_NOTION_FIXTURE |
| notion | Fixture Composer | POST /review | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_NOTION_FIXTURE |
| notion | Fixture Composer | POST /search | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_NOTION_FIXTURE |
| notion | Fixture Composer | POST /{operation}/cancel | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_NOTION_FIXTURE |
| notion | Fixture Composer | POST /{operation}/confirm | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_NOTION_FIXTURE |
| notion | Lab CRM | prepare | Página seleccionada | Añadir una nota de llamada sobre la revisión de inventario; borrador local | STUDIO_CRM_LAB y aceptación |
| notion | Lab CRM | prepare | Registro del caso | Proponer la actualización del estado a seguimiento pendiente; borrador local | STUDIO_CRM_LAB y aceptación |
| notion | Lab CRM | read | Referencia del caso y recurso configurado | Fixture o lectura sandbox | STUDIO_CRM_LAB y aceptación |
| notion | Notion web/fixture | append-note | Página seleccionada; párrafo de hasta 1800 caracteres | PATCH /v1/blocks/{page}/children; Insert content; Escritura existente; confirmación booleana | Conexión/configuración web o flags de fixture |
| notion | Notion web/fixture | create-child | Padre seleccionado; título y párrafo | POST /v1/pages; Insert content; Revisión y confirmación en copia PostgreSQL; sin transporte proveedor | Conexión/configuración web o flags de fixture |
| notion | Notion web/fixture | read | Página seleccionada; texto hijo directo | GET /v1/blocks/{page}/children; Read content; Lectura existente | Conexión/configuración web o flags de fixture |
| notion | Notion web/fixture | search | Conexión OAuth, título y cursor | POST /v1/search; Read content; Lectura existente | Conexión/configuración web o flags de fixture |
| notion | Notion web/fixture | update-block | Página y bloque de texto seleccionados | PATCH /v1/blocks/{block}; Update content; Copia PostgreSQL; proveedor pendiente | Conexión/configuración web o flags de fixture |
| notion | Notion web/fixture | update-title | Página seleccionada; título | PATCH /v1/pages/{page}; Update content; Copia PostgreSQL; proveedor pendiente | Conexión/configuración web o flags de fixture |
| onedrive | Apps | listing | Piloto comercial Microsoft y Files.ReadWrite. | Registro de producto; no acredita operaciones | Registro del producto |
| onedrive | Graph comercial | create-file | Carpeta y nombre exactos; conflicto falla | Trabajo comercial; Files.ReadWrite | MICROSOFT_COMMERCE_ENABLED y política de piloto |
| onedrive | Graph comercial | list-items | Cuenta, drive e item exactos; hasta 250 hijos | El código usa Files.ReadWrite; permiso mínimo de lectura por validar | MICROSOFT_COMMERCE_ENABLED y política de piloto |
| onenote | Apps | listing | Bloc y sección autorizados por Microsoft Graph. | Registro de producto; no acredita operaciones | Registro del producto |
| outlook-calendar | Apps | listing | Outlook y el calendario usan la misma conexión de Microsoft 365. | Registro de producto; no acredita operaciones | Registro del producto |
| outlook-calendar | Graph comercial | list-calendars | /me/calendars; id, name, canEdit | Lectura Calendars.ReadBasic; política piloto | MICROSOFT_COMMERCE_ENABLED y política de piloto |
| outlook-mail | Apps | listing | Outlook y el calendario usan la misma conexión de Microsoft 365. | Registro de producto; no acredita operaciones | Registro del producto |
| pipedrive | Apps | listing | OAuth de Marketplace y cuenta con permisos para cada objeto. | Registro de producto; no acredita operaciones | Registro del producto |
| pipedrive | Asignación Composer | approval | Prospecto de prueba | approval; asignación guardada como borrador | Recurso y recibo de verificación |
| pipedrive | Asignación Composer | read | Prospecto de prueba | read; asignación guardada como borrador | Recurso y recibo de verificación |
| pipedrive | Lab CRM | prepare | Negocio relacionado | Proponer el movimiento a cualificación tras verificar su vinculación; borrador local | STUDIO_CRM_LAB y aceptación |
| pipedrive | Lab CRM | prepare | Nuevo prospecto | Proponer el alta de un prospecto de seguimiento, sujeto a comprobación de duplicados; borrador local | STUDIO_CRM_LAB y aceptación |
| pipedrive | Lab CRM | prepare | Siguiente actividad | Programar una revisión comercial del prospecto; borrador local | STUDIO_CRM_LAB y aceptación |
| pipedrive | Lab CRM | read | Referencia del caso y recurso configurado | Fixture o lectura sandbox | STUDIO_CRM_LAB y aceptación |
| planner | Apps | listing | Cuenta de trabajo, plan básico y conjunto de permisos delegado compatible. | Registro de producto; no acredita operaciones | Registro del producto |
| powerpoint | Apps | listing | Generación local disponible. Falta el guardado integrado en Microsoft. | Registro de producto; no acredita operaciones | Registro del producto |
| quickbooks-online | Catálogo | listing | Sin asignación publicada | Anunciado | Registro anunciado |
| quickbooks-online | Lab CRM | prepare | Factura del caso | Preparar el seguimiento del saldo consultado para revisión por cobranza; borrador local | STUDIO_CRM_LAB y aceptación |
| quickbooks-online | Lab CRM | read | Referencia del caso y recurso configurado | Fixture o lectura sandbox | STUDIO_CRM_LAB y aceptación |
| salesforce | Apps | listing | Aplicación autorizada por el administrador y permiso de objetos. | Registro de producto; no acredita operaciones | Registro del producto |
| salesforce | Catálogo | listing | Sin asignación publicada | Anunciado | Registro anunciado |
| salesforce | Lab CRM | prepare | Nota interna | Registrar la revisión comercial del caso; borrador local | STUDIO_CRM_LAB y aceptación |
| salesforce | Lab CRM | prepare | Oportunidad | Proponer la etapa de cualificación; borrador local | STUDIO_CRM_LAB y aceptación |
| salesforce | Lab CRM | prepare | Tarea de cuenta | Revisar requisitos con el cliente; borrador local | STUDIO_CRM_LAB y aceptación |
| salesforce | Lab CRM | read | Referencia del caso y recurso configurado | Fixture o lectura sandbox | STUDIO_CRM_LAB y aceptación |
| servicedesk | Asignación Composer | create_ticket | Portal autorizado | approval; asignación guardada como borrador | Recurso y recibo de verificación |
| servicedesk | Asignación Composer | get_ticket_status | Portal autorizado | read; asignación guardada como borrador | Recurso y recibo de verificación |
| servicedesk | Voz en Preview | create_ticket | Título, resumen y prioridad permitida | Confirmación y conciliación; SDPOnDemand.requests.CREATE | Opcional por sesión y capacidad autorizada |
| servicedesk | Voz en Preview | get_ticket_status | Número y solicitante en portal vinculado | Consulta acotada; SDPOnDemand.requests.READ | Opcional por sesión y capacidad autorizada |
| sharepoint | Apps | listing | Sitios y bibliotecas seleccionados, con autorización de la organización. | Registro de producto; no acredita operaciones | Registro del producto |
| shopify | Apps | listing | Aplicación instalada por el comerciante y aprobación de datos protegidos si corresponde. | Registro de producto; no acredita operaciones | Registro del producto |
| shopify | Asignación Composer | approval | Tienda y pedido autorizados | approval; asignación guardada como borrador | Recurso y recibo de verificación |
| shopify | Asignación Composer | read | Tienda y pedido autorizados | read; asignación guardada como borrador | Recurso y recibo de verificación |
| shopify | Lab retail | prepare | Caso del recibo | Revisar la devolución del pedido sintético del caso. Borrador local | STUDIO_RETAIL_LAB y aceptación |
| shopify | Lab retail | read | Caso y cuenta de prueba | Fixture o sandbox con inventario vinculado | STUDIO_RETAIL_LAB y aceptación |
| slack | Apps | listing | Instalación OAuth en el espacio y consentimiento de envío. | Registro de producto; no acredita operaciones | Registro del producto |
| slack | Asignación Composer | approval | Canal autorizado | approval; asignación guardada como borrador | Recurso y recibo de verificación |
| slack | Asignación Composer | read | Canal autorizado | read; asignación guardada como borrador | Recurso y recibo de verificación |
| slack | Lab B2B | approve | Canal del borrador | Aprobación local sin publicar | STUDIO_B2B_LAB y aceptación |
| slack | Lab B2B | prepare | Recibo de lectura del caso | Borrador local | STUDIO_B2B_LAB y aceptación |
| slack | Lab B2B | read | Inventario exacto del workspace | Simulación/sandbox | STUDIO_B2B_LAB y aceptación |
| stripe | Catálogo | listing | Sin asignación publicada | Anunciado | Registro anunciado |
| stripe | Lab retail | prepare | Caso del recibo | Proponer un enlace de pago para la factura de prueba del caso. Borrador local | STUDIO_RETAIL_LAB y aceptación |
| stripe | Lab retail | read | Caso y cuenta de prueba | Fixture o sandbox con inventario vinculado | STUDIO_RETAIL_LAB y aceptación |
| teams | Apps | listing | Permisos delegados de envío y destino elegido por el usuario. | Registro de producto; no acredita operaciones | Registro del producto |
| telegram | Catálogo | listing | Sin asignación publicada | Anunciado | Registro anunciado |
| telegram | Lab CRM | prepare | Chat de prueba del caso | Preparar la notificación de solicitud recibida y próxima revisión; borrador local | STUDIO_CRM_LAB y aceptación |
| telegram | Lab CRM | read | Referencia del caso y recurso configurado | Fixture o lectura sandbox | STUDIO_CRM_LAB y aceptación |
| whatsapp | Apps | listing | Registro de WhatsApp Business y plantillas aprobadas según la ventana de atención. | Registro de producto; no acredita operaciones | Registro del producto |
| whatsapp | Catálogo | listing | Sin asignación publicada | Anunciado | Registro anunciado |
| whatsapp | Lab retail | prepare | Caso del recibo | Plantilla de seguimiento · Hola, hemos registrado tu consulta de prueba. Te avisaremos cuando haya una actualización. Borrador local | STUDIO_RETAIL_LAB y aceptación |
| whatsapp | Lab retail | read | Caso y cuenta de prueba | Fixture o sandbox con inventario vinculado | STUDIO_RETAIL_LAB y aceptación |
| woocommerce | Asignación Composer | approval | Tienda, pedido y producto | approval; asignación guardada como borrador | Recurso y recibo de verificación |
| woocommerce | Asignación Composer | read | Tienda, pedido y producto | read; asignación guardada como borrador | Recurso y recibo de verificación |
| woocommerce | Lab CRM | prepare | Pedido y SKU del caso | Proponer una incidencia y revisión para cambio o devolución; borrador local | STUDIO_CRM_LAB y aceptación |
| woocommerce | Lab CRM | read | Referencia del caso y recurso configurado | Fixture o lectura sandbox | STUDIO_CRM_LAB y aceptación |
| word | Apps | listing | Generación local disponible. Guardado sujeto al piloto OneDrive. | Registro de producto; no acredita operaciones | Registro del producto |
| word | Graph comercial | generate-docx | Plantilla fijada y campos permitidos; carpeta OneDrive | Generación local y guardado bajo piloto comercial | MICROSOFT_COMMERCE_ENABLED y política de piloto |
| zendesk | Asignación Composer | approval | Ticket de prueba | approval; asignación guardada como borrador | Recurso y recibo de verificación |
| zendesk | Asignación Composer | read | Ticket de prueba | read; asignación guardada como borrador | Recurso y recibo de verificación |
| zendesk | Lab B2B | prepare | Recibo de lectura del caso | Borrador local | STUDIO_B2B_LAB y aceptación |
| zendesk | Lab B2B | read | Inventario exacto del workspace | Simulación/sandbox | STUDIO_B2B_LAB y aceptación |
| zoom | Apps | listing | Aplicación OAuth de Zoom y permisos para gestionar reuniones. | Registro de producto; no acredita operaciones | Registro del producto |
| zoom | Asignación Composer | approval | Reunión privada | approval; asignación guardada como borrador | Recurso y recibo de verificación |
| zoom | Asignación Composer | read | Reunión privada | read; asignación guardada como borrador | Recurso y recibo de verificación |
| zoom | Lab CRM | prepare | Reunión del caso | Proponer una reunión de seguimiento de 15 minutos y solicitar su enlace al aprobar; borrador local | STUDIO_CRM_LAB y aceptación |
| zoom | Lab CRM | read | Referencia del caso y recurso configurado | Fixture o lectura sandbox | STUDIO_CRM_LAB y aceptación |
