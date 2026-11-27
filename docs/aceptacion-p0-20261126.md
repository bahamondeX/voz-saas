# Recuperación P0: aceptación del 26 de noviembre de 2026

**Estado: P0 publicado y verificado en producción.** El acceso, preview con archivo, llamada gratuita, recarga y continuidad del mismo número pasaron con proveedores reales antes de publicar. El panel público es [VOZ](https://voz.oscarbahamonde.com/panel), Sites 20. La API usa el release `966b329e80d715c2bb71ec64eb0f825f4103ac1f`.

## Versión y aislamiento

La base solicitada es `79efba1`; se conserva su descendiente `e370744`, que implementa la continuidad del número. La recuperación añade procesadores de audio alojados en VOZ, diagnóstico de OB Auth sin datos sensibles, compatibilidad con el comercio ficticio oficial de Mercado Pago y límites totales de la beta. El estado previo era `71f1583` y Sites 19; no se publicaron los cambios hasta completar la aceptación real.

El laboratorio usó un cliente OB Auth exclusivo con un solo sujeto permitido, una base PostgreSQL separada y un frontend Nitro separado. La API aislada corrió en AWS; las claves centrales de los proveedores permanecieron en AWS. Los callbacks de laboratorio usaron HTTPS temporal. La campaña pública se activó únicamente después de la aprobación explícita de US$25.

## Resultados observados

| Recorrido | Evidencia real | Estado |
| --- | --- | --- |
| Identidad | Google → OB Auth → SDK Nitro → API → alta en PostgreSQL; perfil con correo verificado; recarga de página y segundo acceso conservan el espacio; logout seguido de `/api/v1/state` HTTP 401 | Verificado en laboratorio |
| Archivos | TXT ficticio convertido a Markdown de 392 caracteres y mostrado como listo | Verificado |
| Preview | Primer intento falló al cargar AudioWorklets. Tras servir los procesadores exactos del SDK desde el mismo origen, los siguientes previews conectaron. La CSP permanece intacta. El segundo preview terminó con 90 segundos y confirmó el precio del archivo. El tercero (`conv_0401m8cz9x0je538xm5e23kaynz9`) se concilió con 86 segundos; el proveedor confirma precio S/137.42, martes/jueves y horario 10–12. Agente publicado y número permanecieron intactos | Verificado con archivo; código literal no corroborado |
| Número | Compra mediante la interfaz, un número US Local terminado en 7411, asociado a la subcuenta y espacio del laboratorio. Después de agotar la prueba sigue en `retaining`, con idénticos SID, E.164, subcuenta y agente | Verificado antes de recarga |
| Llamada | La originación sintética fue rechazada por Twilio 21216. El propietario realizó una llamada entrante real: Twilio y ElevenLabs registran 180 segundos, liquidación única y cuota gratuita agotada. Se corroboran precio y días del archivo | Verificado |
| Recarga | Checkout Pro Sandbox, comprador y vendedor ficticios oficiales; pago aprobado `191838648022` por PEN 20. Notificación firmada recibida con HTTP 200 y repetida con HTTP 200; exactamente un movimiento de acreditación | Verificado, sin dinero real |
| Continuidad | El número original conserva E.164, SID, subcuenta y agente; estado `paid`, baja promocional cancelada y renovación al término del período ya cubierto. El conciliador no lo liberó. Primera llamada pagada: 179 segundos y cargo único S/1.52. Segunda llamada pagada `CA3a2e035cf678ec2259139f6442507e52`: reinicio de la API del laboratorio a los 28 segundos, Twilio confirmó `in-progress` antes del reinicio; conversación y corte continuaron. Twilio y ElevenLabs registran 180 segundos, un cargo S/1.52 y saldo final S/16.96 | Verificado, incluido reinicio durante llamada activa |

Hubo dos errores transitorios de validación OB Auth durante la primera carga. El tercer intento cargó el archivo y los siguientes accesos funcionaron. Se añadió un registro del tipo de excepción y estado HTTP, sin cookies, cuerpos ni URLs de excepciones. No se atribuye una causa no demostrada a esos errores.

## Corrección de audio

La configuración Nuxt copia durante la compilación los AudioWorklets de la versión instalada de `@elevenlabs/client` y el remuestreador `@alexanderolsen/libsamplerate-js@2.1.2`. Sus URLs contienen el hash del contenido; las rutas se entregan al SDK mediante configuración pública. Se comprobó que los tres recursos responden como JavaScript y que sus bytes coinciden con los paquetes instalados.

No se añadieron `blob:`, `data:` ni `wasm-unsafe-eval` a `script-src`. La revisión automática rechazó ampliar la CSP; el cambio no se ejecutó. La posterior conexión con la alternativa de mismo origen dejó innecesaria esa solicitud de aprobación.

## Presupuesto y validación

El usuario autorizó un máximo total de US$5 para el número y consumo de laboratorio. La asignación conservadora queda en US$3.25 de bienvenida, US$0.75 de preview y US$1 de reserva para pruebas restantes. No equivale a gasto facturado. El primer preview se concilió con el proveedor: 3 segundos y reserva calculada de US$0.06. La tarifa observada de un número US Local fue US$1.15/mes. El segundo preview quedó liquidado con 90 segundos y US$0.35 de presupuesto calculado. El total calculado de ambos previews es US$0.41; no es una factura del proveedor. No se efectuaron recargas con dinero real.

La batería completa actual pasó con **72 pruebas y una omisión**. Después del diagnóstico y arreglo de audio pasaron también seis pruebas del Worker, comprobación de tipos y compilaciones Nitro/estática. Las dos comprobaciones nuevas verifican el límite total de previews frente a concurrencia, sesiones parciales y cambios de día.

## Beta pública autorizada

El propietario autorizó hasta **US$25** para la beta inicial: cinco concesiones telefónicas de hasta tres minutos y diez intentos totales de preview de hasta 90 segundos. La asignación conservadora es US$16.25 para concesiones y US$3.50 para previews; los US$5.25 restantes son reserva, no saldo de clientes. La campaña no se amplía automáticamente. El presupuesto de US$5 del laboratorio permanece separado.

`WELCOME_BUDGET_COST_CENTS=1625` y un costo reservado de 325 por concesión limitan la campaña a cinco altas. `PREVIEW_TOTAL_SESSION_LIMIT=10` limita intentos de por vida en la base de producción, incluidos fallidos, parciales y vencidos; el bloqueo global de admisión evita reservas simultáneas por encima del tope. El presupuesto de preview es 350 y el máximo por espacio 35. Al agotarse el tope, el estado y el endpoint informan que terminó la cuota de la beta; cambiar de día no la restablece. El envío o compra de herramientas externas conserva sus consentimientos independientes.

## Particularidad del entorno oficial de Mercado Pago

Mercado Pago creó la aplicación ficticia `1504483295456530`, distinta de VOZ SaaS principal (`3608817058620600`). El vendedor de pruebas proporciona un token `APP_USR` y sus pagos ficticios indican `live_mode=true`, aun cuando se usa el checkout Sandbox. La API consulta `/users/me` al arrancar y exige el atributo `test_user`, el collector exacto configurado y `ACCEPTANCE_ENVIRONMENT=true` antes de admitir `MERCADO_PAGO_TEST_ACCOUNT=true`. Este indicador elige la URL Sandbox y presenta el entorno como prueba; no elimina las comprobaciones de importe, moneda, collector ni `live_mode` del pago. En producción permanece desactivado.

La firma de la aplicación ficticia quedó guardada exclusivamente en AWS y permitió verificar la entrega normal del pago y su repetición. No se aplicó saldo manualmente. La firma de la aplicación principal es independiente: el propietario informó que la restableció y autorizó actualizarla en AWS. Después de su verificación de identidad, se leyó la firma desde Webhooks de la aplicación principal y se comparó de forma privada con el archivo de AWS y la API en ejecución: los tres valores ya coincidían. No fue necesario modificar archivos ni reiniciar producción. No copiar la firma ficticia a producción. La imagen productiva se mantuvo en `aefdebff48cd…`; `/health` respondió HTTP 200.

## Cierre de aceptación y publicación

1. Preview con archivo verificado: el tercer preview quedó conciliado automáticamente y el proveedor corrobora precio, días y horario. Se mantiene sin afirmar el código literal porque la búsqueda exacta no lo corroboró; no equivale a afirmar que el agente lo pronunció mal. Conservar solo indicadores y huellas. El archivo fue eliminado del borrador desde el navegador a las 17:35:59 (Lima); se preservó ese cambio del usuario.
2. La llamada gratuita entrante y liquidación de 180 segundos pasaron. Durante la llamada pagada de continuidad, verificar también recuperación del control de corte tras reinicio.
3. Firma principal comparada con AWS y API en ejecución: coincide. El pago ficticio y la acreditación única ya están verificados. Una lectura de la pantalla de credenciales incluyó accidentalmente el Access Token en el registro de herramientas; se informó al propietario, quien decidió renovarlo después. No se copió el valor a este documento ni a archivos locales ni se cambió esa credencial.
4. Continuidad y reinicio verificados: llamada creada a las 18:56:21 de Lima; reinicio 18:56:49–18:56:57 de `voz-p0-lab-api` exclusivamente. El observador terminó después de un solo reinicio. Los datos de corte, proveedor y cargo están en `/opt/voz-lab-p0/evidence/restarted-call-proof.json`; los tiempos, en `restart-during-call.json`. Producción respondió HTTP 200 durante la prueba. El primer observador anterior no realizó ningún reinicio.
5. Se restauró una copia privada del respaldo en AWS y se probó la migración: 30 tablas iniciales, 40 después, registros anteriores intactos y ninguna columna del modelo ausente. La copia se eliminó al terminar. Se refrescó el respaldo inmediatamente antes del corte y se publicó la API compatible, su conciliador y Sites 20.

## Comprobaciones públicas y operación

- Dos accesos reales por OB Auth devolvieron la misma cuenta y el perfil mostró «Correo confirmado por OB Auth». Tras salir, el navegador recibió el requerimiento de iniciar sesión; la solicitud anónima con curl devolvió HTTP 401.
- Se consultó inventario real: 20 números iniciales y 30 tras cargar más; no se compraron números en producción durante el smoke. Las tarifas observadas fueron S/6.60 mensuales y S/0.4992 por minuto para US Local.
- Se comprobó el catálogo disponible de la cuenta, las pantallas de archivos y el acceso al preview antes de comprar número o saldo. La conversación por micrófono con archivo fue la aceptación real del laboratorio descrita arriba; no se afirma una segunda conversación pública que no se realizó.
- Los tres AudioWorklets del dominio público respondieron y sus bytes coincidieron con la compilación. La CSP permaneció sin cambios. El conciliador compatible terminó con código 0 y los servicios públicos quedaron saludables.
- Se conservaron las dos cuentas, dos espacios y dos conexiones anteriores. No había números ni movimientos de saldo productivos antes del corte; no se modificó el número Twilio externo del propietario. Los secretos centrales y la imagen del servicio Nitro de autenticación se conservaron.

La imagen API final es `sha256:94a9b9155c8008a1a9d9ceea8ef421c0510d5288062d70089295404b021e5513`. Se compararon sus 35 módulos con el release sin diferencias. Es la imagen aceptada por la llamada real, más los dos módulos que añaden el tope de previews, cubiertos por las 72 pruebas. El frontend de Sites 20 proviene de `8b0779cdff93969c318dda6ed43624dc5c27064e`; mantiene el historial separado de Sites y el mismo frontend aceptado. Los cambios posteriores de cuotas son solo de backend y documentación.

Respaldo privado: `/opt/voz/backups/p0-cutover-1795739129`. Incluye PostgreSQL validado, configuraciones, imágenes anteriores y evidencia de aceptación. El manifiesto vigente es `/opt/voz/.release.json`. El cron `/etc/cron.d/voz-metering` ejecuta `voz.jobs` en la API compatible bajo el bloqueo original.

La revisión automática bloqueó guardar un script de reversión porque interpretó que modificaría la beta y reiniciaría servicios inmediatamente. No se ejecutó rollback. La reversión permanece documentada en `operacion-p0.md`: detener nuevas concesiones, conservar la API y el conciliador compatibles y, si corresponde, volver al frontend Sites 19. Su ID es `appgprj_6af62bdd3f548191813cb76be1db913f~appgver_06c8ecc6a69481918c0aa00ee8b68f1d`. No restaurar la base sobre pagos o números nuevos ni reactivar un cron incompatible.

## Retiro del laboratorio y límites

Tras la aceptación, se verificaron inmediatamente el SID, E.164 y subcuenta del número desechable terminado en 7411 y la ausencia de llamadas activas. Se liberó exclusivamente ese número con la autorización del propietario: DELETE HTTP 204 y ausencia posterior con el código oficial 20404. Se conservaron sus movimientos y evidencia; no se tocó ningún número de cliente.

El cliente OAuth temporal `ob-voz-p0-20261126` quedó desactivado condicionalmente por su aplicación y callback exactos. El respaldo privado del laboratorio se validó en AWS. Se retiraron la API aislada, su cron de baja y sus copias de secretos. El servidor conserva el swap de apoyo porque retirarlo reduciría el margen de memoria; no se forzó su desactivación ni se amplió el plan Lightsail.

La prueba de Mercado Pago usó dinero ficticio; no demuestra un pago con dinero real. La renovación del Access Token queda pendiente por decisión del propietario. Las aplicaciones todavía pendientes y la aprobación administrativa de Microsoft no se presentan como integraciones aceptadas por este P0.

## Referencias

- [ElevenLabs: AudioWorklets con CSP estricta](https://github.com/elevenlabs/packages/blob/main/packages/client/README.md)
- [Twilio: código 21216](https://www.twilio.com/docs/api/errors/21216)
- [Mercado Pago: compras de prueba oficiales](https://www.mercadopago.com.pe/developers/es/docs/checkout-pro-preferences/integration-test/test-purchases)
