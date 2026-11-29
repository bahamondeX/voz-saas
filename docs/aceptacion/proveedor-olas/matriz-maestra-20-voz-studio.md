# Voz Studio · matriz maestra de 20 aplicaciones

Siete lecturas reales acreditadas en Voz Lab. Esta revisión de las once aplicaciones pendientes no añadió lecturas reales desde Studio. Google Workspace conserva sus cinco aplicaciones con evidencia real en su propio hito.

El catálogo pasó 81/81, con cero xfail. La regresión ampliada pasó 128 pruebas y omitió 10. Ruff, typecheck y build pasaron. El aislamiento 409 con cero solicitudes se comprobó con fixtures y un segundo workspace autenticado.

Las propuestas probadas quedan en borrador local pendiente, con sent=false y executed=false.

| Aplicación | Estado | Acciones | Evidencia E2E |
|---|---|---|---|
| HubSpot | Real en laboratorio | Consultar un contacto por ID y preparar seguimiento. | Contacto sintético encontrado. [Recibo](../hito-b.json) |
| Zendesk | Real en laboratorio | Consultar un ticket y preparar una nota interna. | Ticket de prueba #2 encontrado. [Recibo](../hito-b.json) |
| Slack | Real en laboratorio | Verificar metadatos de un canal y preparar una escalación. | Canal de prueba verificado. Escalación pendiente, sin publicar. [Recibo](../hito-b.json) |
| Shopify | Real en laboratorio | Verificar identidad de prueba, consultar pedido y proponer devolución. | Pedido de prueba #1001, pendiente de envío. Devolución local. [Recibo](../shopify-pedido-1001.json) |
| Pipedrive | Real en laboratorio | Buscar prospecto por referencia y proponer etapa o actividad. | Prospecto VOZ-LAB-PIPEDRIVE-001 encontrado. [Recibo](pipedrive-studio-real.json) |
| Intercom | Real en laboratorio | Consultar contacto y conversación, proponer nota o derivación. | Contacto y conversación abierta de VOZ-LAB-INTERCOM-001. [Recibo](intercom-studio-real.json) |
| Freshdesk | Real en laboratorio | Consultar ticket y proponer seguimiento, categoría o equipo. | Ticket abierto #4. Permiso de API restaurado a deshabilitado. [Recibo](freshdesk-studio-real.json) |
| Notion | Página privada creada · lectura real pendiente | Leer página fijada y preparar nota o cambio de estado. | Fixture. Notion solicita aceptar los Developer Terms antes de guardar la conexión interna. [Recibo](notion-pagina-privada-pendiente-terms.json) |
| Linear | Adaptador con fixture | Buscar incidencia exacta y preparar escalación. | Fixture. Incidencia y equipo de laboratorio sin verificar. |
| Airtable | Adaptador con fixture | Leer inventario y solicitud, preparar alta o actualización. | Fixture. Base de laboratorio no identificada. |
| Asana | Adaptador con fixture | Leer proyecto y tarea y preparar una propuesta de tarea. | Fixture. Términos de alta y proyecto de laboratorio. |
| Calendly | Adaptador con fixture | Consultar cita y horario y proponer reserva o reprogramación. | Fixture. Tipo de evento y cita sin verificar. |
| Zoom | Adaptador con fixture | Consultar estado de reunión y proponer seguimiento. | Fixture. Reunión y anfitrión sin verificar. |
| WooCommerce | Adaptador con fixture | Consultar pedido y stock de SKU y proponer incidencia o devolución. | Fixture. Tienda de laboratorio sin verificar. |
| Salesforce | Adaptador con fixture | Consultar cuenta y oportunidad y proponer etapa, tarea o nota. | Fixture. Sesión de sandbox no verificada. |
| QuickBooks Online | Adaptador con fixture | Consultar factura y saldo y preparar seguimiento de cobranza. | Fixture. Acuerdo de desarrollador. |
| DocuSign | Adaptador con fixture | Consultar sobre y plantilla y preparar un sobre local. | Fixture. Inicio de sesión de demo. |
| WhatsApp Business | Simulación | Interpretar estado de entrega de ejemplo y preparar plantilla local. | Fixture. Porfolio y evento auténtico no identificados. |
| Stripe | Fixture · permanece en este estado por alcance. | Consultar factura y pago en Modo Test y preparar propuesta de enlace. | Fixture. |
| Telegram | Simulación · permanece en este estado por alcance. | Interpretar acuse de un botón y preparar notificación local. | Fixture. |

## Desbloqueos en el orden solicitado

- **Notion.** Autorizar los Developer Terms para crear la conexión de solo lectura de la subpágina privada ya creada. [Términos de Notion](https://notion.notion.site/Developer-Terms-ba4131408d0844e08330da2cbb225c20)
- **Linear.** Abrir VOZ-LAB-LINEAR-001 dentro del equipo de pruebas. [Abrir el proveedor](https://linear.app/settings/api)
- **Airtable.** Abrir la base privada Voz Lab con sus dos registros sintéticos para acotar data.records:read. [Abrir el proveedor](https://airtable.com/)
- **Asana.** Abrir una app de lectura ya autorizada y su proyecto de pruebas, o revisar los términos del alta. [Abrir el proveedor](https://app.asana.com/0/my-apps)
- **Calendly.** Abrir el tipo de evento y la cita sintética del laboratorio. [Abrir el proveedor](https://calendly.com/event_types/user/me)
- **Zoom.** Abrir la reunión sintética desde la cuenta del anfitrión del laboratorio. [Abrir el proveedor](https://zoom.us/meeting)
- **WooCommerce.** Abrir el wp-admin de la tienda de prueba con el pedido y el SKU sintéticos. [Abrir el proveedor](https://woocommerce.com/my-account/my-stores/)
- **Salesforce.** Abrir el sandbox de Voz Lab ya autenticado y su cuenta y oportunidad de prueba. [Abrir el proveedor](https://test.salesforce.com/)
- **QuickBooks Online.** Revisar los términos en Intuit y abrir la empresa sandbox con su factura sintética. [Abrir el proveedor](https://developer.intuit.com/app/developer/qbo/docs/develop/sandboxes)
- **DocuSign.** Iniciar sesión en Demo y abrir los recursos de prueba y Apps & Keys. [Abrir el proveedor](https://admindemo.docusign.com/)
- **WhatsApp Business.** Abrir el porfolio y número de prueba de Voz Lab y localizar un evento de entrega preexistente para verificar su origen. [Abrir el proveedor](https://developers.facebook.com/apps/)

La revisión inicial favorece concesiones de lectura limitadas al recurso. Para Linear existe un MCP oficial de solo lectura y selección de equipo. Asana documenta que el token MCP pide todos sus tools, por lo que la API con permiso de lectura sigue siendo la vía acotada. Airtable documenta el MCP de lectura, con scopes adicionales a data.records:read.

[Linear MCP](https://linear.app/docs/mcp) · [Permisos de Asana MCP](https://developers.asana.com/docs/mcp-tools-reference) · [Permisos de Airtable MCP](https://support.airtable.com/articles/9897799762-using-the-airtable-mcp-server).

[Recibo redactado de la revisión](revalidacion-catalogo-11.json) · [SHA-256](SHA256SUMS-matriz-maestra-20)
