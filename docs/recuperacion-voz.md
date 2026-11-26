# Recuperación de VOZ

Candidata del 26 de noviembre de 2026. Los recorridos A, B y C requieren aceptación con cuentas de laboratorio antes de promoverla al dominio público. Consulta la [guía operativa P0](operacion-p0.md). El panel abre en **Mi agente**. Allí se elige un número, se edita el borrador, se añaden archivos, se autorizan aplicaciones opcionales y se prueba la conversación antes de confirmar la telefonía. **Actividad** reúne conversaciones y contactos. **Saldo** muestra el crédito, el consumo y la recarga separada. **Mi cuenta** muestra la identidad y permite cerrar sesión. Las herramientas comerciales, la Academia y el laboratorio de documentos se abren desde Mi cuenta o sus enlaces existentes.

## Línea base de producción

| Superficie | Estado observado |
| --- | --- |
| GitHub `bahamondeX/voz-saas` | `main` en `71f15833f2b1dcd3fb03fb59c9de514068163ca0` al iniciar. Árbol original limpio. |
| Sites | Versión pública 19, fuente `e0ed6c7070235225c4d3d9a2ac0eb49cbf943e9a`. Su árbol coincide con GitHub `main`. |
| Lightsail | `voz-api-pilot`, `us-east-1a`, `micro_3_0`. El manifiesto señala `71f1583`. Los hashes de `main.py`, `config.py`, `workspaces.py` y `billing.py` dentro del contenedor coinciden con GitHub. API, Caddy, PostgreSQL, Nitro y worker comercial en ejecución. |
| PostgreSQL | Consultas de solo lectura. Dos usuarios y espacios, una identidad OB Auth, tres órdenes en `ready`, cero números, conversaciones, documentos de agente, movimientos o recargas recurrentes. |
| Identidad | Chrome llegó del dominio VOZ al portal OB Auth identificado como VOZ. `/auth/session` devolvió sesión nula y el estado privado, HTTP 401 sin una cookie autenticada. |
| Credenciales de proveedores | Twilio, ElevenLabs y Mercado Pago configurados. La API activa carece de secreto para el webhook posllamada de ElevenLabs. El cron de conciliación existe. |

### Causa y corrección

| Hallazgo | Reparación en la candidata |
| --- | --- |
| El acceso público redirige al portal. El alias npm ya resolvía al SDK real. El manejo de alta repetía requisitos de registro y verificación en una sola respuesta. | El alta separa disponibilidad de registro, verificación de OB Auth y existencia de cuenta anterior. Los permisos de sesión se vuelven a consultar por introspección. El perfil muestra la afirmación actual de OB Auth aun cuando el campo histórico sea falso. La vinculación anterior sigue exigiendo contraseña VOZ o prueba del sujeto Google original. |
| Los tres intentos de recarga observados tenían preferencia preparada, pero ningún espacio estaba habilitado para comprar en el código activo. | Recarga variable desde S/ 20 con confirmación y acceso según estado. La preferencia la prepara el servidor. El webhook firmado consulta el pago y concilia estados y devoluciones por identificador. El primer pago aprobado habilita el espacio. Se conserva la conciliación de suscripciones autorizadas históricamente. |
| La búsqueda exigía habilitación manual y devolvía hasta seis números sin carga adicional. | Lista de voz US local con código de área y coincidencia, paginación de una muestra de Twilio y continuación por token si lo devuelve. Cotización por espacio, confirmación explícita, comprobación del precio e inventario antes de comprar. Una selección del navegador dura 15 minutos. |
| La voz se filtraba por una lista corta de IDs y el cliente solo recibía nombre. | Página del catálogo de la cuenta ElevenLabs, filtros, idiomas, variantes cuando el proveedor las etiqueta y muestras. El único ID excluido se configura en el servidor. |
| El componente de prueba estaba en el repositorio sin ruta de backend activa. Sites devolvía `microphone=()` y la primera candidata entregaba una credencial WebRTC directamente al navegador. | Agente de prueba separado, micrófono permitido en el propio sitio y relay WebSocket con una reserva de presupuesto y un ticket de un solo uso. VOZ controla la duración y conserva la credencial de ElevenLabs en el servidor. |
| La subida del agente carecía de ruta activa. Los límites de API y Caddy de 256 KB impedían subir archivos acordes con la interfaz. | Rutas con multipart, extracción en subprocess acotado, límites de contenido activo, Markdown, listado, sustitución, descarga y eliminación del borrador. TXT, Markdown, PDF con texto, DOCX, CSV y XLSX. El editor distingue archivos del agente del laboratorio de Word y PowerPoint. |
| La navegación exponía nueve secciones técnicas. | Cuatro secciones de producto, seis pasos en Mi agente, edición del borrador con guardado automático y navegación inferior en pantallas pequeñas. |

## Tarifas y presupuesto

Los importes que ve el cliente están en PEN. Se conservan las unidades contables de los saldos anteriores. El importe en soles representa la denominación comercial de VOZ. El precio por minuto usa cuatro decimales y la liquidación histórica redondea hacia arriba en incrementos de S/ 0.04 por llamada. La ruta nativa anterior aplica la menor duración confirmada por Twilio y ElevenLabs. Los números del relay consultan el CallSid a Twilio y fijan el régimen y la tarifa al comienzo de cada llamada.

| Concepto | Importe |
| --- | ---: |
| Alquiler de un número US Local, con la configuración observada y tarifa de la cuenta Twilio | S/ 6.60 al mes |
| Minuto de agente y llamada entrante US Local, con la configuración observada | S/ 0.4992 |
| Recarga independiente | S/ 20 a S/ 5,000 en soles enteros |
| Conversación web gratuita | Hasta 90 s por sesión, tres intentos diarios por espacio, 30 de plataforma y presupuesto acumulado independiente |

Precios de proveedor consultados el 26 de noviembre de 2026. US Local cuesta **US$ 1.15/mes** y la llamada local entrante cuesta **US$ 0.0085/min**. ElevenLabs publica **US$ 0.08/min** y **US$ 0.16/min** en exceso de concurrencia. Se usa este último precio para presupuestar. La previsión de **US$ 0.04/min** para el modelo y los márgenes fijos siguientes son parámetros conservadores de la candidata, pendientes de medir con facturación real. [Twilio Voice US](https://www.twilio.com/en-us/voice/pricing/us) · [Precios de ElevenAgents](https://elevenlabs.io/pricing/agents)

| Bolsa | Reserva propuesta por cuenta |
| --- | --- |
| Alquiler promocional de US Local | Máximo US$ 1.15 antes de activarlo |
| 180 s de teléfono y margen por terminación tardía | El acceso gratuito admite hasta tres intentos. La reserva cubre hasta 12 minutos de Twilio (voz y Media Streams, US$ 0.1548), hasta 9 minutos de ElevenLabs (US$ 1.44) y modelo (US$ 0.36), más US$ 0.10 de margen fijo y el alquiler. El coste previsto se redondea a US$ 3.21. |
| Bolsa de campaña telefónica | US$ 3.25 reservados por concesión |
| Preview web | US$ 0.16/min de ElevenLabs, US$ 0.04/min de modelo y US$ 0.05 fijos por preparación. Reserva de US$ 0.35 por 90 s, con techo acumulado de US$ 0.35 por espacio. |
| Configuración de lanzamiento | US$ 0 de fondo telefónico público y US$ 0 de fondo web de plataforma hasta aprobación y aceptación. Una planificación de 10 altas requiere US$ 32.50 de campaña telefónica y US$ 3.50 para sus previews. |

La cuota diaria controla frecuencia. La bolsa independiente controla gasto y concurrencia. Si hay evidencia de una conversación de menos duración, otra prueba puede usar el saldo restante siempre que alcance para al menos 15 s y su preparación. Un ticket vencido que nunca se consumió solo descuenta preparación. Si abrió un WebSocket y ElevenLabs no acredita el resultado, conserva toda la reserva para revisión. Los presupuestos se expresan en centavos de USD de coste de proveedor. El cliente sigue viendo sus importes en PEN.

## Conservación del número con saldo pagado

El defecto se reprodujo en PostgreSQL a partir de `79efba1`. Dos avisos del mismo pago acreditaban el saldo correctamente y dejaban `NumberRenewal` vacío. El número seguía sujeto a segundos promocionales y al conciliador de liberación. Ahora la aprobación verificada conserva E.164, SID, agente y subcuenta. El mismo webhook fija el modo pagado y el siguiente alquiler en la fecha de término del mes ya cubierto. No hay compra, importación ni cambio de webhook durante la conversión. Para números nuevos, VOZ verifica por lectura que Twilio guardó las dos URLs de callback antes de mostrar el número como activo. [Ciclo de cobro de números de Twilio](https://help.twilio.com/articles/223182908)

Tras agotarse el beneficio se conservan el número y sus datos hasta la fecha indicada. La ventana por defecto es siete días adicionales al vencimiento de la concesión, con límite antes del siguiente mes del operador. Una orden relevante que se inició antes del vencimiento da margen para conciliar hasta su expiración más una hora, con un límite de 12 h antes del siguiente período. El conciliador comprueba el propietario, una llamada pendiente, la modalidad, la orden y la fecha. Persiste la reclamación antes de DELETE y vuelve a consultar el mismo SID si se pierde la respuesta. Un pago que llega después de la reclamación sigue acreditando saldo. La pérdida del número solo se muestra al confirmar la ausencia en Twilio.

La promoción admite hasta tres intentos y descuenta minutos iniciados. La API vigila el vencimiento persistido al admitir la llamada y el conciliador puede retomarlo. Para una llamada que Twilio confirma en curso, la API solicita `Status=completed`. Luego consulta el estado terminal y liquida con la duración observada. La duración efectiva y el margen de corte se deben medir en laboratorio. [Redondeo de Twilio](https://help.twilio.com/articles/223132307-How-do-you-rou) · [Actualización de llamadas en Twilio](https://www.twilio.com/docs/voice/api/call-resource#update-a-call)

La modalidad al inicio de la llamada determina su liquidación, aunque el pago o la devolución se reciba antes de colgar. Una devolución conserva el número pagado. Si el saldo disponible queda en cero o falta financiar el siguiente período, las llamadas pagadas se suspenden hasta recargar. Los períodos cubiertos y las tarifas quedan registrados. Los números suspendidos pagados salen del conciliador promocional y su retención posterior se gestiona de forma separada.

## Evidencia de aceptación

| Nivel | Resultados y pendientes |
| --- | --- |
| Automatizada | 44 pruebas de plataforma y regresión en la revisión final con PostgreSQL 17.9 desechable y proveedores simulados. En la pasada completa previa, 65 aprobadas y una variante SQLite omitida. Typecheck, builds de Nuxt y seis pruebas de Worker. Prueba del SDK publicado con H3 y servidor de identidad simulado. Imagen ARM64 compilada. |
| HTTPS local y PostgreSQL | Compose aislado con Caddy y CA local. Migración ejecutada con salida 0, tablas aditivas presentes, inicio y `/health` HTTP 200, `/auth/session` sin sesión, `/api/v1/state` HTTP 401 y upgrade WebSocket sin ticket HTTP 403. Política `microphone=(self)` observada. |
| Simulación de continuidad | E.164 `+14155550123` y SID ficticio `PNtrial` antes y después. Saldo acreditado una vez, llamada previa liquidada con la promoción, siguiente llamada por la ruta pagada, ejecución tardía de liberación descartada y primer alquiler pagado al finalizar el período cubierto. Casos con procesos concurrentes y Twilio simulado. |
| Verificaciones de la candidata anterior | Chrome local con catálogos simulados, guardado y carga de TXT. Lectura de inventario y tarifa de Twilio, catálogo de ElevenLabs y creación de una preferencia Mercado Pago de S/ 20 sin transacción. |
| Aceptación real A, B y C | Pendiente de host HTTPS y callbacks dedicados, sesión OB Auth, autorización Calendar, número de laboratorio o tope aprobado y Checkout Pro de prueba o autorización específica para recarga real. Producción continúa en Sites 19 y Lightsail `71f1583`. |

El reconocimiento de sesión usa el SDK `@oscarbahamonde/ob-auth@0.1.0`, instalado por alias, con canje y grant opaco. El SDK permite reautorizar y reemplazar el grant. La versión publicada carece de un método separado de refresh. [Contrato OB Auth](ob-auth.md)

Los archivos se extraen durante una solicitud limitada a 15 segundos. Los PDF de imagen requieren OCR previo. Los documentos del borrador llegan a un corpus de recuperación separado del agente publicado. Para retirar del agente activo una fuente previamente publicada, vuelve a publicar el conocimiento. Persistencia de trabajos de extracción, auditoría de versiones por fuente, OCR integrado y respuestas trazables por fragmento siguen pendientes. El LangGraph del flujo comercial conserva sus recetas, checkpoints, aprobaciones y outbox existente. El preview guarda una configuración declarativa v1 con huellas del borrador y sus documentos y una conexión de Calendar opcional. Su grafo fijo revalida la conexión y consulta solo disponibilidad. Las escrituras permanecen simuladas. El compilador general queda pendiente.

## Operación y rollback

1. Verificar `git ls-remote`, la versión activa de Sites, el manifiesto `/opt/voz/.release.json` y los hashes de los contenedores. Validar región, instancia, compose overlays, presupuesto, audiencia del Site y callbacks exactos. Usar el checkout de la candidata para compilar el frontend y el backend. El navegador local debe apuntar a datos de laboratorio.
2. En Lightsail, guardar el release anterior y hashes de imágenes de API, Caddy y Nitro. Hacer `pg_dump -Fc` en el servidor con permisos 600 y verificar `pg_restore --list`. Registrar los conteos de tablas existentes. Guardar `deploy/.env` y `deploy/.env.ob-auth` por separado y con permisos restrictivos. No copiarlos a Sites o Git.
3. Antes de exponer el catálogo, configurar `ELEVENLABS_EXCLUDED_VOICE_IDS` con el ID verificado de la voz personal. Instalar el secreto del webhook posllamada cuando se utilice esa ruta. Mantener la campaña y `WELCOME_PHONE_ENABLED` desactivados hasta verificar el límite y la liberación del número en laboratorio. Para Notion registra una aplicación pública, activa capacidades de lectura e inserción de contenido y configura el callback `https://voz.oscarbahamonde.com/api/v1/apps/notion/callback`.
4. Aplicar las tablas aditivas con `python -m voz.admin init-db` usando la nueva imagen y el Compose existente. Validar los conteos anteriores. Conservar los overlays `ob-auth-release.compose.yml` y `commerce.compose.yml` y el Nitro ya validado. Recrear API y Caddy según corresponda. Confirmar que el cron de `voz.jobs` usa la imagen nueva y que el contenedor alcanza PostgreSQL, Nitro y los proveedores. Revisar el presupuesto y la memoria de la instancia antes de habilitar procesos adicionales.
5. Completar primero los recorridos A, B y C en el entorno aislado. Empaquetar con `npm run build`. Publicar el Worker en el proyecto de Sites existente preservando dominio y audiencia. Registrar el ID de despliegue, estado, commit y checksum. Verificar headers, login, catálogo, archivos, conversación web, llamada, saldo y checkout con una cuenta de laboratorio y presupuesto explícito antes de declarar la versión operativa.
6. Para rollback, desactivar las nuevas concesiones. Tras la primera conversión, conservar API, callbacks y conciliador compatibles con la continuidad hasta tener otro release que preserve esa modalidad. Revertir la UI de forma independiente si es compatible. Mantener las tablas aditivas y el saldo. Ver la [guía operativa](operacion-p0.md).

## Límites de lanzamiento

- Compra o provisión con respuesta incierta conserva una reserva y un bloqueo. El operador debe cotejar subcuenta, número exacto y referencia de adquisición antes de resolver el caso. El reintento de una compra incierta nunca inicia otra compra.
- Para un número pagado, la conciliación no equivale a un límite de consumo en tiempo real. La promoción tiene una ruta de tiempo separada cuya capacidad debe demostrarse con Twilio.
- Las consultas y escrituras de Notion se prueban aparte. El preview puede consultar disponibilidad del calendario principal con autorización explícita. Para las demás integraciones, revisar la [matriz de aceptación](aplicaciones.md).
