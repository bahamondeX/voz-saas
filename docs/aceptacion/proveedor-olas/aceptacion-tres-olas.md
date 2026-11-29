# Voz Studio · aceptación de proveedores

Las tres olas terminaron con **cero lecturas nuevas verificadas en proveedor**. Las cuatro lecturas reales acreditadas previamente conservan su evidencia. Las otras dieciséis aplicaciones mostraron un resultado de fixture y un borrador local pendiente de aprobación desde Studio compilado con autenticación de laboratorio.

Los dos endpoints de cada aplicación devolvieron **409** al segundo workspace, con **cero llamadas a proveedores**. Cada borrador registró `pending_approval`, `sent=false` y `executed=false`. [Matriz base y escenarios](../../catalogo-20-aceptacion.md).

## Matriz y desbloqueos

| Aplicación | Ola | Estado desde Studio | Acción concreta para acceder a proveedor |
|---|---:|---|---|
| HubSpot | Previa | Proveedor real · Completada | [Recibo previo](../hito-b.json) |
| Zendesk | Previa | Proveedor real · Completada | [Recibo previo](../hito-b.json) |
| Slack | Previa | Proveedor real · Completada | [Recibo previo](../hito-b.json) |
| Shopify | Previa | Proveedor real · Completada | [Recibo previo](../shopify-pedido-1001.json) |
| Stripe | 1 | Fixture · proveedor bloqueado. Ruta de autenticación. | Acceder al sandbox existente y vincular una clave restringida con lectura de factura y PaymentIntent sintéticos. [Página oficial](https://dashboard.stripe.com/test/dashboard) |
| Notion | 1 | Fixture · proveedor bloqueado. Ruta de autenticación. | Vincular una integración interna con Read content y acceso a la página Voz Lab y su página padre. [Página oficial](https://www.notion.so/developers/connections) |
| Linear | 1 | Fixture · proveedor bloqueado. Ruta de autenticación. | Vincular OAuth de lectura para la organización y equipo de prueba con una incidencia sintética por referencia. [Página oficial](https://linear.app/developers/oauth-2-0-authentication) |
| Airtable | 1 | Fixture · proveedor bloqueado. Ruta de autenticación. | Vincular PAT con data.records:read en la base Voz Lab y fijar tablas y registros sintéticos. [Página oficial](https://airtable.com/create/tokens) |
| Asana | 1 | Fixture · proveedor bloqueado. Ruta de autenticación. | Vincular OAuth projects:read y tasks:read de una cuenta aislada, con proyecto y tarea sintéticos. [Página oficial](https://app.asana.com/0/developer-console) |
| Telegram | 1 | Fixture · proveedor bloqueado. Sin sesión activa de laboratorio en las pestañas. | Identificar bot y chat de pruebas propios con un CallbackQuery auténtico, preexistente y atribuible al caso. [Página oficial](https://core.telegram.org/bots/api#callbackquery) |
| Calendly | 2 | Fixture · proveedor bloqueado. Sin indicador de una sesión de laboratorio. | Vincular scheduled_events:read y event_types:read a un tipo de evento y una cita sintética fijados. [Página oficial](https://developer.calendly.com/docs/authentication/scopes) |
| Zoom | 2 | Fixture · proveedor bloqueado. Sin indicador de una sesión de laboratorio. | Vincular meeting:read:meeting a la cuenta de un anfitrión de pruebas y su reunión sintética. [Página oficial](https://marketplace.zoom.us/) |
| WooCommerce | 2 | Fixture · proveedor bloqueado. Ruta de autenticación. | Vincular una clave Read de la tienda de laboratorio y fijar un pedido y producto sintéticos. [Página oficial](https://woocommerce.com/document/woocommerce-rest-api/) |
| Pipedrive | 2 | Fixture · proveedor bloqueado. Ruta de autenticación. | Vincular un entorno de desarrollo con leads:read y un prospecto sintético con referencia exacta. [Página oficial](https://pipedrive.readme.io/docs/developer-sandbox-account) |
| Freshdesk | 2 | Fixture · proveedor bloqueado. Sin indicador de una sesión de laboratorio. | Identificar una cuenta de prueba y un agente limitado a lectura de tickets, con ticket sintético fijado. [Página oficial](https://developers.freshworks.com/docs/getting-started/freshdesk/developer-subscription/) |
| Intercom | 2 | Fixture · proveedor bloqueado. Ruta de autenticación. | Vincular un workspace de desarrollo con lectura de contactos y conversaciones sintéticos relacionados. [Página oficial](https://www.intercom.com/signup/developer) |
| Salesforce | 3 | Fixture · proveedor bloqueado. Ruta de autenticación. | Vincular sandbox con MCP de lectura autorizado, o Developer Edition con rol lector y cuenta y oportunidad sintéticas. [Página oficial](https://test.salesforce.com/) |
| QuickBooks Online | 3 | Fixture · proveedor bloqueado. Ruta de autenticación. | Vincular la empresa sandbox y una factura sintética con un grant de contabilidad aislado. [Página oficial](https://developer.intuit.com/app/developer/qbo/docs/develop/sandboxes) |
| DocuSign | 3 | Fixture · proveedor bloqueado. Ruta de autenticación. | Vincular el grant signature de la cuenta demo autorizada y fijar sobre y plantilla sintéticos. [Página oficial](https://account-d.docusign.com/) |
| WhatsApp Business | 3 | Fixture · proveedor bloqueado. Sin indicador de una sesión de laboratorio. | Identificar el porfolio y la app de laboratorio, con un evento auténtico preexistente y verificable del número de prueba. [Página oficial](https://developers.facebook.com/apps/) |

## Google Workspace

Los 28 recibos de `e9b64d6` y el recibo del borrador MCP probado en `ecf2e29` están en la ascendencia de `0de56f8`, con SHA-256 coincidente. El calendario quedó libre en ambas ventanas al finalizar la prueba anterior y conserva el mismo ID durante reserva, reprogramación y limpieza. Drive y Docs confirmaron los archivos sintéticos autorizados. Sheets registró una fila y la releyó. Tasks y Meet quedaron fuera de las operaciones aceptadas.

El recibo de Gmail acredita un solo borrador, releído por el mismo ID, en el mismo hilo y para el destinatario previsto. Consta `DRAFT=true`, `SENT=false` y `sent=false`. La frontera MCP admite `create_draft` y `get_draft` con aprobación puntual. El control de concurrencia pasó con respuestas de Google simuladas en PostgreSQL local. [Cotejo y casos exactos](olas-google-workspace.json).

## Checkpoints

| Ola | Fixtures autenticados | Promociones | Commit local | SHA-256 |
|---|---:|---:|---|---|
| 1 | 6 | 0 | `dfff837` | [Recibo](ola-1.json) · `64cffbd4caac3d1337ced667a156ee852bfe7295962a6e9e0788813bfcaa14ca` |
| 2 | 6 | 0 | `3f40a96` | [Recibo](ola-2.json) · `cdde21a007a5cbd7f709333018592bd559c7e10e5fef19bd3222ba125aab6d27` |
| 3 | 4 | 0 | `d549d00` | [Recibo](ola-3.json) · `f41fdba056f89adf9e73ff2e060abd9b82a9ae85de923a32668e0b5828cf9a34` |

El código probado fue `0de56f8`. Pasaron 127 pruebas con SQLite y la prueba de concurrencia de Gmail por separado con PostgreSQL. Ruff, typecheck, build y los recorridos de las tres olas en Playwright pasaron.

**Demo aprobada** con los orígenes de la matriz. **Producción pendiente** para las dieciséis aplicaciones que necesitan una lectura externa verificada. La siguiente acción es habilitar el acceso al sandbox existente de Stripe en Modo Test y vincular la clave restringida de lectura a la factura y al PaymentIntent de prueba.
