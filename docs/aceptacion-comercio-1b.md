# Comercio en Voz Lab

En **Probar → Pedidos, pagos y seguimiento**, elige el servicio y el origen. Con el fixture de Shopify, introduce la prueba sintética que indica el formulario. Una prueba incorrecta bloquea el pedido y su devolución. Consulta Stripe y revisa la propuesta local de enlace. En WhatsApp el evento sintético pertenece a un mensaje anterior del fixture. La plantilla nueva permanece pendiente de aprobación. Cada propuesta se vincula al recibo de su consulta durante quince minutos.

## Acceso de laboratorio

Habilitar `STUDIO_RETAIL_LAB` y `ACCEPTANCE_ENVIRONMENT` solo en la copia de aceptación. Inyectar `ACCEPTANCE_RETAIL_JSON` desde el almacén privado del operador. El campo obligatorio `workspace` identifica al propietario. Los campos opcionales `shopify` y `stripe` siguen los modelos del módulo `retail_connectors`. Con solo el workspace se puede ensayar el recorrido completo con fixtures. El entorno de producción devuelve 404.

| Servicio | Acceso requerido para la lectura real | Operación |
|---|---|---|
| Shopify | Dev store verificada, permiso exclusivo `read_orders`, un pedido de prueba vinculado al cliente sintético mediante etiqueta y una prueba aleatoria privada con vencimiento entregada fuera de Studio | Primero se valida la prueba del cliente. La API comprueba dominio, plan de desarrollo y scopes antes de leer el pedido fijado. Solo se muestra su estado de envío. [ShopPlan](https://shopify.dev/docs/api/admin-graphql/latest/objects/ShopPlan) |
| Stripe | Clave restringida `rk_test_` del sandbox con lectura de facturas y PaymentIntents. Fijar los dos IDs sintéticos y el mismo valor de `metadata.voz_lab_case` en ambos | Dos GET comprueban los IDs, el caso y `livemode=false`. La propuesta queda local. [API de facturas](https://docs.stripe.com/api/invoices/retrieve) · [API de pagos](https://docs.stripe.com/api/payment_intents/retrieve) |
| WhatsApp | El fixture local reproduce un estado de webhook de Meta | La entrega real queda bloqueada mientras no haya un evento verificable. Se puede preparar la plantilla aunque falte el estado de entrega. [WhatsApp Business Platform](https://developers.facebook.com/documentation/business-messaging/whatsapp/overview/) |

La API de Shopify permite fijar un pedido sin solicitar los datos personales requeridos por su MCP de cuentas de cliente. En Stripe, los GET por ID evitan listar otras facturas o pagos. Ninguna propuesta puede ejecutarse desde estas rutas. Para reproducir los contratos, ejecutar `pytest tests/test_retail_lab.py` desde el backend.
