# Revisión de la candidata

Base local `studio/voz-studio` en `377ee8a`. Revisión funcional `90953a4`. Nuxt/Vue, FastAPI y el SDK instalado se ejecutaron en loopback con PostgreSQL 14 y Chromium 159. Se reutilizaron las dependencias y el entorno Python locales.

| Fricción observada | Cambio y comprobación |
|---|---|
| La plantilla de recepción abría tres campos. Para elegir voz había que salir de la revisión. | Las tarjetas incluyen negocio, nombre, saludo, instrucciones, voz, modelo, idioma, turnos, interrupciones, herramientas y referencia telefónica. El catálogo permite escuchar y corregir la elección antes de aplicar. Playwright comprobó que la versión y la voz del servidor seguían intactas hasta la confirmación. |
| La prueba mostraba el calendario del fixture como disponibilidad real. | La misma dependencia de pruebas que instala los proveedores sintéticos identifica la simulación. El panel distingue permiso, ejecución y resultado. El runner observó escucha, procesamiento, ejecución de herramienta, respuesta, silencio y fin de la prueba. |
| La activación sin número llevaba al inventario. | Activar indica el número faltante y permite volver a la prueba. La publicación del agente del espacio requiere una confirmación explícita. Un número de referencia del borrador se valida contra los números activos de ese espacio. |
| El micrófono o el SDK podían seguir preparándose después de cancelar. | Se comprueba el intento después de cargar el SDK. Un ticket emitido que sigue sin consumir puede invalidarse en competencia con su uso. Una sesión tardía que logra conectarse se cierra por su propio identificador de intento. Se conserva la contabilidad de admisión. |
| Calendar podía enviar una invitación adicional a la confirmación de Gmail. | El propietario puede reservar sin asistentes invitados y aprobar Gmail por separado. La opción habitual de invitar por Calendar sigue disponible. |

## Resultados ejecutados

| Entorno | Resultado |
|---|---|
| FastAPI con PostgreSQL desechable y variantes de comercio en SQLite y PostgreSQL | 83 aprobadas, una omitida. El caso de bloqueos exige PostgreSQL y pasó en esa variante. |
| Suite de Studio aislada en SQLite | 8 aprobadas. Se comprobaron también el rechazo del número ajeno y de capacidades o valores inválidos. |
| Playwright, API y SDK reales con medios y proveedores sintéticos | 2 recorridos aprobados, 1280 × 900 y 390 × 844. El permiso de micrófono se resolvió con dos pistas después de cancelar y comenzar otra prueba. Se comprobaron cero solicitudes de ticket en la cancelación previa al SDK y cero entradas de historial. |
| SDK en conexión tardía | Se revocó un ticket ya emitido antes de usarlo. El registro interno quedó cancelado, sin inicio ni conversación. En un segundo caso, un WebSocket de fixture completó la negociación del SDK después de conectar la prueba nueva. Se verificaron el cierre del socket antiguo, el fin de sus pistas y la continuidad de las pistas nuevas. |
| Calendar y Gmail con fixtures HTTP | Un solo POST de creación tras competir y reintentar. Gmail aceptó con ID, devolvió 503 o respondió sin ID. En los tres casos, la cita siguió confirmada y el reintento no produjo otro envío. |
| Catálogos en navegador | Escritorio y móvil aprobados con selección, muestras, número, cotización y preview de fixture. |
| Nuxt, Worker y OB Auth | Typecheck y build aprobados. Siete pruebas Node aprobadas. Ruff y la comprobación de espacios del diff pasaron. |

REA completó cinco pasos por tamaño antes y después. La cobertura de eventos de su captura CDP es parcial. Las aserciones sobre pistas, tickets, historial y conteos proceden de Playwright, FastAPI, PostgreSQL y los contadores de los fixtures. [Identificadores REA](rea.json)

[Tarjetas en móvil](propuesta-movil.png) · [Prueba en escritorio](prueba-escritorio.png) · [Herramientas en móvil](herramientas-movil.png) · [Activación en móvil](activar-movil.png)

**Demo local aprobada** con proveedores identificados como simulados. **Producción pendiente** de la conversación física y la verificación del calendario y los dos buzones de laboratorio. La inferencia con un modelo instalado también queda sin verificar. La siguiente acción es autorizar una ejecución del guion de cinco minutos en el laboratorio designado.
