# Aceptación de Shopify y WhatsApp Business

En **Probar → Pedidos y seguimiento**, selecciona el servicio y el origen del caso. Cada propuesta queda vinculada al recibo de consulta del mismo workspace durante quince minutos.

| Operación | Evidencia | Alcance |
|---|---|---|
| Consultar el pedido de Shopify | Recibo sellado en `3a27104`, pedido de prueba #1001 | Studio verificó la identidad sintética, la tienda de desarrollo, el permiso exclusivo `read_orders`, el ID, la etiqueta del caso y el estado de preparación `UNFULFILLED`. El artículo se configuró como no físico y el pedido indicaba «No se requiere envío». |
| Preparar la devolución | Borrador local vinculado al recibo anterior | Pendiente de aprobación, sin reembolso. |
| Preparar seguimiento de WhatsApp | En **Sandbox del proveedor**, consulta WhatsApp y elige **Preparar plantilla de seguimiento** | El borrador local queda disponible incluso cuando la consulta de estado está bloqueada. El recibo registra `pending_approval` y `sent=false`. |
| Consultar el estado de WhatsApp | El modo **Fixture sintético** muestra un ejemplo local. El modo **Sandbox del proveedor** indica que falta un evento verificable. | Para aceptar un evento de Meta hacen falta un origen verificable, la cuenta de prueba y su vínculo con el workspace. Un callback de prueba solo permite comprobar su procesamiento. La entrega a un teléfono sigue pendiente. |
| Aislamiento | Dos cuentas autenticadas en la API local, con el transporte saliente instrumentado | La segunda cuenta recibe HTTP 409 al consultar o preparar y genera cero solicitudes externas. |

La copia privada usa `STUDIO_RETAIL_LAB`, `ACCEPTANCE_ENVIRONMENT` y el inventario de servidor `ACCEPTANCE_RETAIL_JSON`. El inventario fija el workspace y, para Shopify, su dev store y el pedido. El backend de producción deshabilita las rutas de laboratorio. La implementación actual de WhatsApp prepara borradores locales y carece de un receptor de eventos Meta. La prueba negativa y los contratos se ejecutan con `pytest tests/test_retail_lab.py`.
