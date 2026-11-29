# Ola 1 · acceso a proveedor

Studio compilado confirmó los seis bloqueos de sandbox. Los seis fixtures produjeron una lectura y un borrador local pendiente. En cada caso, el segundo workspace autenticado recibió 409 en consulta y preparación, con cero llamadas a proveedores. [Recibo de la ola](ola-1.json) · [Google Workspace y Gmail](olas-google-workspace.json).

| Aplicación | Paso observado | Acción para una lectura real |
|---|---|---|
| Stripe | Ruta de autenticación | Acceder al sandbox existente y vincular una clave restringida con lectura de factura y PaymentIntent sintéticos. [Página oficial](https://dashboard.stripe.com/test/dashboard) |
| Notion | Ruta de autenticación | Vincular una integración interna con Read content y acceso a la página Voz Lab y su página padre. [Página oficial](https://www.notion.so/developers/connections) |
| Linear | Ruta de autenticación | Vincular OAuth de lectura para la organización y equipo de prueba con una incidencia sintética por referencia. [Página oficial](https://linear.app/developers/oauth-2-0-authentication) |
| Airtable | Ruta de autenticación | Vincular PAT con data.records:read en la base Voz Lab y fijar tablas y registros sintéticos. [Página oficial](https://airtable.com/create/tokens) |
| Asana | Ruta de autenticación | Vincular OAuth projects:read y tasks:read de una cuenta aislada, con proyecto y tarea sintéticos. [Página oficial](https://app.asana.com/0/developer-console) |
| Telegram | Sin sesión activa ni callback auténtico de laboratorio identificado | Identificar bot y chat de pruebas propios con un CallbackQuery auténtico, preexistente y atribuible al caso. [Página oficial](https://core.telegram.org/bots/api#callbackquery) |

La comprobación con navegador de los seis casos usa un propietario sintético autenticado y un segundo usuario en la misma base desechable. Los recibos identifican por separado los pasos observados en la sesión de Voz Lab.
