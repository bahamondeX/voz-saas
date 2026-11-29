# Voz Studio · aceptación de 20 aplicaciones

La matriz maestra registra la evidencia vigente. [Matriz de 20 aplicaciones](aceptacion/proveedor-olas/matriz-maestra-20-voz-studio.md).

Cuatro aplicaciones tienen una lectura de proveedor acreditada desde Studio en los hitos anteriores. Las otras dieciséis tienen una demostración con fixtures y la lectura externa bloqueada. Los once casos incorporados o recuperados en este sprint se recorrieron en **Probar**, con la sesión OB Auth del propietario de Voz Lab. Las escrituras de esta aceptación se limitan a los recibos y borradores de la base local.

| Aplicación | Origen de la lectura | Operación observada | Propuesta o requisito pendiente | Recibo |
|---|---|---|---|---|
| HubSpot | Proveedor real | Contacto sintético por ID | Contacto verificado con lectura de contactos. | [hito-b](aceptacion/hito-b.json) |
| Zendesk | Proveedor real | Ticket de laboratorio #2 | Ticket verificado. | [hito-b](aceptacion/hito-b.json) |
| Slack | Proveedor real | Canal de prueba | Escalación local pendiente. | [hito-b](aceptacion/hito-b.json) |
| Shopify | Proveedor real | Pedido de prueba #1001 | Devolución local pendiente. | [shopify-pedido-1001](aceptacion/shopify-pedido-1001.json) |
| WhatsApp Business | Fixture · proveedor bloqueado | Estado de entrega de ejemplo | Plantilla local pendiente. Falta porfolio de laboratorio y evento de entrega verificable. | [fase-1b-meta](aceptacion/fase-1b-meta.json) · [fase-1b-shopify-whatsapp](aceptacion/fase-1b-shopify-whatsapp.json) |
| Stripe | Fixture · proveedor bloqueado | Factura abierta y pago pendiente de confirmación | Propuesta de enlace local. Falta clave restringida de prueba con factura y PaymentIntent del caso. | [catalogo-stripe](aceptacion/catalogo-stripe.json) |
| Salesforce | Fixture · proveedor bloqueado | Cuenta y oportunidad | Etapa, tarea y nota. Falta organización Developer Edition autorizada. | [fase-2-lote-2](aceptacion/fase-2-lote-2.json) |
| Pipedrive | Fixture · proveedor bloqueado | Prospecto exacto | Alta, etapa y actividad. Falta sandbox autorizado. | [fase-2-lote-2](aceptacion/fase-2-lote-2.json) |
| Intercom | Fixture · proveedor bloqueado | Contacto y conversación | Nota interna y derivación. Falta workspace de desarrollo autorizado. | [fase-2-lote-2](aceptacion/fase-2-lote-2.json) |
| Freshdesk | Fixture · proveedor bloqueado | Ticket abierto | Nuevo caso, categoría y equipo. Falta agente de pruebas con lectura. | [fase-2-lote-2](aceptacion/fase-2-lote-2.json) |
| Telegram | Fixture · proveedor bloqueado | Acuse explícito del botón de solicitud | Notificación local. Falta un callback auténtico preexistente y su fuente vinculada. El acuse del fixture acredita solo la pulsación simulada. | [catalogo-lote3](aceptacion/catalogo-lote3.json) |
| Calendly | Fixture · proveedor bloqueado | Cita activa y próximo horario UTC | Reserva o reprogramación. Faltan tipo de evento y cita fijados en una cuenta autorizada. | [catalogo-lote3](aceptacion/catalogo-lote3.json) |
| Zoom | Fixture · proveedor bloqueado | Reunión en espera, 15 min | Reunión de seguimiento y propuesta de enlace. Faltan reunión y anfitrión de prueba vinculados. | [catalogo-lote3](aceptacion/catalogo-lote3.json) |
| WooCommerce | Fixture · proveedor bloqueado | Pedido en proceso, 8 unidades del SKU | Incidencia o devolución. Falta tienda autorizada con pedido y producto identificados. | [catalogo-lote3](aceptacion/catalogo-lote3.json) |
| QuickBooks Online | Fixture · proveedor bloqueado | Factura de USD 80, saldo de USD 25 | Seguimiento de cobranza. Faltan empresa y factura del sandbox. | [catalogo-lote4](aceptacion/catalogo-lote4.json) |
| Notion | Fixture · proveedor bloqueado | Instrucción de la página de conocimiento | Nota de llamada y actualización local. Faltan página y página padre de prueba autorizadas. | [catalogo-lote4](aceptacion/catalogo-lote4.json) |
| Airtable | Fixture · proveedor bloqueado | 12 unidades y solicitud abierta vinculada | Alta o actualización. Faltan base, tablas y registros fijados. | [catalogo-lote4](aceptacion/catalogo-lote4.json) |
| Asana | Fixture · proveedor bloqueado | Proyecto en plazo y tarea pendiente | Tarea propuesta con responsable y fecha. Faltan proyecto y tarea de prueba autorizados. | [catalogo-lote4](aceptacion/catalogo-lote4.json) |
| Linear | Fixture · proveedor bloqueado | Una coincidencia exacta en curso | Escalación para la coincidencia. Falta equipo de prueba vinculado a la organización. | [catalogo-lote5](aceptacion/catalogo-lote5.json) |
| DocuSign | Fixture · proveedor bloqueado | Sobre en borrador y plantilla verificada en fixture | Sobre propuesto localmente. Faltan cuenta demo, sobre y plantilla de prueba. | [catalogo-lote5](aceptacion/catalogo-lote5.json) |

## Checkpoints del sprint

| Lote | Código probado | Sello | Casos pytest en el checkpoint | Typecheck y build | SHA-256 del recibo |
|---|---|---|---:|---|---|
| stripe | `716cd82` | `67b6021` | 9 | OK | `6e390d0ee73c57ae4755ac4c3c8b0d497dd71c3f9e40d1091ecda3f9c75327e4` |
| lote3 | `08c74ba` | `1304247` | 5 | OK | `c25ec64a7161f0eb397c5344dcba6e164fbf9337abe97f5e2cb4fcc44bd291de` |
| lote4 | `a72eaa0` | `637c7b6` | 14 | OK | `2afd1c8ece51c733e951750b8cd1f807373fbda842f8b3b19b57d5c11da8831b` |
| lote5 | `546b7b5` | `db3a0de` | 20 | OK | `08e764dd81c5b378011d11da77232172e7a962778bddd73b0ddc037be5550534` |

Las cifras de cada checkpoint son acumulativas dentro de su suite. La regresión final reúne **64 pruebas**: 9 de comercio, 17 del lote 2, 20 del catálogo y 18 de transporte HTTP simulado. Estas últimas comprueban método, destino y rechazo de permisos más amplios en nueve adaptadores. Linear usa POST exclusivamente para la consulta GraphQL fija.

La prueba negativa autentica un segundo workspace en SQLite desechable, usa la referencia de lectura de la sesión del propietario y cuenta las llamadas del transporte. Los once servicios nuevos o recuperados dieron **409 al consultar, 409 al preparar y cero llamadas**. Cada borrador lleva `pending_approval`, `sent=false` y `executed=false`. La repetición de la preparación devuelve el mismo borrador.

## Reproducir la demo

1. En el workspace de laboratorio del propietario, abrir **Probar**. Para Stripe, elegir **Pedidos, pagos y seguimiento**. Para los lotes 3–5, elegir **Consultas y seguimiento**.
2. Elegir un servicio y **Sandbox del proveedor**. Sin una concesión vinculada, la consulta queda bloqueada.
3. Cambiar a **Fixture sintético**, consultar y revisar la referencia y el resultado. Preparar el borrador y revisar el destino y los cambios. La pantalla indica **Borrador local · Pendiente de aprobación**.

## Alcance de proveedor

La inspección encontró cero pestañas de los once proveedores con un sandbox identificable y ninguna credencial vinculada en el inventario de Voz Lab para estos casos. El entorno tampoco exponía un MCP de esos proveedores autorizado para los objetos de prueba. Se utilizaron los adaptadores HTTP de lectura y fixtures locales. Telegram reproduce un callback de botón de la Bot API; integrar un evento real exige una fuente preexistente verificable.

El adaptador de WooCommerce admite tiendas de laboratorio alojadas bajo el patrón autorizado de WordPress.com. QuickBooks usa el host de sandbox, y DocuSign el host demo. Notion reutiliza el reconocimiento de títulos y la versión del conector existente. En los servicios con OAuth de alcance amplio, la implementación solo ofrece las operaciones de lectura enumeradas. No se ha verificado una concesión real para esos servicios.

Fuentes de los contratos de lectura. [Stripe facturas](https://docs.stripe.com/api/invoices/retrieve) · [Stripe pagos](https://docs.stripe.com/api/payment_intents/retrieve) · [Telegram](https://core.telegram.org/bots/api#callbackquery) · [Calendly](https://developer.calendly.com/docs/authentication/scopes) · [Zoom](https://developers.zoom.us/docs/api/meetings/) · [WooCommerce](https://woocommerce.github.io/woocommerce-rest-api-docs/) · [QuickBooks](https://developer.intuit.com/app/developer/qbo/docs/develop/sandboxes) · [Notion](https://developers.notion.com/reference/retrieve-a-page) · [Airtable](https://airtable.com/developers/web/api/get-record) · [Asana](https://developers.asana.com/reference/gettask) · [Linear](https://linear.app/developers/graphql) · [DocuSign](https://developers.docusign.com/docs/esign-rest-api/reference/envelopes/envelopes/get/).

**Demo** aprobada para estos recorridos con el origen que figura en la matriz. **Producción** pendiente de aceptación externa en los dieciséis casos con fixtures. El siguiente paso de menor alcance es vincular una credencial Stripe restringida de Modo Test a una factura y un PaymentIntent sintéticos ya existentes y repetir solo su lectura.
