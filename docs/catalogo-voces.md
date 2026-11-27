# Catálogos de Mi agente

Candidata para revisión del 26 de noviembre de 2026. La rama parte de `c3e36d0` en GitHub. Se comprobaron Sites 20 y el manifiesto de la API en Lightsail `966b329e80d715c2bb71ec64eb0f825f4103ac1f`. El dominio productivo y su presupuesto permanecen en servicio con esas versiones.

## Referencia pública observada con REA

Se usó `capture_browser_scenario` con Chrome temporal y páginas públicas. El dashboard redirigió a registro o inicio de sesión. El orden, los controles y los nombres de la tabla de abajo se observaron en la documentación pública. La posición exacta de los controles en el dashboard privado y la conservación de su página quedaron sin verificar.

| Patrón observado | Fricción que resuelve en VOZ | Aplicación |
| --- | --- | --- |
| Vapi documenta un botón de reproducción en Voice Library y una elección separada en Voice Settings. Su guía de voces de GPT-Live muestra nombre, variante y muestra por fila. | Permite comparar cómo suenan dos voces sin sustituir la selección. | Cada fila presenta nombre original, descripción en español, idioma, muestra y acción de elegir. Se conserva el ID elegido al volver a la página o al borrador. |
| El quickstart indica iniciar una llamada web con Talk y solicitar micrófono antes de conectar un número. | Una persona puede conversar con su borrador sin resolver todavía la telefonía. | Probar mi agente abre el preview del borrador. Iniciar prueba web solicita el micrófono. Escuchar muestra reproduce un audio existente. |
| La guía muestra un diálogo separado para elegir una modalidad y un código de área antes de crear un número. | Hace explícito el momento en que se adquiere el número. | Elegir número abre el inventario sin consulta previa. La siguiente pantalla muestra el importe de hoy, precio mensual, tarifa por minuto y renovación antes de Confirmar adquisición. |

Evidencia REA conservada en los resultados de la sesión:

- Voz y muestra, `ev_1073ae55017f5ca4d34102645f23c7777ea7b6036c7c3c9f55dfe41eea4f56df`. [Guía de voces de Vapi](https://docs.vapi.ai/providers/voice/overview)
- Variantes y reproducción por fila, `ev_b161003c7a9217f77ce491f149c0eeaa4aaf03242482862d907417ad3b8a0493`. [Configuración GPT-Live de Vapi](https://docs.vapi.ai/gpt-live/configuration#voices)
- Llamada web previa al número y diálogo de adquisición ilustrado, `ev_133954a87578b9fc9dc013fbdf6806214a60e3d133417eeac58193732df567d9`. [Quickstart de Vapi](https://docs.vapi.ai/assistants/quickstart)
- Pantalla de registro del dashboard, `ev_139a95aa6b68ba9f7be363b56d41cab2ff3f576fe019a09176abcb6aac57439f`. [Dashboard de Vapi](https://dashboard.vapi.ai/assistants)

## Voces y números

VOZ recorre `GET /v2/voices` con los cursores de ElevenLabs y guarda temporalmente el catálogo por espacio. Presenta grupos de hasta 20, con cursor vinculado al espacio y al filtro. El filtro de idioma cruza la etiqueta principal y los idiomas verificados en todo el catálogo accesible. El filtro del proveedor solo utiliza la etiqueta principal. El idioma del agente y el filtro del catálogo son independientes. La variante regional utiliza el locale del proveedor cuando existe. Un acento expresamente etiquetado puede mostrarse como texto. [ElevenLabs List Voices](https://elevenlabs.io/docs/api-reference/voices/search)

Las 22 descripciones observadas se adaptaron al español y se guardaron en `backend/voz/voice_descriptions_es.json` por ID y SHA-256 del texto original recortado. Una descripción nueva o editada sin traducción revisada usa una frase basada en las etiquetas disponibles, o invita a escuchar si faltan. El nombre original permanece literal. El operador puede revisar nuevas descripciones y añadir la pareja ID y hash sin enviar texto a un servicio de traducción. La exclusión del clon personal se aplica por el ID configurado en `ELEVENLABS_EXCLUDED_VOICE_IDS`, tanto al navegar como al validar la elección, iniciar la prueba o publicar.

Números ofrece US Local con voz y sin requisitos de dirección. Los filtros son opcionales. Se presentan páginas de hasta 20 de la muestra del operador; si Twilio proporciona un token, VOZ continúa con él. Sin token termina la búsqueda disponible con esos filtros. La lista y la confirmación muestran importes del servidor. La fecha previa al cobro es estimada a partir de la fecha de consulta; después de adquirir el número se usa la fecha del período real. La confirmación vuelve a consultar precio y stock. La falta de saldo muestra el importe pendiente y acceso a Saldo. Un número agotado queda marcado y el usuario puede volver a su lista. La recarga sigue conservando el mismo número, subcuenta y agente. [Inventario Twilio US Local](https://www.twilio.com/docs/phone-numbers/api/availablephonenumberlocal-resource)

## Verificación

| Alcance | Resultado |
| --- | --- |
| ElevenLabs real, lecturas | `/v2/voices` devolvió 23 filas. Se excluyó el ID del clon y las restantes 22 respondieron HTTP 200 por ID. Adam y Bill quedaron en la segunda página. Chrome reprodujo ambas muestras publicadas. |
| Biblioteca compartida de ElevenLabs, lecturas | Se consultaron tres voces españolas compartidas. Estaban fuera de la colección de VOZ, sus IDs no respondieron como voces accesibles de la cuenta y la biblioteca informó tarifa propia para las tres. ElevenLabs ofrece una operación para añadir voces compartidas a la colección. Harían falta revisar la tarifa y comprobar el uso tras añadirlas. [Añadir voz compartida en ElevenLabs](https://elevenlabs.io/docs/api-reference/voices/voice-library/share) |
| Twilio real, lecturas | US Local sin filtros devolvió 30 números elegibles en una respuesta sin cursor. VOZ los divide en 20 y 10. El código de área 415 devolvió cero. Tarifa mayorista US Local observada de US$1.15 al mes. Precio publicado de VOZ observado de S/6.60 al mes y S/0.4992 por minuto en la aceptación P0. [Aceptación P0](aceptacion-p0-20261126.md) |
| Chrome con fixtures, 1280 × 900 y 390 × 844 | Apertura sin escribir, navegación con teclado, dos muestras sucesivas y detención, elección en página 2 y persistencia tras recarga. Probó filtro de idioma con respuesta tardía, página intermedia vacía, cursor vencido, cotización, saldo insuficiente y alternativas ante inventario agotado. Con micrófono simulado y el SDK real, la conversación por WebSocket de laboratorio abrió antes de adquirir un número. |
| FastAPI y PostgreSQL 17.9 con proveedores simulados | 75 pruebas aprobadas. Una variante SQLite de concurrencia se omitió. Incluye doble confirmación solapada con una sola compra simulada, protección contra cargo sin saldo, archivos y preview, OB Auth y continuidad del mismo SID tras pago. Los catálogos no abren llamadas, reservas de preview ni cargos. |
| Compilación | Comprobación de tipos, compilación estática y pruebas del Worker. Prueba del SDK OB Auth con grants simulados. |

Las lecturas y muestras reales se hicieron sin comprar, llamar ni gastar intentos de la beta pública. La prueba web de esta candidata se realizó contra el proveedor simulado. La prueba con llamada y recarga de proveedores reales corresponde a la versión vigente de P0. [Aceptación P0](aceptacion-p0-20261126.md)

### Capturas de VOZ

| Vista | Escritorio | Móvil |
| --- | --- | --- |
| Antes | [Mi agente](evidence/catalogos/antes-escritorio.png) | [Mi agente](evidence/catalogos/antes-movil.png) |
| Después | [Mi agente](evidence/catalogos/despues-escritorio.png) | [Mi agente](evidence/catalogos/despues-movil.png) |
| Página 2 de voces | [Voces](evidence/catalogos/voces-pagina-2-escritorio.png) | [Voces](evidence/catalogos/voces-pagina-2-movil.png) |
| Cotización previa | [Adquisición](evidence/catalogos/confirmacion-escritorio.png) | [Adquisición](evidence/catalogos/confirmacion-movil.png) |

Las ocho capturas usan los mismos datos ficticios. Para repetir el recorrido, servir el build de la base en `127.0.0.1:3071`, el de la candidata en `127.0.0.1:3072` y ejecutar `uv run --no-project --with playwright python scripts/check-agent-catalogs.py` desde la raíz. El script intercepta la API y el WebSocket en el navegador.
