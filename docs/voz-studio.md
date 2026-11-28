# Voz Studio · candidata local

La entrada es **Panel → Agentes → Crear**. Cada espacio conserva un borrador y su agente de producción. «En blanco» y «Recepción y agenda» proponen cambios al borrador del espacio. El propietario revisa los campos actuales y propuestos, puede editarlos y aplica la propuesta explícitamente. La voz, los archivos, las conexiones y los números permanecen asociados al espacio.

La revisión posterior a `377ee8a` amplía las propuestas con identidad del negocio, voz, modelo, turnos, permisos y número de referencia del espacio. La selección dentro de la propuesta se guarda al aplicar. El editor manual sigue usando autoguardado. Las expresiones breves de asentimiento se configuran con `turn.interruption_ignore_terms` según el idioma.

El laboratorio identifica sus proveedores sintéticos en el panel y en los eventos. Si se cancela antes de conceder el micrófono, el intento termina sin ticket ni historial. Si FastAPI ya emitió un ticket y el SDK aún no lo consumió, la cancelación lo invalida y libera la reserva de concurrencia. El registro interno conserva el intento para la contabilidad de cuota. Una conversación que ya llegó al proveedor conserva su historial y requiere conciliación. [Guion de aceptación real](aceptacion-voz-studio.md)

[Resultados y capturas de la revisión](evidence/studio/pulido/revision.md)

## Demo de 90 segundos

| Tiempo | Acción | Qué comprobar |
|---|---|---|
| 0–15 s | En Agentes, pulsar Crear y Recepción y agenda | Aparece una propuesta con nombre, saludo, instrucciones y versión de partida |
| 15–30 s | Cambiar el nombre propuesto, aplicar y recargar | El formulario y la versión guardada reflejan la elección |
| 30–45 s | Abrir Elegir voz, escuchar una muestra, elegirla y volver | La muestra termina al volver. El panel indica que la conversación está lista |
| 45–55 s | En Herramientas, habilitar disponibilidad de Google Calendar para el borrador si existe consentimiento | En el laboratorio, la cuenta y las respuestas son ficticias. Sin conexión se puede omitir este paso |
| 55–75 s | Probar mi agente, elegir micrófono, autorizar fragmentos, iniciar, silenciar y colgar | La prueba usa el borrador, con lectura de calendario opcional. Las reservas y envíos están deshabilitados en el preview |
| 75–90 s | Revisar historial y abrir Saldo | La versión y la consulta confirmada llevan su propio estado. Saldo muestra la recarga independiente. Terminar antes de confirmar un pago |

## Qué reutiliza

El panel sigue en Nuxt 4 y Vue 3. Tras comparar los cambios propios de las dos ramas de interfaz, se recuperaron el orden configurar–probar–activar y el historial telefónico filtrable de `ui/voz-workspace`. Los catálogos paginados, el refresh de cotizaciones, OB Auth/Nitro, los documentos y las reglas de continuidad proceden de `main`. `ui/voz-live-base` tiene otra línea de historia y un panel anterior. La candidata parte de `91a2b0ad18e8fef37b5b9eeae76538172ba455d1`, árbol `b38be588b1b90311a497587b9e3a6fd2f49744a3`.

Se adaptaron tres patrones de Vapi. La plantilla ofrece un saludo editable antes de una llamada. El control de conversación web tiene inicio, fin y transcripción en el contexto del editor. Cada herramienta tiene una capacidad delimitada y devuelve un resultado diferenciado de la conversación. [Assistants](https://docs.vapi.ai/assistants/quickstart) · [Web Calls](https://docs.vapi.ai/quickstart/web) · [Tools](https://docs.vapi.ai/tools)

**Fronteras de ejecución.** ElevenLabs controla conversación y audio mediante el SDK ya instalado y sus AudioWorklets del mismo origen. FastAPI autentica el relay, limita cuota y duración, compila el snapshot y ejecuta la lectura autorizada. Twilio conserva el inventario y la telefonía. La muestra de voz, el preview, publicar un agente y confirmar la adquisición de un número son acciones independientes.

**Versión pública observada.** Sites confirmó la versión 21, publicación correcta, fuente `0fe1bdc5ea69d8d3187f6686c6025e28c2061c35` y archivo `sha256:25f24399fefb21d85e8c92f8c7ce9384f7debe00af4e0292278ba25d0fd66b58`. Esa fuente pertenece a Sites. El SHA de GitHub y el árbol local se verificaron por Git. Este sprint se ejecutó exclusivamente en laboratorio.

## Evidencia de la sesión del 28 de noviembre de 2026

Se ejecutó REA 6.7.0. El analizador nativo de macOS encontró una restricción al compilar su auxiliar en la caché de Swift. La misma herramienta completó el mapa estático en un contenedor local, con el checkout montado en lectura. Las plantillas de Vue y las mutaciones de FastAPI se siguieron además en el repositorio. La captura de navegador por CDP abrió Crear, comprobó la plantilla y llegó al formulario «Continuar a Mercado Pago». Se observaron lecturas de estado, voz, propuesta y saldo. La cobertura de eventos de REA es parcial y los cinco pasos declarados terminaron correctamente. [Registro de REA](evidence/studio/rea.json)

Chromium 156 ejecutó el panel compilado a 1280 × 900 y 390 × 844. Se comprobó una recarga inmediata durante una edición, el rechazo HTTP 409 de la pestaña atrasada, la muestra de voz y el rechazo de micrófono antes de consumir cuota. El SDK recibió transcripción y PCM sintéticos a través del relay local. La audición física queda pendiente. FastAPI consultó el calendario de prueba y registró el resultado. Se verificaron mute y cierre de las pistas al colgar y al navegar a la portada. En escritorio se cortó la conexión del proveedor durante una tercera sesión y el control permitió iniciar otra. Al terminar, el espacio conservaba saldo cero, cero números y ningún agente publicado. [Propuesta en móvil](evidence/studio/propuesta-movil.png) · [Conversación en móvil](evidence/studio/prueba-movil.png)

La suite de catálogos también recorrió dos páginas sin texto de búsqueda, alternó muestras, conservó la selección y ejercitó falta de inventario y de saldo con fixtures. El pago, la sesión OB Auth, los documentos y la continuidad del mismo número se comprobaron mediante las regresiones existentes con proveedores simulados.

El commit funcional es `5a5b3d1792103bc2093995b1beec46164ea4e826`. En la regresión completa pasaron 80 pruebas de backend y se omitió la variante SQLite que exige bloqueos PostgreSQL. Su variante PostgreSQL pasó. Pasaron siete pruebas Node de Worker y OB Auth, el typecheck de Nuxt, la compilación, los dos recorridos de Studio y los dos recorridos de catálogos en navegador. Ruff pasó en los archivos Python revisados.

## Contratos y operación

- El entero `_revision` vive en el JSON del perfil. Una escritura de Studio envía `baseVersion`. FastAPI bloquea el espacio, verifica la versión y actualiza condicionalmente. Un conflicto conserva la edición de la pestaña y ofrece cargar explícitamente la guardada. La caché temporal por espacio y pestaña cubre una recarga durante el autoguardado.
- El configurador usa POST con SSE autenticado, ID de solicitud y versión. El cliente reconoce `tool.status`, `text.delta`, `draft.proposed`, `error` y `done`. Las propuestas pendientes son privadas del espacio y vencen a las 24 horas. Aplicar o descartar dos veces conserva el resultado. La edición directa funciona aunque falle el modelo.
- Sin modelo local, una descripción libre se propone literalmente como instrucción. Las plantillas funcionan en FastAPI. Para ensayar inferencia, establecer `STUDIO_LOCAL_MODEL` al nombre de un modelo instalado en un Ollama de laboratorio en `127.0.0.1:11434`. El modelo recibe el borrador revisable, las opciones y permisos del espacio y la petición, con esquema cerrado. Una respuesta inválida se descarta.
- `STUDIO_VOICE_MODELS` permite habilitar, tras validar precio y acceso de la cuenta, `gpt-4o-mini` y/o `gpt-4.1-mini` separados por coma. Por defecto se conserva el modelo de plataforma. El control de ritmo usa `turn.turn_eagerness`, que determina cuánto espera el agente para responder. El SDK informa de las interrupciones observadas. El contrato consultado carece de un umbral numérico de sensibilidad de interrupción. [Contrato de ElevenLabs](https://api.elevenlabs.io/openapi.json)
- Las herramientas de Google requieren consentimiento, capacidad habilitada y alcance compatible. La preview consulta disponibilidad. En aceptación, la preview y las reservas quedan vinculadas al ID explícito del calendario secundario Voz Lab. El comportamiento predeterminado fuera del laboratorio utiliza el calendario principal. Las llamadas publicadas pueden preparar citas y seguimientos para aprobación en el panel. Una conexión registrada por sí sola no acredita ejecución. Las capacidades publicadas anteriores de Microsoft y HubSpot requieren conservar su asociación al agente.
- Una cita aprobada reclama el intervalo en PostgreSQL antes del efecto externo. Las solicitudes concurrentes del mismo espacio y proveedor no pueden tomar intervalos solapados. La solicitud conserva su ID. Un resultado incierto queda en revisión y mantiene la protección del intervalo. Un fallo de Gmail conserva la cita. Un acuse de Gmail acredita aceptación del envío, sin garantía de entrega al destinatario.
- El historial web muestra hasta 20 pruebas recientes por espacio. Los fragmentos requieren consentimiento por sesión. Las trazas son acotadas y se omiten líneas que parecen contener contactos, enlaces o credenciales. La purga de eventos de más de siete días forma parte de `reconcile_previews`. Usar datos ficticios en el laboratorio. La conciliación de duración sigue dependiendo de evidencia terminal del proveedor.
- Para números asignados se muestra el estado de recepción y su renovación cuando existe. Studio solo ofrece recepción. El inventario US, el precio, el vencimiento y la segunda confirmación utilizan la cotización existente.

## Matriz de aceptación

| Capacidad | Implementado | Probado con simulación | Probado con proveedor en este sprint | Pendiente |
|---|---|---|---|---|
| Crear, proponer, editar, recargar y conflicto entre pestañas | Sí | Nuxt, FastAPI y PostgreSQL reales en navegador | No requiere proveedor para la plantilla | Inferencia con modelo local instalado |
| Voz, selección y muestras | Sí | SDK instalado, dos muestras sucesivas y selección en página 2 | Contrato publicado consultado | Escucha con una voz y micrófono físicos de laboratorio |
| Preview con herramienta, transcripción e historial | Sí | Relay y SDK reales, audio PCM, calendario y proveedor de voz simulados | No | Conversación real y lectura de calendario consentida en laboratorio autorizado |
| Permisos, reservas simultáneas y seguimiento fallido | Sí, Google Calendar y Gmail | OAuth vencida, intervalos competidores, webhook repetido y envío incierto | No | Confirmar reserva e inspeccionar acuse con cuentas de prueba |
| Números y pago separados | Se conserva P0 | Catálogo, stock, saldo insuficiente, cotización, pago y continuidad en regresión | No | Otro sprint con autorización expresa para cualquier operación externa |
| Otras aplicaciones | Se conservan sus estados previos | Catálogo y controles existentes | No | Conectores pendientes fuera de este sprint |

## Verificación local

El ensayo de navegador usa micrófono sintético, voz de muestra generada, respuestas PCM y eventos de calendario de laboratorio. El formulario de recarga se habilita mediante fixture únicamente para inspeccionarlo. La prueba termina antes de enviar una orden. El registro de voz, permisos y acciones se comprueba en la base de datos y en el panel.

Usar PostgreSQL desechable. La suite de plataforma reconstruye las tablas de la base **voz_platform_test**. `TEST_VOZ_PLATFORM_DATABASE_URL` debe apuntar exclusivamente a esa base del laboratorio. `TEST_COMMERCE_DATABASE_URL` habilita las variantes de comercio en PostgreSQL. Ejecutar las suites que reconstruyen tablas de manera secuencial.

```sh
(cd frontend && npm ci && npm run typecheck && npm run build)
node scripts/build-worker.mjs
node --test tests/worker.test.mjs frontend/tests/ob-auth.test.mjs
(cd backend && uv sync --frozen && uv run pytest -q)
```

Para la demo de navegador, ejecutar desde la raíz con el entorno de pruebas de FastAPI y Playwright. El runner levanta la API y el frontend compilado en loopback. Puede lanzar Chromium con dispositivos ficticios o adjuntarse al Chromium de laboratorio mediante `VOZ_LAB_CDP`. Si se usa un contenedor, su loopback en el puerto 3089 debe alcanzar el mismo puerto del servidor local. `VOZ_LAB_REA` selecciona el ejecutable para la captura de interacción por CDP.

```sh
python -m pytest -s -q scripts/check-studio.py
VOZ_CATALOG_PORT=3088 VOZ_CAPTURE_DIR=/tmp/voz-catalogos-revision python scripts/check-agent-catalogs.py --candidate-only
```

El segundo comando necesita el build servido en ese puerto y usa el backend de fixtures de los catálogos. Las capturas del Studio se guardan en documentación, fuera del sitio publicado. [Escritorio](evidence/studio/studio-escritorio.png) · [Móvil](evidence/studio/studio-movil.png) · [Preview](evidence/studio/prueba-escritorio.png) · [Historial](evidence/studio/historial-movil.png)

## Validación posterior con proveedores

Con autorización específica para conversación de voz, abrir una preview HTTPS aislada con la cuenta OB Auth de laboratorio. Conectar únicamente un calendario de pruebas, habilitar disponibilidad en el borrador y usar un intervalo conocido. Escuchar el saludo con un micrófono físico, preguntar por ese intervalo, colgar y cotejar la respuesta, la versión del borrador y la duración con la conversación del proveedor. Para una prueba de escritura separada harían falta un calendario y un buzón de laboratorio aprobados para crear el evento y verificar el mensaje. La entrega de esta candidata termina antes de esas operaciones.

## Reversión

La candidata es local. Para salir del ensayo, detener el servidor de pruebas y volver a la base en una copia limpia. Mantener los datos de laboratorio separados. Para iniciar otra base de laboratorio, la operación existente `python -m voz.admin init-db` crea las tablas aditivas `studio_meeting_claims` y `studio_preview_events`. La estructura anterior de números y movimientos se conserva.

Si más adelante se prueba una publicación de agentes con permisos de Studio, conservar el backend que reconoce `published-tools`, las reclamaciones de horarios y las operaciones en revisión al revertir el frontend. Una versión antigua del backend desconoce esas restricciones. Conciliar las solicitudes inciertas con sus proveedores antes de cualquier repetición. La reversión de código no revierte una cita ni un envío ya aceptados.

El sprint de recepción añade un recorrido de Google Workspace y una verificación específica de escritorio y móvil. [Guion, destinos y pruebas del laboratorio](laboratorio-google-workspace.md)
