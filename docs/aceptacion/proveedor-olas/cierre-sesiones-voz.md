# Voz Studio · cierre de sesiones de laboratorio

El código probado en las tres olas fue `6ce2825`. La suite pasó 81 de 81 casos, con cero `xfail`. Para un workspace ajeno al vínculo B2B, consulta y preparación devuelven 409 antes de deserializar las credenciales de proveedor. Un intento sobre el ID real y uno sobre un ID desconocido reciben la misma respuesta. El propietario recibe 404 por un recibo inexistente y una petición sin sesión recibe 401. HubSpot y Zendesk tienen borradores locales propios. La escalación de Slack conserva su recorrido y devuelve `executed=false`, incluso al releer un borrador anterior. [Recibo del gate](b2b-81-gate.json).

La revisión comprobó etiquetas del navegador, destino de laboratorio y requisitos de lectura. Las sesiones disponibles no permitieron verificar una concesión acotada y un recurso sintético para una nueva lectura. Los MCP se evaluaron mediante documentación oficial. Las llamadas MCP autenticadas quedan pendientes del vínculo autorizado por aplicación. Los 16 fixtures pasaron por Studio compilado con cuentas sintéticas autenticadas y cero tráfico externo. Cada borrador quedó pendiente con `sent=false` y `executed=false`. La consulta y preparación en el segundo workspace dieron 409 en todos los casos.

## Matriz de 20 aplicaciones y acciones de desbloqueo

| Aplicación | Ola | Lectura verificada desde Studio | Observación y siguiente acción |
|---|---|---|---|
| HubSpot | Aceptación previa | Proveedor real · Completada | [Recibo de proveedor](../hito-b.json) |
| Zendesk | Aceptación previa | Proveedor real · Completada | [Recibo de proveedor](../hito-b.json) |
| Slack | Aceptación previa | Proveedor real · Completada | [Recibo de proveedor](../hito-b.json) |
| Shopify | Aceptación previa | Proveedor real · Completada | [Recibo de proveedor](../shopify-pedido-1001.json) |
| Notion | A | Fixture · lectura externa bloqueada | Home autenticado mostró la referencia del evento sintético de Calendar. Quedó sin identificar una página y página padre de Notion de laboratorio. Vincular una página ficticia y su página padre a una integración interna de lectura en Voz Lab. [Página oficial](https://www.notion.so/developers/connections) |
| Linear | A | Fixture · lectura externa bloqueada | Home y Projects disponibles en la sesión. La interfaz revisada no identificó un equipo Voz Lab ni una incidencia sintética fijada. Identificar el equipo Voz Lab y una incidencia sintética, y vincular la concesión de solo lectura de ese equipo. [Página oficial](https://linear.app/docs/mcp) |
| Airtable | A | Fixture · lectura externa bloqueada | El formulario de PAT abrió Add a base. El selector revisado no mostró un destino Voz Lab verificable. Hacer disponible la base Voz Lab en el selector y fijar los dos registros sintéticos vinculados antes de emitir el PAT. [Página oficial](https://airtable.com/create/tokens) |
| Asana | A | Fixture · lectura externa bloqueada | Home, Projects y Dashboard disponibles. Quedó sin identificar un proyecto de pruebas atribuible a Voz Lab. Identificar el workspace de prueba, el proyecto y su tarea, con OAuth limitado a lectura de proyectos y tareas. [Página oficial](https://app.asana.com/0/developer-console) |
| Calendly | B | Fixture · lectura externa bloqueada | Dos pestañas sin indicador de sandbox. Se encontró Settings, pero quedó sin identificar una cita sintética ligada a un tipo de evento de prueba. Fijar en Voz Lab un tipo de evento y una cita sintética existentes, con lectura de agenda y disponibilidad. [Página oficial](https://developer.calendly.com/docs/mcp/calendly-mcp-server) |
| Zoom | B | Fixture · lectura externa bloqueada | La página mostró Sign In. Quedó sin verificar una reunión y un anfitrión de laboratorio. Abrir la cuenta de un anfitrión de laboratorio y fijar una reunión sintética con permiso de lectura de reuniones. [Página oficial](https://marketplace.zoom.us/) |
| WooCommerce | B | Fixture · lectura externa bloqueada | La pestaña no identificó una tienda WooCommerce de laboratorio ni un pedido o SKU verificado. Identificar la tienda Voz Lab y sus IDs de pedido y producto, con acceso Read acotado. [Página oficial](https://woocommerce.com/my-account/) |
| Pipedrive | B | Fixture · lectura externa bloqueada | Dashboard y Projects disponibles. Quedó sin identificar un entorno de desarrollo y un prospecto de Voz Lab. Abrir el sandbox de desarrollo existente y fijar un prospecto por ID y referencia exacta con leads:read. [Página oficial](https://pipedrive.readme.io/docs/developer-sandbox-account) |
| Freshdesk | B | Fixture · lectura externa bloqueada | Dashboard visible, sin un tenant de laboratorio y un ticket sintético identificados en la inspección. Identificar el tenant de prueba y su ticket sintético con un agente limitado a lectura. [Página oficial](https://www.freshworks.com/login/) |
| Intercom | B | Fixture · lectura externa bloqueada | La pestaña identificada seguía en una ruta de autenticación. Quedó sin verificar un workspace de desarrollo. Abrir el workspace de laboratorio existente y vincular solo lectura de un contacto y su conversación sintética. [Página oficial](https://app.intercom.com/) |
| Salesforce | C | Fixture · lectura externa bloqueada | No apareció una pestaña de Salesforce ni una ruta de sandbox Salesforce en la ventana autorizada. Abrir el sandbox existente y fijar cuenta y oportunidad sintéticas para un usuario lector. [Página oficial](https://test.salesforce.com/) |
| QuickBooks Online | C | Fixture · lectura externa bloqueada | La pestaña de Intuit no era la lista de compañías sandbox y no identificó una empresa de pruebas fijada. Abrir la empresa sandbox de Voz Lab y fijar el ID de la factura sintética. [Página oficial](https://developer.intuit.com/app/developer/docs/develop/sandboxes) |
| DocuSign | C | Fixture · lectura externa bloqueada | La pestaña de integraciones no estaba en un host DocuSign demo. Quedó sin verificar una cuenta demo con sobre y plantilla sintéticos. Abrir la cuenta demo existente y fijar el sobre y la plantilla de laboratorio. [Página oficial](https://admindemo.docusign.com/) |
| WhatsApp Business | C | Fixture · lectura externa bloqueada | La consola Meta estaba abierta, sin una identificación verificable de porfolio, número de prueba y evento de estado sintético. Identificar el porfolio y la app de laboratorio con un evento auténtico preexistente del número de prueba. [Página oficial](https://developers.facebook.com/apps/) |
| Stripe | C · opcional | Fixture · lectura externa bloqueada | Sin pestaña Stripe ni concesión Test Mode vinculada en la copia de Studio. Abrir Stripe en el sandbox existente y vincular una clave restringida de lectura a la factura y al PaymentIntent de prueba. [Página oficial](https://dashboard.stripe.com/test/dashboard) |
| Telegram | C · opcional | Fixture · lectura externa bloqueada | Sin pestaña Telegram, bot de laboratorio identificado ni CallbackQuery sintético auténtico. Identificar el bot y chat de pruebas propios con un CallbackQuery auténtico preexistente ligado al caso. [Página oficial](https://core.telegram.org/bots/api#callbackquery) |

## Checkpoints

| Ola | Escenarios con fixture | Lecturas nuevas de proveedor | Commit de evidencia | SHA-256 del recibo |
|---|---:|---:|---|---|
| A | 4 | 0 | `b74776f` | [Recibo](sesiones-ola-a.json) · `91ac20bedc54b1dc3a1aa17e2350885f5ce0ca891486705882930e1832a1d361` |
| B | 6 | 0 | `08e8157` | [Recibo](sesiones-ola-b.json) · `2c0e5f613021c666b6b35da46cabd804577b6a03eec8deceaa7f06de12875095` |
| C | 6 | 0 | `17480c7` | [Recibo](sesiones-ola-c.json) · `77e2cc037a9a2c5ca9d0c81c2135fe7c12b15cb9fbeb93467bb949df07e5a19f` |

La regresión por ola pasó 134 pruebas. El caso de concurrencia de Gmail requiere PostgreSQL, donde pasó durante la aceptación previa. Pasaron Ruff, typecheck, build y Playwright. El recibo histórico de Workspace acredita el mismo borrador de Gmail con `sent=false`. [Cotejo de Workspace y Gmail](olas-google-workspace.json).

**Demo aprobada. Producción pendiente** para las lecturas externas faltantes. Para avanzar según el orden solicitado, el primer acceso por confirmar es una página sintética de Notion y su página padre, con una integración interna de solo lectura fijada a esos recursos.
