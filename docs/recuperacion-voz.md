# Recuperación de VOZ

Candidata del 26 de noviembre de 2026. El panel abre en **Mi agente**. Allí se elige un número, se edita el borrador, se añaden archivos, se autorizan aplicaciones opcionales y se prueba la conversación antes de confirmar la telefonía. **Actividad** reúne conversaciones y contactos. **Saldo** muestra el crédito, el consumo y la recarga separada. **Mi cuenta** muestra la identidad y permite cerrar sesión. Las herramientas comerciales, la Academia y el laboratorio de documentos se abren desde Mi cuenta o sus enlaces existentes.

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
| El componente de prueba estaba en el repositorio sin ruta de backend activa. Sites devolvía `microphone=()` y CSP restringido al mismo origen. | Se restauró el endpoint autenticado con agente de prueba separado, token WebRTC, cuota, duración y una sesión simultánea. Sites permite micrófono al propio sitio y conexiones a LiveKit de ElevenLabs. |
| La subida del agente carecía de ruta activa. Los límites de API y Caddy de 256 KB impedían subir archivos acordes con la interfaz. | Rutas con multipart, extracción en subprocess acotado, límites de contenido activo, Markdown, listado, sustitución, descarga y eliminación del borrador. TXT, Markdown, PDF con texto, DOCX, CSV y XLSX. El editor distingue archivos del agente del laboratorio de Word y PowerPoint. |
| La navegación exponía nueve secciones técnicas. | Cuatro secciones de producto, seis pasos en Mi agente, edición del borrador con guardado automático y navegación inferior en pantallas pequeñas. |

## Tarifas y presupuesto

Los importes que ve el cliente están en PEN. Se conservan las unidades contables de los saldos anteriores. El importe en soles representa la denominación comercial de VOZ. El precio por minuto usa cuatro decimales y la liquidación histórica redondea hacia arriba en incrementos de S/ 0.04 por llamada. La candidata calcula el cargo telefónico con la menor duración confirmada por Twilio y ElevenLabs.

| Concepto | Importe |
| --- | ---: |
| Alquiler de un número US Local, con la configuración observada y tarifa de la cuenta Twilio | S/ 6.60 al mes |
| Minuto de agente y llamada entrante US Local, con la configuración observada | S/ 0.4992 |
| Recarga independiente | S/ 20 a S/ 5,000 en soles enteros |
| Cuota web de lanzamiento | 3 intentos diarios por espacio, máximo 90 s por prueba y 30 intentos diarios de plataforma |

La cuenta Twilio cotizó **US$ 1.15/mes** para US Local y **US$ 2.15/mes** para toll-free. La tarifa publicada de voz local entrante es **US$ 0.0085/min**. ElevenLabs publica **US$ 0.08/min** en su esquema actual y **US$ 0.16/min** en exceso de concurrencia. El LLM y los impuestos se calculan aparte. Tres minutos telefónicos, un número y una prueba web de 90 segundos representan **US$ 1.5355** antes del LLM, impuestos y exceso de concurrencia. El cálculo conservador parte de **US$ 2.00** reservados por alta; confirmar el plan de la cuenta, los impuestos y el consumo de las otras pruebas web antes de aprobar el presupuesto. [Twilio Voice US](https://www.twilio.com/en-us/voice/pricing/us) · [Precios ElevenAgents](https://elevenlabs.io/pricing/agents)

El cálculo de la campaña se guarda aparte del saldo pagado. `WELCOME_CAMPAIGN_ID` y `WELCOME_BUDGET_COST_CENTS` establecen el fondo máximo de adquisición. El valor predeterminado es cero. `WELCOME_COST_PER_GRANT_CENTS=200` reserva presupuesto una vez por emisor y sujeto. `WELCOME_PHONE_ENABLED=false` conserva desactivado el efecto telefónico hasta verificarlo en campo. Una oferta activa da acceso a un US Local con coste de alquiler dentro de `WELCOME_MAX_RENT_COST_CENTS=115`, hasta 180 s telefónicos y 7 días de vigencia de lanzamiento. Con un presupuesto de prueba de 2,000 centavos de dólar cabrían hasta 10 concesiones con la política propuesta. Ese ejemplo requiere autorización antes de activarlo en producción.

El endpoint firmado de la promoción inmoviliza segundos, solicita `TimeLimit` a Twilio y conecta al agente con Register Call de ElevenLabs. El cierre consulta el `CallSid` a Twilio. El conciliador libera exclusivamente el número comprado con esa promoción cuando vence su plazo. El cliente deberá seleccionar un número pagado tras el vencimiento. Se mantiene la ruta actual de números pagados y antiguos. La prueba simulada acredita el contrato de VOZ. El corte efectivo y la retención dependen de la aceptación con una llamada real. [Twilio Call Resource](https://www.twilio.com/docs/voice/api/call-resource) · [Register Twilio calls](https://elevenlabs.io/docs/eleven-agents/phone-numbers/twilio-integration/register-call)

## Evidencia de aceptación

| Nivel | Resultados y pendientes |
| --- | --- |
| Automatizada | Backend con PostgreSQL 17.9 desechable y fixtures de proveedores. 52 pruebas aprobadas y 1 variante SQLite de concurrencia omitida. Typecheck, build de Nuxt y cinco pruebas de Worker. Prueba de SDK real con H3, estado inválido, canje PKCE, renovación por nuevo acceso, vencimiento y revocación. Imagen ARM64 compilada y Caddy adaptado. |
| Chrome local y PostgreSQL | Alta local sin tarjeta, CTA, cuatro secciones, seis pasos, búsqueda con 20+6 números simulados, selección de borrador, dos páginas de voces simuladas, guardado, carga de un TXT de 168 caracteres, estado listo y revisión de catálogo. A 400 px se comprobó la navegación inferior y la persistencia tras recargar. |
| Simulación de telefonía, consumo y pagos | Reserva de 180 s, reconciliación de 27 s con el `CallSid`, replay, aislamiento y liberación exclusiva del número promocional. Compra pagada simulada. Checkout variable y pago consultado, duplicados, firma inválida y devolución. |
| Cuentas reales y sin cargo | Lectura de inventario y tarifa US Local de Twilio. Catálogo de cuenta ElevenLabs, respuesta paginada e identificación del clon personal configurado. Mercado Pago Perú confirmó identidad del comercio y generó una preferencia de S/ 20 sin transacción. ElevenLabs creó un agente temporal con la configuración de preview, emitió su token WebRTC y confirmó su eliminación. |
| Pendiente en producción | Sesión autenticada de una cuenta de laboratorio en este turno, contexto de documentos durante audio real, verificación de permiso de micrófono con la versión de Sites, llamada que alcance el límite de promoción, corte, consumo, pago y devolución de prueba, y permisos de cada aplicación. |

El reconocimiento de sesión usa el SDK `@oscarbahamonde/ob-auth@0.1.0`, instalado por alias, con canje y grant opaco. El SDK permite reautorizar y reemplazar el grant. La versión publicada carece de un método separado de refresh. [Contrato OB Auth](ob-auth.md)

Los archivos se extraen durante una solicitud limitada a 15 segundos. Los PDF de imagen requieren OCR previo. Los documentos del borrador llegan a un corpus de recuperación separado del agente publicado. Para retirar del agente activo una fuente previamente publicada, vuelve a publicar el conocimiento. Persistencia de trabajos de extracción, auditoría de versiones por fuente, OCR integrado y respuestas trazables por fragmento siguen pendientes. El LangGraph del flujo comercial conserva sus recetas, checkpoints, aprobaciones y outbox existente. La candidata no introduce un compilador general de grafos ni da herramientas de escritura al preview.

## Operación y rollback

1. Verificar `git ls-remote`, la versión activa de Sites, el manifiesto `/opt/voz/.release.json` y los hashes de los contenedores. Validar región, instancia, compose overlays, presupuesto, audiencia del Site y callbacks exactos. Usar el checkout de la candidata para compilar el frontend y el backend. El navegador local debe apuntar a datos de laboratorio.
2. En Lightsail, guardar el release anterior y hashes de imágenes de API, Caddy y Nitro. Hacer `pg_dump -Fc` en el servidor con permisos 600 y verificar `pg_restore --list`. Registrar los conteos de tablas existentes. Guardar `deploy/.env` y `deploy/.env.ob-auth` por separado y con permisos restrictivos. No copiarlos a Sites o Git.
3. Antes de exponer el catálogo, configurar `ELEVENLABS_EXCLUDED_VOICE_IDS` con el ID verificado de la voz personal. Instalar el secreto del webhook posllamada cuando se utilice esa ruta. Mantener la campaña y `WELCOME_PHONE_ENABLED` desactivados hasta verificar el límite y la liberación del número en laboratorio. Para Notion registra una aplicación pública, activa capacidades de lectura e inserción de contenido y configura el callback `https://voz.oscarbahamonde.com/api/v1/apps/notion/callback`.
4. Aplicar las tablas aditivas con `python -m voz.admin init-db` usando la nueva imagen y el Compose existente. Validar los conteos anteriores. Conservar los overlays `ob-auth-release.compose.yml` y `commerce.compose.yml` y el Nitro ya validado. Recrear API y Caddy según corresponda. Confirmar que el cron de `voz.jobs` usa la imagen nueva y que el contenedor alcanza PostgreSQL, Nitro y los proveedores. Revisar el presupuesto y la memoria de la instancia antes de habilitar procesos adicionales.
5. Empaquetar con `npm run build`. Publicar el Worker en el proyecto de Sites existente preservando dominio y audiencia. Registrar el ID de despliegue, estado, commit y checksum. Verificar headers, login, catálogo, archivos, WebRTC, llamada, saldo y checkout con una cuenta de laboratorio y presupuesto explícito antes de declarar la versión operativa.
6. Para rollback, desactivar primero las nuevas concesiones. Si se emitieron números promocionales, mantener el conciliador nuevo hasta agotar o liberar las concesiones pendientes. Reinstalar la imagen y configuración de API/Caddy previas y desplegar el artefacto anterior de Sites. Mantener las tablas aditivas. Restaurar un volcado PostgreSQL solo para una recuperación autorizada que reconcilie las escrituras posteriores al respaldo.

## Límites de lanzamiento

- Compra o provisión con respuesta incierta conserva una reserva y un bloqueo. El operador debe cotejar subcuenta, número exacto y referencia de adquisición antes de resolver el caso. El reintento de una compra incierta nunca inicia otra compra.
- Para un número pagado, la conciliación no equivale a un límite de consumo en tiempo real. La promoción tiene una ruta de tiempo separada cuya capacidad debe demostrarse con Twilio.
- Las consultas y escrituras de Notion se prueban aparte. El preview no usa aplicaciones autorizadas en esta versión. Para las demás integraciones, revisar la [matriz de aceptación](aplicaciones.md).
