# Voz Studio · cierre del reintento de proveedor

El reintento conserva las cuatro lecturas reales acreditadas y los dieciséis casos con lectura externa pendiente. El navegador permitió avanzar en formularios y consolas, con impedimentos de acceso, términos, controles ambiguos o recursos de laboratorio sin identificar. No hubo nuevas lecturas reales desde Studio, claves emitidas ni cambios en proveedores. La suite de 81 casos corresponde al gate previo. El código y los recibos de Google Workspace, Gmail y las lecturas reales coinciden con la base. [Gate 81/81](b2b-81-gate.json).

| Aplicación | Ola | Estado de lectura desde Studio | Paso observado y acción humana |
|---|---|---|---|
| HubSpot | Previa | Proveedor real · Completada | [Recibo de la sesión anterior](../hito-b.json) |
| Zendesk | Previa | Proveedor real · Completada | [Recibo de la sesión anterior](../hito-b.json) |
| Slack | Previa | Proveedor real · Completada | [Recibo de la sesión anterior](../hito-b.json) |
| Shopify | Previa | Proveedor real · Completada | [Recibo de la sesión anterior](../shopify-pedido-1001.json) |
| Notion | A | Fixture · lectura externa bloqueada | En la consola oficial, New connection abrió el formulario que presentaba Connection name y Create connection. En app.notion.com se abrió Search y se buscó Voz Lab mediante el campo accesible y el teclado. La respuesta visible fue No results. Abrir la página padre privada de Voz Lab en la sesión autenticada de Notion o indicar su enlace. [Página oficial](https://app.notion.com/) |
| Linear | A | Fixture · lectura externa bloqueada | Abrí el panel autenticado API keys y comprobé el acceso a Security & access. Abrir el equipo de laboratorio en Linear y su panel Security & access para verificar una clave Read restringida al equipo. [Página oficial](https://linear.app/settings/api) |
| Airtable | A | Fixture · lectura externa bloqueada | Abrí Personal access tokens, pulsé Create token para llegar al formulario y abrí Add a base. Dar acceso en esta cuenta a la base privada Voz Lab y abrirla para confirmarla en Add a base. [Página oficial](https://airtable.com/create/tokens) |
| Asana | A | Fixture · lectura externa bloqueada | Abrí My apps con la sesión activa y pulsé New app para ver el formulario OAuth. Revisar y aceptar los términos desde My apps si se desea crear una app OAuth de pruebas, o abrir la app de laboratorio ya autorizada. [Página oficial](https://app.asana.com/0/my-apps) |
| Calendly | B | Fixture · lectura externa bloqueada | Abrí API & Webhooks con la sesión existente. La página mostró las secciones OAuth y Personal access tokens. Abrir el tipo de evento y la cita de laboratorio en esa cuenta para fijar sus referencias y confirmar el alcance OAuth de lectura. [Página oficial](https://calendly.com/integrations/api_webhooks) |
| Zoom | B | Fixture · lectura externa bloqueada | Abrí App Marketplace y comprobé Develop y Manage. Al intentar activar Develop, la capa de accesibilidad devolvió más de un control coincidente. Abrir Develop → Build App en la cuenta de Zoom del anfitrión de laboratorio y dejar visible la pantalla de la app de prueba. [Página oficial](https://marketplace.zoom.us/) |
| WooCommerce | B | Fixture · lectura externa bloqueada | Abrí My account para localizar la tienda y el acceso a los ajustes de WooCommerce. La página mostraba Log in y no el administrador de una tienda. Abrir el wp-admin de la tienda Voz Lab en WooCommerce → Settings → Advanced → REST API. [Página oficial](https://woocommerce.com/my-account/) |
| Pipedrive | B | Fixture · lectura externa bloqueada | Abrí el área de ajustes de API y reconocí Company settings. Abrir la compañía sandbox y su Developer Hub, donde se puede configurar la app con leads:read. [Página oficial](https://app.pipedrive.com/settings/api) |
| Freshdesk | B | Fixture · lectura externa bloqueada | Abrí la entrada oficial de Freshworks. La página mostró App Marketplace y Login, sin un panel de administración de Freshdesk de laboratorio. Abrir el portal de agente del subdominio de pruebas con el ticket sintético. [Página oficial](https://www.freshworks.com/login/) |
| Intercom | B | Fixture · lectura externa bloqueada | Abrí la entrada a la consola de Intercom con el perfil activo y comprobé la pantalla resultante una vez cargada. Abrir el workspace de desarrollo y su app privada con lectura de contactos y conversaciones. [Página oficial](https://app.intercom.com/) |
| Salesforce | C | Fixture · lectura externa bloqueada | Solicité abrir la entrada oficial de Salesforce Sandbox en Chrome. La revisión automática rechazó el comando antes de ejecutarlo. Autorizar directamente en este hilo la apertura de Salesforce Sandbox en Chrome para comprobar el acceso de Voz Lab. [Página oficial](https://test.salesforce.com/) |
| QuickBooks Online | C | Fixture · lectura externa bloqueada | Abrí el panel oficial de Intuit con la sesión existente. Apareció Sandbox companies, seguido de Review the Terms. La pantalla de revisión mostró la opción AGREE, que quedó sin pulsar. Revisar el acuerdo de Intuit y, si procede, aceptarlo directamente para abrir la empresa sandbox de Voz Lab. [Página oficial](https://developer.intuit.com/app/developer/sandbox) |
| DocuSign | C | Fixture · lectura externa bloqueada | Abrí Admin Demo en el perfil activo. Una vez cargada, la página mostró Log in y el campo Email. Iniciar sesión directamente en la cuenta demo existente y dejar abierto Apps & Keys de ese entorno. [Página oficial](https://admindemo.docusign.com/) |
| WhatsApp Business | C | Fixture · lectura externa bloqueada | Solicité abrir la consola oficial Meta Apps en Chrome. La revisión automática rechazó la navegación antes de ejecutarla. Autorizar directamente en este hilo la apertura de Meta Apps para comprobar el porfolio y el recurso de pruebas de Voz Lab. [Página oficial](https://developers.facebook.com/apps/) |
| Stripe | Fuera del reintento | Fixture · lectura externa bloqueada | [Matriz anterior](cierre-sesiones-voz.md) |
| Telegram | Fuera del reintento | Fixture · lectura externa bloqueada | [Matriz anterior](cierre-sesiones-voz.md) |

## Checkpoints

| Ola | Aplicaciones | Promociones | Commit | Recibo |
|---|---:|---:|---|---|
| A | 4 | 0 | `ea55d5a` | [Recibo redactado](reintento-ola-a.json) |
| B | 6 | 0 | `c8cbfa5` | [Recibo redactado](reintento-ola-b.json) |
| C | 4 | 0 | `a78a70c` | [Recibo redactado](reintento-ola-c.json) |

La revisión automática rechazó abrir Salesforce Sandbox y Meta Apps por falta de autorización directa en el alcance vigente. La apertura de esas dos consolas requiere esa autorización antes de otra comprobación.
