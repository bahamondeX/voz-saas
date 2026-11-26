# VOZ: plan por consumo y cobros

- Números: Twilio US Local, precio vigente consultado al buscar y revalidado al comprar, más US$0.50 mensuales de gestión. Primer mes reservado antes de comprar; siguientes meses a partir del aniversario de adquisición.
- Agente y telefonía entrante US: costo de diseño configurable de US$0.10 + US$0.0085 por minuto, más recargo de 15%. Tarifa comercial resultante US$0.1248/min. Estos son supuestos comerciales, no costos efectivos de una factura. Revisar contra el plan de ElevenLabs, LLM elegido, impuestos y cargo efectivo de Twilio antes de escalar.
- Se cobra por segundos y se redondea el total de cada llamada al centavo superior. No se cobran conversaciones anteriores a USAGE_BILLING_START ni pruebas web. Cada cargo lleva identificador de conversación único.
- Conciliación mediante webhook firmado y consulta autenticada a ElevenLabs cada minuto; el saldo no constituye un bloqueo de gasto en tiempo real. Los alquileres continúan mientras se conserve el número. Solicitar liberación a VOZ; no hay autoservicio de liberación en esta versión.
- Plan prepago sin cuota fija por agente. Los paquetes de Mercado Pago especifican precio en PEN y crédito de servicio en USD; la relación es comercial y explícita, no una cotización del mercado cambiario. No es dinero retirable ni transferible.
- Checkout Pro alojado; las tarjetas nunca pasan por VOZ. El retorno del navegador no acredita saldo: solo el webhook firmado más verificación independiente del pago, comercio, entorno, moneda e importe.
- Primer pago aprobado activa el espacio. Notificaciones duplicadas no duplican crédito. Reembolsos y contracargos revierten saldo.
- Credenciales únicamente en /opt/voz/deploy/.env con permisos 600. Nunca en Git, interfaz ni navegador del cliente.

## Puesta en marcha

1. Configurar una aplicación de Mercado Pago Perú, Checkout Pro.
2. Activar credenciales de producción y establecer MERCADO_PAGO_ACCESS_TOKEN, MERCADO_PAGO_COLLECTOR_ID y MERCADO_PAGO_LIVE_MODE=true.
3. Configurar webhook de pagos: https://api.voz.oscarbahamonde.com/api/v1/hooks/mercadopago. Guardar la firma en MERCADO_PAGO_WEBHOOK_SECRET.
4. Configurar BILLING_CATALOG_JSON y PAYMENTS_ENABLED=true solo después de verificar el comercio y completar prueba real autorizada.
5. USAGE_BILLING_START debe corresponder al lanzamiento; USAGE_BILLING_ENABLED=true activa conciliación y alquileres. Instalar deploy/voz-metering.cron en /etc/cron.d/voz-metering.

## Google

Cliente OAuth web: callbacks google, google-link, calendar y gmail bajo https://voz.oscarbahamonde.com/api/v1/oauth/{provider}/callback.
Calendar requiere Calendar API y scopes calendar.events, calendar.freebusy; Gmail requiere Gmail API y gmail.send. La conexión se guarda solo si Google concede todos los scopes operativos. En modo Testing añadir usuarios de prueba y prever caducidad del refresh token de Google a los siete días para scopes sensibles. El acceso público a scopes sensibles puede requerir verificación de Google, política de privacidad y dominio validado.

## Referencias oficiales consultadas

- https://developers.google.com/identity/protocols/oauth2 (caducidad en Testing)
- https://elevenlabs.io/docs/api-reference/voices/search (catálogo paginado)
- https://elevenlabs.io/docs/eleven-creative/voices/voice-library (clonación profesional en biblioteca)
- https://elevenlabs.io/docs/eleven-agents/workflows/post-call-webhooks (datos y firma de llamadas)
- https://www.twilio.com/en-us/voice/pricing/us (telefonía US)
- https://www.mercadopago.com.pe/developers/es/docs/checkout-pro/landing (checkout alojado)
