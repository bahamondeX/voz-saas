# Cobros y números por cliente

Actualizado: 12 de noviembre de 2026. Código de piloto; no se han cobrado pagos reales.

## Propiedad y provisión

El cliente es el espacio (`Workspace`). Cada `Number` tiene `workspace_id`, SID de Twilio, número E.164, identificador de ElevenLabs, estado y alquiler mensual en centavos USD. La búsqueda crea cotizaciones con vencimiento, asociadas al cliente autenticado. La compra confirma el precio, reserva saldo, crea/reutiliza la subcuenta de Twilio del cliente, compra el número y persiste su asignación antes de conectarlo al agente. El navegador no decide el cliente ni recibe las claves de los proveedores. Las pruebas comprueban que otro cliente no ve ni adquiere su cotización y que el número persiste con su propietario.

Crear la instancia de AWS es un paso de infraestructura. No compra un número ni activa una cuota telefónica. La compra del número sigue incluida en el producto y se ejecuta desde el panel, después de que el cliente confirme el precio y disponga de saldo. Las subcuentas se facturan a la cuenta principal de VOZ.

## Recomendación: Mercado Pago Checkout Pro

Para un primer piloto peruano, usar el checkout alojado de Mercado Pago: el usuario paga en su página y VOZ recibe notificaciones verificables. No almacenar datos de tarjetas. Esta integración es para cobrar el servicio de VOZ, no un marketplace que reparta dinero a terceros.

El código implementa pagos únicos para recargar saldo. Mercado Pago también documenta suscripciones, pero el flujo de autorización recurrente, cobros de renovación, cancelación y conciliación todavía no está implementado. No anunciar una suscripción automática hasta completarlo.

## Importe y saldo

El catálogo lo establece el administrador en `BILLING_CATALOG_JSON`: lista de objetos con `sku`, `title`, `priceCents` (precio final en centavos PEN) y `creditCents` (saldo de servicio en centavos USD). Por defecto está vacío; no hay un precio comercial ni tipo de cambio inventado. Definir precios que contemplen comisiones, impuestos y margen. La pantalla muestra ambos importes antes de ir al checkout. El saldo de servicio no es dinero retirable ni un saldo bancario.

Las órdenes y los pagos están en `billing_orders` y `billing_payments`, ligados al mismo `workspace_id`. Precio y saldo quedan fijados al crear la orden. Cambiar el catálogo no modifica órdenes ya creadas. El precio enviado desde el navegador se rechaza: solo se admite el SKU y un identificador de solicitud.

## Activación

1. Contar con cuenta de vendedor peruana habilitada y aplicación propia en Mercado Pago. No enviar claves por chat ni pedirlas al cliente de VOZ.
2. En el servidor, configurar `MERCADO_PAGO_ACCESS_TOKEN`, `MERCADO_PAGO_WEBHOOK_SECRET` y `MERCADO_PAGO_COLLECTOR_ID`; usar credenciales y comercio de prueba primero. `MERCADO_PAGO_LIVE_MODE=false` selecciona la URL sandbox y exige pagos con ese entorno.
3. Registrar solo notificaciones del tópico **payment**, con firma Webhooks, en `https://api.voz.oscarbahamonde.com/api/v1/hooks/mercadopago`. No usar IPN. Tanto `API_URL` como `APP_URL` deben ser HTTPS.
4. Configurar el catálogo aprobado; habilitar `PAYMENTS_ENABLED=true` para un espacio ya activado y con proveedores de voz/telefonía configurados. Conservar el registro público cerrado durante el piloto.
5. Probar un pago aprobado, pendiente, rechazado, notificación repetida y devolución con cuentas de prueba. Verificar orden, pago y saldo en PostgreSQL. Las pruebas locales usan SQLite y respuestas simuladas, no acreditan funcionamiento de la cuenta real ni concurrencia de PostgreSQL.
6. Al pasar a producción, usar las credenciales, secreto de firma y collector ID del comercio real, `MERCADO_PAGO_LIVE_MODE=true`, confirmar sus tarifas vigentes y realizar una compra controlada autorizada.

## Verificación y recuperación

La vuelta del navegador a `/panel?billing=success` no acredita saldo. El webhook valida HMAC-SHA256 sobre ID, request-id y timestamp, admite timestamp en segundos o milisegundos y consulta el pago por API con el token del servidor. Comprueba ID, comercio, entorno, moneda, importe y referencia de la orden; solo un pago aprobado puede acreditar saldo. La confirmación puede tardar: el usuario puede actualizar su historial.

Cada orden se bloquea durante la conciliación en PostgreSQL. El ID de pago es único, y las actualizaciones del saldo usan operaciones atómicas. Repeticiones no duplican el saldo. Si existe un segundo pago real para la misma orden, queda `duplicate_review` y requiere devolución/revisión administrativa; no se devuelve automáticamente. La orden se guarda antes de crear la preferencia: ante respuesta incierta, no se repite automáticamente la operación con el mismo ID. Revisar el proveedor antes de reiniciarla. La pantalla permite retomar un checkout vigente.

Las devoluciones verificadas reducen el crédito proporcionalmente, redondeando hacia arriba en centavos; un contracargo o devolución total revierte todo el crédito. Las reversiones son acumulativas: una notificación antigua no repone crédito devuelto. Si ese saldo ya se gastó, puede quedar negativo y bloquear nuevas compras de números por saldo insuficiente. Esto no cancela automáticamente llamadas ni libera números existentes: la suspensión del servicio, control de minutos, facturación mensual, conciliación periódica y alertas de disputa siguen pendientes. No usar este piloto como venta masiva sin completar esos controles.

## Fuentes oficiales

- [Mercado Pago: Checkout Pro vía Preferences API](https://www.mercadopago.com.pe/developers/es/docs/checkout-pro-preferences/overview).
- [Crear preferencia](https://www.mercadopago.com.pe/developers/es/reference/online-payments/checkout-pro-preferences/create-preference/post).
- [Notificaciones y firma](https://www.mercadopago.com.pe/developers/es/docs/checkout-pro-preferences/payment-notifications).
- [Suscripciones](https://www.mercadopago.com.pe/developers/es/docs/subscriptions/overview).
- [Tarifas del checkout](https://www.mercadopago.com.pe/herramientas-para-vender/check-out).
- [Planes de Lightsail](https://aws.amazon.com/lightsail/pricing/).
