# Recuperación P0: aceptación del 26 de noviembre de 2026

**Estado: aceptación técnica P0 completada en laboratorio; candidata todavía sin publicar.** El acceso, preview con archivo, llamada gratuita, recarga y continuidad del mismo número pasaron con proveedores reales. La activación pública requiere respaldo fresco, publicación compatible y un presupuesto de campaña autorizado.

## Versión y aislamiento

La base solicitada es `79efba1`; se conserva su descendiente `e370744`, que implementa la continuidad del número. La recuperación de esta sesión añade procesadores de audio alojados en VOZ y diagnóstico de OB Auth sin datos sensibles. Producción conserva el manifiesto `71f1583` y Sites 19. La salud pública de la API respondió correctamente.

El laboratorio usa un cliente OB Auth exclusivo con un solo sujeto permitido, una base PostgreSQL separada y un frontend Nitro separado. La API aislada corre en AWS; las claves de los proveedores permanecen en AWS. Los callbacks de laboratorio usan HTTPS temporal. La campaña pública permanece desactivada.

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

## Acciones pendientes antes de publicar

1. Preview con archivo verificado: el tercer preview quedó conciliado automáticamente y el proveedor corrobora precio, días y horario. Se mantiene sin afirmar el código literal porque la búsqueda exacta no lo corroboró; no equivale a afirmar que el agente lo pronunció mal. Conservar solo indicadores y huellas. El archivo fue eliminado del borrador desde el navegador a las 17:35:59 (Lima); se preservó ese cambio del usuario.
2. La llamada gratuita entrante y liquidación de 180 segundos pasaron. Durante la llamada pagada de continuidad, verificar también recuperación del control de corte tras reinicio.
3. Firma principal comparada con AWS y API en ejecución: coincide. El pago ficticio y la acreditación única ya están verificados. Una lectura de la pantalla de credenciales incluyó accidentalmente el Access Token en el registro de herramientas; se informó al propietario, quien decidió renovarlo después. No se copió el valor a este documento ni a archivos locales ni se cambió esa credencial.
4. Continuidad y reinicio verificados: llamada creada a las 18:56:21 de Lima; reinicio 18:56:49–18:56:57 de `voz-p0-lab-api` exclusivamente. El observador terminó después de un solo reinicio. Los datos de corte, proveedor y cargo están en `/opt/voz-lab-p0/evidence/restarted-call-proof.json`; los tiempos, en `restart-during-call.json`. Producción respondió HTTP 200 durante la prueba. El primer observador anterior no realizó ningún reinicio.
5. Refrescar el respaldo y publicar únicamente si los resultados anteriores están documentados; seguir `operacion-p0.md` para despliegue y rollback compatibles.

La revisión automática rechazó inicialmente una baja futura sin autorización expresa. El propietario autorizó después liberar exclusivamente el número desechable terminado en 7411 al concluir o dentro de siete días. Se instaló entonces el guard de baja restringido a ese E.164, SID y subcuenta; no se ha liberado mientras se verifica la continuidad. No liberar números de clientes ni recursos no identificados como laboratorio. El servidor conserva swap temporal y contenedores aislados durante la aceptación; retirar esos recursos después de las pruebas sin afectar producción.

## Referencias

- [ElevenLabs: AudioWorklets con CSP estricta](https://github.com/elevenlabs/packages/blob/main/packages/client/README.md)
- [Twilio: código 21216](https://www.twilio.com/docs/api/errors/21216)
- [Mercado Pago: compras de prueba oficiales](https://www.mercadopago.com.pe/developers/es/docs/checkout-pro-preferences/integration-test/test-purchases)
