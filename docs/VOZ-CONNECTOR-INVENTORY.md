# Inventario de operaciones por superficie

Versión 1. Generado con `python -m voz.connector_inventory` desde `backend`. Cada fila representa un registro, un despacho o un hueco identificado. Una capacidad puede aparecer en varias superficies. Las filas cuentan entradas de inventario. La aceptación local, la aceptación con proveedor y las implementaciones únicas tienen denominadores propios.

Entradas por superficie (238 en total): Apps (40), Asignación Composer (43), Catálogo (6), Fixture Composer (47), Graph comercial (6), Lab B2B (7), Lab CRM (38), Lab Google (17), Lab retail (6), Notion web/fixture (6), Voz /request (7), Voz comercial (12), Voz en Preview (3).

## Inventario reproducible

| Conector | Superficie | Operación | Destino | Estado en el código | Puerta | Evidencia |
| --- | --- | --- | --- | --- | --- | --- |
| airtable | Asignación Composer | approval | Base y registros de prueba | approval; asignación guardada como borrador | Recurso y recibo de verificación | Consultar suites y recibos del conector |
| airtable | Asignación Composer | read | Base y registros de prueba | read; asignación guardada como borrador | Recurso y recibo de verificación | Consultar suites y recibos del conector |
| airtable | Lab CRM | prepare | Solicitud consultada | Actualizar su estado a En revisión tras aprobación; borrador local | STUDIO_CRM_LAB y aceptación | Consultar suites y recibos del conector |
| airtable | Lab CRM | prepare | Tabla de solicitudes del caso | Proponer un nuevo registro de revisión del inventario; borrador local | STUDIO_CRM_LAB y aceptación | Consultar suites y recibos del conector |
| airtable | Lab CRM | read | Referencia del caso y recurso configurado | Fixture o lectura sandbox | STUDIO_CRM_LAB y aceptación | Consultar suites y recibos del conector |
| asana | Apps | listing | Consentimiento de Asana y proyecto seleccionado. | Registro de producto; no acredita operaciones | Registro del producto | Consultar suites y recibos del conector |
| asana | Asignación Composer | approval | Proyecto y tarea autorizados | approval; asignación guardada como borrador | Recurso y recibo de verificación | Consultar suites y recibos del conector |
| asana | Asignación Composer | read | Proyecto y tarea autorizados | read; asignación guardada como borrador | Recurso y recibo de verificación | Consultar suites y recibos del conector |
| asana | Lab CRM | prepare | Proyecto del caso | Crear la tarea Revisar solicitud. Responsable propuesto: Operador de laboratorio. Fecha propuesta: 2026-12-02; borrador local | STUDIO_CRM_LAB y aceptación | Consultar suites y recibos del conector |
| asana | Lab CRM | read | Referencia del caso y recurso configurado | Fixture o lectura sandbox | STUDIO_CRM_LAB y aceptación | Consultar suites y recibos del conector |
| bookings | Apps | listing | Reserva compartida compatible, licencia y consentimiento de la organización. | Registro de producto; no acredita operaciones | Registro del producto | Consultar suites y recibos del conector |
| calendar | Voz /request | availability | Conexión del workspace | Consulta | Credencial de herramienta, conexión y política del agente | Consultar suites y recibos del conector |
| calendar | Voz /request | meeting | Conexión del workspace | Borrador para aprobación del propietario | Credencial de herramienta, conexión y política del agente | Consultar suites y recibos del conector |
| calendly | Apps | listing | OAuth y plan compatible con consulta y creación de reservas. | Registro de producto; no acredita operaciones | Registro del producto | Consultar suites y recibos del conector |
| calendly | Asignación Composer | approval | Tipo de evento y cita | approval; asignación guardada como borrador | Recurso y recibo de verificación | Consultar suites y recibos del conector |
| calendly | Asignación Composer | read | Tipo de evento y cita | read; asignación guardada como borrador | Recurso y recibo de verificación | Consultar suites y recibos del conector |
| calendly | Lab CRM | prepare | Cita del caso | Ofrecer la reprogramación como alternativa a la reserva; borrador local | STUDIO_CRM_LAB y aceptación | Consultar suites y recibos del conector |
| calendly | Lab CRM | prepare | Horario del tipo de evento consultado | Proponer una reserva en el horario disponible; borrador local | STUDIO_CRM_LAB y aceptación | Consultar suites y recibos del conector |
| calendly | Lab CRM | read | Referencia del caso y recurso configurado | Fixture o lectura sandbox | STUDIO_CRM_LAB y aceptación | Consultar suites y recibos del conector |
| clickup | Apps | listing | Autorización de ClickUp y lista seleccionada. | Registro de producto; no acredita operaciones | Registro del producto | Consultar suites y recibos del conector |
| commerce | Voz comercial | availability | Agenda seleccionada | Por política comercial y receta; mutaciones en flujo de revisión | MICROSOFT_COMMERCE_ENABLED y política de piloto | Consultar suites y recibos del conector |
| commerce | Voz comercial | contact_create | Contacto por correo | Por política comercial y receta; mutaciones en flujo de revisión | MICROSOFT_COMMERCE_ENABLED y política de piloto | Consultar suites y recibos del conector |
| commerce | Voz comercial | contact_find | Contacto por correo | Por política comercial y receta; mutaciones en flujo de revisión | MICROSOFT_COMMERCE_ENABLED y política de piloto | Consultar suites y recibos del conector |
| commerce | Voz comercial | lead | Tabla de seguimiento | Por política comercial y receta; mutaciones en flujo de revisión | MICROSOFT_COMMERCE_ENABLED y política de piloto | Consultar suites y recibos del conector |
| commerce | Voz comercial | mail | Buzón y documento VOZ | Por política comercial y receta; mutaciones en flujo de revisión | MICROSOFT_COMMERCE_ENABLED y política de piloto | Consultar suites y recibos del conector |
| commerce | Voz comercial | meeting_cancel | Cita VOZ | Por política comercial y receta; mutaciones en flujo de revisión | MICROSOFT_COMMERCE_ENABLED y política de piloto | Consultar suites y recibos del conector |
| commerce | Voz comercial | meeting_create | Agenda seleccionada | Por política comercial y receta; mutaciones en flujo de revisión | MICROSOFT_COMMERCE_ENABLED y política de piloto | Consultar suites y recibos del conector |
| commerce | Voz comercial | meeting_update | Cita VOZ | Por política comercial y receta; mutaciones en flujo de revisión | MICROSOFT_COMMERCE_ENABLED y política de piloto | Consultar suites y recibos del conector |
| commerce | Voz comercial | price | Comercio (SKU) | Por política comercial y receta; mutaciones en flujo de revisión | MICROSOFT_COMMERCE_ENABLED y política de piloto | Consultar suites y recibos del conector |
| commerce | Voz comercial | quote | Comercio (trabajo local y documentos) | Por política comercial y receta; mutaciones en flujo de revisión | MICROSOFT_COMMERCE_ENABLED y política de piloto | Consultar suites y recibos del conector |
| commerce | Voz comercial | status | Trabajo de la llamada | Por política comercial y receta; mutaciones en flujo de revisión | MICROSOFT_COMMERCE_ENABLED y política de piloto | Consultar suites y recibos del conector |
| commerce | Voz comercial | stock | Comercio (SKU) | Por política comercial y receta; mutaciones en flujo de revisión | MICROSOFT_COMMERCE_ENABLED y política de piloto | Consultar suites y recibos del conector |
| docusign | Catálogo | listing | Sin asignación publicada | Anunciado | Registro anunciado | Consultar suites y recibos del conector |
| docusign | Lab CRM | prepare | Plantilla del caso | Preparar el sobre de revisión con la plantilla consultada. Destinatarios pendientes de aprobación; borrador local | STUDIO_CRM_LAB y aceptación | Consultar suites y recibos del conector |
| docusign | Lab CRM | read | Referencia del caso y recurso configurado | Fixture o lectura sandbox | STUDIO_CRM_LAB y aceptación | Consultar suites y recibos del conector |
| dropbox | Apps | listing | Aplicación Dropbox, alcance de archivos y carpeta autorizada. | Registro de producto; no acredita operaciones | Registro del producto | Consultar suites y recibos del conector |
| excel | Apps | listing | Piloto comercial y libro compatible con sesiones de Graph. | Registro de producto; no acredita operaciones | Registro del producto | Consultar suites y recibos del conector |
| excel | Graph comercial | create-lead-row | Libro, tabla y columnas de seguimiento configuradas | Trabajo comercial con revisión; Files.ReadWrite | MICROSOFT_COMMERCE_ENABLED y política de piloto | Consultar suites y recibos del conector |
| excel | Graph comercial | list-tables-columns | Cuenta de trabajo, drive y libro; tabla para columnas | El código usa Files.ReadWrite; libro personal excluido | MICROSOFT_COMMERCE_ENABLED y política de piloto | Consultar suites y recibos del conector |
| freshdesk | Asignación Composer | approval | Ticket de prueba | approval; asignación guardada como borrador | Recurso y recibo de verificación | Consultar suites y recibos del conector |
| freshdesk | Asignación Composer | read | Ticket de prueba | read; asignación guardada como borrador | Recurso y recibo de verificación | Consultar suites y recibos del conector |
| freshdesk | Lab CRM | prepare | Clasificación | Asignar la categoría Consulta de laboratorio; borrador local | STUDIO_CRM_LAB y aceptación | Consultar suites y recibos del conector |
| freshdesk | Lab CRM | prepare | Equipo | Proponer la asignación al equipo de soporte de laboratorio; borrador local | STUDIO_CRM_LAB y aceptación | Consultar suites y recibos del conector |
| freshdesk | Lab CRM | prepare | Nuevo ticket | Proponer un ticket de seguimiento del caso; borrador local | STUDIO_CRM_LAB y aceptación | Consultar suites y recibos del conector |
| freshdesk | Lab CRM | read | Referencia del caso y recurso configurado | Fixture o lectura sandbox | STUDIO_CRM_LAB y aceptación | Consultar suites y recibos del conector |
| gmail | Apps | listing | Enviar seguimiento tras tu aprobación. | Registro de producto; no acredita operaciones | Registro del producto | Consultar suites y recibos del conector |
| gmail | Asignación Composer | approval | Hilo sintético autorizado | approval; asignación guardada como borrador | Recurso y recibo de verificación | Consultar suites y recibos del conector |
| gmail | Asignación Composer | read | Hilo sintético autorizado | read; asignación guardada como borrador | Recurso y recibo de verificación | Consultar suites y recibos del conector |
| gmail | Fixture Composer | GET /gmail/recipients | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_GMAIL_DRAFT_FIXTURE y actor autorizado | API PostgreSQL y Composer Chromium |
| gmail | Fixture Composer | GET /gmail/reviews/{operation} | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_GMAIL_DRAFT_FIXTURE y actor autorizado | API PostgreSQL y Composer Chromium |
| gmail | Fixture Composer | POST /gmail/reviews | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_GMAIL_DRAFT_FIXTURE y actor autorizado | API PostgreSQL y Composer Chromium |
| gmail | Fixture Composer | POST /gmail/reviews/{operation}/cancel | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_GMAIL_DRAFT_FIXTURE y actor autorizado | API PostgreSQL y Composer Chromium |
| gmail | Fixture Composer | POST /gmail/reviews/{operation}/confirm | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_GMAIL_DRAFT_FIXTURE + STUDIO_GMAIL_DRAFT_FIXTURE_SAVE y permiso de destinatario | API PostgreSQL y Composer Chromium |
| gmail | Fixture Composer | send | Fuera del alcance del borrador | Sin ruta ni transporte de envío en el fixture | Capacidad ausente | POST de prueba devuelve 404; no hay transporte |
| gmail | Lab Google | draft | recipient: Preparar borrador | Revisión antes de ejecutar; scope gmail.compose | Configuración de lab, consentimiento y modo | Consultar suites y recibos del conector |
| gmail | Lab Google | followup | recipient: Consultar seguimiento | Consulta; scope gmail.compose | Configuración de lab, consentimiento y modo | Consultar suites y recibos del conector |
| gmail | Lab Google | mail_reply | recipient: Preparar respuesta sin enviar | Revisión antes de ejecutar; scope gmail.compose | Configuración de lab, consentimiento y modo | Consultar suites y recibos del conector |
| gmail | Lab Google | mail_thread | recipient: Buscar y leer hilo de prueba | Consulta; scope gmail.readonly | Configuración de lab, consentimiento y modo | Consultar suites y recibos del conector |
| gmail | Voz /request | email | Conexión del workspace | Borrador para aprobación del propietario | Credencial de herramienta, conexión y política del agente | Consultar suites y recibos del conector |
| google-calendar | Apps | listing | Consultar disponibilidad y gestionar citas. | Registro de producto; no acredita operaciones | Registro del producto | Consultar suites y recibos del conector |
| google-calendar | Asignación Composer | book | Calendario de prueba | approval; asignación guardada como borrador | Recurso y recibo de verificación | Consultar suites y recibos del conector |
| google-calendar | Asignación Composer | cleanup | Calendario de prueba | approval; asignación guardada como borrador | Recurso y recibo de verificación | Consultar suites y recibos del conector |
| google-calendar | Asignación Composer | read | Calendario de prueba | read; asignación guardada como borrador | Recurso y recibo de verificación | Consultar suites y recibos del conector |
| google-calendar | Asignación Composer | reschedule | Calendario de prueba | approval; asignación guardada como borrador | Recurso y recibo de verificación | Consultar suites y recibos del conector |
| google-calendar | Fixture Composer | GET /calendar/availability | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_CALENDAR_FIXTURE | Consultar suites y recibos del conector |
| google-calendar | Fixture Composer | GET /calendar/calendars | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_CALENDAR_FIXTURE | Consultar suites y recibos del conector |
| google-calendar | Fixture Composer | GET /calendar/proposals/{proposal_id} | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_CALENDAR_FIXTURE | Consultar suites y recibos del conector |
| google-calendar | Fixture Composer | POST /calendar/proposals | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_CALENDAR_FIXTURE | Consultar suites y recibos del conector |
| google-calendar | Fixture Composer | POST /calendar/proposals/{proposal_id}/cancel | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_CALENDAR_FIXTURE | Consultar suites y recibos del conector |
| google-calendar | Fixture Composer | POST /calendar/proposals/{proposal_id}/confirm | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_CALENDAR_FIXTURE | Consultar suites y recibos del conector |
| google-calendar | Lab Google | availability | calendar: Consultar horario | Consulta; scope calendar.freebusy | Configuración de lab, consentimiento y modo | Consultar suites y recibos del conector |
| google-calendar | Lab Google | book | calendar: Reservar sin invitados | Revisión antes de ejecutar; scope calendar.events | Configuración de lab, consentimiento y modo | Consultar suites y recibos del conector |
| google-calendar | Lab Google | cleanup | calendar: Eliminar reserva de prueba | Revisión antes de ejecutar; scope calendar.events | Configuración de lab, consentimiento y modo | Consultar suites y recibos del conector |
| google-calendar | Lab Google | reschedule | calendar: Reprogramar reserva de prueba | Revisión antes de ejecutar; scope calendar.events | Configuración de lab, consentimiento y modo | Consultar suites y recibos del conector |
| google-calendar | Voz en Preview | consultar_disponibilidad | Calendario vinculado, intervalo RFC3339 | Solo lectura; permiso de disponibilidad | Opcional por sesión y capacidad autorizada | Consultar suites y recibos del conector |
| google-chat | Apps | listing | Consentimiento de Chat y acceso al espacio elegido. | Registro de producto; no acredita operaciones | Registro del producto | Consultar suites y recibos del conector |
| google-contacts | Apps | listing | People API y revisión de permisos de contactos. | Registro de producto; no acredita operaciones | Registro del producto | Consultar suites y recibos del conector |
| google-docs | Apps | listing | Selección de documentos y permisos para crearlos o editarlos. | Registro de producto; no acredita operaciones | Registro del producto | Consultar suites y recibos del conector |
| google-docs | Asignación Composer | read | Documento autorizado | read; asignación guardada como borrador | Recurso y recibo de verificación | Consultar suites y recibos del conector |
| google-docs | Fixture Composer | POST /drive/diffs | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_DRIVE_FIXTURE | Consultar suites y recibos del conector |
| google-docs | Lab Google | note | doc: Editar resumen | Revisión antes de ejecutar; scope drive.file | Configuración de lab, consentimiento y modo | Consultar suites y recibos del conector |
| google-docs | Lab Google | read-doc | doc: Verificar referencia del documento | Consulta; scope drive.file | Configuración de lab, consentimiento y modo | Consultar suites y recibos del conector |
| google-drive | Apps | listing | Selección por archivo con Google Picker y permiso drive.file. | Registro de producto; no acredita operaciones | Registro del producto | Consultar suites y recibos del conector |
| google-drive | Asignación Composer | read | Carpeta autorizada | read; asignación guardada como borrador | Recurso y recibo de verificación | Consultar suites y recibos del conector |
| google-drive | Fixture Composer | GET /drive/picker | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_DRIVE_FIXTURE | Consultar suites y recibos del conector |
| google-drive | Fixture Composer | GET /drive/state | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_DRIVE_FIXTURE | Consultar suites y recibos del conector |
| google-drive | Fixture Composer | POST /drive/choose | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_DRIVE_FIXTURE | Consultar suites y recibos del conector |
| google-drive | Fixture Composer | POST /drive/connect | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_DRIVE_FIXTURE | Consultar suites y recibos del conector |
| google-drive | Fixture Composer | POST /drive/read | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_DRIVE_FIXTURE | Consultar suites y recibos del conector |
| google-drive | Fixture Composer | POST /drive/search | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_DRIVE_FIXTURE | Consultar suites y recibos del conector |
| google-drive | Fixture Composer | PUT /drive/selection | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_DRIVE_FIXTURE | Consultar suites y recibos del conector |
| google-drive | Lab Google | create | folder: Crear ficha | Revisión antes de ejecutar; scope drive.file | Configuración de lab, consentimiento y modo | Consultar suites y recibos del conector |
| google-drive | Lab Google | find | folder: Buscar fichas | Consulta; scope drive.file | Configuración de lab, consentimiento y modo | Consultar suites y recibos del conector |
| google-forms | Apps | listing | Acceso a respuestas y formulario seleccionado. | Registro de producto; no acredita operaciones | Registro del producto | Consultar suites y recibos del conector |
| google-meet | Apps | listing | Aplicación habilitada para crear espacios de Google Meet. | Registro de producto; no acredita operaciones | Registro del producto | Consultar suites y recibos del conector |
| google-meet | Asignación Composer | approval | Espacio de prueba del workspace | approval; asignación guardada como borrador | Recurso y recibo de verificación | Consultar suites y recibos del conector |
| google-meet | Lab Google | meet-create | meet: Crear espacio de prueba | Revisión antes de ejecutar; scope meetings.space.created | Configuración de lab, consentimiento y modo | Consultar suites y recibos del conector |
| google-sheets | Apps | listing | Selección de hoja y rango, y permiso de lectura o escritura correspondiente. | Registro de producto; no acredita operaciones | Registro del producto | Consultar suites y recibos del conector |
| google-sheets | Asignación Composer | approval | Hoja y pestaña autorizadas | approval; asignación guardada como borrador | Recurso y recibo de verificación | Consultar suites y recibos del conector |
| google-sheets | Asignación Composer | read | Hoja y pestaña autorizadas | read; asignación guardada como borrador | Recurso y recibo de verificación | Consultar suites y recibos del conector |
| google-sheets | Fixture Composer | GET /drive/sheets/fixture-receipts/{operation} | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_DRIVE_FIXTURE + STUDIO_DRIVE_FIXTURE_SHEET_CONFIRM | Consultar suites y recibos del conector |
| google-sheets | Fixture Composer | POST /drive/sheets | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_DRIVE_FIXTURE | Consultar suites y recibos del conector |
| google-sheets | Fixture Composer | POST /drive/sheets/diffs | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_DRIVE_FIXTURE | Consultar suites y recibos del conector |
| google-sheets | Fixture Composer | POST /drive/sheets/fixture-confirm | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_DRIVE_FIXTURE + STUDIO_DRIVE_FIXTURE_SHEET_CONFIRM | Consultar suites y recibos del conector |
| google-sheets | Fixture Composer | POST /drive/sheets/preview | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_DRIVE_FIXTURE | Consultar suites y recibos del conector |
| google-sheets | Lab Google | read-row | sheet: Verificar fila de recepción | Consulta; scope drive.file | Configuración de lab, consentimiento y modo | Consultar suites y recibos del conector |
| google-sheets | Lab Google | row | sheet: Anexar fila | Revisión antes de ejecutar; scope drive.file | Configuración de lab, consentimiento y modo | Consultar suites y recibos del conector |
| google-slides | Apps | listing | Consentimiento de Slides y almacenamiento en Drive. | Registro de producto; no acredita operaciones | Registro del producto | Consultar suites y recibos del conector |
| google-slides | Asignación Composer | approval | Presentación autorizada | approval; asignación guardada como borrador | Recurso y recibo de verificación | Consultar suites y recibos del conector |
| google-slides | Lab Google | slide | slides: Generar diapositiva | Revisión antes de ejecutar; scope drive.file | Configuración de lab, consentimiento y modo | Consultar suites y recibos del conector |
| google-tasks | Apps | listing | Consentimiento de Tasks y selección de lista. | Registro de producto; no acredita operaciones | Registro del producto | Consultar suites y recibos del conector |
| google-tasks | Asignación Composer | read | Lista autorizada | read; asignación guardada como borrador | Recurso y recibo de verificación | Consultar suites y recibos del conector |
| google-tasks | Lab Google | tasks-read | tasks: Consultar lista de tareas | Consulta; scope tasks.readonly | Configuración de lab, consentimiento y modo | Consultar suites y recibos del conector |
| hubspot | Apps | listing | El conector existente trabaja con contactos. Oportunidades y actividades están pendientes. | Registro de producto; no acredita operaciones | Registro del producto | Consultar suites y recibos del conector |
| hubspot | Asignación Composer | approval | Contacto de prueba | approval; asignación guardada como borrador | Recurso y recibo de verificación | Consultar suites y recibos del conector |
| hubspot | Asignación Composer | read | Contacto de prueba | read; asignación guardada como borrador | Recurso y recibo de verificación | Consultar suites y recibos del conector |
| hubspot | Fixture Composer | GET /hubspot/reviews/{operation} | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_HUBSPOT_FIXTURE y permiso del actor | API PostgreSQL; Composer Chromium |
| hubspot | Fixture Composer | POST /hubspot/choose | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_HUBSPOT_FIXTURE y permiso del actor | API PostgreSQL; Composer Chromium |
| hubspot | Fixture Composer | POST /hubspot/review | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_HUBSPOT_FIXTURE + STUDIO_HUBSPOT_FIXTURE_NOTE y permiso | API PostgreSQL; Composer Chromium |
| hubspot | Fixture Composer | POST /hubspot/reviews/{operation}/cancel | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_HUBSPOT_FIXTURE y permiso del actor | API PostgreSQL desechable; cancelación sin efecto |
| hubspot | Fixture Composer | POST /hubspot/reviews/{operation}/confirm | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_HUBSPOT_FIXTURE + STUDIO_HUBSPOT_FIXTURE_NOTE y permiso | API PostgreSQL; Composer Chromium |
| hubspot | Fixture Composer | POST /hubspot/search | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_HUBSPOT_FIXTURE y permiso del actor | API PostgreSQL; Composer Chromium |
| hubspot | Lab B2B | prepare | Recibo de lectura del caso | Borrador local | STUDIO_B2B_LAB y aceptación | Consultar suites y recibos del conector |
| hubspot | Lab B2B | read | Inventario exacto del workspace | Simulación/sandbox | STUDIO_B2B_LAB y aceptación | Consultar suites y recibos del conector |
| hubspot | Voz /request | contact | Conexión del workspace | Borrador para aprobación del propietario | Credencial de herramienta, conexión y política del agente | Consultar suites y recibos del conector |
| intercom | Asignación Composer | approval | Contacto y conversación | approval; asignación guardada como borrador | Recurso y recibo de verificación | Consultar suites y recibos del conector |
| intercom | Asignación Composer | read | Contacto y conversación | read; asignación guardada como borrador | Recurso y recibo de verificación | Consultar suites y recibos del conector |
| intercom | Lab CRM | prepare | Derivación | Proponer la transferencia de la conversación a soporte de segundo nivel; borrador local | STUDIO_CRM_LAB y aceptación | Consultar suites y recibos del conector |
| intercom | Lab CRM | prepare | Nota interna | Resumir el caso para el equipo de soporte; borrador local | STUDIO_CRM_LAB y aceptación | Consultar suites y recibos del conector |
| intercom | Lab CRM | read | Referencia del caso y recurso configurado | Fixture o lectura sandbox | STUDIO_CRM_LAB y aceptación | Consultar suites y recibos del conector |
| jira | Apps | listing | OAuth de Atlassian, sitio y proyecto con permisos. | Registro de producto; no acredita operaciones | Registro del producto | Consultar suites y recibos del conector |
| linear | Asignación Composer | approval | Incidencia del equipo | approval; asignación guardada como borrador | Recurso y recibo de verificación | Consultar suites y recibos del conector |
| linear | Asignación Composer | read | Incidencia del equipo | read; asignación guardada como borrador | Recurso y recibo de verificación | Consultar suites y recibos del conector |
| linear | Lab CRM | prepare | Equipo del caso | Revisar las coincidencias y escalar la incidencia existente; borrador local | STUDIO_CRM_LAB y aceptación | Consultar suites y recibos del conector |
| linear | Lab CRM | read | Referencia del caso y recurso configurado | Fixture o lectura sandbox | STUDIO_CRM_LAB y aceptación | Consultar suites y recibos del conector |
| mercado-libre | Apps | listing | OAuth del vendedor y autorización de pedidos en el sitio correspondiente. | Registro de producto; no acredita operaciones | Registro del producto | Consultar suites y recibos del conector |
| mercado-pago-negocio | Apps | listing | Aplicación OAuth independiente de las recargas y consentimiento del comerciante. | Registro de producto; no acredita operaciones | Registro del producto | Consultar suites y recibos del conector |
| microsoft | Voz /request | availability | Conexión del workspace | Consulta | Credencial de herramienta, conexión y política del agente | Consultar suites y recibos del conector |
| microsoft | Voz /request | email | Conexión del workspace | Borrador para aprobación del propietario | Credencial de herramienta, conexión y política del agente | Consultar suites y recibos del conector |
| microsoft | Voz /request | meeting | Conexión del workspace | Borrador para aprobación del propietario | Credencial de herramienta, conexión y política del agente | Consultar suites y recibos del conector |
| microsoft-lists | Apps | listing | Lista seleccionada, campos admitidos y permisos de escritura. | Registro de producto; no acredita operaciones | Registro del producto | Consultar suites y recibos del conector |
| microsoft-todo | Apps | listing | Permisos de Tasks y lista seleccionada. | Registro de producto; no acredita operaciones | Registro del producto | Consultar suites y recibos del conector |
| monday | Apps | listing | Instalación de la aplicación y tablero autorizado. | Registro de producto; no acredita operaciones | Registro del producto | Consultar suites y recibos del conector |
| notion | Apps | listing | Aplicación pública de Notion y selección de páginas durante el consentimiento. | Registro de producto; no acredita operaciones | Registro del producto | Registro de la superficie |
| notion | Asignación Composer | approval | Página autorizada | approval; asignación guardada como borrador | Recurso y recibo de verificación | Registro de la superficie |
| notion | Asignación Composer | read | Página autorizada | read; asignación guardada como borrador | Recurso y recibo de verificación | Registro de la superficie |
| notion | Fixture Composer | GET /notion/mutations/{operation} | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_NOTION_FIXTURE + STUDIO_NOTION_FIXTURE_WRITE y permiso | API PostgreSQL y recorrido Chromium |
| notion | Fixture Composer | POST /notion/child-proposal | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_NOTION_FIXTURE | API PostgreSQL y recorrido Chromium |
| notion | Fixture Composer | POST /notion/children | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_NOTION_FIXTURE | API PostgreSQL y recorrido Chromium |
| notion | Fixture Composer | POST /notion/choose | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_NOTION_FIXTURE | API PostgreSQL y recorrido Chromium |
| notion | Fixture Composer | POST /notion/mutations/copy/view | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_NOTION_FIXTURE + STUDIO_NOTION_FIXTURE_WRITE y permiso | API PostgreSQL desechable |
| notion | Fixture Composer | POST /notion/mutations/review | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_NOTION_FIXTURE + STUDIO_NOTION_FIXTURE_WRITE y permiso | API PostgreSQL y recorrido Chromium |
| notion | Fixture Composer | POST /notion/mutations/{operation}/cancel | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_NOTION_FIXTURE + STUDIO_NOTION_FIXTURE_WRITE y permiso | API PostgreSQL y recorrido Chromium |
| notion | Fixture Composer | POST /notion/mutations/{operation}/confirm | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_NOTION_FIXTURE + STUDIO_NOTION_FIXTURE_WRITE y permiso | API PostgreSQL y recorrido Chromium |
| notion | Fixture Composer | POST /notion/read | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_NOTION_FIXTURE | API PostgreSQL y recorrido Chromium |
| notion | Fixture Composer | POST /notion/search | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_NOTION_FIXTURE | API PostgreSQL y recorrido Chromium |
| notion | Lab CRM | prepare | Página seleccionada | Añadir una nota de llamada sobre la revisión de inventario; borrador local | STUDIO_CRM_LAB y aceptación | Registro de la superficie |
| notion | Lab CRM | prepare | Registro del caso | Proponer la actualización del estado a seguimiento pendiente; borrador local | STUDIO_CRM_LAB y aceptación | Registro de la superficie |
| notion | Lab CRM | read | Referencia del caso y recurso configurado | Fixture o lectura sandbox | STUDIO_CRM_LAB y aceptación | Registro de la superficie |
| notion | Notion web/fixture | append-note | Página seleccionada; párrafo de hasta 1800 caracteres | PATCH /v1/blocks/{page}/children; Insert content; Escritura existente; confirmación booleana | Conexión/configuración web o flags de fixture | Contrato existente; proveedor no verificado en este tramo |
| notion | Notion web/fixture | create-child | Padre seleccionado; título y párrafo | POST /v1/pages; Insert content; Revisión y confirmación en copia PostgreSQL; sin transporte proveedor | STUDIO_NOTION_FIXTURE + STUDIO_NOTION_FIXTURE_WRITE y permiso | Copia PostgreSQL y recorrido Chromium; proveedor pendiente |
| notion | Notion web/fixture | read | Página seleccionada; texto hijo directo | GET /v1/blocks/{page}/children; Read content; Lectura existente | Conexión/configuración web o flags de fixture | Contrato existente; proveedor no verificado en este tramo |
| notion | Notion web/fixture | search | Conexión OAuth, título y cursor | POST /v1/search; Read content; Lectura existente | Conexión/configuración web o flags de fixture | Contrato existente; proveedor no verificado en este tramo |
| notion | Notion web/fixture | update-block | Página y bloque de texto seleccionados | PATCH /v1/blocks/{block}; Update content; Copia PostgreSQL; proveedor pendiente | STUDIO_NOTION_FIXTURE + STUDIO_NOTION_FIXTURE_WRITE y permiso | Copia PostgreSQL y recorrido Chromium; proveedor pendiente |
| notion | Notion web/fixture | update-title | Página seleccionada; título | PATCH /v1/pages/{page}; Update content; Copia PostgreSQL; proveedor pendiente | STUDIO_NOTION_FIXTURE + STUDIO_NOTION_FIXTURE_WRITE y permiso | Copia PostgreSQL y recorrido Chromium; proveedor pendiente |
| onedrive | Apps | listing | Piloto comercial Microsoft y Files.ReadWrite. | Registro de producto; no acredita operaciones | Registro del producto | Consultar suites y recibos del conector |
| onedrive | Graph comercial | create-file | Carpeta y nombre exactos; conflicto falla | Trabajo comercial; Files.ReadWrite | MICROSOFT_COMMERCE_ENABLED y política de piloto | Consultar suites y recibos del conector |
| onedrive | Graph comercial | list-items | Cuenta, drive e item exactos; hasta 250 hijos | El código usa Files.ReadWrite; permiso mínimo de lectura por validar | MICROSOFT_COMMERCE_ENABLED y política de piloto | Consultar suites y recibos del conector |
| onenote | Apps | listing | Bloc y sección autorizados por Microsoft Graph. | Registro de producto; no acredita operaciones | Registro del producto | Consultar suites y recibos del conector |
| outlook-calendar | Apps | listing | Outlook y el calendario usan la misma conexión de Microsoft 365. | Registro de producto; no acredita operaciones | Registro del producto | Consultar suites y recibos del conector |
| outlook-calendar | Graph comercial | list-calendars | /me/calendars; id, name, canEdit | Lectura Calendars.ReadBasic; política piloto | MICROSOFT_COMMERCE_ENABLED y política de piloto | Consultar suites y recibos del conector |
| outlook-mail | Apps | listing | Outlook y el calendario usan la misma conexión de Microsoft 365. | Registro de producto; no acredita operaciones | Registro del producto | Consultar suites y recibos del conector |
| pipedrive | Apps | listing | OAuth de Marketplace y cuenta con permisos para cada objeto. | Registro de producto; no acredita operaciones | Registro del producto | Consultar suites y recibos del conector |
| pipedrive | Asignación Composer | approval | Prospecto de prueba | approval; asignación guardada como borrador | Recurso y recibo de verificación | Consultar suites y recibos del conector |
| pipedrive | Asignación Composer | read | Prospecto de prueba | read; asignación guardada como borrador | Recurso y recibo de verificación | Consultar suites y recibos del conector |
| pipedrive | Lab CRM | prepare | Negocio relacionado | Proponer el movimiento a cualificación tras verificar su vinculación; borrador local | STUDIO_CRM_LAB y aceptación | Consultar suites y recibos del conector |
| pipedrive | Lab CRM | prepare | Nuevo prospecto | Proponer el alta de un prospecto de seguimiento, sujeto a comprobación de duplicados; borrador local | STUDIO_CRM_LAB y aceptación | Consultar suites y recibos del conector |
| pipedrive | Lab CRM | prepare | Siguiente actividad | Programar una revisión comercial del prospecto; borrador local | STUDIO_CRM_LAB y aceptación | Consultar suites y recibos del conector |
| pipedrive | Lab CRM | read | Referencia del caso y recurso configurado | Fixture o lectura sandbox | STUDIO_CRM_LAB y aceptación | Consultar suites y recibos del conector |
| planner | Apps | listing | Cuenta de trabajo, plan básico y conjunto de permisos delegado compatible. | Registro de producto; no acredita operaciones | Registro del producto | Consultar suites y recibos del conector |
| powerpoint | Apps | listing | Generación local disponible. Falta el guardado integrado en Microsoft. | Registro de producto; no acredita operaciones | Registro del producto | Consultar suites y recibos del conector |
| quickbooks-online | Catálogo | listing | Sin asignación publicada | Anunciado | Registro anunciado | Consultar suites y recibos del conector |
| quickbooks-online | Lab CRM | prepare | Factura del caso | Preparar el seguimiento del saldo consultado para revisión por cobranza; borrador local | STUDIO_CRM_LAB y aceptación | Consultar suites y recibos del conector |
| quickbooks-online | Lab CRM | read | Referencia del caso y recurso configurado | Fixture o lectura sandbox | STUDIO_CRM_LAB y aceptación | Consultar suites y recibos del conector |
| salesforce | Apps | listing | Aplicación autorizada por el administrador y permiso de objetos. | Registro de producto; no acredita operaciones | Registro del producto | Consultar suites y recibos del conector |
| salesforce | Catálogo | listing | Sin asignación publicada | Anunciado | Registro anunciado | Consultar suites y recibos del conector |
| salesforce | Lab CRM | prepare | Nota interna | Registrar la revisión comercial del caso; borrador local | STUDIO_CRM_LAB y aceptación | Consultar suites y recibos del conector |
| salesforce | Lab CRM | prepare | Oportunidad | Proponer la etapa de cualificación; borrador local | STUDIO_CRM_LAB y aceptación | Consultar suites y recibos del conector |
| salesforce | Lab CRM | prepare | Tarea de cuenta | Revisar requisitos con el cliente; borrador local | STUDIO_CRM_LAB y aceptación | Consultar suites y recibos del conector |
| salesforce | Lab CRM | read | Referencia del caso y recurso configurado | Fixture o lectura sandbox | STUDIO_CRM_LAB y aceptación | Consultar suites y recibos del conector |
| servicedesk | Asignación Composer | create_ticket | Portal autorizado | approval; asignación guardada como borrador | Recurso y recibo de verificación | Consultar suites y recibos del conector |
| servicedesk | Asignación Composer | get_ticket_status | Portal autorizado | read; asignación guardada como borrador | Recurso y recibo de verificación | Consultar suites y recibos del conector |
| servicedesk | Voz en Preview | create_ticket | Título, resumen y prioridad permitida | Confirmación y conciliación; SDPOnDemand.requests.CREATE | Opcional por sesión y capacidad autorizada | Consultar suites y recibos del conector |
| servicedesk | Voz en Preview | get_ticket_status | Número y solicitante en portal vinculado | Consulta acotada; SDPOnDemand.requests.READ | Opcional por sesión y capacidad autorizada | Consultar suites y recibos del conector |
| sharepoint | Apps | listing | Sitios y bibliotecas seleccionados, con autorización de la organización. | Registro de producto; no acredita operaciones | Registro del producto | Consultar suites y recibos del conector |
| shopify | Apps | listing | Aplicación instalada por el comerciante y aprobación de datos protegidos si corresponde. | Registro de producto; no acredita operaciones | Registro del producto | Consultar suites y recibos del conector |
| shopify | Asignación Composer | approval | Tienda y pedido autorizados | approval; asignación guardada como borrador | Recurso y recibo de verificación | Consultar suites y recibos del conector |
| shopify | Asignación Composer | read | Tienda y pedido autorizados | read; asignación guardada como borrador | Recurso y recibo de verificación | Consultar suites y recibos del conector |
| shopify | Lab retail | prepare | Caso del recibo | Revisar la devolución del pedido sintético del caso. Borrador local | STUDIO_RETAIL_LAB y aceptación | Consultar suites y recibos del conector |
| shopify | Lab retail | read | Caso y cuenta de prueba | Fixture o sandbox con inventario vinculado | STUDIO_RETAIL_LAB y aceptación | Consultar suites y recibos del conector |
| slack | Apps | listing | Instalación OAuth en el espacio y consentimiento de envío. | Registro de producto; no acredita operaciones | Registro del producto | Consultar suites y recibos del conector |
| slack | Asignación Composer | approval | Canal autorizado | approval; asignación guardada como borrador | Recurso y recibo de verificación | Consultar suites y recibos del conector |
| slack | Asignación Composer | read | Canal autorizado | read; asignación guardada como borrador | Recurso y recibo de verificación | Consultar suites y recibos del conector |
| slack | Lab B2B | approve | Canal del borrador | Aprobación local sin publicar | STUDIO_B2B_LAB y aceptación | Consultar suites y recibos del conector |
| slack | Lab B2B | prepare | Recibo de lectura del caso | Borrador local | STUDIO_B2B_LAB y aceptación | Consultar suites y recibos del conector |
| slack | Lab B2B | read | Inventario exacto del workspace | Simulación/sandbox | STUDIO_B2B_LAB y aceptación | Consultar suites y recibos del conector |
| stripe | Catálogo | listing | Sin asignación publicada | Anunciado | Registro anunciado | Consultar suites y recibos del conector |
| stripe | Lab retail | prepare | Caso del recibo | Proponer un enlace de pago para la factura de prueba del caso. Borrador local | STUDIO_RETAIL_LAB y aceptación | Consultar suites y recibos del conector |
| stripe | Lab retail | read | Caso y cuenta de prueba | Fixture o sandbox con inventario vinculado | STUDIO_RETAIL_LAB y aceptación | Consultar suites y recibos del conector |
| teams | Apps | listing | Permisos delegados de envío y destino elegido por el usuario. | Registro de producto; no acredita operaciones | Registro del producto | Consultar suites y recibos del conector |
| telegram | Catálogo | listing | Sin asignación publicada | Anunciado | Registro anunciado | Consultar suites y recibos del conector |
| telegram | Lab CRM | prepare | Chat de prueba del caso | Preparar la notificación de solicitud recibida y próxima revisión; borrador local | STUDIO_CRM_LAB y aceptación | Consultar suites y recibos del conector |
| telegram | Lab CRM | read | Referencia del caso y recurso configurado | Fixture o lectura sandbox | STUDIO_CRM_LAB y aceptación | Consultar suites y recibos del conector |
| whatsapp | Apps | listing | Registro de WhatsApp Business y plantillas aprobadas según la ventana de atención. | Registro de producto; no acredita operaciones | Registro del producto | Consultar suites y recibos del conector |
| whatsapp | Catálogo | listing | Sin asignación publicada | Anunciado | Registro anunciado | Consultar suites y recibos del conector |
| whatsapp | Lab retail | prepare | Caso del recibo | Plantilla de seguimiento · Hola, hemos registrado tu consulta de prueba. Te avisaremos cuando haya una actualización. Borrador local | STUDIO_RETAIL_LAB y aceptación | Consultar suites y recibos del conector |
| whatsapp | Lab retail | read | Caso y cuenta de prueba | Fixture o sandbox con inventario vinculado | STUDIO_RETAIL_LAB y aceptación | Consultar suites y recibos del conector |
| woocommerce | Asignación Composer | approval | Tienda, pedido y producto | approval; asignación guardada como borrador | Recurso y recibo de verificación | Consultar suites y recibos del conector |
| woocommerce | Asignación Composer | read | Tienda, pedido y producto | read; asignación guardada como borrador | Recurso y recibo de verificación | Consultar suites y recibos del conector |
| woocommerce | Lab CRM | prepare | Pedido y SKU del caso | Proponer una incidencia y revisión para cambio o devolución; borrador local | STUDIO_CRM_LAB y aceptación | Consultar suites y recibos del conector |
| woocommerce | Lab CRM | read | Referencia del caso y recurso configurado | Fixture o lectura sandbox | STUDIO_CRM_LAB y aceptación | Consultar suites y recibos del conector |
| word | Apps | listing | Generación local disponible. Guardado sujeto al piloto OneDrive. | Registro de producto; no acredita operaciones | Registro del producto | Consultar suites y recibos del conector |
| word | Graph comercial | generate-docx | Plantilla fijada y campos permitidos; carpeta OneDrive | Generación local y guardado bajo piloto comercial | MICROSOFT_COMMERCE_ENABLED y política de piloto | Consultar suites y recibos del conector |
| zendesk | Asignación Composer | approval | Ticket de prueba | approval; asignación guardada como borrador | Recurso y recibo de verificación | Consultar suites y recibos del conector |
| zendesk | Asignación Composer | read | Ticket de prueba | read; asignación guardada como borrador | Recurso y recibo de verificación | Consultar suites y recibos del conector |
| zendesk | Fixture Composer | GET /zendesk/reviews/{operation} | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_ZENDESK_FIXTURE y permiso del actor | API PostgreSQL; Composer Chromium |
| zendesk | Fixture Composer | POST /zendesk/choose | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_ZENDESK_FIXTURE y permiso del actor | API PostgreSQL; Composer Chromium |
| zendesk | Fixture Composer | POST /zendesk/review | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_ZENDESK_FIXTURE + STUDIO_ZENDESK_FIXTURE_NOTE y permiso | API PostgreSQL; Composer Chromium |
| zendesk | Fixture Composer | POST /zendesk/reviews/{operation}/cancel | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_ZENDESK_FIXTURE y permiso del actor | API PostgreSQL desechable; cancelación sin efecto |
| zendesk | Fixture Composer | POST /zendesk/reviews/{operation}/confirm | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_ZENDESK_FIXTURE + STUDIO_ZENDESK_FIXTURE_NOTE y permiso | API PostgreSQL; Composer Chromium |
| zendesk | Fixture Composer | POST /zendesk/search | Recurso sintético vinculado al espacio | Solo fixture; flags OFF por defecto | STUDIO_ZENDESK_FIXTURE y permiso del actor | API PostgreSQL; Composer Chromium |
| zendesk | Lab B2B | prepare | Recibo de lectura del caso | Borrador local | STUDIO_B2B_LAB y aceptación | Consultar suites y recibos del conector |
| zendesk | Lab B2B | read | Inventario exacto del workspace | Simulación/sandbox | STUDIO_B2B_LAB y aceptación | Consultar suites y recibos del conector |
| zoom | Apps | listing | Aplicación OAuth de Zoom y permisos para gestionar reuniones. | Registro de producto; no acredita operaciones | Registro del producto | Consultar suites y recibos del conector |
| zoom | Asignación Composer | approval | Reunión privada | approval; asignación guardada como borrador | Recurso y recibo de verificación | Consultar suites y recibos del conector |
| zoom | Asignación Composer | read | Reunión privada | read; asignación guardada como borrador | Recurso y recibo de verificación | Consultar suites y recibos del conector |
| zoom | Lab CRM | prepare | Reunión del caso | Proponer una reunión de seguimiento de 15 minutos y solicitar su enlace al aprobar; borrador local | STUDIO_CRM_LAB y aceptación | Consultar suites y recibos del conector |
| zoom | Lab CRM | read | Referencia del caso y recurso configurado | Fixture o lectura sandbox | STUDIO_CRM_LAB y aceptación | Consultar suites y recibos del conector |
