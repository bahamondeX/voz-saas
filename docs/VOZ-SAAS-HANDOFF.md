# Voz Studio · entrega de las ventanas 1 y 2

**Rama local** `studio/voz-saas-window-1`

**Worktree en el MacBook** `/Users/oscarbahamonde/Desktop/voz-studio-window-1`

**Base** `becbf43`, `origin/main` local al inicio, con el Studio revisionado y el merge existente de ServiceDesk Plus Cloud.

El checkout original en `/Users/oscarbahamonde/Desktop/voz` quedó en `review/voz-agent-catalogs` a `91a2b0a`. El `main` local coincidía con ese SHA. El `origin/main` local tenía 110 commits adicionales y contenía `91a2b0a`. Se creó el worktree desde el candidato inicial y se movió solo la rama nueva a `becbf43` para ampliar el Composer existente. La rama queda disponible para revisión local.

| Commit | Contenido |
| --- | --- |
| `94c7d12` | Propuesta guiada sobre Composer SSE, catálogo de disponibilidad, OAuth ligado a sesión/espacio y simulación de texto con revisión guardada |
| `bd23a26` | Estimado de uso entrante con tarifa de configuración y redondeo del ledger |
| `b9a0a62` | Recorrido editable en el panel, experiencia de conexiones, pruebas, uso, cotización y estilos de Studio |
| `2117bc4` | Conflicto visible al recibir 409, preservación de grants en carrera, consumo desde el ledger y cotización comprobada en navegador |
| `294d7e9` | Regresión de navegador anterior actualizada para el panel y Chromium local |

## Ventana 2 · documentos autorizados

La ventana parte de `db46a05` en el mismo worktree. Se reutilizaron Nuxt, FastAPI y los entornos locales. El checkout original permanece en `91a2b0a`.

| Commit | Entrega |
| --- | --- |
| `4effdd6` | Picker ficticio, grants por archivo, filtro antes del ranking, cursor y lectura ligada a selección y revisión. |
| `cecc991` | Búsqueda, elección y fragmentos citados desde el Composer existente. |
| `f631f58` | Diff local con permiso separado y aplicación deshabilitada. Retiro de resultados en el panel cuando se revoca el acceso. |

### Demo reproducible

El runner de Chromium activa `STUDIO_DRIVE_FIXTURE` solo en memoria, crea datos ficticios y establece un grant de diff independiente en escritorio. Para una ejecución manual en una base descartable, la bandera se habilita con `STUDIO_DRIVE_FIXTURE=true` en desarrollo. `STUDIO_DRIVE_FIXTURE_DRAFT_GRANTS` acepta un JSON que mapea IDs de espacios a listas de IDs de archivos ficticios. Sin ese grant, la lectura sigue disponible para los archivos permitidos y el botón de diff no aparece. El servidor rechaza la ruta del fixture en producción y en aceptación.

```sh
npm --prefix frontend run generate
PYTHONPATH="$BROWSER_DEPS" \
  VOZ_BROWSER_EXECUTABLE="/Applications/Chromium.app/Contents/MacOS/Chromium" \
  VOZ_CAPTURE_DIR="/private/tmp/voz-window2-evidence" \
  "$PY_VOZ" -m pytest -q scripts/check-studio-onboarding.py
```

1. En el Composer, conectar la cuenta ficticia y elegir archivos en el Picker. El selector muestra únicamente opciones del catálogo ficticio de esa cuenta. La búsqueda empieza cuando el propietario guarda una selección.
2. Escribir «Encuentra la guía de mantenimiento». Hay tres candidatos de la primera página. Operaciones solo permite metadatos. Avanzar a la segunda página y elegir Taller sur.
3. Abrir de forma explícita los fragmentos del archivo elegido. Se muestran título, carpeta, revisión y hasta dos líneas citadas. Un resultado de búsqueda único tampoco se abre automáticamente.
4. Con el grant separado, seleccionar la línea 2 y proponer un texto. La revisión muestra antes y después. El backend calcula una huella ligada a actor, workspace, época de selección, archivo, revisión, línea y valores. No existe una ruta para aplicar el diff.
5. Revocar los archivos en la selección e intentar abrir de nuevo. El servidor rechaza el ticket anterior. El panel retira los resultados y refleja cero archivos seleccionados. Si la búsqueda tarda demasiado, el usuario puede reintentar.

[Homónimos en móvil](evidence/studio/window-2/drive-homonimos-390.png) · [Fragmentos citados en escritorio](evidence/studio/window-2/drive-fragmentos-1280.png) · [Diff que permanece sin aplicar](evidence/studio/window-2/drive-diff-local.png)

| Verificado | Pendiente |
| --- | --- |
| Dos espacios ficticios, archivo no seleccionable ausente, búsqueda de títulos y carpetas tras filtrar por actor y selección, tres candidatos por página, segunda página y cero coincidencias. | Ranking semántico. |
| Cursores cifrados vinculados a búsqueda, actor y época de selección. Elección cifrada separada de la lectura. Revocación, cambio de revisión e intento de usar URL o ticket ajeno rechazados. | Picker, scopes y revisión del proveedor con una cuenta de laboratorio autorizada. |
| Fragmentos acotados renderizados como texto. Un archivo de prueba contiene texto con etiquetas y órdenes. El sistema lo devuelve como dato y no lo ejecuta. | Contenido y permisos provenientes de Drive real. |
| Diff con grant separado y huella reproducible. Sin efecto al revisar y sin API de aplicación. | Edición de Docs o Sheets en proveedor. |
| 41 pruebas focalizadas en SQLite y 41 en PostgreSQL desechable, incluidas regresiones de Calendar y ManageEngine. Dos recorridos Chromium a 390 y 1280 px con foco, Escape, modo de movimiento reducido, timeout y reintento. Typecheck, locales ES/EN y generación Nuxt aprobados. | Validación con proveedores reales. |

El código implementa ranking por coincidencia de palabras y título. Las referencias al contrato de [`drive.file` y Picker](https://developers.google.com/workspace/drive/api/guides/api-specific-auth) sirven de criterio de alcance. No se habilitó búsqueda global, escritura de documentos, OAuth real, servicios de pago, llamadas ni despliegue. Twilio sigue siendo el único proveedor de telefonía.

### Segundo corte de la ventana 2 · rangos de Sheets

`acfd99e` añade permisos de rango y recibos de diff en el backend. `e2f05ab` integra el libro y la revisión en el Composer existente. Tras elegir el candidato **Inventario del taller**, el usuario selecciona **Repuestos** y abre `A1:C3`. Ve nueve valores, incluida una fórmula literal. En escritorio el grant permite proponer un reemplazo de texto solo en `B2`. En móvil hay lectura sin permiso de borrador. Los controles de lectura de Docs permanecen separados y el botón **Aplicar cambio** de Sheets está deshabilitado.

La bandera existente `STUDIO_DRIVE_FIXTURE` controla el laboratorio. El Picker otorga acceso de metadatos al archivo ficticio seleccionado. Las pestañas aparecen únicamente cuando son visibles y tienen algún rango autorizado. Lectura y borrador se configuran por separado con `STUDIO_DRIVE_FIXTURE_SHEET_GRANTS` en la forma `{workspace: {archivo: {pestaña: {read: [...], draft: [...]}}}}`. El runner usa `read: ["A1:C3","A2:B3"]` y `draft: ["B2"]` en escritorio. Los valores del grant se comparan antes de leer una celda.

El contrato acepta una celda o un rectángulo A1 dentro de A–Z y filas 1–99, con máximo **3 columnas × 4 filas**. Se normaliza a mayúsculas. Cada solicitud debe caber por completo en un solo rango autorizado. Los rangos completos, invertidos, discontinuos, con referencias a pestañas, las pestañas ocultas y los IDs ajenos se rechazan. Los valores pueden ser texto, números o fórmulas literales. La propuesta de este corte reemplaza una sola celda con texto literal de hasta 120 caracteres, incluso si comienza con `=`. El fixture no evalúa fórmulas ni abre enlaces.

- El [recibo del diff](evidence/studio/window-2/sheets-recibo-local.json) incluye la huella que liga actor y espacio, selección, archivo y revisión, pestaña y revisión, rango activo, celda, permiso, valores y operación. Una vista más reciente o una nueva elección invalida el ticket anterior. También se verifica expiración y revocación al preparar el diff. No existe una API de aplicación.
- [Rango y diff en escritorio](evidence/studio/window-2/sheets-rango-y-diff.png) y [rango de solo lectura en móvil](evidence/studio/window-2/sheets-rango-movil.png). El mismo comando de Chromium de la demo anterior reproduce Docs y Sheets. Verifica cambio de tipo, navegación de teclado y foco, ES/EN, movimiento reducido, timeout con reintento, cambio de rango y eliminación de la vista después de revocar lectura.
- 42 pruebas focalizadas aprobadas en SQLite y 42 en PostgreSQL desechable, con las regresiones de Docs, Calendar y ManageEngine. Pasaron los dos recorridos Chromium, el typecheck y las pruebas de locales. Se reutilizaron dependencias y se mantuvo más de 20 GiB disponibles.
- El laboratorio valida un único cambio de celda y usa exclusivamente datos ficticios. Quedan fuera de la evidencia la API real de Sheets, cuentas, scopes y permisos reales, escritura y fórmulas evaluadas. Twilio permanece como único proveedor telefónico y no se tocaron llamadas, números ni cotizaciones.

### Tercer corte de la ventana 2 · lotes de Sheets y confirmación aislada

- `aa8f5c1` amplía la revisión a lotes de **2 a 4 celdas** del mismo rango activo. La ruta conserva el contrato anterior de una celda. Autoriza todas las coordenadas y valida todos los reemplazos antes de leer los valores de la propuesta. Rechaza el lote completo si una coordenada se repite, no está permitida, queda fuera del rango o el cambio no usa texto literal. Ordena por fila y columna antes de calcular la huella, por lo que cambiar el orden de envío no altera el recibo.
- En la [revisión de escritorio](evidence/studio/window-2/sheets-lote-local.png), el taller cambia el stock de `B2` y propone texto que empieza con `=` en `C2`. El [recibo del lote](evidence/studio/window-2/sheets-recibo-lote.json) muestra los dos valores anteriores y propuestos. El selector deshabilita coordenadas duplicadas, cambiar a **Turnos** limpia el diff y **Aplicar cambio** permanece deshabilitado. El recorrido móvil conserva solo lectura.
- `4f4a6ef` agrega una confirmación exclusivamente de backend bajo `STUDIO_DRIVE_FIXTURE_SHEET_CONFIRM`, segunda bandera apagada por defecto. Solo funciona con SQLite en memoria o PostgreSQL local en la base descartable `voz_platform_test`. El endpoint exige confirmación explícita, token firmado con vencimiento, actor, espacio, selección y ejecución del laboratorio, y huella coincidente. Revalida vista, permisos y revisión antes de modificar una copia ficticia. Escribe la copia y un único recibo en la misma transacción. Un fallo al registrar el recibo revierte todo el lote. Un reintento válido recupera el mismo recibo.
- Pasaron **46 pruebas focalizadas en SQLite y 46 en PostgreSQL desechable**, con duplicados, revocación, expiración, actor, cambios concurrentes, obsolescencia y rollback. También pasaron dos recorridos Chromium con el segundo flag apagado, typecheck y comprobaciones de locales. La suite incluye regresiones de Calendar y ManageEngine. No se probó un proveedor real, no hay transporte externo de escritura y la confirmación de backend carece de entrada en el panel.

El comando Chromium de la demo anterior reproduce el lote con ambas capturas y el recibo de revisión. Para repetir solo las comprobaciones del lote y la confirmación en base desechable, ejecutar desde `backend` con el entorno de pruebas local.

```sh
"$PY_VOZ" -m pytest -q tests/test_studio_drive_fixture.py -k 'batch or confirmation'
```

### Cuarto corte de la ventana 2 · recibos entre sesiones

El commit `38c0690` separa la lectura histórica de una operación de los permisos actuales sobre archivo, pestaña y rango. Con ambas banderas habilitadas en la base descartable, el plan de Sheets devuelve `operationId` y `digest` antes de confirmar. Si se pierde la respuesta, una sesión autenticada del mismo propietario consulta:

```text
GET /api/v1/studio/fixtures/drive/sheets/fixture-receipts/{operationId}?digest={digest}
```

La respuesta contiene únicamente `fixture`, `status`, `operationId`, `digest` y `recordedAt`. No incluye archivo, rango, celdas ni valores. El recibo se compromete junto a la copia de fixture y se vincula al actor y a su espacio. Un ID inexistente, ajeno, malformado, con huella distinta o con evidencia que no coincide devuelve la misma respuesta 404. Un fallo de almacenamiento devuelve 503 y se vuelve a intentar el GET. Un 404 deja el resultado sin evidencia para el solicitante y nunca desencadena otra confirmación. Los registros locales anteriores sin actor y operación vinculados carecen de recibo histórico verificable.

| Contrato común | Calendar | Docs y Sheets |
| --- | --- | --- |
| Revisión previa | Identidad, calendario, intervalo, versión y guardas de autorización. | Identidad, selección exacta, archivo, revisión, pestaña, rango y permisos de celdas según la operación. |
| Confirmación | Un intento sobre el payload revisado. `done` mantiene su nombre en el panel de Calendar. | Docs se queda en un diff. Sheets sólo confirma la copia desechable bajo la segunda bandera. La proyección histórica usa `confirmed`. |
| Conciliación | GET consulta evidencia de esa operación. `uncertain` conserva la franja. | GET devuelve el recibo mínimo tras el commit, incluso si venció la confirmación o se revocaron los grants de contenido. |
| Ausencia y errores | Una consulta sin evidencia conserva el estado incierto. | Un 404 uniforme o un 503 deja pendiente la verificación. Se vuelve a leer, sin reenviar una escritura. |

`studio_receipts.py` define el vocabulario de estados de revisión y la forma mínima de recibo. El JSON anterior de Calendar conserva el campo `status` y su propio comprobante. No se unifican las autorizaciones ni los adaptadores. Un proveedor futuro debe demostrar cómo entrega evidencia de la misma operación antes de implementar reconciliación automática.

Se verificó una respuesta perdida después del commit, dos sesiones auténticamente separadas del mismo usuario ficticio, vencimiento y revocación, ausencia y colisiones, digest incorrecto y fallo de lectura. La recuperación emitió un solo POST de confirmación y las consultas siguientes fueron GET. Pasaron 47 pruebas focalizadas en SQLite, 47 en PostgreSQL descartable y dos recorridos Chromium con los assets existentes. Ambos flags permanecen apagados por defecto. El panel sigue sin una acción pública de escritura, y Twilio queda intacto como único proveedor de telefonía.

```sh
(cd backend && "$PY_VOZ" -m pytest -q tests/test_studio_drive_fixture.py -k receipt)
```

### Quinto corte de la ventana 2 · Notion de laboratorio

| Commit | Entrega |
| --- | --- |
| `b26e4b0` | Búsqueda acotada, paginación y lectura explícita de páginas o hijos con grants separados. |
| `fb9961c` | Selección, lectura de bloques citados y navegación de hijos en Composer. |
| `30243c0` | Propuesta local de subpágina con revisión del padre exacto y creación deshabilitada. |

El panel **Páginas Notion de laboratorio** usa `STUDIO_NOTION_FIXTURE`, apagada por defecto y limitada a desarrollo. `STUDIO_NOTION_FIXTURE_GRANTS` vincula cada espacio de prueba con páginas sintéticas. El runner configura ambos en memoria. Cada grant tiene una revisión y permisos separados para metadatos, lectura, hijos y propuesta local. La autorización se resuelve por actor y espacio antes del ranking por título. El cursor queda ligado a ese conjunto, su contexto y revisiones. Una página que solo tiene metadatos se puede distinguir por su contexto, sin permitir abrirla.

La lectura exige elegir la página y luego abrirla de forma explícita. Devuelve hasta dos fragmentos de texto con IDs de bloque. El panel renderiza las etiquetas y órdenes como texto literal. Un padre solo enumera hijos incluidos expresamente en su grant y con su propio grant. El cursor de hijos pertenece al padre exacto y la lectura posterior revalida también esa relación.

En escritorio, Taller sur tiene autorización separada para preparar un título y hasta 400 caracteres de contenido mínimo. La revisión muestra el título, contexto y revisión del padre exacto y una huella vinculada a actor, espacio, grant y contenido propuesto. **Crear subpágina** queda deshabilitado y no existe una ruta para ejecutar la propuesta. En móvil, la demo conserva lectura sin permiso de propuesta.

[Lectura móvil](evidence/studio/window-2/notion-pagina-390.png) · [Lectura y subpáginas en escritorio](evidence/studio/window-2/notion-pagina-1280.png) · [Propuesta sin crear](evidence/studio/window-2/notion-subpagina-propuesta.png)

Pasaron 51 pruebas focalizadas con SQLite y 26 con PostgreSQL desechable (Notion, Calendar y ManageEngine). También pasaron los dos recorridos Chromium (390 y 1280 px), el chequeo de tipos y la generación de Nuxt, cuatro pruebas de locales, tema y marca, y Ruff.

El mismo runner Chromium de la demo anterior comprueba los dos tamaños con teclado, foco, movimiento reducido, timeout y reintento, homónimos, páginas de solo metadatos, hijo no autorizado y revocación entre selección y apertura. Las pruebas de API añaden separación de espacios, cursores cruzados, cambios de revisión, límite de bloques y ausencia de una ruta de escritura. No se consultó Notion personal ni un proveedor real. Tampoco se verificó OAuth, permisos o paginación de la API real de Notion. Twilio se conserva como único proveedor de telefonía.

```sh
(cd backend && "$PY_VOZ" -m pytest -q tests/test_studio_notion_fixture.py tests/test_studio_drive_fixture.py tests/test_studio_calendar_fixture.py tests/test_studio_onboarding.py tests/test_studio.py tests/test_servicedesk.py)
```

### Sexto corte de la ventana 2 · Bloques Notion paginados

La página seleccionada mantiene su ticket de lectura. `POST /read` acepta un cursor opcional cifrado y autenticado de cinco minutos. Liga la continuación a su actor, espacio, grant, capacidad de lectura raíz, página, revisión y, si se eligió desde un padre, a ese origen. Cambios en el conjunto ordenado de fragmentos visibles invalidan el cursor incluso si la revisión del fixture quedó sin actualizar.

Se muestran dos bloques por página y hasta 24 por lectura, en orden del fixture. Antes de emitir el cursor se excluyen enlaces, bloques con padre y bloques fuera de la lista permitida si el grant la define. Los IDs repetidos cuentan una vez. No se devuelve un total. El Composer sustituye la página de fragmentos, mantiene la selección y mueve el foco al encabezado numerado o al error. Ante un timeout se puede reintentar la misma continuación y ante un conflicto o revocación se limpia la selección.

```sh
(cd backend && PYTHONDONTWRITEBYTECODE=1 ../../voz/backend/.venv/bin/python -m pytest -p no:cacheprovider -q tests/test_studio_notion_fixture.py)
node --test frontend/tests/studio-preferences.test.mjs
```

Se verificaron SQLite (6 pruebas), locales/tema/marca (4 pruebas), Ruff y la compilación en memoria del componente Vue y su plantilla. Queda pendiente comprobar en Chromium móvil y escritorio que el foco pasa al encabezado de la página 2 o al aviso de error, que el reintento conserva la página seleccionada y que la revocación deja el panel sin fragmentos. Reutilizar la demo de **Taller sur** con un build local cuando el disco tenga margen.

## Primer tramo de escritura y actualización · PostgreSQL

Base local `b72be69` en `studio/voz-saas-window-1`. La referencia local `origin/main` estaba en `becbf43`. El [inventario reproducible](VOZ-CONNECTOR-INVENTORY.md) contiene 220 filas de catálogo, Composer, fixtures, voz y ejecución registrada. La [guía de revisión y publicación](VOZ-CONNECTOR-RELEASE.md) registra los permisos y operaciones prioritarios, el nivel de prueba y el procedimiento de staging, smoke y reversión. Falta auditar cada operación aplicable contra el proveedor, sobre todo los API y scopes mínimos fuera del grupo prioritario. El inventario no certifica la cobertura de escritura del producto.

| Commit | Cambio |
| --- | --- |
| `0f8aeb0` | Runner de aceptación con comprobación del clúster PostgreSQL desechable y navegador migrado a PostgreSQL. |
| `46fea3a` | Revisar, confirmar, cancelar y conciliar alta de subpágina, edición de título o edición de un bloque permitido, solo sobre una copia sintética. |
| `d989fa8` | Inventario y guía de publicación. |

Pasaron 39 pruebas focalizadas en PostgreSQL 14.17 desechable, con inventario, Notion, Calendar y ManageEngine. Pasaron 2 recorridos Chromium de la paginación Notion en PostgreSQL, a 390 y 1280 px, incluidos foco, timeout/reintento y revocación. La prueba de escritura usó API. El botón público de creación sigue deshabilitado. El recibo histórico muestra solo ID, huella y fecha para el actor, sin contenido ni permiso de escritura. Los timeouts antes/después de confirmar se conciliaron con GET sin segundo POST. El ensayo no utilizó cuentas, telefonía ni transportes externos. Twilio conserva la telefonía.

Con el clúster PostgreSQL descartable local ya arrancado y un intérprete existente:

```sh
export PY_VOZ="$PWD/../voz/backend/.venv/bin/python"
export TEST_VOZ_PLATFORM_DATABASE_URL=postgresql+psycopg://voz_window2@127.0.0.1:55439/voz_platform_test
export TEST_VOZ_DISPOSABLE_PGDATA=/private/tmp/voz-window2-pg.7ORQmf/data
scripts/check-studio-postgres.sh tests/test_connector_inventory.py tests/test_studio_notion_fixture.py tests/test_studio_notion_mutations.py tests/test_studio_calendar_fixture.py tests/test_servicedesk.py
# Con frontend/.output/public generado y margen APFS:
PYTHONPATH=/private/tmp/voz-studio-window-1-browser312 \
  VOZ_BROWSER_EXECUTABLE='/Applications/Chromium.app/Contents/MacOS/Chromium' \
  scripts/check-studio-postgres.sh ../scripts/check-studio-onboarding.py
```

Próximo tramo para revisión: conectar al Composer la revisión del padre y de un campo de texto permitido, exponer la consulta segura de recibo después del timeout y repetir las pruebas de dos sesiones en navegador. Mantener apagada la capacidad por defecto y revisar el contrato oficial de Notion para validar recurso y campo antes de proponer un transporte real.

## Segundo tramo de escritura · Notion en Composer

Implementación y prueba del recorrido en `f7b944a`, sobre la base `11656f3`.

El panel de laboratorio presenta solo las acciones autorizadas por el backend. La selección y la revisión son pasos separados de la confirmación. Se ve el destino exacto, permiso, revisión, vencimiento y antes/después. La confirmación guarda la copia sintética y el recibo en la misma transacción. Los conflictos y revocaciones se vuelven terminales para la revisión rechazada. Ante una respuesta perdida la interfaz conserva el identificador y consulta por GET. Si el recibo no está disponible, la UI mantiene el resultado incierto y solo ofrece volver a consultarlo.

El flag `STUDIO_NOTION_FIXTURE_WRITE` sigue apagado por defecto, exige el fixture de Notion en desarrollo, el PostgreSQL local `voz_platform_test` y un permiso separado del workspace. El título y el bloque leídos reflejan la copia autorizada. La búsqueda sigue basada en el catálogo sintético inicial. La subpágina creada tiene un ID sintético en el recibo y el almacén, sin conceder acceso automático a ese recurso. El recibo del panel queda disponible durante la sesión del componente. Para recuperar tras recargar, el GET protegido exige el ID de operación y el mismo actor.

```sh
# Reusar las variables del tramo anterior, Chromium local y frontend/.output/public generado.
scripts/check-studio-postgres.sh tests/test_connector_inventory.py tests/test_studio_notion_fixture.py tests/test_studio_notion_mutations.py tests/test_studio_calendar_fixture.py tests/test_servicedesk.py ../scripts/check-studio-onboarding.py
node --test frontend/tests/studio-preferences.test.mjs
```

Pasaron 39 pruebas focalizadas de API e inventario y 2 recorridos Chromium sobre PostgreSQL desechable. También pasaron Nuxt typecheck y generate, cuatro pruebas de locales/tema/marca y Ruff. Los dos tamaños de Chromium prueban selección por teclado, foco al revisar y al terminar, cancelación, creación con pérdida de acuse y un solo POST, y ausencia de controles con el flag apagado. Móvil confirma un bloque y comprueba una revocación. Escritorio confirma un título y comprueba que una edición adelantada impide confirmar una revisión obsoleta. Sin staging ni proveedor real. [Candidata y checklist](VOZ-CONNECTOR-RELEASE.md) · [Siguiente contrato, Zendesk](VOZ-ZENDESK-FIXTURE-CONTRACT.md)

## Tercer tramo de escritura · Zendesk

Base `2bbdf21`, implementación y navegador en `40d29b2`. El [contrato Zendesk](VOZ-ZENDESK-FIXTURE-CONTRACT.md) enlaza las operaciones oficiales y delimita la copia local. El [inventario](VOZ-CONNECTOR-INVENTORY.md) suma seis entradas por ruta de fixture y anota evidencia independiente en búsqueda, elección, revisión, confirmación, cancelación y recibo.

El Composer busca por referencia o asunto y devuelve hasta tres tickets después de filtrar por workspace, actor y cuenta ficticia. El usuario elige el ticket y revisa la nota con visibilidad privada fija, destino exacto y revisión. El servidor construye `public=false` y rechaza una propiedad de visibilidad en cualquier cuerpo del cliente. La nota y el recibo se guardan atómicamente en la copia de PostgreSQL. Ambas banderas siguen apagadas. La confirmación no puede cambiar visibilidad, destinatarios, adjuntos ni campos del ticket.

Pasaron **45 pruebas sobre PostgreSQL desechable**, incluidas 4 de Zendesk y 2 recorridos Chromium. Escritorio ejercitó resultados homónimos, ticket de solo lectura, foco, confirmación privada, pérdida de acuse y recuperación por GET con un solo POST. Móvil verificó que Zendesk queda ausente cuando la bandera está apagada. Cancelación, concurrencia, separación de espacios, revocación y rollback antes de commit se probaron por API. Pasaron typecheck y generación acotada de Nuxt, cuatro pruebas de frontend y Ruff.

```sh
# Reusar las variables del primer tramo y Chromium local con frontend/.output/public generado.
scripts/check-studio-postgres.sh tests/test_connector_inventory.py tests/test_studio_zendesk_fixture.py tests/test_studio_notion_fixture.py tests/test_studio_notion_mutations.py tests/test_studio_calendar_fixture.py tests/test_servicedesk.py ../scripts/check-studio-onboarding.py
```

Pendientes de validación real: scopes y rol efectivos, concurrencia con `safe_update`, respuesta 429 y disparadores que puedan notificar en un tenant. Tampoco se verificó una escritura en el navegador móvil con el fixture encendido. La demo no usó credenciales, servicios externos ni datos reales. Twilio queda intacto. El próximo microcorte propuesto es [una nota de CRM ligada a un contacto HubSpot seleccionado](VOZ-HUBSPOT-NOTE-CONTRACT.md).

## Cuarto tramo de escritura · HubSpot

Base `31926ff`, implementación y pruebas en `c211419`. HubSpot y Zendesk comparten las rutas de revisión y recibo y el componente del Composer. Cada proveedor conserva sus permisos, datos, copias y recibos aislados. El [inventario](VOZ-CONNECTOR-INVENTORY.md) incorpora seis entradas para HubSpot con evidencia por operación. Las banderas de HubSpot y de su nota permanecen apagadas por defecto.

El Composer filtra contactos ficticios por actor, workspace y portal antes de la búsqueda. Muestra alias, referencia y contexto, sin correo. Elección y confirmación son acciones separadas. La revisión muestra portal, contacto exacto, texto y fecha UTC. PostgreSQL vincula la nota a ese único contacto y guarda la asociación y el recibo en el mismo commit. El estado incierto permite consultar el recibo por GET sin reenviar. Al elegir de nuevo el contacto autorizado, el contador confirma el efecto de la copia.

Pasaron **49 pruebas sobre PostgreSQL desechable**, incluidos dos recorridos Chromium a **390 y 1280 px**. Ambos confirmaron HubSpot con un solo POST tras perder el acuse y comprobaron una nota en el contacto seleccionado. También pasaron Zendesk móvil y escritorio con el fixture habilitado. Tras añadir la aserción de revisión competidora, se repitieron **8 pruebas focalizadas de HubSpot y Zendesk**. Cubren IDs iguales entre portales, permiso vencido, cambio de portal, cancelación, doble confirmación, revisión obsoleta, rollback y timeout. Pasaron Nuxt typecheck, generación acotada, cuatro pruebas de frontend y Ruff.

```sh
# Reusar las variables PostgreSQL y Chromium del primer tramo, con frontend/.output/public generado.
scripts/check-studio-postgres.sh tests/test_connector_inventory.py tests/test_studio_hubspot_fixture.py tests/test_studio_zendesk_fixture.py tests/test_studio_notion_fixture.py tests/test_studio_notion_mutations.py tests/test_studio_calendar_fixture.py tests/test_servicedesk.py ../scripts/check-studio-onboarding.py
```

Los recibos históricos de Zendesk conservan su formato y claves. Una selección o revisión Zendesk emitida antes de este cambio necesita volver a abrirse para incorporar la nueva vinculación al proveedor. El recibo del Composer conserva el ID durante la sesión del componente. La [prueba local](VOZ-HUBSPOT-NOTE-CONTRACT.md) no verifica OAuth, visibilidad real, cuentas de HubSpot, staging ni despliegue. Twilio quedó intacto. El siguiente corte recomendado es la revisión de un borrador Gmail solo en fixtures, documentada en el [roadmap](VOZ-SAAS-ROADMAP.md).

## Quinto tramo de escritura · Borrador Gmail

Base `b8808eb`, implementación y pruebas en `c118a02`. El Composer exige elegir una dirección sintética autorizada y revisar destinatario, asunto y cuerpo de texto simple. La vista previa y el guardado tienen permisos separados. Cancelar abre el editor sin un permiso de guardado heredado. Una revisión posterior invalida la anterior. El servidor revalida la huella contra su propio payload sellado, el actor, el espacio, el grant y el vencimiento. Guarda la copia y el recibo en la misma transacción PostgreSQL. Un acuse perdido da paso a GET sin otro POST de confirmación.

Pasaron **53 pruebas sobre PostgreSQL desechable**, incluidos **dos recorridos Chromium a 390 y 1280 px**, más **10 pruebas focalizadas de Gmail e inventario** tras endurecer la denegación de destinatarios. Escritorio editó, volvió a revisar y recuperó el recibo tras perder la respuesta, con un solo intento de guardado. Móvil comprobó el permiso de solo vista previa. La API comprobó vencimiento, revocación, concurrencia, rollback, aislamiento y rechazo de CC, CCO, HTML, adjuntos y envío. El POST de prueba a envío dio 404 en la API y 405 bajo el montaje estático del navegador. El ejecutor legado rechazó el ID de la copia. Nuxt typecheck, generación acotada, cuatro pruebas de frontend y Ruff también pasaron.

```sh
# Reusar PostgreSQL y Chromium del primer tramo, con frontend/.output/public generado.
scripts/check-studio-postgres.sh tests/test_connector_inventory.py tests/test_studio_gmail_draft_fixture.py tests/test_studio_hubspot_fixture.py tests/test_studio_zendesk_fixture.py tests/test_studio_notion_fixture.py tests/test_studio_notion_mutations.py tests/test_studio_calendar_fixture.py tests/test_servicedesk.py ../scripts/check-studio-onboarding.py
```

Las banderas siguen apagadas. El ID del recibo permanece durante la sesión del componente. La prueba no usó OAuth, Gmail API ni cuentas reales, y no incluyó staging. El [inventario](VOZ-CONNECTOR-INVENTORY.md) separa vista previa, guardado y envío ausente. El [checklist de release](VOZ-CONNECTOR-RELEASE.md) distingue los cambios de laboratorio revisables con flags apagados de los gates con cuentas de prueba. El [contrato](VOZ-GMAIL-DRAFT-CONTRACT.md) deja como siguiente corte un borrador Slack local para un canal elegido. Twilio permanece intacto.

## Sexto tramo de escritura · Slack

Base `c5b8005`, implementación y navegador en `9bf87fe`. El [contrato Slack](VOZ-SLACK-DRAFT-CONTRACT.md) describe elección por ID exacto, permisos separados para consultar y guardar, pertenencia al canal y texto literal. El panel muestra nombre, ID, equipo, visibilidad y texto antes de confirmar. La confirmación revalida revisión y permisos. La copia y el recibo se guardan juntos en PostgreSQL; la reconciliación solo consulta GET.

Pasaron **57 pruebas con PostgreSQL desechable**, incluidos dos recorridos Chromium a 390 y 1280 px. Escritorio eligió un canal privado y recuperó el recibo después de perder el acuse con un solo POST. Móvil probó vista previa sin permiso de guardado. La API cubrió menciones, pertenencia, canales ajenos con IDs repetidos, revisión obsoleta, revocación, cancelación, concurrencia y rollback. La API devuelve 404 al intentar publicar, alterar canales o ejecutar el borrador con el flujo legado. No hubo tráfico Slack. Pasaron Nuxt typecheck, generación acotada, cuatro pruebas de frontend y Ruff.

```sh
# Reusar las variables PostgreSQL y Chromium del primer tramo con frontend/.output/public generado.
scripts/check-studio-postgres.sh tests/test_connector_inventory.py tests/test_studio_slack_draft_fixture.py tests/test_studio_gmail_draft_fixture.py tests/test_studio_hubspot_fixture.py tests/test_studio_zendesk_fixture.py tests/test_studio_notion_fixture.py tests/test_studio_notion_mutations.py tests/test_studio_calendar_fixture.py tests/test_servicedesk.py ../scripts/check-studio-onboarding.py
scripts/check-studio-postgres.sh tests/test_connector_release_guards.py tests/test_connector_inventory.py tests/test_studio_slack_draft_fixture.py
```

La evaluación de release se separó del código. Hubo **14 pruebas PostgreSQL** de banderas, inventario y Slack. Incluyen valores por defecto y rutas inactivas con banderas forzadas en configuración de staging, producción y aceptación. La [evaluación local](VOZ-RELEASE-READINESS-LOCAL.md) compara el corte de código con `origin/main` registrado en `becbf43`. GitHub exigió autenticación en la consulta anónima del HEAD remoto. Quedan pendientes la punta remota viva, versión desplegada y smoke con cuentas de prueba en staging. Twilio no se modificó.

## Tramo de aceptación · contrato Notion fijado

Base `3697d79`. En `0d64e43` se conserva `Notion-Version: 2026-03-11`. El cliente web omitió la consulta vacía, excluyó páginas y bloques en papelera y diferencia un cursor incompleto de un fin de lista. El [contrato Notion](VOZ-NOTION-PINNED-CONTRACT.md) incluye las guías oficiales, las fronteras del lector conectado y las diferencias entre fixture y transporte.

Pasaron **24 pruebas en PostgreSQL desechable**. Dos sesiones y dos PIDs confirmaron la misma propuesta de laboratorio, con una subpágina y un recibo compartido. Otra prueba con dos PIDs mantuvo el PATCH ficticio pendiente mientras una segunda solicitud recibió 409. La repetición posterior obtuvo el acuse del flujo legado con un solo PATCH total. La prueba de compatibilidad preservó conexión, selección y acuse previo al inicializar las tablas existentes sin DDL. Las comprobaciones locales confirmaron que los estados de autorización de fixtures siguen apagados y las rutas representativas devuelven 404 fuera de desarrollo permitido.

```sh
scripts/check-studio-postgres.sh --tb=short \
  tests/test_notion_pinned_contract.py tests/test_studio_notion_mutations.py \
  tests/test_studio_notion_fixture.py tests/test_connector_release_guards.py \
  tests/test_catalog_http.py tests/test_platform.py -k 'notion or fixture_routes'
```

Quedan pendientes la paginación visible del panel Notion conectado, la conciliación de timeouts del append legado con el proveedor y el smoke en staging. El siguiente corte propuesto es un recorrido Chromium que consuma el cursor del contenido en Ajustes sin recorrer hijos y que congele el criterio de búsqueda por cursor. La unidad menor para revisión de release es el cambio de lectura API de Notion con su contrato HTTP ficticio, al aplicar una selección de commits sobre la punta remota autorizada. No hubo llamada a Notion real ni cambios de despliegue; Twilio se preservó.

## Integración local de release con GitHub main

`review/studio-release-c2045cd` integra `c2045cd0209a18c369d93698f830e42a4788babf` y `e83841c3c0825d5b4f71f083b5b1b28594e5590d` en `034a759992b4f2dc0da33b7b6370f65ba3ee4480`. El respaldo `backup/studio-pre-release-e83841c` preserva la punta anterior. Pasaron 58 pruebas PostgreSQL, 3 Chromium, 11 Node, typecheck, generación Nuxt y empaquetado Worker. El [informe de candidata](VOZ-RELEASE-READINESS-LOCAL.md) registra los comandos, el alcance, la conservación de roster/ManageEngine y los gates de reversión. Staging y producción siguen pendientes. La lectura Notion conectada conserva el pin y todavía requiere exponer el cursor en Ajustes.

## Ajustes de Notion conectado · paginación

Base `d0df9dd`, rama local separada `review/notion-connected-pagination`, implementación en `f32c714`. Ajustes conserva el criterio original de búsqueda y puede continuar después de un lote de contenido vacío. Los resultados se deduplican por ID. El cursor se cifra, caduca después de diez minutos y queda ligado al actor, workspace, instalación, autorización, API y consulta o página. La continuación de lectura revalida la revisión. Revocar acceso limpia el panel. El texto se renderiza literalmente y los hijos siguen pasando por selección explícita.

Pasaron **34 pruebas sobre PostgreSQL desechable**, incluido el recorrido Chromium de Ajustes a 390 px con Notion simulado, además de catálogo y ManageEngine. Pasaron typecheck, generación Nuxt, cuatro pruebas Node y Ruff. El recorrido cubrió teclado, foco, consulta congelada, lote vacío, reintento tras 503, duplicados y revocación. El contrato HTTP cubrió cursor cruzado entre espacios, cambio de versión y de token, y revisión obsoleta.

```sh
scripts/check-studio-postgres.sh --tb=short tests/test_notion_pinned_contract.py tests/test_servicedesk.py tests/test_integration_catalog.py ../scripts/check-notion-connected.py
```

No se repitió el smoke de release anterior. El [informe](VOZ-RELEASE-READINESS-LOCAL.md) separa este corte de `90fe910` y distingue pruebas sin efectos de los gates de proveedor para Google, Gmail y Slack. La imagen API y staging siguen pendientes. Twilio quedó intacto.

## Google Workspace · paquete de escritura de laboratorio

Base `556fe59`, código en `02f0148`. El [contrato Google](VOZ-GOOGLE-WRITE-LAB.md) documenta cuatro operaciones y sus gates. Calendar añade una prueba de reprogramación existente que rechaza un ETag obsoleto sin repetir PATCH. Docs reemplaza una línea con revisión obligatoria. Drive renombra el archivo elegido con un grant independiente. Sheets añade la validación del payload RAW de celdas exactas en el flujo existente. Los tres contratos nuevos ejecutan solo `MockTransport` y conservan los flags apagados por defecto.

Pasaron **27 pruebas en PostgreSQL desechable**, incluidos dos recorridos Chromium, además de Nuxt typecheck, generación, cuatro pruebas Node y Ruff. El Composer de escritorio confirmó Docs, perdió el acuse y recuperó por GET tras un solo POST. Drive se validó por API. Sheets conserva su confirmación de laboratorio por API y su control de guardado público deshabilitado. Calendar se validó por API con transporte interceptado. Ningún proveedor recibió solicitudes.

```sh
scripts/check-studio-postgres.sh --tb=short tests/test_google_lab_calendar.py tests/test_studio_google_write_wire.py tests/test_studio_drive_fixture.py tests/test_connector_inventory.py tests/test_connector_release_guards.py ../scripts/check-studio-onboarding.py
```

Quedan pendientes la autorización y concurrencia reales por recurso, la revisión remota de Docs/Drive/Sheets y la conciliación de efectos desconocidos con cada proveedor. El próximo corte local puede profundizar en la conciliación y protección de versión de Drive/Sheets antes de proponer staging. La revisión remota y Twilio quedaron intactos.

## Continuación de la ventana 1

| Commit | Cambio verificado |
| --- | --- |
| `784a10d` | Respuestas confirmadas en servidor, recuperación en una sesión nueva, descarte y revisión independiente del intake. |
| `dd35ee1` | El Composer exige la revisión guardada del intake y rechaza preparar o aplicar sobre un avance descartado, vencido o sustituido. |
| `be9a032` | Contrato aislado de cita en Calendar con adaptador ficticio e idempotencia transaccional. |
| `6772459` | Recuperación de avances de la versión anterior, guardados solo en la pestaña, y captura del conflicto entre sesiones. |

La prueba de escritorio registra la cuenta desde el formulario, guarda el objetivo y abre un segundo contexto de Chromium con un login independiente. La segunda sesión retoma el avance. Una edición adelantada en esa sesión impide sobrescribirlo desde la primera hasta cargar la revisión guardada. Se repitieron la omisión y el retorno de OAuth, la edición y la simulación de texto. El navegador guarda solo la respuesta aún sin confirmar y el estado de interfaz en su pestaña. El servidor guarda respuestas confirmadas y el paso durante 24 horas desde la última edición. El descarte y la aplicación de una propuesta ligada borran el avance de forma explícita. El contenido vencido se elimina en la siguiente consulta. La conexión, sus secretos y los permisos del agente se gestionan por separado.

El contrato de cita usa `/api/v1/studio/fixtures/calendar`. Está limitado al entorno local `development` con `STUDIO_CALENDAR_FIXTURE=true` y fuera del modo de aceptación con proveedores. La bandera viene apagada. El endpoint devuelve 404 fuera de ese entorno. El contrato ofrece franjas ficticias de 30 minutos, valida una zona IANA y devuelve un resumen junto a una huella de la propuesta, tenant, payload, revisión y vencimiento de cinco minutos. Confirmar hace una sola inserción ficticia en la base local. Un reintento da el mismo recibo con cargo cero. La API rechaza un intervalo ocupado, una revisión cambiada, una confirmación de otro tenant y un vínculo alterado o vencido. En ese corte, el fixture aún carecía de entrada en el panel. El adaptador usa exclusivamente la base local.

### Evidencia de la continuación

- **307 pruebas de backend aprobadas, 15 omitidas** en la suite normal. **16 aprobadas** en el conjunto focalizado de Studio, onboarding y cita ficticia, con SQLite y con PostgreSQL desechable. La variante PostgreSQL confirma desde dos solicitudes concurrentes y comprueba un solo evento.
- **2 recorridos de Chromium aprobados**. Móvil migra y descarta un avance de la versión anterior. Escritorio prueba el [conflicto entre sesiones](evidence/studio/window-1/conflicto-sesiones.png). Los servicios externos fueron interceptados. También pasaron los tipos de Nuxt, la generación del panel, las cuatro verificaciones de locales, contraste y marca, y Ruff en los archivos Python nuevos o editados.
- Comandos focalizados desde `backend` con Python de pruebas y, para la concurrencia PostgreSQL, `TEST_VOZ_PLATFORM_DATABASE_URL` apuntando solo a la base descartable `voz_platform_test`.

```sh
"$PY_VOZ" -m pytest -q tests/test_studio.py tests/test_studio_onboarding.py tests/test_studio_calendar_fixture.py
```

La recuperación se verificó con sesiones independientes de la cuenta ficticia y con aislamiento entre propietarios. El caso de cita cubre el contrato de confirmación y el efecto transaccional local. En ese corte seguían pendientes la validación con proveedor, el selector de calendario autorizado, la revisión en el panel y la conciliación frente a timeout. En ese corte el ensayo era un guion fijo de texto para el taller.

## Cierre de la ventana · citas en el panel

| Commit | Cambio |
| --- | --- |
| `fb08a94` | Cancelación transaccional, bloqueo de confirmaciones invalidadas y consulta de recibo para resultados inciertos. |
| `f2013a4` | Revisión de cita, corrección, confirmación y conciliación visibles en Pruebas bajo la bandera del fixture. |

Desde **Pruebas → Citas de laboratorio**, el propietario elige una franja, indica zona IANA y escribe el resumen. El modal de revisión muestra calendario ficticio, inicio, fin y resumen. Cancelar o pulsar Escape cancela esa propuesta y permite corregir el formulario. Una propuesta vencida, de otra revisión o de una ejecución anterior del laboratorio requiere una nueva revisión. La bandera permanece apagada por defecto y la API devuelve 404 fuera del entorno local permitido.

Si el envío pierde su respuesta, el panel conserva el identificador de la operación en la pestaña y muestra el resultado como incierto. **Consultar estado** realiza una lectura. Si existe recibo del mismo identificador, muestra la confirmación. Si el adaptador no dejó un recibo, mantiene el estado pendiente y la franja ocupada para impedir otro intento. El adaptador ficticio deposita sus efectos en SQLite o PostgreSQL local. Para una integración real aún hay que definir conservación de idempotencia, consulta de evidencias del proveedor, reconciliación y manejo operativo de reservas pendientes.

- **17 pruebas focalizadas aprobadas** en SQLite y PostgreSQL desechable para Studio, onboarding y Calendar. Cubren bandera apagada, doble confirmación concurrente en PostgreSQL, cancelación sin efecto, revisión obsoleta, expiración, revocación, timeout con recibo y timeout sin recibo. El caso de revocación frente al reinicio fue verificado en SQLite.
- **2 recorridos de Chromium aprobados** con regresión del onboarding. Móvil verifica que la bandera apagada oculte el control y cierre la API. Escritorio verifica foco, Escape, cancelación, doble activación y pérdida de respuesta después de un único POST. La consulta de estado recuperó el recibo sin otro envío.
- [Revisión de la cita](evidence/studio/window-1/cita-revision.png), [resultado incierto](evidence/studio/window-1/cita-incierta.png) y [recibo conciliado](evidence/studio/window-1/cita-conciliada.png). Las capturas usan datos ficticios. Pasaron TypeScript, la generación de Nuxt, las pruebas de locales y contraste y Ruff de los módulos revisados.

## Permisos por calendario y demo local

Los commits `789d84f` y `2d522cb` separan permisos de **disponibilidad** y **creación** para los calendarios ficticios `calendar-fixture` y `calendar-overflow`. El fixture conserva un borrador activo por workspace. El listado resuelve el propietario en servidor y solo muestra calendarios habilitados para ese espacio. La API de creación vuelve a validar el calendario y los campos `start`, `end`, `timezone` y `summary`. La revisión liga actor, tenant, calendario, campos, revisión de grant y borrador. Cambiar un grant exige una revisión nueva. Los recibos anteriores y los resultados inciertos siguen consultables por su actor sin ejecutar de nuevo.

El laboratorio usa `STUDIO_CALENDAR_FIXTURE=true` y `STUDIO_CALENDAR_FIXTURE_GRANTS`, un objeto JSON de workspaces a calendarios. La configuración por defecto deja la bandera apagada y los grants vacíos. El runner configura ambos en memoria y usa dos calendarios, uno con lectura y creación y otro solo de lectura. La configuración manual, si se requiere en un entorno descartable, tiene este formato. El identificador de workspace debe pertenecer a un usuario ficticio.

```json
{
  "ID_DEL_WORKSPACE_FICTICIO": {
    "calendar-fixture": {
      "revision": "v1",
      "availability": true,
      "create": true,
      "fields": ["start", "end", "timezone", "summary"]
    },
    "calendar-overflow": {
      "revision": "v1",
      "availability": true,
      "create": false
    }
  }
}
```

Para reproducir el alta, la reanudación del onboarding, el ensayo de texto, la selección de calendario y la reserva ficticia, ejecutar desde el worktree con las dependencias locales descritas abajo.

```sh
npm --prefix frontend run generate
PYTHONPATH="$BROWSER_DEPS" \
  VOZ_BROWSER_EXECUTABLE="/Applications/Chromium.app/Contents/MacOS/Chromium" \
  VOZ_CAPTURE_DIR="/private/tmp/voz-window1-grants-evidence" \
  "$PY_VOZ" -m pytest -q scripts/check-studio-onboarding.py
```

| Verificado | Límite de la evidencia |
| --- | --- |
| 30 pruebas focalizadas en SQLite y 30 en PostgreSQL desechable. Dos espacios, dos calendarios, lectura sin creación, creación sin lectura por API, ID ajeno, campos restringidos, revocación, actualización posterior y dos confirmaciones concurrentes sobre una franja. | Autorización de un borrador por workspace en el fixture. No evalúa un catálogo de varios agentes por workspace ni scopes de Google reales. |
| Rechazos definitivos del adaptador falso 403/409/429, con código de máquina y `Retry-After` para 429. Timeout con y sin recibo, incluido acceso de conciliación después de revocar creación. | Una respuesta definitiva no tiene recibo. Un resultado desconocido retiene la franja para conciliación. No hay transporte real ni cola operativa de conciliación. |
| Dos recorridos Chromium con alta, onboarding, prueba, cotización, [calendario solo de lectura sin confirmación habilitada](evidence/studio/window-1/cita-calendario-solo-lectura.png) y confirmación en calendario autorizado. ManageEngine aprobado por su suite focalizada. | La prueba de escritorio pierde la respuesta de un POST ficticio y recupera el recibo con GET. No usa credenciales reales. |
| Números y cotizaciones siguen sobre la integración existente de Twilio y sus fixtures. | Twilio es el único proveedor de telefonía hasta nuevo aviso. No se ejecutaron compras, llamadas, cargos, cambios externos, push ni despliegue. |

## Frontera tipada del adaptador Calendar

El commit `6fd46f7` introduce en `backend/voz/calendar_booking.py` disponibilidad, reserva de un solo intento y conciliación de solo lectura. El adaptador local devuelve `Reserved`, `Rejected` o `Uncertain`. La API conserva las respuestas del panel. El adaptador simulado puede devolver 403, 409 o 429 como rechazos definitivos, o un resultado incierto con evidencia disponible o ausente. Esos resultados no reejecutan la escritura.

El identificador del evento nuevo deriva del espacio y la operación. El recibo queda ligado a ese identificador, al calendario y a la huella del payload autorizado. La conciliación verifica tanto el recibo como los datos de la fila de evidencia. Se rechazan divergencias de operación, calendario, ID de evento, huella y contenido. Los recibos locales anteriores mantienen su ID cuando una fila del mismo espacio y operación contiene los mismos campos. Una conciliación sin evidencia coincidente conserva la franja y la incertidumbre.

- Pasaron 37 pruebas focalizadas en SQLite y 37 en PostgreSQL desechable para Studio, Calendar, onboarding y ManageEngine, incluidos permisos revocados, colisión concurrente, 429, timeout con y sin evidencia, y metadatos de recibo cruzados. La UI mantiene su contrato de respuesta y los dos recorridos de Chromium aprobados conservan el onboarding y comprueban un solo POST seguido por consulta de estado.
- El smoke test desde `backend` usa las pruebas locales y configura la bandera y los grants en memoria. No requiere cuentas, secretos ni scopes de proveedor.

```sh
"$PY_VOZ" -m pytest -q tests/test_studio_calendar_fixture.py
```

La receta Chromium de la sección anterior arma el recorrido completo de forma aislada. Para una integración futura quedan por decidir la evidencia que entregará el proveedor, la política de retención y conciliación, y su validación en una cuenta de pruebas autorizada. La implementación actual carece de transporte de escritura real. La integración de Twilio se conserva.

## Ensayo determinista con dos borradores

El commit `0ab55e0` usa el saludo de la revisión guardada y proyecta objetivo, tareas, permisos y derivación a un conjunto fijo de guiones. Evalúa el permiso vigente además de la configuración del agente antes de mencionar Calendar o una solicitud de cita. Una prohibición reconocida de agendar mantiene el recorrido de recepción. Las instrucciones privadas solo se usan para reconocer intenciones limitadas. Las respuestas son plantillas y la única frase del borrador que se reproduce es el saludo público. El ensayo no verifica ni predice cómo razonaría un modelo.

- [Taller en escritorio](evidence/studio/window-1/ensayo-taller-1280.png). Disponibilidad de Calendar permitida en el borrador, con el alcance ficticio de solo lectura. El guion dice explícitamente que no consultó horarios. La urgencia termina en una derivación de ejemplo.
- [Recepción en móvil](evidence/studio/window-1/ensayo-recepcion-390.png). Nuevo saludo guardado, consulta general y toma de mensaje. El guion omite Calendar y las reservas.
- Pasaron 38 pruebas focalizadas en SQLite y 38 en PostgreSQL desechable, incluidas Calendar y ManageEngine. Verifican revisión obsoleta, sustitución del saludo, permiso expirado, determinismo, ausencia de secretos en la respuesta y cero solicitudes a proveedores durante el ensayo. Los dos recorridos de Chromium también pasaron. Para reproducirlos, usar el comando del navegador aislado de la sección de demo. La prueba de escritorio usa OAuth y Calendar ficticios.
- Twilio sigue siendo el único proveedor de telefonía. El ensayo usa el backend local y no emite llamadas, no consume créditos y no genera efectos externos.

## Caso recorrido

1. Alta ficticia desde Acceder y entrada a Agentes. Studio pide objetivo, tareas, reglas y escalamiento en turnos separados.
2. El objetivo de agendar mantenimientos activa la recomendación de Calendar. La tarjeta del servidor explica la consulta de libre/ocupado del calendario principal. El teclado abre y cierra el modal y recupera el foco.
3. Tras denegar, el usuario retoma sus respuestas. En móvil se omite. En escritorio se reintenta y se acepta un grant ficticio. El grant y el permiso de lectura para el agente se deciden por separado.
4. El Composer prepara y recupera la propuesta de servidor. Antes de aplicar se puede corregir saludo e instrucciones. Una revisión obsoleta devuelve 409. Se descarta, se crea otra a partir de la revisión actual, se edita y se vuelve a cargar.
5. El ensayo lee el saludo y selecciona un guion de recepción o de citas con base en la intención, las acciones permitidas y la regla de derivación guardadas. La voz, una consulta real de disponibilidad y la generación libre permanecen fuera de esta evidencia.
6. Uso muestra saldo leído del servidor, crédito promocional, consumo contabilizado y un estimado condicional. El catálogo abre una cotización con vigencia y alquiler separados. Se cerró sin adquirir un número.

## Matriz de evidencia

| Superficie | Real local | Fixture | Pendiente |
| --- | --- | --- | --- |
| Alta, sesión, panel y borrador | Chromium, Nuxt compilado y FastAPI. Persistencia de propuesta y revisión del espacio. | Cuenta de prueba, taller ficticio, base aislada. | Alta OB Auth con una cuenta de prueba autorizada. Recuperación entre dispositivos. |
| Calendar | URL oficial de Google, PKCE, estado de un uso, validación de sesión y tenant, token cifrado, verificación de scope al revisar. | Denegación, cancelación, fallo de intercambio, scope excesivo, reintento, grant mínimo y desconexión/revocación antes de aplicar. | Consentimiento real y lectura en Google. Confirmar la política del cliente OAuth ante scopes que se acumulan. |
| Ensayo | Backend y vista leen una revisión guardada. En caso de revisión obsoleta se rechaza la operación. | Texto para el taller. Cero cargos, sesiones de voz, llamadas y escrituras en proveedor. | Prueba con audio y coste medido en un entorno autorizado. |
| Saldo, uso y cotización | Ledger y lectura de saldo, formato de tarifa y vigencia, vista de cotización. | Filas de uso por tenant e inventario de EE. UU. simulado. | Precio o disponibilidad con un proveedor real. Checkout y compra quedan para validación separada. |
| Conectores del roadmap | Contratos y catálogos existentes revisados. | La tarjeta nueva cubre Calendar. | Capacidades adicionales, recurso, campos y confirmaciones de cada proveedor. |

## Evidencia visual

- [Calendar denegado en móvil](evidence/studio/window-1/recorrido-390.png) y [permiso de disponibilidad](evidence/studio/window-1/permiso-390.png).
- [Revisión del borrador](evidence/studio/window-1/borrador-1280.png) y [ensayo de texto](evidence/studio/window-1/ensayo-1280.png).
- [Cotización con tarifas e inventario ficticios](evidence/studio/window-1/cotizacion-390.png).

## Verificación local

La base del Composer pasó 11 pruebas antes del cambio. El checkout inicial estaba limpio y tenía 37 GiB disponibles. El Mac conserva 34 GiB libres después de la verificación. La prueba del recorrido compilado abrió servidores de loopback en puertos libres. El ensayo legado usó el puerto 3089 con PostgreSQL desechable UTF-8 en loopback. La app productiva y los procesos de Cauce quedaron fuera del laboratorio.

Ejecutar desde este worktree con los entornos de pruebas locales `PY_VOZ` y `BROWSER_DEPS` definidos. `PY_VOZ` apunta a un Python 3.12 con los paquetes bloqueados del backend. `BROWSER_DEPS` apunta a los paquetes de Playwright para ese mismo intérprete.

```sh
(cd backend && "$PY_VOZ" -m pytest -q)
npm --prefix frontend ci --prefer-offline --no-audit --no-fund
npm --prefix frontend run typecheck
npm --prefix frontend run generate
node scripts/build-worker.mjs
node --test tests/worker.test.mjs frontend/tests/*.test.mjs
PYTHONPATH="$BROWSER_DEPS" \
  VOZ_BROWSER_EXECUTABLE="/Applications/Chromium.app/Contents/MacOS/Chromium" \
  VOZ_CAPTURE_DIR="/private/tmp/voz-studio-window-1-evidence" \
  "$PY_VOZ" -m pytest -q scripts/check-studio-onboarding.py
```

- Backend local con SQLite. **305 pruebas aprobadas, 15 omitidas**. Las variantes omitidas requieren PostgreSQL desechable para sus escenarios de transacción y bloqueos.
- Composer y OAuth en SQLite tras las últimas guardas. **3 pruebas focalizadas aprobadas**. Se comprueba cambio de sesión con el mismo navegador, preservación del grant previo y scope revocado durante revisión.
- Chromium local. **2 recorridos aprobados** a 390 y 1280 px con movimiento reducido. Alta visible, cambio a inglés y vuelta a español, denegación/cancelación de modal, omisión/reintento, restauración, rechazo de revisión obsoleta, cotización sin compra, cero cargos y foco de ensayo.
- PostgreSQL desechable UTF-8. **16 pruebas aprobadas** para Composer y onboarding, incluidos los 2 recorridos anteriores con Chromium, SDK de audio, micrófono y Calendar sintéticos. La verificación usa `TEST_VOZ_PLATFORM_DATABASE_URL` contra la base descartable `voz_platform_test` y ejecuta `pytest -q backend/tests/test_studio.py backend/tests/test_studio_onboarding.py scripts/check-studio.py` con `backend` y Playwright en `PYTHONPATH`.
- Tipos Nuxt, generación estática, compilación del Worker y **12 pruebas Node aprobadas**. Ruff y `git diff --check` aprobados en los archivos revisados.
- Referencias públicas inspeccionadas con Chromium del Mac. [Vapi Composer](https://docs.vapi.ai/composer), [OAuth de Google](https://developers.google.com/identity/protocols/oauth2/web-server), [Calendar freeBusy](https://developers.google.com/workspace/calendar/api/v3/reference/freebusy/query) y [alcances de Drive](https://developers.google.com/workspace/drive/api/guides/api-specific-auth).

## Decisiones de alcance

- Las respuestas confirmadas del intake, la propuesta y la revisión aplicada permanecen en servidor. Las respuestas aún sin confirmar y las ediciones de revisión sin aplicar se recuperan en la pestaña. Se eligió un recorrido autenticado y se postergó la vista de invitado.
- La detección de agenda parte de objetivo y tareas. La propuesta guiada compone instrucciones directamente desde las cuatro respuestas. La edición manual y las plantillas anteriores siguen disponibles.
- Calendar solicita solo `calendar.freebusy` en el flujo nuevo. Se rechaza la acumulación de scopes más amplios que devuelva Google y se preservan conexiones existentes. El callback oficial coincide con el de Calendar del proyecto. El paso de revisar permite habilitar la lectura de forma explícita si el grant sigue vigente.
- El estimado usa 30–60 llamadas entrantes de 5 minutos a un número estadounidense, con fecha de cálculo, tarifa de plataforma configurada y redondeo por llamada. La medición deshabilitada se muestra como estimación no disponible. El alquiler del número va separado. El consumo registrado sale de movimientos `usage` del workspace y muestra segundos y cargos contabilizados.
- La rama se ejecutó localmente con datos ficticios. No se hizo push, despliegue, adquisición, envío, escritura remota de negocio ni cambio de permisos del equipo.

## Siguiente prompt

> Siguiente hito pequeño. Agrega paginación de bloques al lector de Notion ya autorizado. Liga cada cursor al actor, espacio, página y revisión, y vuelve a comprobar el grant antes de cada página. Conserva fragmentos como texto literal y demuestra que revocar el permiso entre páginas impide seguir leyendo. Usa fixtures y deja la propuesta de subpágina sin ejecutar.

## Sprint de conectores · Google en Composer

Worktree `/Users/oscarbahamonde/Desktop/voz-studio-window-1`, rama local `review/notion-connected-pagination`, base de este tramo `c625039`. `8185d15` implementa el renombre en Composer. `d87eb44` añade el guardado ficticio de Sheets, el test de reagendamiento y las guardas del laboratorio. El [inventario](VOZ-CONNECTOR-INVENTORY.md) y la [guía del laboratorio](VOZ-GOOGLE-WRITE-LAB.md) registran las capacidades y el nivel de evidencia.

- **Drive.** En Documentos de laboratorio, seleccionar la guía de Taller sur, abrir sus fragmentos y revisar un nombre nuevo. La revisión muestra el ID, la carpeta y ambos nombres. Editar o cancelar invalida la revisión visible. Confirmar guarda el nombre en la copia PostgreSQL. Si se pierde el acuse, Consultar estado recupera el recibo por GET sin reenviar el PATCH ficticio. La búsqueda usa todavía los títulos del catálogo sintético inicial.
- **Sheets.** Seleccionar el inventario de Taller sur, pestaña Repuestos, rango A1:C3. Revisar dos celdas autorizadas y guardar el lote ficticio. Para mostrar el control en Composer se necesitan `STUDIO_DRIVE_FIXTURE`, `STUDIO_DRIVE_FIXTURE_SHEET_CONFIRM` y `STUDIO_DRIVE_FIXTURE_SHEET_UI_SAVE`; sus valores por defecto son falsos. Aplicar cambio permanece deshabilitado. El lote usa RAW y conserva fórmulas como texto. Una respuesta perdida tras guardar se recupera por GET. Si el transporte da timeout, la consulta devuelve conciliación pendiente al propietario y la copia queda intacta.
- **Calendar.** En Chromium se reservó un caso simulado sin invitados, se eligió un horario distinto y se confirmó el reagendamiento en ambos tamaños. PostgreSQL también verificó por separado el contrato PATCH interceptado, con `If-Match`, `sendUpdates=none` y rechazo del segundo intento tras 412.
- **Ámbito.** 28 pruebas aprobaron, incluidas las dos de Chromium. Después aprobaron 37 pruebas focalizadas de inventario, guardas de release y ServiceDesk en PostgreSQL. Cuatro pruebas Node verificaron locales y preferencias. Typecheck, generación estática y Ruff aprobaron. Aceptación en PostgreSQL desechable `voz_platform_test` sobre loopback y Chromium compilado a 390 y 1280 px. Los scopes se comprueban mediante el contrato del transporte ficticio y los permisos de recurso del laboratorio. El alcance de OAuth y ACL de proveedor, precondiciones remotas, imagen API, staging y producción quedan pendientes. Twilio sigue siendo el único proveedor de telefonía.

Para reproducir, usar `npm --prefix frontend run typecheck`, `npm --prefix frontend run generate` y el corredor `scripts/check-studio-postgres.sh` con el PostgreSQL desechable, `PY_VOZ`, `VOZ_BROWSER_EXECUTABLE` y Playwright local. Ejecutar las pruebas en secuencia y dejar `VOZ_CAPTURE_DIR` sin definir para evitar capturas.

```sh
scripts/check-studio-postgres.sh --tb=short tests/test_studio_google_write_wire.py \
  tests/test_studio_drive_fixture.py tests/test_google_lab_calendar.py \
  tests/test_connector_inventory.py tests/test_connector_release_guards.py \
  ../scripts/check-studio-onboarding.py
node --test frontend/tests/studio-preferences.test.mjs
```

**Siguiente corte.** Revisar la candidata por separado con flags apagados y conservar la rama remota de revisión en su SHA publicado. Como corte de producto fuera de Google, el registro ya incluye la preparación WooCommerce de una incidencia para revisión por pedido/SKU. Verificar primero si ese borrador local puede persistirse y recuperarse con permiso por recurso y recibo mínimo. Excluir cobros, reembolsos, pedidos y envíos externos del corte. Revisar imagen y staging cuando el Mac tenga margen y se autorice el destino exacto.

## Sprint de conectores · comercio

Base local `7ecf008` en `review/notion-connected-pagination`. El [contrato y matriz de comercio](VOZ-COMMERCE-FIXTURES.md) describe condiciones por conector y clasificación de publicación. WooCommerce confirma una nota interna en copia PostgreSQL y comprueba su REST con un fake. Shopify conserva un borrador operativo local ligado al pedido. Stripe conserva la lectura de los dos IDs autorizados y la vista previa se limita al estado interno de la factura. Mercado Pago del negocio, Mercado Libre y QuickBooks se clasifican por registro, sin añadirles transporte.

Aprobaron 49 pruebas con PostgreSQL, incluidos ambos recorridos Chromium. Después del ajuste de Stripe aprobaron 16 pruebas de retail e inventario, incluidas lecturas bloqueadas por caso ajeno o modo real. También aprobaron typecheck, generación estática, Ruff y cuatro pruebas Node. Para reproducir con el mismo entorno de PostgreSQL desechable y Playwright local, generar antes el frontend y ejecutar:

```sh
scripts/check-studio-postgres.sh --tb=short tests/test_studio_commerce_fixture.py \
  tests/test_studio_zendesk_fixture.py tests/test_studio_hubspot_fixture.py \
  tests/test_connector_inventory.py tests/test_connector_release_guards.py \
  tests/test_crm_lab.py tests/test_retail_lab.py ../scripts/check-studio-onboarding.py
```

El siguiente corte es revisar la candidata aislada con flags apagados. Para ampliar comercio, priorizar verificación de un metafield privado de app en Shopify o diseñar autorización de solo lectura de un pago de prueba de Mercado Pago, separado de la facturación de Voz. Falta verificar imagen y staging. Twilio sigue intacto.

## Sprint de conectores · aceptación por superficie

Base local `e13f27c` en `review/notion-connected-pagination`. El [reporte normalizado](VOZ-CONNECTOR-COVERAGE.md) deriva del inventario y de los tipos del código. Cuenta 120 funciones por conector antes de cruzarlas con superficie, 128 combinaciones funcionales, 43 asignaciones y 46 anuncios o listados en sus propios denominadores. Las fases HTTP de una revisión cuentan como una sola función. La prueba de snapshot detecta cambios en el registro, y la tabla conserva los orígenes y el nivel por fila.

- **Composer.** 28 funciones en el alcance del inventario, con 26 fixtures y 2 operaciones ausentes de forma explícita. Hay 26 con evidencia PostgreSQL y 25 de navegador.
- **Configuración.** 76 funciones registradas o de laboratorio, con 5 pruebas de contrato/PG atribuibles y 3 de navegador. Crear subpágina o editar título/bloque de Notion se atribuye a Composer; Ajustes conserva búsqueda, lectura y la ruta de nota existente.
- **Voz.** 24 funciones incluyendo tres brechas deliberadas. Cuatro tienen contrato y PG, tres de ellas con un intercambio sintético de eventos. La sesión válida del relay consulta Calendar por la ruta de lectura; una cuenta ajena no puede redimir el ticket. Intentos de crear o reagendar una cita, crear subpágina de Notion o añadir una nota Zendesk se rechazan en el relay. Las banderas de Composer no habilitan esos comandos en voz, y la ruta legada rechaza nombres de proveedor fuera de su contrato. Notion solo muta la copia al recibir la confirmación exacta en el fixture activo. Zendesk exigió digest y confirmación explícita en la copia local. ServiceDesk y Gmail legado conservan los flujos con aprobación. La prueba de voz usa eventos sintéticos de texto y llamadas de herramienta, sin audio de personas ni llamadas reales.
- **Release.** Solo cambian el reporte, su generador y pruebas. No hay cambios en las rutas de despacho, adaptadores, permisos, flags, migraciones ni telefonía. Staging y proveedor real no tienen evidencia atribuida en este reporte.

Pruebas secuenciales en PostgreSQL desechable. Primera aceptación de reporte, runtime, Notion/Zendesk, Calendar, ServiceDesk y comercio: 72 aprobadas y 10 variantes omitidas. Pasada de contratos y navegador: 31 aprobadas, incluidos Composer móvil/escritorio y Notion conectado. Verificación final focalizada de runtime y snapshot: 57 aprobadas.

```sh
(cd backend && python -m voz.connector_coverage)
scripts/check-studio-postgres.sh --tb=short tests/test_connector_inventory.py \
  tests/test_preview_budget.py tests/test_studio_notion_mutations.py \
  tests/test_studio_zendesk_fixture.py tests/test_servicedesk.py \
  tests/test_platform.py::test_agent_only_drafts_owner_approves_email
```

El siguiente lote debe cubrir las operaciones registradas sin evidencia local antes de ampliar voz. Priorizar publicación de política y aprobación legada de Calendar, selección de destino y revocación en Microsoft, y prueba de nota Notion de Ajustes con transporte interceptado. Una futura propuesta de Notion o Zendesk iniciada desde voz requiere un despacho de laboratorio autorizado y una revisión explícita en Composer, con la ejecución ligada al actor y sin habilitación en producción.

## Sprint de conectores · Calendar legado y Microsoft

Base `72cda5a` en `review/notion-connected-pagination`. La [matriz](VOZ-CONNECTOR-COVERAGE.md) cuenta ahora 122 funciones distintas y 130 combinaciones por superficie. Las pruebas de este corte se atribuyen a Ajustes y voz de Calendar y a la lista de calendarios de Graph. El Composer mantiene sus capacidades y flags de laboratorio.

- **Google Calendar.** Ajustes muestra disponibilidad y escritura por separado, considerando tanto el grant almacenado como el scope efectivo del token si está declarado. La voz con permiso de lectura puede consultar FreeBusy en el calendario autorizado. La prueba de política publicada y la prueba con token degradado comprobaron el rechazo de creación no autorizada, cambio de calendario y solicitud de reagendamiento. Una aprobación legada existente comprueba de nuevo escritura antes de consultar disponibilidad o insertar. Si la renovación reduce el grant, se conserva esa reducción y los reintentos posteriores ya no invocan el proveedor. La API requiere confirmación del titular. El formulario deja la invitación desmarcada y el cuerpo sin opt-in usa `sendUpdates=none` y omite asistentes. El laboratorio restringido sigue exigiendo la decisión explícita sin invitación. [FreeBusy](https://developers.google.com/workspace/calendar/api/v3/reference/freebusy/query) · [Events.insert](https://developers.google.com/workspace/calendar/api/v3/reference/events/insert)
- **Microsoft.** Graph `GET /me/calendars` se limita a la cuenta delegada seleccionada y devuelve ID, nombre y capacidad efectiva de edición. `canEdit` del recurso requiere además `Calendars.ReadWrite` para presentar escritura en Voz. Una cuenta ajena fue rechazada antes de Graph. La renovación ficticia con scopes adicionales mantuvo la ACL local, una respuesta con permisos reducidos cerró la consulta y una revocación local durante la renovación impidió reactivar la conexión. No se extrapola esta evidencia a las rutas Outlook legadas ni a un tenant real. [Calendarios de Graph](https://learn.microsoft.com/en-us/graph/api/user-list-calendars?view=graph-rest-1.0) · [Renovación en Entra](https://learn.microsoft.com/en-us/entra/identity-platform/v2-oauth2-auth-code-flow#refresh-the-access-token)

Primera aceptación verde: 37 pruebas PostgreSQL con Chromium móvil y escritorio, incluida la elección de invitación en Ajustes. Pasada final focalizada: 17 pruebas PostgreSQL, incluido el filtro efectivo de escritura de la lista de Graph, la regresión de reservas de Microsoft y snapshot de la matriz. Typecheck, generación estática, Ruff y cuatro pruebas Node aprobaron.

Ejecutar con la base desechable existente y su directorio exacto. Compartir la DSN verificada con la fixture de comercio y seleccionar solo sus variantes PostgreSQL.

```sh
export TEST_COMMERCE_DATABASE_URL="$TEST_VOZ_PLATFORM_DATABASE_URL"
scripts/check-studio-postgres.sh --tb=short tests/test_studio.py \
  tests/test_google_lab_calendar.py tests/test_preview_budget.py \
  'tests/test_commerce.py::test_calendar_resource_refresh_does_not_expand_grant_and_revocation_wins[postgres]' \
  'tests/test_commerce.py::test_429_token_recovery_and_revoke_releases_reservation[postgres]' \
  tests/test_studio_onboarding.py ../scripts/check-studio-onboarding.py
```

La candidata requiere revisión coordinada de API y frontend para que la casilla y la acción de aprobación se publiquen juntas. El frontend anterior puede enviar `calendarInvite: true` sin una elección separada. No hay migración ni flag nuevo. Staging e imagen siguen pendientes. Siguiente corte: validar la nota de Notion conectado desde Ajustes, con digest y vencimiento en una revisión visible, y probar que una renovación o revocación entre revisión y ejecución impide el PATCH. Mantener el contrato de notas ya existente y usar transporte interceptado.

## Compatibilidad de publicación · invitación de Google Calendar

Base `0311c7e`. El envío requiere un comprobante sellado de elección positiva emitido desde la solicitud en Ajustes, ligado a actor, workspace, acción, digest de revisión, calendario y vencimiento. Emitirlo no consulta Google. La ejecución revalida permisos y vigencia. Una solicitud cancelada, cambiada o caducada y cualquier comprobante faltante o incompatible bloquean el envío. La aprobación se registra una sola vez mediante el cambio condicional de estado y revisión.

- **API nueva con frontend antiguo.** El `calendarInvite: true` sin comprobante recibe 409 con instrucción para volver a Ajustes. La aprobación sin invitación sigue funcionando, incluido el checkbox antiguo de «Reservar sin invitar».
- **API nueva con frontend nuevo.** La casilla empieza desmarcada. Al marcarla y aprobar, el cliente solicita el comprobante y lo presenta al ejecutar. El día y destinatario quedan ligados a la revisión aprobada.
- **Frontend nuevo con API anterior inmediata (`0311c7e`).** La casilla desmarcada envía el mismo `false`. El intento positivo se detiene si falta la ruta de comprobante. El cliente nuevo nunca manda `calendarInvite: true` como fallback. Para despliegue gradual, actualizar primero toda la API que recibe aprobaciones y después el frontend. No dejar réplicas antiguas detrás del mismo balanceador mientras clientes antiguos puedan pedir invitaciones con su valor por defecto.

Aceptación local: 20 pruebas de PostgreSQL, incluidos Chromium móvil/escritorio, Calendar, Gmail legado, degradación de scope, expiración, cancelación, revisión cambiada y rechazo del cliente antiguo. El transporte estuvo interceptado. Typecheck y generación estática aprobados. Sin migraciones, OAuth real ni lanzamiento.

## Notion B2B · contexto paginado y citado

Base `4fcc997`. El lector del laboratorio CRM usa únicamente la página y el padre preautorizados en el grant de prueba. Conserva `Notion-Version: 2026-03-11` y consulta como máximo cuatro lotes de hasta 20 bloques directos. Compara la identidad y última edición de la página antes y después de cada lote. Conserva una cita al párrafo del caso por ID de bloque. El contenido se usa como dato de consulta y el borrador local conserva la cita en su recibo. No se siguen subpáginas ni enlaces, ni se habilita lectura por URL. Cursor vacío no final, repetición, presupuesto agotado, revisión cambiada o permiso revocado bloquean el resultado completo. Si se retira o cambia el grant después de leer, se bloquea preparar un borrador con el recibo anterior.

Pasaron 137 pruebas de adaptadores, laboratorio CRM, catálogo y contrato Notion, con flujos de API en PostgreSQL desechable y transporte interceptado. En la pasada final de verificación aprobaron 14 pruebas del snapshot, el justificante Calendar y la paginación Notion. La [matriz](VOZ-CONNECTOR-COVERAGE.md) atribuye esta evidencia a configuración y laboratorio B2B. Ajustes de Notion conectado y la voz conservan sus alcances propios.

El siguiente gate es desplegar la protección de invitaciones de forma coordinada en staging y comprobar tráfico entre versiones con cuenta sintética y fakes antes de considerar publicación. Para Notion B2B queda por verificar la representación del contexto citado desde el panel visible en móvil y la política de acceso sobre un tenant de staging, con autorización separada. Sin evidencia de staging o proveedor real.

## Candidata `e6e92f0` · smoke de release

El [registro de release](VOZ-RELEASE-READINESS-LOCAL.md) contiene el SHA exacto, las mediciones Colima/APFS, el hash local del Worker, las referencias de GitHub y las instrucciones de reproducción. Se verificó la API del árbol `e6e92f0` en loopback con PostgreSQL 14.17 y se empaquetó el Worker desde el mismo árbol. No se pudo acotar el pico de BuildKit sobre el piso de 20 GiB y la imagen Docker queda pendiente. El destino privado continúa sin corroborar.

En PostgreSQL aprobaron 32 pruebas de guardas, ServiceDesk y Notion conectado en la primera pasada. El test nuevo de Notion B2B requería activar el gate de laboratorio después del arranque del servidor de desarrollo para conservar la validación de arranque de aceptación; al corregir el harness aprobó en Chromium móvil. La cita del segundo lote aparece en el panel y se conserva en el borrador local. La prueba bloquea tráfico fuera de loopback en el navegador y finge los GET exactos de Notion en el backend. También aprobó la comprobación nueva de Calendar en escritorio: si el endpoint de comprobante devuelve 404, el panel muestra el error y no ejecuta la invitación.

El siguiente gate sigue siendo identificar el destino de staging, acreditar espacio y caché para la imagen y verificar el par con las banderas apagadas allí. Si se reduce el alcance, revisar primero el par de consentimiento de Calendar. Twilio permanece intacto.

## Cobertura acotada · Slack, Gmail y nota conectada de Notion

Base `dea1a48`. El buscador Slack filtra por nombre e ID dentro de la intersección concedida de lectura y membresía. El mismo ID sintético puede resolverse en dos equipos, cada uno con su propio nombre autorizado. Las búsquedas de usuarios, DMs, canales privados sin membresía y destinos ajenos devuelven cero resultados. Se mantiene la elección por ID del canal exacto y el transporte de publicación sigue ausente. El laboratorio B2B legado conserva su contrato separado de consulta puntual.

El borrador Gmail admite un único archivo fijo del catálogo de fixtures. `STUDIO_GMAIL_DRAFT_FIXTURE_ATTACH` está apagada por defecto. El permiso de adjuntar se limita a actor y destinatario, separado de guardar. La revisión muestra destino, nombre, MIME, tamaño y SHA-256. La huella y la autorización se vuelven a verificar antes de guardar. El recibo conserva solo el resumen de la operación. La copia local conserva la referencia y sus metadatos, sin subir archivos, exponer bytes ni añadir una ruta de envío o nuevos scopes.

La nota existente de Notion conectado conserva `Notion-Version: 2026-03-11`. Exige confirmación booleana explícita y vuelve a comprobar la selección y la conexión exacta que se resolvió antes de registrar el claim. PostgreSQL verificó que perder la selección o cambiar de instalación entre esas validaciones bloquea el PATCH sin crear recibo. Se conserva la deduplicación de solicitudes de nota existente. No se introdujo un editor ni una nueva ruta de proveedor.

Pruebas sobre PostgreSQL desechable y fakes HTTP. Pasaron 28 pruebas, incluido Chromium móvil. El recorrido de escritorio pasó las aserciones de búsqueda, selección, adjunto, revisión y recuperación de recibos de Slack y Gmail, y falló más adelante antes de seleccionar la casilla de Calendar tras una recarga. Se añadió espera por el panel cargado y se dejó sin repetir por el margen de unos 3 MiB sobre 20 GiB. No se atribuye una pasada completa de escritorio. Typecheck, generación estática, Ruff, cuatro pruebas Node y comparación de ambos snapshots aprobaron.

Siguiente gate: repetir solo Chromium de escritorio cuando haya margen. Para una release pequeña, revisar por separado la protección de la nota conectada de Notion, con la prueba del PATCH fijado y pérdida de selección/instalación. Los cambios Slack/Gmail requieren el par API/frontend solo para mostrar los controles nuevos en laboratorio; la bandera de adjuntos permanece apagada. Imagen, staging y proveedores reales no se probaron.

## Ajustes de Gmail y Slack · límites de lectura y borrador

Base `eaa7e97`. Se conserva `2c088ab` como alternativa de release separada. El [registro de conectores](VOZ-CONNECTOR-RELEASE.md) añade el diff exportado, checklist y gates de Google, Notion y Microsoft.

Gmail en Ajustes ahora identifica el recurso por hilo, ancla, instalación y grant en vez de usar solo el destinatario. Un token efectivo sin lectura retira el recurso del panel. Slack admite solo el canal fijado y el grant local `channels:read`; la consulta exacta comprueba miembros, privacidad, canal compartido y respuesta con ID ajeno antes de emitir una verificación. Asignar esas capacidades guarda un borrador local.

Antes del despacho del borrador de Gmail, el runtime revalida el estado, el texto y el destino y rechaza cualquier adjunto fuera del contrato de laboratorio. La continuación MCP también comprueba los argumentos que se aprobaron en el reto frente al borrador vigente. Una confirmación de borrador no habilita envío; el ejecutor legado de Gmail vuelve a exigir `gmail.send` y rechaza perfiles de solo lectura. Cambiar cuerpo, destinatario o adjunto en las pruebas no produjo un segundo POST ni permitió enviar.

En PostgreSQL desechable, la pasada amplia aprobó 45 pruebas. La pasada focalizada de Ajustes, permisos y snapshots aprobó 29. Después de añadir las guardas del reto MCP aprobaron 42 pruebas de contrato/runtime, inventario y legado. Los transportes estuvieron interceptados, sin builds ni navegador. Intervalos UTC de carga: 13:41:54–13:42:09, 13:43:17–13:43:24 y 13:44:20–13:44:34. PostgreSQL quedó detenido después de cada pasada. Verificaciones de navegador, imagen y staging no se ejecutaron en este tramo.

Siguiente corte propuesto: ligar el correo legado y Microsoft comercial a una revisión de destinatario y contenido comparable al comprobante de Calendar, exclusivamente con transporte ficticio, y validar que una concesión de solo lectura no entre a ninguna rama de escritura. Conservar el subconjunto Notion como vía pequeña e independiente.

## Aprobación exacta de comunicaciones

Base `3f0c1b7`. Gmail y Outlook legado exigen revisión positiva ligada al titular, workspace, conexión instalada, destinatario normalizado y digest de la solicitud. El asunto y cuerpo forman parte del digest. El formato legado admite un destinatario; rechaza CC, CCO, adjuntos, hilo arbitrario y asuntos multilínea. La conexión vuelve a comprobar scopes específicos antes del despacho. Una aprobación anterior al cambio de contenido, permiso o conexión queda inutilizable. Clientes antiguos reciben rechazo si no presentan comprobante. Después de un timeout, el titular puede consultar el estado mínimo de la operación por GET; un resultado incierto permanece bloqueado para evitar reenvíos.

El correo comercial de Microsoft liga la revisión al tenant, cuenta, actor, receta, destinatario, asunto, cuerpo, documento origen y SHA-256 de los adjuntos existentes de la cotización. El worker verifica una huella vigente antes del POST y solo almacena actor, digest y caducidad como comprobante. Tras un acuse perdido, la consulta de Elementos enviados exige el marcador de la operación, el asunto y el destinatario exactos, con CC/CCO vacíos. Un 202 acredita aceptación del request y la coincidencia en Elementos enviados acredita ese recibo, sin confirmar entrega. Mail.Send es independiente de Mail.Read. [Contrato Graph](https://learn.microsoft.com/en-us/graph/api/user-sendmail?view=graph-rest-1.0)

En Slack, la revisión más nueva suplanta a la pendiente del mismo actor y workspace. El digest sigue ligado al canal y texto exactos. Adjuntos, creación de canal, unión y publicación permanecen fuera de la capacidad existente.

Aceptación secuencial en PostgreSQL desechable: 33 pruebas de correo, Slack, Gmail y regresiones Graph. Pasaron 19 pruebas focalizadas después de probar permiso Mail.Read y caducidad en la aprobación comercial. La última pasada de conciliación con CC ajeno, guardas de release e inventario aprobó 12 pruebas. Typecheck, generación estática, Ruff y cuatro pruebas Node aprobaron. No se repitió Chromium ni se verificó staging. Intervalos de carga final UTC: 13:52:17–13:52:25 para frontend, 13:52:40–13:52:52, 13:53:48–13:53:54 y 13:54:35–13:54:40 para PostgreSQL. La matriz conserva 29 filas Composer, 83 de configuración y 24 de voz, con niveles por superficie.

Gate de publicación reversible: desplegar API y workers comerciales como par, mantener los envíos antiguos en espera durante el recambio y abrir después el frontend nuevo. No volver a ejecutar los efectos inciertos ni dar por válidas aprobaciones antiguas sin comprobante. El estado comparte el esquema existente y puede conservarse durante rollback. Si se quiere volver al worker anterior, primero debe quedar impedido el despacho de trabajos pendientes bajo un contrato sin las guardas nuevas. La alternativa local de un solo archivo `2c088ab` de Notion sigue intacta.

Siguiente corte: en staging aislado, probar el recambio API/worker y reconfirmación después de una aprobación caducada, con un buzón sintético y documentos de prueba. En ausencia de destino acreditado, añadir un smoke local del recambio que conserve los recibos y verifique la UI de revisión comercial con un adaptador ficticio. Sin llamadas ni envíos reales.

## Recambio local y gates de staging

- Rama local `review/notion-connected-pagination`, worktree `~/Desktop/voz-studio-window-1`. API y frontend candidato del ensayo en `1861aaacb4dea9556a99d6c34cea68fa72061bca`. Evidencia reproducible en `3971208` y checklist por proveedor en `9aa5f66`. Se confirmó `c2045cd` como ancestro local. La rama remota de revisión de `90fe910` queda intacta.
- Mismo PostgreSQL 14.17 para `c2045cd` → `1861aaa` → `e6e92f0`. Pasaron los tres smoke API, 33 pruebas enfocadas en PostgreSQL y siete Node. El formulario nuevo no envió después del 404 de revisión antigua. La solicitud de Outlook de resultado incierto persistió durante el fallback y no se reenvió.
- `135a85060b3e2010e49cf643d811e7e78f861b71` es un cambio posterior separable. Ajustes de Microsoft limita cada cursor a su colección de calendarios, carpeta o tablas del libro. Cuatro pruebas PostgreSQL pasaron con Graph interceptado, incluyendo página corta con cursor, cambio de recurso sin petición posterior y regresión de renovación/revocación sin ampliar permisos. Repetir con `scripts/check-studio-postgres.sh`, `TEST_COMMERCE_DATABASE_URL` igual a la URL PostgreSQL descartable, y `tests/test_commerce.py -k 'postgres and (test_settings_resource_pagination_preserves_collection or test_calendar_resource_refresh_does_not_expand_grant_and_revocation_wins)'`. La primera selección de pytest incluyó accidentalmente casos parametrizados SQLite. Se corrigió el selector y la aceptación que se registra corresponde exclusivamente a PostgreSQL.
- Opción mínima y reversible: `review/notion-note-guard-c2045cd` en `2c088ab13eba8907840b90386ce59ef335f38f8c`. Padre directo `c2045cd`. Conserva aparte el cambio de nota Notion y sus tres pruebas de PostgreSQL.
- Próximo corte: validar el artefacto inmutable de la opción pequeña solo cuando se conozca el destino autorizado y el pico de escritura de Docker. Ensayar pausa y drenaje de workers, reutilización de recibos y smoke API/Worker en staging desechable, con flags apagados. Pendientes imagen, staging, worker antiguo en el recambio y comprobación externa de la punta remota actual. No hubo push, deploy ni efectos de proveedor en este corte.

## Pausa del worker comercial y límites de contexto

`65ee96b` reutiliza la compuerta de admisión existente de Microsoft en el loop de producción y permite probarla con dos instancias lógicas y checkpointers distintos sobre PostgreSQL 14.17. El transporte Graph interceptado retuvo un envío en curso mientras el segundo worker dejó intactos los encolados. Se drenó el primero con acuse perdido. Tras reanudar, el contacto sin permiso vigente falló sin escribir, el cancelado permaneció cancelado y el worker reabierto consultó el recibo de correo sin un segundo POST. Este escenario pasó con `scripts/check-studio-postgres.sh 'tests/test_commerce.py::test_durable_quote_approval_isolation_and_uncertain_send[postgres]'` y `TEST_COMMERCE_DATABASE_URL` igual a la URL PostgreSQL descartable. El test espera explícitamente el acuse y verifica el estado en la base durante la pausa.

En `backend/voz/commerce_queue.py`, `claim` usa la cola durable `CommerceJob` con `FOR UPDATE SKIP LOCKED`, estado y lease. En cambio Gmail, Outlook y HubSpot legados en `backend/voz/actions.py` escriben directamente tras el claim de `Operation` a `executing`. La pausa comercial no detiene esos handlers. El recambio anterior verificó el bloqueo de reintento de una operación legada incierta. Para el despliegue falta un ensayo real de parar admisión y dejar terminar solicitudes legadas, drenar consumidores comerciales y arrancar los workers de los SHA anterior y nuevo sin superposición. La aceptación actual usa dos workers en un proceso de pruebas y la misma versión de código. No sustituye ese ensayo de procesos ni el staging.

Segunda fase: diez casos PostgreSQL de Graph y Notion. Ajustes exige la colección exacta y rechaza una proyección `$select` distinta antes de consultar el cursor; el token de continuación sin proyección explícita conserva la ruta y pasa intacto. El lector Notion del laboratorio conserva la cita del bloque autorizado y descarta el atributo de enlace sin seguirlo; los casos de cursor roto, revisión cambiada y revocación quedan bloqueados. Se probó el contrato de contexto del backend, sin nueva herramienta ni ejecución audio de voz. Repetir con `tests/test_commerce.py tests/test_crm_lab.py -k 'notion_paged_context_is_cited_only_after_review_of_same_grant or (postgres and (test_settings_resource_pagination_preserves_collection or test_calendar_resource_refresh_does_not_expand_grant_and_revocation_wins))'` bajo el mismo runner.

Siguiente gate: contar con artefactos inmutables y destino de staging privado autorizado para ensayar apagado, drenaje y arranque con versiones realmente distintas de API y worker. Mantener el release mínimo Notion `2c088ab` separado. Sin build, push, despliegue ni tráfico de proveedores en este corte.

## Admisión de despacho legado

`ce332cdbb952d096b6e8769a3de345b8a3b51f9f` añade pausa independiente para Gmail, Outlook y HubSpot y recibo GET mínimo para esos tres flujos. La configuración permanece explícita por proceso y requiere una compuerta de ingreso durante el recambio con versiones anteriores. Casos concurrentes y smoke loopback con PostgreSQL 14.17 y proveedores falsos. Confirmación tardía, revocación, cancelación local y recibo incierto se verificaron con dos sesiones. Ver secuencia exacta, límites de la pausa y procedimiento de rollback en [VOZ-RELEASE-READINESS-LOCAL.md](VOZ-RELEASE-READINESS-LOCAL.md).

Opción corta `2c088ab` preservada. Diff reconstruible con `git diff --binary c2045cd..2c088ab -- backend/voz/notion.py`, exportado a `/private/tmp/voz-notion-release.0HWf4r/2c088ab.patch`. SHA-256 `fd8def0386dcecfe21c8f0b491b73377c2fb288b829390ddb629bc8362b9a8c1`. No se construyó Docker ni se probó staging remoto. El siguiente gate es acreditar presupuesto de capas y caché o usar un destino de build autorizado, luego ejecutar staging aislado con la secuencia de pausa y dos versiones reales.

## Preparación de edición acotada en Google Docs

La edición de una línea del Composer queda implementada y simulada. La ruta usa Picker y grants ficticios, separados del anexo de aceptación que fija el documento por configuración. Proveedor real y staging pendientes. El nuevo contrato simula rechazo, acuse incompleto y pérdida después de aceptación. Usa dos sesiones PostgreSQL, recibo mínimo y bloqueo de una segunda revisión si el resultado quedó incierto. [Contrato y pasos concretos de piloto](VOZ-GOOGLE-WRITE-LAB.md). Antes de habilitar un adaptador real hacen falta revisión de código, Picker verificado, concesión por archivo y un claim anterior al envío que sobreviva la caída de proceso. No se añadieron rutas ni capacidades de proveedor.

## Reserva durable de edición Docs

Se completó el claim previo a escritura simulada con las filas existentes de `operations`. Primero se reserva la revisión. Una segunda transacción revalida contexto y confirma el estado de despacho junto con la marca por documento antes de invocar el fake. Otra sesión puede retomar una reserva vigente con confirmación explícita, pero una interrupción después de admisión queda incierta y bloquea reenvíos u otras ediciones sobre la copia. El comprobante final se consulta una y otra vez sin despacho. Revisar la definición del grant de Picker real y la integración de la conciliación del proveedor antes de activar escritura. No se añadieron flags de transporte ni se extendió esta reserva a otros conectores. [Contrato de Docs y checklist](VOZ-GOOGLE-WRITE-LAB.md).

## Cobertura de Configuración y voz comercial

El informe inicial 120/128 era una fotografía anterior. El generador actual conserva 128 funciones distintas y 136 combinaciones en Composer, Configuración y voz. El cambio añade evidencia PG y HTTP interceptado para cuatro lecturas de Configuración y las once propuestas locales derivadas de Salesforce, Pipedrive, Intercom y Freshdesk. La evidencia verifica las propuestas como conjunto de cambios locales, no su ejecución en proveedor. Una huella del grant liga la lectura al destino, scopes y credencial. Cambiar ese grant invalida la preparación y el acceso a un borrador previamente generado mediante el mismo recibo. Una lectura de sandbox histórica sin la huella requiere volver a consultar. Pipedrive rechaza una búsqueda incompleta con cursor y respuestas ambiguas sin seguir paginación.

Dos recorridos nuevos de voz sintética ejercitan la receta comercial publicada, la admisión de llamada de herramienta, PostgreSQL, worker y Graph interceptado para disponibilidad y búsqueda de contacto. Devuelven solo disponibilidad o identificador y nombre. Con revocación después de encolar, el worker no consulta al proveedor. Cobertura solo de API y herramienta sintética, sin navegador nuevo, audio, scopes reales, staging ni producción.

Repetir en PostgreSQL desechable con `scripts/check-studio-postgres.sh tests/test_crm_lab.py tests/test_connector_inventory.py tests/test_servicedesk.py` y, para voz, la misma URL en `TEST_COMMERCE_DATABASE_URL` con `tests/test_commerce.py -k 'postgres and test_voice_read_from_published_recipe_with_revocation'`. Regenerar los dos informes desde `backend` con `python -m voz.connector_coverage` y `python -m voz.connector_inventory`. Siguiente cuello de botella: verificar Picker real en un entorno aislado y contrastar archivos homónimos y revocación, según el [objetivo y criterios del piloto](VOZ-GOOGLE-WRITE-LAB.md).

## Empaquetado y smoke de la candidata exacta

`10242f7d582f947596d23d3a6f5e0ae892e1b61b` conserva su árbol. El build de imagen se intentó en Colima y se detuvo en `uv sync` por el guard preventivo de APFS. No hay imagen candidata ni staging remoto. El Worker se empaquetó con 81 activos del frontend cuyo árbol coincide con el SHA, y pasaron siete pruebas Node. En el runtime instalado, API exacta y PostgreSQL 14.17 pasaron pausa, despacho simulado y recuperación con 20 flags apagados. Pasaron además 35 regresiones PG, con Chromium de escritorio, Calendar, ManageEngine y recuperación del worker. [Huellas, comandos y siguiente gate](VOZ-RELEASE-READINESS-LOCAL.md).

## Imagen local verificada y lectura de cabecera Excel

La imagen local `sha256:ad2e3264b3b66887f291cb14440e63fc61effbfe70e82650e613005122c113ab` corresponde exactamente a `b61dc84`. Con caché temporal de uv de 512 MiB pasó auditoría de capa, arranque normal y tres smoke PostgreSQL 17.9 en un namespace de loopback aislado. El [recibo de imagen](VOZ-RELEASE-READINESS-LOCAL.md) incluye insumos, huellas, comandos y espacio observado. No se publicó ni se verificó staging.

El commit separable `3d805cb` en Ajustes de Excel pide solo `headerRowRange` de la tabla elegida. Conserva `Files.ReadWrite` como scope mínimo documentado para esa lectura, sin cargar filas y sin reutilizar la ruta que consulta rangos para la ejecución comercial. Cinco pruebas de Configuración en PostgreSQL con Graph falso cubren destino exacto, otro workspace, respuesta malformada, revocación y regresiones de paginación/calendario. La cobertura PG de Configuración pasa de 30 a 32 al atribuir también la lista OneDrive que ya pasó en el mismo conjunto. Este código es posterior a la imagen. [Graph HeaderRowRange](https://learn.microsoft.com/en-us/graph/api/table-headerrowrange?view=graph-rest-1.0)

## Manifiesto de promoción y compatibilidad de arquitectura

El [manifiesto local](VOZ-RELEASE-READINESS-LOCAL.md) fija imagen API ARM64 `b61dc84`, origen histórico Lightsail, proyecto histórico de Sites y huella del Worker. La arquitectura efectiva del servidor y un destino privado de staging siguen sin verificación. La combinación ARM64 candidata con el Worker exacto se intentó en loopback contra PostgreSQL 17.9. El primer intento agotó la memoria del harness Node y se detuvo. Se preparó un reintento con menor copia del bundle, más memoria acotada y chequeo de readiness. Cauce estaba midiendo y quedaban unos 110 MiB sobre el piso APFS, así que queda pendiente esa comprobación conjunta. Se preservan los resultados anteriores por superficie y el commit Excel separado. No se consultó infraestructura ni se publicó.

## Loopback integrado de la candidata empaquetada

Concluyó la prueba local de imagen ARM64 `b61dc84`, Worker exacto y PostgreSQL 17.9. Pasaron pausa, candidata, recuperación y fallback por código `e6e92f0`, con sesión sintética, panel/roster/catálogo y 11 rutas fixture cerradas. El recibo Outlook siguió incierto y no se repitió el envío simulado. La prueba del gesto de aprobación fue HTTP a través del Worker. Navegador emparejado, plataforma productiva, worker comercial anterior por imagen y staging permanecen pendientes. No se compiló ni publicó otro artefacto. [Prueba, límites de recursos y reversión](VOZ-RELEASE-READINESS-LOCAL.md).

## Puertas visibles y de reversión

Se consolidó [el manifiesto verificable de b61dc84](VOZ-RELEASE-MANIFEST-b61dc84.json) y se dejó listo el modo de clic sintético del probe. La versión empaquetada y el Worker siguen idénticos. Sin Chromium en el namespace de Colima, el clic emparejado quedó sin ejecutar. El inventario de imágenes no acredita una imagen anterior restaurable. Quedó verde una prueba PostgreSQL enfocada que comprueba que leer calendarios en Ajustes no publica herramientas de voz ni encola creación de citas. No es una capacidad nueva. [Límites, comandos y próximos requisitos](VOZ-RELEASE-READINESS-LOCAL.md).

## Cuatro operaciones con evidencia adicional

- **Ajustes de Google**. `read-doc`, `read-row` y `find` del laboratorio existente. Tres casos PostgreSQL prueban el recurso fijado, separación de workspace y rechazo sin transporte cuando cambia el destino o falta `drive.file`. Una nueva confirmación explícita con el permiso restaurado puede ejecutar la lectura bloqueada; el recibo completado es estable y no repite la consulta. Docs devuelve el marcador sintético y Sheets la fila verificada, sin devolver contenido ajeno al caso. Drive consulta la carpeta exacta y excluye archivos compartidos de la respuesta. Esta evidencia no acredita el Picker real ni su grant por archivo.
- **Voz sintética comercial**. `price` resuelve un SKU exacto por una receta publicada con Microsoft Graph interceptado. El consumidor de voz recibe solo el precio y la procedencia, sin la segunda fila ni metadatos de otros campos. La lectura Excel existente sigue usando el rango de la tabla configurada y su permiso `Files.ReadWrite`; el ensayo acredita minimización de la respuesta a voz. Otro workspace u otra conversación no obtiene el resultado, y la revocación antes de que el worker tome el trabajo evita una petición a Graph.
- Pasaron cuatro pruebas PostgreSQL nuevas. La primera pasada detectó que la lectura pendiente se puede confirmar otra vez tras restaurar permiso, y se ajustó la expectativa al comportamiento explícito de la ruta. No se recuentan los recorridos CRM anteriores. Configuración pasa de 32 a 35 funciones verificadas por PG de 83; voz de 7 a 8 de 24 y de 5 a 6 en voz sintética. El inventario generado no registra avances en navegador, staging ni proveedor.
- Repetir en PostgreSQL desechable con `scripts/check-studio-postgres.sh tests/test_google_lab.py tests/test_commerce.py -k 'test_settings_google_selected_read_requires_current_pin_and_grant or (postgres and price and test_voice_read_from_published_recipe_with_revocation)'`, con `TEST_COMMERCE_DATABASE_URL` igual a la URL descartable verificada. La corrida adicional de inventario PG quedó sin iniciar al comenzar otra medición de Cauce. Se regeneraron los dos reportes desde código y pasó Ruff.
- Próximo corte con beneficio para piloto: validar un archivo real seleccionado por Picker en un entorno de pruebas autorizado. Para release, sigue pendiente el clic con Chromium dentro del namespace aislado y los digests/arquitectura del destino y rollback. Se mantienen intactos el manifiesto y la candidata `b61dc84`.

## Acceso exacto en soporte y CRM

PostgreSQL y transportes falsos confirman Zendesk y HubSpot de Ajustes: lectura del recurso exacto y borrador local reutilizable solo con el mismo destino y permiso. Los recibos de sandbox antiguos sin huella deben volver a consultar antes de preparar esos borradores. Freshdesk e Intercom respetan la denegación del rol del proveedor aun con scope declarado. HubSpot Composer verificó baja a visor, revisión obsoleta, rechazo de campos para cambiar dueño o enviar, nueva confirmación local y recibo único. El agente sintético HubSpot exige publicación separada y scope de creación para proponer un contacto, y solo el propietario revisa o descarta. No se ejecutó esa escritura.

Cuatro filas nuevas de Configuración y una de voz: 39/83 y 9/24 en PostgreSQL, siete recorridos de voz sintética. No hay incremento de navegador, staging ni proveedor. La candidata `b61dc84` y su manifiesto se conservan por separado. [Checklist de beta limitada](VOZ-CONNECTOR-RELEASE.md).

## Aceptación conjunta de CRM, soporte y voz

La candidata empaquetada `b61dc84` y el manifiesto de rollback se conservan. Este corte agrega pruebas y atribución de evidencia. No activa acciones ni modifica las rutas de ejecución.

| Familia | Resultado para revisión del cliente | Alcance pendiente |
| --- | --- | --- |
| Ajustes CRM | Seis escenarios de Salesforce y Pipedrive. El GET simulado valida organización, cuenta y oportunidad de Salesforce o tenant, referencia e ID de prospecto de Pipedrive. Preparar conserva la propuesta de cualificación del recurso verificado. Un recibo expirado o scope modificado pide consultar de nuevo. Enviar campos de dueño, otro registro o correo durante la preparación no cambia la propuesta. No hay ruta de confirmar, ejecutar o cancelar esos borradores. | Portal y registro sintéticos con el rol efectivo mínimo. Salesforce requiere Developer Edition y permisos por objeto. El caso Pipedrive necesita el prospecto seleccionado y una comprobación independiente de vínculo antes de proponer un negocio real. |
| Soporte y seguimiento interno | Notion selecciona el bloque exacto, muestra antes/después y deja que otra sesión del titular cancele la revisión. Gmail selecciona un adjunto sintético permitido, lo muestra en el borrador y permite cancelar en una sesión nueva. Otros usuarios no cancelan el borrador ajeno y un borrador cancelado no se confirma. Ni la copia del bloque ni el almacén de borradores cambian y no hay notificación. | Identidad y navegador en destino aislado, sin habilitar transporte Gmail ni edición de Notion. La revisión estática no acredita el clic emparejado con la imagen. |
| Voz comercial | Receta publicada con propuesta de contacto o seguimiento, validación del payload sin override de cuenta, resultado mínimo vinculado a la conversación y aprobación propietaria separada. Revocar la herramienta bloquea otra invocación. El titular puede descartar la solicitud pendiente y ya no se admite aprobación. No se invocó el worker de escritura. | Agente y conversación sintéticos en staging. Verificar políticas de publicación, scope y recurso de receta antes de exponer herramienta. No se probó audio ni telefonía. |

Aceptación local: pasaron diez casos con PostgreSQL descartable, sin egress. Configuración conserva 39/83 y Composer 27/29 con evidencia PG. Voz pasa de 9/24 a 11/24 por `contact_create` y `lead`; nueve tienen evidencia de invocación sintética. Sin nuevas cifras de staging o proveedor.

Comando focalizado, con URL verificada de PostgreSQL y `TEST_COMMERCE_DATABASE_URL` apuntando a la misma base:

```sh
scripts/check-studio-postgres.sh -x tests/test_crm_lab.py tests/test_studio_notion_mutations.py tests/test_studio_gmail_draft_fixture.py tests/test_commerce.py \
  -k '((Salesforce or Pipedrive) and (expired-read or changed-scope or account-fields)) or test_support_block_preview_cancelled_from_new_owner_session or test_support_attachment_preview_cancelled_without_sending or (postgres and test_voice_crm_proposals_cancel_even_after_publication_revoked)'
```

Orden de beta: identificar staging y digests compatibles, configurar dos identidades de rol distinto y dos espacios aislados, probar login y clic con flags de fixture apagados, validar una lectura por recurso, y solo después probar propuesta, revocación y descarte. No activar escrituras, notificaciones ni telefonía para la primera medición. Conservar recibos y aplicar el [rollback de release](VOZ-RELEASE-READINESS-LOCAL.md) si cambian permisos o estado. La autenticación de infraestructura sigue pendiente del titular autorizado.

## Siete filas nuevas en Ajustes y voz

Se partió de siete filas sin evidencia atribuida. Ocho casos PostgreSQL pasaron y añadieron cinco filas de Ajustes y dos de voz sin mover el denominador. Ajustes pasa de 39 a 44 de 83 funciones con contrato y PG; voz de 11 a 13 de 24, con once operaciones de voz sintética. Composer conserva 27/29 en PG. No hay nueva evidencia de navegador, staging o proveedor.

- **Slack B2B**: leer, preparar y aprobar localmente una revisión del caso verificado. La lectura valida canal, membresía y scope `channels:read` con transporte interceptado. La preparación y la aprobación aún no finalizada verifican que sigan fijos el canal, ticket y contacto del caso, más los grants configurados. Cambiar uno bloquea el borrador sin tráfico. El comprobante final puede volver a consultarse. La huella comprueba la configuración local y no sustituye una comprobación remota de membresía vigente. Los recibos históricos de sandbox sin huella requieren volver a leer. Ninguna acción publica en Slack.
- **Shopify**: leer el pedido seleccionado y preparar un borrador local para revisar una posible devolución. El fake verifica tienda de desarrollo, scope exacto `read_orders`, ID y marca de pedido de prueba, y minimiza el resultado al estado de preparación del pedido. Otro actor o prueba inválida se bloquea antes de consultar. Si cambia pedido, prueba de identidad o credencial, el recibo histórico deja de autorizar preparación. No existe ruta de ejecutar reembolsos en ese laboratorio.
- **Voz**: disponibilidad Microsoft en calendario principal con scope delegado documentado y `$select=showAs,isCancelled`; otro ID o un permiso solo de correo se rechazan antes de consultar. Stock comercial consulta la tabla de la receta publicada y entrega vocabulario mínimo del SKU solicitado, con cantidad, fecha, precio y procedencia. Otros datos de la tabla permanecen fuera de la respuesta y revocar la conexión antes del worker evita lectura. Sin audio, llamadas ni escrituras. [Graph CalendarView](https://learn.microsoft.com/en-us/graph/api/user-list-calendarview)

Repetir con PostgreSQL descartable, usando `TEST_COMMERCE_DATABASE_URL` igual a la URL de prueba para stock: `scripts/check-studio-postgres.sh -x tests/test_b2b_lab.py tests/test_retail_lab.py tests/test_platform.py tests/test_commerce.py -k 'test_slack_sandbox_review_uses_same_verified_case_and_permits_only_local_approval or test_shopify_sandbox_order_read_binds_local_proposal_to_current_grant or test_microsoft_voice_availability_requires_calendar_scope_and_uses_default_calendar or (postgres and stock and test_voice_read_from_published_recipe_with_revocation)'`.

Para staging: confirmar un caso sintético con canal Slack permitido, pedido Shopify de desarrollo y cuenta Microsoft de pruebas con lectura de calendario y una tabla dedicada. Ejercitar revocación por separado y verificar cero notificaciones, reembolsos o reservas. El corte altera código posterior al SHA de la imagen congelada `b61dc84` y debe revisarse como delta independiente. Siguen pendientes el clic exacto en navegador aislado y la autorización de infraestructura. No hubo build ni despliegue.

## Cobertura de turnos, tareas y estado por receta

El reporte estructurado identifica los dos huecos de Composer como `gmail / send` y `slack / publish`. Ambos permanecen ausentes por diseño. Se probó que aun con flags de borrador encendidos no hay ruta, no se contacta al proveedor y no se escribe una operación. Ese rechazo se atribuye como contrato negativo. La cobertura funcional de Composer permanece en 27/29.

- **Calendar en Ajustes**: recuperar disponibilidad con ventanas de cinco y quince minutos y scope `calendar.freebusy`. Se consultó solo el calendario fijado. Se verificaron estados disponible/ocupado, datos ajenos omitidos y denegación de otro workspace, cambio de calendario o pérdida de scope sin red. No reservó ni publicó herramientas.
- **Tasks en Ajustes**: leer la lista fijada con `tasks.readonly` y máximo solicitado de 100. El recibo devuelve la referencia mínima de la tarea verificada, sin notas ni títulos de otras tareas. Cambiar lista o scope bloquea antes de red. Una lectura completada se recupera sin consultar otra vez.
- **Estado de voz comercial**: la receta publicada con stock puede recuperar el resultado en su propia conversación. Un cambio de receta o cuenta conectada bloquea el resultado anterior desde voz. El titular conserva la consulta histórica en el panel. Revocar el scope antes de que el worker lea bloquea otra operación. Sin audio, telefonía ni llamadas reales.

Siete casos focalizados aprobados en PostgreSQL desechable, más una regresión de estado comercial. El primer intento del caso de stock falló al repetir el ID sintético de la cuenta en la fixture; se corrigió la identidad del segundo recurso y pasó al volver a ejecutarlo. Configuración pasa a 46/83 y voz a 14/24 con evidencia PG, doce recorridos de voz sintética. El inventario conserva dos rechazos sin marcarlos como implementaciones.

Para beta acotada, verificar primero los mismos casos en el entorno de prueba autorizado, con calendario secundario, lista de tareas sintética y receta con stock de prueba. Exigir identidad, revocación, resultados mínimos y cero escrituras o notificaciones. Envío, publicación y reserva requieren su propia decisión y otra prueba. El cambio de estado de voz queda como delta local posterior a `b61dc84`. No se intentó desplegar ni el siguiente clic emparejado, que sigue requiriendo navegador en el entorno aislado.

## Simulación separada de Gmail y Slack

Composer puede mostrar un ensayo de entrega después de guardar un borrador ficticio. El panel exige una segunda revisión y confirmación con asunto, texto, destino y, para Gmail, nombre, MIME, tamaño y huella del adjunto. Slack muestra equipo, canal, visibilidad y revisión. La confirmación local guarda un recibo «Simulación: no enviado». Conserva el límite de una simulación por workspace y proveedor. No existe transporte de envío, publicación ni conexión con el ejecutor legado. La copia actualizada y los flags son posteriores a `b61dc84`; la imagen y su manifiesto no cambiaron.

Pasaron 16 pruebas PostgreSQL de simulación y regresiones de borradores/flags. Tras vincular el digest a la operación, pasaron otras 15 pruebas de simulación e inventario. Se verificaron dos sesiones, recibo sin reenviar, falta de permiso, cambio de borrador, cambio de adjunto o revisión de canal, cancelación, vencimiento, intento con digest de otra revisión y flags forzados fuera de desarrollo. Compilaron las plantillas y bloques script de los cinco componentes Vue afectados, y se validaron ambos JSON de locales. No se generó un frontend nuevo ni se probó el clic en navegador.

La cobertura funcional de Composer queda en 27/29. El [reporte de cobertura](VOZ-CONNECTOR-COVERAGE.md) identifica el ensayo como evidencia local separada. Ver [permisos y plan de aceptación](VOZ-CONNECTOR-RELEASE.md) antes de una beta autorizada. El próximo corte visible es probar guardar → revisar → cancelar/confirmar → consultar el recibo en un entorno de desarrollo aislado con navegador. El ensayo debe permanecer inaccesible en staging y producción; un futuro beta que use envíos requiere otro contrato y autorización.

## Ensayo visible de Gmail/Slack y límites de Asana/Linear

Corte de trabajo a partir de `f938f92` en `review/notion-connected-pagination`. Chromium pasó dos recorridos con frontend generado offline desde ese SHA, API local en loopback y PostgreSQL 14.17 desechable. A 390 y 1280 px, cada recorrido guardó los dos borradores con teclado, comprobó destino y texto exactos, probó la segunda confirmación y el foco, y forzó un cambio sintético de adjunto Gmail o revisión de canal Slack. El servidor respondió 403. El panel mostró el error y requirió consultar el recibo antes de cancelar y preparar una revisión nueva. La confirmación fresca devolvió `sent:false` y el aviso «Simulación: no enviado». Con la bandera apagada desaparecieron los dos controles y sobrevivieron los borradores. La primera ejecución falló en la intercepción del cambio de adjunto; al trasladar esa inyección a la entrada ASGI local, ambas anchuras pasaron. Se reutilizó Chromium instalado, con movimiento reducido y tráfico del navegador restringido al origen local.

Asana y Linear aportan cuatro filas nuevas a Ajustes con pruebas funcionales PostgreSQL. Se verifican proyecto/tarea y organización/equipo exactos junto con scopes de lectura. El borrador queda pendiente, con efecto externo y ejecución deshabilitados. Otro workspace y cambiar el recurso o scope invalidan el permiso, antes de nueva consulta. Los recibos de sandbox antiguos sin huella requieren repetir la lectura. Ajustes queda en 50/83, voz en 14/24 y Composer en 27/29. El simulador se acredita aparte del envío de Gmail y la publicación de Slack.

```sh
# Usar únicamente PostgreSQL local descartable y dependencias de prueba instaladas.
# VOZ_REHEARSAL_STATIC apunta a frontend/.output/public generado desde f938f92.
# VOZ_BROWSER_EXECUTABLE apunta al Chromium existente.
scripts/check-studio-postgres.sh --tb=short \
  ../scripts/check-studio-delivery-rehearsal.py \
  tests/test_crm_lab.py::test_project_support_reads_and_prepares_against_exact_resource
scripts/check-studio-postgres.sh --tb=short \
  tests/test_studio_delivery_rehearsal.py tests/test_connector_inventory.py tests/test_crm_lab.py
```

El primer comando pasó 6 casos en 9,01 s. El segundo pasó 65 regresiones en 13,88 s. Se usaron puertos efímeros de loopback para la prueba y el runner cerró su PostgreSQL. Ni la imagen `b61dc84` ni el Worker candidato cambiaron. El ensayo cubre el delta local y queda pendiente el clic contra el par exacto de la candidata publicada. Para el siguiente gate, usar el [runbook de release privado](VOZ-RELEASE-READINESS-LOCAL.md#qa-mínimo-para-el-destino-privado) con arquitectura confirmada, identidad sintética autorizada y artefactos de reversión identificados. Twilio sigue siendo el único proveedor de telefonía.

## Notas, filas y revisión de un adjunto de voz

Corte desde `f1ba3ae` en `review/notion-connected-pagination`. El inventario suma cuatro filas de Ajustes y una de voz sin mover denominadores. Ajustes 54/83, voz 15/24 con 13 recorridos sintéticos y Composer 27/29 con evidencia PostgreSQL.

- **Docs y Sheets en Ajustes**. Las rutas existentes anexan una nota al documento fijado o una fila de tres celdas de texto en la pestaña numérica fijada. La prueba intercepta todo HTTP y exige contenido exacto, confirmación positiva, `drive.file` y el mismo workspace y destino vigentes. Un acuse incompleto queda en revisión e impide repetir la escritura. No hubo escritura en Google ni cambio del contrato de producción.
- **Notion en Ajustes**. Se comprobaron las dos propuestas registradas, nota de seguimiento y cambio de estado. Se devuelven juntas en un borrador local, pendiente y ligado a la página verificada. Cambiar la página, revocar el grant u operar desde otro workspace invalida la preparación. Las únicas llamadas interceptadas son GET sobre la página y sus bloques directos.
- **Correo comercial desde voz**. Un intento de usar la cotización de otra conversación se rechaza en el servidor. La revisión del titular comprueba también que el documento de origen conserve conversación, agente y workspace. El recorrido sintético usa una cotización de la propia conversación, verifica destino, texto y huella del adjunto, rechaza una modificación posterior, acepta la revisión fresca una vez y cancela antes de ejecutar. La misma conversación consulta el recibo cancelado. No hubo audio, llamadas ni tráfico Graph. El alcance del correo desde el panel se conserva.

```sh
# PostgreSQL desechable, TEST_COMMERCE_DATABASE_URL igual a la URL de prueba.
scripts/check-studio-postgres.sh --tb=short \
  tests/test_google_lab.py tests/test_crm_lab.py tests/test_connector_inventory.py \
  'tests/test_commerce.py::test_durable_quote_approval_isolation_and_uncertain_send[postgres]' \
  'tests/test_commerce.py::test_voice_actions_require_approval_and_call_scoped_status[postgres]' \
  'tests/test_commerce.py::test_voice_mail_requires_the_current_conversations_document_and_owner_review[postgres]'
```

La prueba focalizada pasó 12 casos en 4,36 s y la regresión pasó 110 en 25,00 s. En el primer intento, el validador de correo rechazó la dirección sintética con dominio `.test` y el selector comercial incluyó variantes SQLite por omisión. Se corrigió la dirección y se repitió con selectores `[postgres]` explícitos. La evidencia publicada cuenta solo PostgreSQL. La imagen y el Worker congelados de `b61dc84` siguen intactos. No se verificó staging ni producción. El siguiente gate de release sigue siendo el clic con el par exacto en un destino privado autorizado, con arquitectura y rollback verificados. Como corte local independiente, empezar por correo o citas de Outlook en voz con una receta sintética y revisión de permisos por operación.

## Dos huecos de entrega en Composer y propuesta Outlook por voz

Corte desde `5e2cea4`. El [contrato de release](VOZ-CONNECTOR-RELEASE.md#simulación-de-entrega-desde-composer) enumera ambas filas pendientes, `gmail / composer / send` y `slack / composer / publish`, con las rutas exactas de selección que sí existen y los requisitos de un piloto de entrega. Se repitieron en PostgreSQL los contratos de ausencia, selección y ensayo local. El ensayo conserva su recibo `simulation=true`, `sent=false`. Las dos filas de entrega siguen fuera de cobertura y Composer queda en 27/29.

La ruta de cliente `microsoft / voice / email` ahora tiene evidencia funcional PostgreSQL y voz sintética. El agente propone el mensaje con su credencial de herramienta de workspace. Se exige `Mail.Send` vigente, se rechaza el acceso cruzado y el titular debe revisar el destinatario y texto exactos. Cambiar esos datos genera otra propuesta; el comprobante anterior no la autoriza. Se probó cancelar, revocar el scope antes de ejecutar, y recibir un 202 o un timeout en Graph interceptado. En ambos resultados se ejecuta una sola solicitud. La respuesta de voz ante el mismo payload distingue pendiente de aprobación, cancelada, aceptada por el proveedor y resultado por verificar. Un 202 representa aceptación de la solicitud; el estado no afirma entrega al buzón. La ruta legada tiene credencial de workspace y selección publicada, sin identidad independiente de conversación en su esquema. Este corte no le añade ese contrato.

```sh
scripts/check-studio-postgres.sh --tb=short \
  tests/test_platform.py::test_outlook_voice_proposal_requires_exact_owner_review_and_does_not_replay \
  tests/test_connector_release_guards.py::test_composer_external_delivery_is_absent_even_with_draft_flags \
  tests/test_studio_delivery_rehearsal.py
scripts/check-studio-postgres.sh --tb=short \
  tests/test_connector_inventory.py tests/test_connector_release_guards.py \
  tests/test_platform.py::test_agent_only_drafts_owner_approves_email \
  tests/test_platform.py::test_legacy_dispatch_pause_transition_and_revocation \
  tests/test_platform.py::test_hubspot_voice_contact_is_only_owner_review_proposal \
  tests/test_studio.py::test_legacy_calendar_approval_checks_scope_and_requires_invite_opt_in
```

Doce casos focalizados pasaron en 4,22 s y veinte regresiones en 4,19 s. Ajustes conserva 54/83 y voz sube a 16/24, con 14 recorridos sintéticos. El transporte fue interceptado y no hubo audio, correo real ni cambios en Twilio. La imagen y el Worker `b61dc84` siguen congelados. Para producción sigue pendiente el clic contra el par exacto en staging privado, la arquitectura y rollback, y, por separado, el contrato autorizado de cada entrega real en Composer. El siguiente corte local puede cubrir `microsoft / voice / meeting` con calendario sintético y verificación de permiso antes de crear una propuesta.

## Adaptador Gmail interceptado desde el borrador de Composer

Corte desde `a7e2cb7`. El adaptador ejecutable `backend/tests/gmail_send_contract.py` toma un borrador guardado por la ruta real de Composer y genera MIME para `users.messages.send`. Vive exclusivamente en el árbol de pruebas, excluido de la imagen y el router. Está apagado por defecto incluso dentro del fixture. El único transporte que construye es `httpx.MockTransport` con credencial sintética y sin fallback. No solicita permisos OAuth, ni registra texto, adjuntos o tokens en los comprobantes.

Antes del intento se revalidan titular, workspace, agente, instalación, scope `gmail.send`, destinatario, revisión, contenido y adjunto. PostgreSQL reserva el intento antes de entrar al transporte. Dos sesiones ven la misma reserva; cancelar, dejar vencer, revocar el scope o cambiar contenido, adjunto o agente bloquea antes de la solicitud. El ensayo existente genera su recibo local sin consumir esta reserva. El fixture validó MIME, remitente/destinatario únicos, texto y bytes del adjunto. Ante un acuse perdido, solo una observación sintética ligada a la huella exacta permite reconciliar. Una observación ajena no cambia el estado y la reconciliación no hace POST. El contrato no demuestra una consulta real de Gmail: `gmail.send` solo no acredita permisos de lectura ni se añadió un scope de búsqueda.

```sh
scripts/check-studio-postgres.sh --tb=short \
  tests/test_composer_gmail_send_contract.py tests/test_connector_release_guards.py \
  tests/test_studio_delivery_rehearsal.py
scripts/check-studio-postgres.sh --tb=short \
  tests/test_connector_inventory.py tests/test_platform.py::test_agent_only_drafts_owner_approves_email \
  tests/test_platform.py::test_outlook_voice_proposal_requires_exact_owner_review_and_does_not_replay
```

La primera tanda pasó 22 casos en 5,75 s, con ocho escenarios nuevos del contrato de Gmail. La regresión pasó 10 casos en 1,84 s. Composer conserva 27/29, Ajustes 54/83 y voz 16/24. El [contrato de release](VOZ-CONNECTOR-RELEASE.md#contrato-interceptado-de-gmail-composer) registra la evidencia separada. Para evaluar una habilitación futura faltan identidad de buzón, autorización real por destino y conciliación dentro de un staging aislado y autorizado. El gate de publicación de `b61dc84` sigue siendo el clic del par exacto, identidad de staging, arquitectura y artefactos de rollback. La imagen, el Worker y Twilio quedaron intactos.

## Gate visual del par congelado y corte Outlook/Airtable

Se partió de `e6253c2`. La imagen local ARM64 de `b61dc84` sigue en `sha256:ad2e3264b3b66887f291cb14440e63fc61effbfe70e82650e613005122c113ab` y el Worker sigue en SHA-256 `faba7199b819099c904d2bc76a91d1b14f4e94a0f0068b506e1f8ce830c9a7b4`. El [preflight reproducible](VOZ-RELEASE-READINESS-LOCAL.md#preflight-del-clic-emparejado-desde-e6253c2) confirmó que el Chromium instalado vive en el host y no está disponible dentro del namespace privado de Colima. No se abrió puente, no se levantaron contenedores y no se repitió el smoke HTTP. Falta navegador dentro de ese namespace para el clic exacto. El acceso privado, arquitectura del destino y rollback por digest siguen como gates independientes.

- **Outlook por voz**. La cita al calendario principal requiere `Calendars.ReadWrite`. El panel de este delta presenta una casilla desmarcada para invitar. El servidor omite asistentes si no hay consentimiento positivo y verificable; el comprobante se liga a titular, revisión e instalación. Una credencial reemplazada invalida el comprobante. Las pruebas Graph interceptadas verificaron no invitar por defecto, denegación ante revocación, una sola solicitud ante acuse perdido y consulta del estado por el titular. La primera ejecución encontró que la ruta general de estado excluía citas; se añadió la lectura mínima al mismo contrato. El Worker congelado no incluye la nueva casilla. [Crear eventos en Microsoft Graph](https://learn.microsoft.com/en-us/graph/api/user-post-events?view=graph-rest-1.0)
- **Airtable en Ajustes**. Una consulta de inventario y solicitud exactos, y dos propuestas locales, quedan ligadas al grant que produjo la lectura. Cambiar el registro o quitar el permiso invalida el recibo como fuente de una propuesta. La prueba interceptó solo GET, descartó el dato ajeno al resultado y verificó separación de workspaces. El recibo histórico sin huella requiere repetir lectura.

```sh
scripts/check-studio-postgres.sh --tb=short \
  tests/test_platform.py::test_outlook_voice_meeting_needs_write_scope_and_separate_invite \
  tests/test_crm_lab.py::test_airtable_settings_keeps_exact_inventory_and_request_for_local_drafts \
  tests/test_studio.py::test_legacy_calendar_approval_checks_scope_and_requires_invite_opt_in \
  tests/test_studio.py::test_calendar_invitation_proof_rejects_changed_revision_and_expired_or_rejected_action
scripts/check-studio-postgres.sh --tb=short \
  tests/test_crm_lab.py tests/test_connector_inventory.py tests/test_connector_release_guards.py \
  tests/test_platform.py::test_microsoft_voice_availability_requires_calendar_scope_and_uses_default_calendar \
  tests/test_platform.py::test_outlook_voice_proposal_requires_exact_owner_review_and_does_not_replay \
  tests/test_platform.py::test_legacy_dispatch_pause_transition_and_revocation
```

La tanda focalizada pasó siete casos en 3,00 s y la regresión pasó 71 casos en 14,13 s. La plantilla Vue y los locales ES/EN compilaron o validaron con las dependencias existentes, sin build. Ajustes sube a 57/83 y voz a 17/24, con 15 recorridos sintéticos. Composer conserva 27/29. Son cambios locales posteriores al SHA congelado, sin staging, audio, invitaciones reales, cambios de telefonía, push ni despliegue.

## Checkpoint de soporte, documentos y citas desde 3fd35bc

Trabajo en `review/notion-connected-pagination` desde las 16:09 UTC en el Mac. Los lotes se ejecutaron secuencialmente después de los benchmarks de Cauce y con más de 20 GiB físicos. El [manifiesto incremental](VOZ-LOCAL-DELTA-MANIFEST.md) separa artefactos congelados, commits locales y evidencia. El área de trabajo original quedó fuera de la ejecución.

- **Soporte** (`5e3dc45)). Ajustes lee únicamente el pedido y SKU de WooCommerce vinculados al caso. La propuesta de incidencia es local, no reembolsa, no edita el pedido y deja de admitir confirmación si cambian el identificador o el scope. Se omitieron Zendesk, HubSpot y ServiceDesk en el recuento porque sus filas equivalentes ya estaban cubiertas. La tanda de soporte y regresiones aprobó 38 casos en 5,84 s.
- **Documentos** (`cd06b1f)). Una edición revisada de Slides reserva IDs deterministas para página y cuadro. Si el transporte pierde el acuse, Ajustes permite consultar en la presentación y carpeta exactas una vez revalidado `drive.file`. Deben coincidir ID de página, cuadro y texto. Si falta evidencia, se mantiene en revisión, sin repetir el lote de edición. No se reconstruyó el frontend. La plantilla Vue compiló con las dependencias instaladas. La tanda Google aprobó 57 casos en 14,26 s. [Lectura de página en Slides](https://developers.google.com/workspace/slides/api/reference/rest/v1/presentations.pages/get)
- **Voz** (`eb30544)). Cambio o cancelación exige una cita confirmada de la misma conversación y agente. La propuesta conserva el destino original y lo revalida con la receta, titular y scope antes de marcar un efecto. Un permiso retirado tras la lectura de disponibilidad bloquea la escritura. La cancelación con acuse perdido consulta el mismo evento y deja un recibo para la conversación, con un solo POST interceptado. La ruta de panel conserva su alcance de workspace y calendario para sus propios casos. La tanda PostgreSQL de voz y regresión de cotización aprobó 14 casos en 7,85 s.
- **Ampliación de Ajustes** (`033ddbc`). Calendly exige el tipo, cita, ventana y scopes exactos antes de preparar alternativas de reserva y cambio. DocuSign y Zoom comprueban cuenta/plantilla y reunión/anfitrión respectivamente; solo preparan borradores. Drive comprueba `drive.file` en el grant efectivo antes de crear o recuperar el archivo. Calendar conserva el permiso efectivo, el ETag y el recibo de la reserva privada sin invitados. Si se pierde el acuse de limpieza, retiene el claim y no vuelve a borrar. La tanda aprobó 137 casos en 28,61 s.
- **Excel** (`6fdc1f4`). La misma referencia no basta para conciliar una fila. Deben coincidir nombre, destinatario y motivo, con tratamiento de texto literal. Al retirar el scope se bloquea la lectura de recuperación; una observación incompatible no genera otro POST. La tanda con regresión de cotización aprobó tres casos en 3,32 s.
- **Word y OneDrive** (`6a862b5`). La generación usa plantilla fijada. La persistencia y recuperación requieren nombre, unidad y carpeta exactos. Después de perder el acuse, una carpeta ajena o bytes distintos no dan por confirmado el archivo. El resultado exacto recupera el documento ya creado; la entrega posterior se canceló en PostgreSQL. La tanda Graph interceptada aprobó siete casos en 7,45 s. [Metadatos del archivo en Graph](https://learn.microsoft.com/en-us/graph/api/resources/driveitem?view=graph-rest-1.0)
- **Meet** (`7cd8c09`). El scope efectivo de creación es independiente de la lectura de Calendar. Se acepta el enlace solo tras leer el mismo espacio y comprobar que coincide; perder esa confirmación mantiene la revisión. No se agregan invitados ni se repite la creación. El primer intento de prueba tenía la configuración de Meet desactualizada; se guardó de nuevo y los tres casos pasaron en 3,01 s.

La matriz queda en 74/83 para Ajustes, 19/24 para voz (17 recorridos sintéticos) y 27/29 para Composer. Las cifras registran evidencia local. El transporte interceptado no acredita proveedor activo, entrega ni staging. El gate de release sigue siendo el navegador del par exacto en un entorno privado autorizado. El siguiente corte local de mayor valor es `commerce / voice / meeting_create`: separar el permiso de publicar la herramienta y el permiso de enviar invitaciones, probar el calendario exacto con una receta sintética y dejar la entrega real apagada.

A las 16:37 UTC el inventario final aprobó siete casos en 0,84 s. También se ejecutaron 29 guardas y regresiones de Composer antes de los deltas Word/OneDrive y Meet. Las pruebas de la matriz se repitieron tras esos deltas. El árbol de esquema, dependencias y deploy no cambió frente a `b61dc84`; el ID de imagen y la huella Worker siguen registrados en el manifiesto.

## Cierre de citas por voz y Ajustes desde 0071d61

Se retomó el Mac a las 16:38 UTC en `review/notion-connected-pagination`. La conexión inicial figuró fuera de línea y se recuperó por ID exacto. El worktree original quedó intacto. El par congelado sigue siendo API ARM64 `b61dc84` con ID `sha256:ad2e3264b3b66887f291cb14440e63fc61effbfe70e82650e613005122c113ab` más Worker SHA-256 `faba7199b819099c904d2bc76a91d1b14f4e94a0f0068b506e1f8ce830c9a7b4`.

- **Cita por voz comercial** (`36401a7`). El titular revisa calendario, zona, título, intervalo y destinatario. Dos comprobantes caducables permiten crear sin invitados o crear e invitar al destinatario exacto. Se vinculan a actor, conversación, agente, tenant, instalación, credencial, receta y acción. Los destinatarios preautorizados dejan de saltarse esa revisión en voz. La API y el worker revalidan el grant antes del efecto. Se registra un solo POST interceptado; el mismo evento debe confirmar ID, asunto, horario, destinatario elegido y correlación antes de pasar a completado. Ante acuse perdido o respuesta incompatible no se reintenta. El componente Vue pasó compilación de script y plantilla tras corregir la ubicación de un campo de tipo. No se reconstruyó ni se probó en navegador. [Evento de Microsoft Graph](https://learn.microsoft.com/en-us/graph/api/resources/event?view=graph-rest-1.0)
- **Ajustes** (`a257e53`). QuickBooks y Telegram condicionan el borrador local al objeto y permiso que verificaron la lectura. Gmail comprueba alcance efectivo, separa creación de borrador de consulta de estado y guarda un vínculo interno a la misma conexión. Un recibo viejo o una credencial rotada no autorizan consultar el borrador desde otra conexión. La lectura de hilo en Lab Google tiene su propia prueba de operación y recibo, separada de la verificación para asignación. Cambiar el mensaje seleccionado o revocar/vencer el permiso bloquea antes de solicitar contenido. Ninguna ruta de esta tanda envía. Permanecen abiertas las dos filas de WhatsApp: el ejemplo sintético y su borrador local no acreditan un recibo de entrega vinculado al proveedor.

La tanda ampliada de regresión se interrumpió tras detectar el inicio de una medición de Cauce. Se interrumpió solo el proceso propio y se descartó ese resultado. El siguiente pase focalizado comprueba de nuevo la contención durante su ejecución. Ver [readiness, migración y rollback por artefacto](VOZ-LOCAL-DELTA-MANIFEST.md#recomendación-para-una-candidata-posterior-a-b61dc84).

```sh
scripts/check-studio-postgres.sh --tb=short tests/test_commerce.py \
  -k 'postgres and (voice_booking_requires_exact_owner_review or voice_appointment_approves_exact_source or voice_actions_require_approval_and_call_scoped_status or voice_mail_requires_the_current_conversations_document)'
scripts/check-studio-postgres.sh --tb=short \
  tests/test_crm_lab.py::test_quickbooks_settings_binds_followup_to_exact_synthetic_invoice \
  tests/test_crm_lab.py::test_telegram_settings_binds_local_notification_to_the_current_callback \
  tests/test_google_lab.py::test_gmail_settings_draft_and_readback_share_exact_effective_mailbox \
  tests/test_google_lab.py::test_only_read_created_gmail_draft tests/test_google_lab_gmail.py
```

La regresión focalizada de citas pasó 11 casos en 7,04 s, incluido cambio del tenant y descarte antes de la ejecución. Ajustes pasó 20 casos en 12,47 s. Los dos tramos se ejecutaron en el PostgreSQL 14.17 desechable local. El ensayo conjunto de la imagen congelada conserva su propia evidencia PostgreSQL 17.9.

La regresión corta, con guardia durante la ejecución, pasó 14 casos en 12,49 s. Incluyó cotización desde voz (`d9d8c0d`): propuesta y adjuntos del caso exacto, destinatario visible al titular y descarte sin enviar correo. El inventario final pasó siete casos en 1,24 s. La cobertura local quedó en 81/83 para Ajustes, 21/24 para voz (19 sintéticas) y 27/29 para Composer. Las tres filas ausentes de voz son reagendar Calendar, crear subpágina Notion y añadir nota interna Zendesk. El resto pendiente depende del contrato de proveedor, staging y operación autorizada, no de repetir los ensayos locales.

La revisión de cambios desde `b61dc84` encontró 54 archivos: 20 de backend, nueve de interfaz, 15 de pruebas, siete de documentación y tres guiones. No cambió el esquema, el lockfile, el Dockerfile ni deploy. Tampoco se ejecutaron llamadas, envío, rebuild, push, despliegue ni cambios de Twilio. La recomendación es promover más adelante un par único de seguridad y revisión, con pausa y rollback probados antes de abrir tráfico.
