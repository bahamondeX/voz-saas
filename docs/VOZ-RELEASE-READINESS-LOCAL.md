# Evaluación local de la candidata de Voz Studio

## Candidata integrada con GitHub main

La descarga autorizada de `refs/heads/main` confirmó en GitHub `c2045cd0209a18c369d93698f830e42a4788babf`. La rama candidata local es `review/studio-release-c2045cd`. Su commit de integración `034a759992b4f2dc0da33b7b6370f65ba3ee4480` tiene como primer padre esa punta y como segundo `e83841c3c0825d5b4f71f083b5b1b28594e5590d`. La rama de origen `studio/voz-saas-window-1`, el respaldo `backup/studio-pre-release-e83841c` y el checkout original de Oscar quedaron intactos. Los datos de la sección histórica siguiente corresponden a la comparación anterior al fetch autenticado.

Los cuatro commits del remoto son ancestros de la candidata. El diff de integración tiene **92 archivos cambiados**, 10.579 inserciones y 90 eliminaciones, sin contar este registro de evidencia. Se conservan los archivos remotos de catálogo, preview y ServiceDesk y las nueve entradas de locales nuevas o cambiadas por idioma. El diff en `workspaces.py` suma los estados de fixtures. La única adaptación del merge fue la expectativa de branding, que ahora comprueba el PNG y acento ServiceDesk ya incorporados en el remoto. Twilio conserva su adaptador.

| Superficie | Evidencia de la candidata integrada |
| --- | --- |
| PostgreSQL desechable | **58 pruebas** de catálogo, roster/ManageEngine, guardas de release y contrato Notion. Incluye tablas existentes y filas de Notion legadas. |
| Chromium con proveedores ficticios | **3 recorridos**. ServiceDesk usa micrófono y proveedor sintéticos en viewport móvil y escritorio. Los dos recorridos de Composer cubren los fixtures de laboratorio. |
| Artefactos locales | Nuxt typecheck, generación de frontend, paquete Worker (81 archivos preparados) y **11 pruebas Node** de locales, marca, contraste y proxy del worker. |
| Configuración y esquema | El diff desde `c2045cd` no cambia `db.py`, `admin.py`, `commerce_migration.py`, `deploy/`, configuración de hosting ni código del worker. La inicialización existente fue idempotente en PostgreSQL local. Las rutas de fixtures siguen cerradas al probar configuraciones fuera de desarrollo permitido. |

```sh
git merge-base --is-ancestor c2045cd0209a18c369d93698f830e42a4788babf 034a759
git merge-base --is-ancestor e83841c3c0825d5b4f71f083b5b1b28594e5590d 034a759
git diff --stat c2045cd..034a759
npm --prefix frontend run typecheck
npm --prefix frontend run generate
node scripts/build-worker.mjs
node --test frontend/tests/studio-preferences.test.mjs tests/worker.test.mjs
# En PostgreSQL desechable, en secuencia y con las variables descritas en el handoff:
scripts/check-studio-postgres.sh --tb=short tests/test_servicedesk.py tests/test_integration_catalog.py tests/test_agent_catalogs.py tests/test_connector_inventory.py tests/test_connector_release_guards.py tests/test_notion_pinned_contract.py tests/test_studio_notion_mutations.py tests/test_studio_notion_fixture.py
VOZ_TEST_CHROMIUM="$VOZ_BROWSER_EXECUTABLE" scripts/check-studio-postgres.sh --tb=short ../scripts/check-servicedesk.py ../scripts/check-studio-onboarding.py
```

**Staging y reversión.** El paquete estático/Worker se pudo preparar en el Mac. Docker, el motor PostgreSQL de staging y el smoke en un destino real quedaron fuera de esta ejecución. Antes de promover, el responsable debe verificar destino, SHA e imágenes/artefactos vigentes, confirmar fixtures apagados y ejecutar `/health`, sesión, roster y catálogo con datos sintéticos autorizados. Usar PostgreSQL de staging y verificar el contrato con su versión. Si hay regresión, revertir el merge por su primer padre (base `c2045cd`) en una revisión aprobada, o reconstruir y restaurar la imagen API y el artefacto frontend/Worker anteriores. Conservar la base y los recibos. La paginación en Ajustes de Notion conectado sigue pendiente, independiente del sandbox de Notion aprobado localmente.

## Gate de empaquetado API y smoke en loopback

Código de aplicación probado: `90fe910445507b83dd9687bcabe476dee6e5dbb5`, en `review/studio-release-c2045cd`. Este registro añade el comando de aceptación y documentación. Las referencias remotas quedan a cargo del responsable de release.

- Docker Desktop respondió con servidor 27.4.0. El contexto `backend/` ocupaba 1.772 KiB antes de exclusiones. El Dockerfile usa Python slim Bookworm, copia uv 0.9.9 y ejecuta `uv sync --frozen --no-dev` antes de copiar `voz/`. `.dockerignore` excluye entornos, archivos de configuración local, bases y tests. La imagen base Python estaba inventariada (149 MB) y una imagen histórica de aceptación ocupaba 400 MB. No se pudo acreditar qué capas reutilizaría el build de la candidata ni un pico bajo el margen de unos 240 MiB sobre el piso. No se construyó ni se descargó ninguna imagen.
- En el Mac arrancó el ASGI exacto sobre Uvicorn, en un puerto efímero **solo loopback**, con PostgreSQL 14 desechable, entorno de configuración `production` y banderas apagadas. Validó `/health`, cabecera del proxy, autenticación local con cuenta sintética, roster de ManageEngine y catálogo (23 entradas). Contó 132 rutas en el esquema generado y nueve consultas de fixtures dieron 404. La prueba emuló la frontera TLS mandando al loopback la cookie Secure que había emitido el servidor. No probó terminación TLS, OB Auth real, sistema de archivos de la imagen ni runtime Linux.
- El repositorio define el perfil privado `voz-acceptance` en `deploy/acceptance.compose.yml` y una variante loopback en `deploy/acceptance.ngrok.compose.yml`. No se encontraron contenedores de ese proyecto en el Docker consultado. Los archivos locales `deploy/.env.acceptance` y `deploy/.env.acceptance-auth` estaban ausentes. Se comprobó su presencia sin abrir valores. El destino privado activo y su versión desplegada siguen sin identificar. No se consultó un entorno publicado.

Con PostgreSQL descartable ya arrancado en loopback, ejecutar en la raíz del worktree:

```sh
source_voz="$PWD/backend"
script_voz="$PWD/scripts/check-release-api-loopback.py"
python_voz="$PWD/../voz/backend/.venv/bin/python"
smoke_dir=$(mktemp -d /private/tmp/voz-release-smoke.XXXXXX)
(
  cd "$smoke_dir"
  env -i PATH="$PATH" PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$source_voz:$source_voz/tests" \
    ENVIRONMENT=production APP_URL=https://voz-smoke.invalid \
    DATABASE_URL=postgresql+psycopg://voz_window2@127.0.0.1:55439/voz_platform_test \
    TEST_VOZ_DISPOSABLE_PGDATA=/private/tmp/voz-window2-pg.7ORQmf/data \
    "$python_voz" "$script_voz"
)
```

**Próxima verificación de release.** El responsable debe identificar el proyecto privado, base descartable y SHA anterior de API y Worker. Medir espacio en el ejecutor y acreditar caché/pico antes del build de `backend/Dockerfile`. Con la imagen de prueba local, probar usuario 10001, salud, PostgreSQL 17.9 y configuración de staging en una red aislada con exposición solo loopback. Generar frontend/Worker del mismo SHA y probar primero el par con los flags apagados. Conservar digests e imagen/paquete anteriores. Si hay regresión, restaurar el par anterior o revertir por el primer padre del merge, sin restaurar ni eliminar datos como parte del rollback de código.

Si se reduce el alcance, revisar solo el endurecimiento de lectura Notion en `backend/voz/notion.py` y su contrato HTTP ficticio. Mantiene el pin y el esquema, solo requiere imagen API y no habilita transportes nuevos ni toca las rutas o el roster de ManageEngine. Su smoke de imagen y staging siguen pendientes igual que los de la candidata completa. La paginación de Ajustes permanece separada.

## Destino y base

El remoto configurado es `https://github.com/bahamondeX/voz-saas.git` y su HEAD **registrado localmente** apunta a `origin/main`. La referencia local y el merge-base coinciden en `becbf43e2fff32820b264060b069ca68d3e10279`. El corte de código que incluye Slack es `9bf87feb7c2267cb504ff9d00ae0eb8d7fdf2e8d`.

Comparado con ese `origin/main` local, el corte de código tiene **0 commits exclusivos de la referencia base y 51 en la candidata**, con 85 archivos cambiados. Los 13 commits posteriores a `b72be69` contienen el sprint de escritura y no cubren por sí solos los 38 anteriores. La lectura directa de `HEAD` y `refs/heads/main` con Git por HTTPS, sin credenciales, pidió autenticación. La punta remota viva y cualquier destino actualmente desplegado quedan pendientes de comparación. No se ejecutaron fetch, push ni despliegue.

```sh
git merge-base refs/remotes/origin/main HEAD
git rev-list --left-right --count refs/remotes/origin/main...HEAD
git log --oneline b72be69..HEAD
git diff --name-status refs/remotes/origin/main...HEAD -- backend/voz/db.py backend/voz/admin.py backend/voz/commerce_migration.py deploy frontend/Dockerfile backend/Dockerfile worker scripts/build-worker.mjs
```

## Evidencia por superficie

| Superficie | Evidencia local | Gate pendiente |
| --- | --- | --- |
| Catálogo e inventario | Snapshot regenerable y pruebas de correspondencia con registros del backend. Las entradas por superficie no son un conteo de implementaciones únicas. | Revisar cobertura y scopes por recurso antes de cualquier habilitación real. |
| Composer en navegador | Chromium de 390 y 1280 px sobre PostgreSQL desechable. Pasan selección, revisión, estados y conciliación de los fixtures según [handoff](VOZ-SAAS-HANDOFF.md). | Staging con frontend/API emparejados, sesión de prueba y banderas de laboratorio apagadas. |
| API de fixtures | PostgreSQL local: Calendar, Notion, HubSpot, Zendesk, Gmail, Slack y regresiones de ManageEngine. Slack tiene 404 temprana fuera del ambiente permitido y sin transporte de publicación. | Proveedor, rol, configuración y política de tenant deberán verificarse en otra tarea autorizada. |
| Rutas y estado con fixtures apagados | 14 pruebas focalizadas en PostgreSQL cubren inventario, Slack y puertas de fixtures. Las solicitudes autenticadas de los siete paneles y la confirmación Sheets dan 404. El estado del panel muestra estas capacidades desactivadas con banderas apagadas y con banderas forzadas bajo configuración de aceptación, staging y producción. | Repetir el smoke en staging con su configuración de autenticación efectiva. |
| Runtime de voz y cobro | Regresiones focalizadas de ManageEngine y simulaciones. El diff amplio incluye un agregado de uso en billing; no hay cambio en el adaptador Twilio en esta comparación. | Verificar el contrato de uso y saldo con fixtures de staging. Una prueba de llamada real requiere autorización separada. |
| Artefactos y ejecución | Nuxt typecheck y generación estática local. La configuración versionada identifica Docker Compose para API/PostgreSQL/Caddy, worker comercial separado si se usa, y empaquetado de frontend como `voz-managed`. | Confirmar el inventario de servicios y sus hashes en el destino. Build de imagen, paquete Worker y despliegue de staging quedan pendientes en este corte. |

## Compatibilidad y reversión

- El rango comparado no modifica los archivos de esquema ni scripts de despliegue listados en el comando anterior. Los fixtures usan la tabla `operations` existente y tipos de operación separados. No hay migración DDL para el corte Slack. La aceptación usó PostgreSQL 14 local y el Compose versionado selecciona PostgreSQL 17.9. Verificar en staging la versión de destino, FK y bloqueo transaccional sobre una copia autorizada.
- El panel consume campos booleanos opcionales. Un frontend anterior ignora los campos nuevos y uno nuevo oculta los paneles si un backend anterior no los anuncia. Mantener API/frontend emparejados para la revisión. Las revisiones antiguas de Zendesk emitidas antes de vincular el proveedor requieren elegir de nuevo. Los recibos históricos conservan su formato.
- Antes de promover: identificar la punta remota viva con acceso aprobado, revisar el rango seleccionado en lugar de incorporar los 51 commits como bloque, e identificar el SHA y artefacto anterior de cada servicio. Empaquetar y validar en staging con una copia autorizada de Postgres. Con fixtures apagados, comprobar `/health`, sesión, catálogo y ausencia de los controles/rutas de laboratorio. Verificar cargadores, rutas visibles y el proxy del worker sin activar transportes.
- Para revertir: mantener apagadas las banderas de fixture, volver a las imágenes y artefactos anteriores compatibles y comprobar salud, sesión y catálogo. Los recibos se conservan. Si una operación quedó incierta se concilia por lectura, sin reejecutar. Esta evaluación no autoriza publicación ni efectos externos.

El corte posterior de Notion conserva la versión REST fijada y añade [pruebas de transporte y compatibilidad PostgreSQL](VOZ-NOTION-PINNED-CONTRACT.md). El cambio de lectura API es la menor unidad revisable. El recorrido de paginación en Ajustes y el smoke con cuenta de staging quedan pendientes.


## Corte separable · Paginación de Notion conectado

En la rama local `review/notion-connected-pagination`, `f32c714` conecta Ajustes y la API para paginar resultados sin mezclar consultas, grants o revisiones. Este cambio debe promoverse como par API/frontend del mismo SHA porque el servidor empieza a emitir cursores cifrados. Una página abierta con un cursor anterior al cambio debe volver a buscar o consultar. Para revertir, restaurar el par anterior, conservar la base y emitir una lectura nueva. La candidata remota `90fe910` permanece separada. El build de imagen y staging continúan sin verificar.

| Operación registrada | Evidencia posible sin efectos externos | Gate de proveedor en staging |
| --- | --- | --- |
| Notion · buscar y leer selección | Contrato REST fijado, PostgreSQL y Chromium con respuestas cortas, cursor, errores y revocación ficticios. | Una cuenta autorizada debe demostrar scopes, selección, seguimiento de cursor real y revisión de página. |
| Calendar · disponibilidad y borrador de cita | Slots sintéticos, fechas, elección de recurso, aprobación y conciliación en PostgreSQL. | Disponibilidad, zona y permisos del calendario con lectura autorizada. Una reserva o cancelación real requiere aprobación aparte. |
| Drive/Docs/Sheets · metadatos, lectura y diff | Selección por archivo, rangos y celdas, vinculación de cursores y revisiones, diff y recibos ficticios sin tocar archivos. | Picker con cuenta de prueba, `drive.file` efectivo, homónimos y permisos de lectura de archivo/hoja/rango. Las escrituras del proveedor quedan fuera de este smoke. |
| Gmail · hilo/lectura, borrador local | Transporte ficticio, permiso por recurso y reconciliación del borrador local. Los endpoints del fixture y la separación del ejecutor legado se prueban sin envío. | Validar lectura de hilo con el permiso efectivo y la frontera del operador. Una creación remota posterior requiere autorización explícita. `gmail.compose` también puede enviar; el smoke no debe enviar ni adjuntar. |
| Slack · selección, metadatos y borrador local | IDs repetidos entre equipos, pertenencia revocada, visibilidad y rechazo de publicación con fixtures. | Verificar el tipo de canal, el ID y pertenencia efectiva con cuenta de prueba en solo lectura. Crear canal, publicar o adjuntar requieren otro alcance. |

## Candidata `e6e92f0` · runtime local y compatibilidad entre versiones

Código exacto verificado: `e6e92f0c6e9155c383ba198068bbf10ac3c432c7`. `ls-remote` con el helper Git autorizado confirmó `main` en `c2045cd0209a18c369d93698f830e42a4788babf` y la rama remota de revisión en `90fe910445507b83dd9687bcabe476dee6e5dbb5`. Ambas puntas son ancestros de este corte; la diferencia con main es 0 commits exclusivos del remoto y 71 de la candidata. No se modificaron referencias remotas. El rango contra main conserva el Dockerfile, el esquema, la migración comercial, los manifiestos de despliegue y el código del Worker.

| Gate | Resultado para `e6e92f0` |
| --- | --- |
| Docker y APFS | Preflight de solo lectura. Colima Docker 27.4.0 arm64, 25.126.784 KiB libres en el invitado y disco diferencial con 76.395.200 KiB asignados en APFS. El host tenía 22.234.884 KiB libres y 1.263.364 KiB de margen sobre el piso de 20 GiB. El contexto `backend/` medía 1.856 KiB antes de las exclusiones. Python slim Bookworm estaba etiquetado localmente (149.400.890 bytes) y la imagen histórica `voz-api:acceptance` medía 399.536.168 bytes. No apareció una etiqueta local `ghcr.io/astral-sh/uv:0.9.9`. El Dockerfile ejecuta `uv sync --frozen --no-dev` con compilación de bytecode. Los tamaños de imágenes existentes no permiten acotar capas intermedias, extracción, caché de wheels o crecimiento de APFS. Build e imagen nueva quedan pendientes. |
| Runtime API exacto | Uvicorn en loopback, entorno `production`, PostgreSQL desechable **14.17 Homebrew**. Pasaron salud, proxy, sesión sintética, catálogo de 23 entradas y roster de ManageEngine. El esquema expuso 136 rutas. Se verificaron 19 flags del modelo de configuración con valor efectivo falso, nueve estados de panel deshabilitados y 11 rutas de fixture cerradas con 404. |
| Calendar entre versiones | La API nueva rechazó la aprobación antigua con `calendarInvite: true` antes de tráfico de Calendar. Pasó la reserva antigua sin invitación y la aprobación nueva con comprobante. Solo el transporte ficticio recibió los dos POST de creación esperados. |
| Worker | Frontend regenerado y 81 archivos empaquetados desde el mismo árbol fuente. SHA-256 local de `dist/server/index.js`: `a9bb125d2b12c471f86df89269ea4f663b744ab7412bea8038fd49878f5ca695`. Aprobaron siete pruebas Node del proxy y recursos. El hash identifica este artefacto local de una ejecución y no expresa reproducibilidad binaria entre builds. |
| Destino privado | El Compose versionado contiene PostgreSQL 17.9, migración, API, jobs, auth y Caddy, con variante para TLS privado. Los archivos locales de configuración de aceptación faltaban y el socket Colima no mostró instancias del proyecto de aceptación. El destino remoto y su SHA no quedaron corroborados. |

**Orden y reversión.** Actualizar primero todas las réplicas de API detrás del balanceador y luego el Worker/frontend emparejado. La protección de Calendar depende de todas las réplicas, porque una API anterior podría aceptar el valor por defecto del frontend antiguo. Si se revierte el frontend, conservar la API nueva como guardia. Si se requiere revertir la API, mantener la ruta de invitación antigua fuera de servicio hasta que el par alterno bloquee ese consentimiento implícito. Los recibos y los datos PostgreSQL se conservan. Este smoke verifica la compatibilidad local con un entorno de configuración equivalente, no certifica TLS, imagen Linux, Compose en ejecución ni staging.

**Subconjunto mínimo para revisión.** La primera promoción útil es Calendar, con los cambios de scope efectivo, aprobación y comprobante en API y el control explícito del panel. Extraer esos hunks a partir de `0311c7e` y `4fcc997` sobre la punta aprobada y ejecutar el mismo smoke de versiones antes de considerar una publicación. No es necesario incluir escrituras de laboratorio, conectores de comercio ni la nueva lectura Notion B2B en esa primera promoción. El subconjunto se propone para revisión y requiere verificar su propio SHA y artefactos.

**Reproducción.** Usar el comando de loopback de la sección anterior con `scripts/check-release-api-loopback.py`; el script verifica el directorio de PostgreSQL, versión y flags a partir de Settings. Para Chromium, con la misma DSN desechable y la salida estática disponible:

```sh
npm --prefix frontend run generate
node scripts/build-worker.mjs
node --test tests/worker.test.mjs
scripts/check-studio-postgres.sh --tb=short tests/test_connector_release_guards.py \
  tests/test_servicedesk.py ../scripts/check-notion-connected.py
```

## Candidata `586b0d1` · confirmación de escritorio y reversión local

La candidata probada fue `586b0d19bca86cce4ed60dc7436f50cb42275e1d`. Lectura autenticada de las referencias Git confirmó `main` en `c2045cd0209a18c369d93698f830e42a4788babf` y la revisión remota en `90fe910445507b83dd9687bcabe476dee6e5dbb5`. Ambos son ancestros. Hay 74 commits exclusivos de la candidata respecto de main y 0 exclusivos de main. Desde la revisión remota, el diff suma 58 archivos, 3.134 inserciones y 194 eliminaciones. Ese rango no modifica DDL central, migración comercial, Dockerfiles, manifiestos de deploy ni el código del Worker.

| Verificación | Resultado |
| --- | --- |
| Chromium escritorio | Recorrido a 1280 px completo. Pasó el punto de recarga de Calendar con la espera por el panel cargado, además de Slack y Gmail. El fallo anterior era compatible con una carrera de inicialización del harness. |
| PostgreSQL y Chromium móvil | 55 pruebas, con snapshot de inventario, guardas de release, ServiceDesk, Notion, Gmail y Slack, y recorrido móvil a 390 px. |
| API y reversión | Arrancó `586b0d1` con configuración de producción emulada sobre PostgreSQL 14.17 descartable. Salud, proxy, sesión, roster, 23 entradas de catálogo, 136 rutas, 20 flags apagados y 11 rutas de fixture con 404. En la misma base arrancó después `e6e92f0`, con 19 flags apagados y los mismos gates. Los recibos de acción pasaron de dos antes de la reversión a cuatro tras las dos operaciones ficticias de la segunda ejecución. No se restauró ni migró la base. Ambos SHA conservaron el comprobante de consentimiento de Calendar. |
| Worker | 81 recursos generados desde `586b0d1` y 11 pruebas Node aprobadas. SHA-256 del artefacto local `dist/server/index.js`: `1bf7e22c695d72897f6e22d5e8166581d6ecf8cfe8e4f803bc9ce096d602c4c0`. |
| Docker y staging | Sigue faltando un pico de escritura acotado y un destino corroborado. No se repitió Docker ni se descargaron imágenes. El runtime local no acredita imagen ni staging. |

Carga ejecutada en secuencia, en UTC del 10 de diciembre. Escritorio 13:33:42–13:34:08, API/reversión 13:34:43–13:34:48, frontend/Worker 13:35:03–13:35:09, suite amplia 13:35:43–13:36:10 y contrato del subconjunto 13:37:06–13:37:11. Menor margen de APFS observado en los controles: 21.142.276 KiB, por encima de 20 GiB. PostgreSQL se detuvo después de cada ejecución.

### Alternativa local de un archivo

El cherry-pick directo del cambio de Notion `cf0cccc` no aplica sobre `main`, porque el código del sprint ya había cambiado la paginación y la forma de devolver la identidad de conexión. Se verificó una adaptación mínima en `review/notion-note-guard-c2045cd` a `2c088ab13eba8907840b90386ce59ef335f38f8c`, descendiente directo de `c2045cd`. Cambia únicamente `backend/voz/notion.py` y conserva la API existente. Pasaron tres pruebas PostgreSQL sobre esos bytes: concurrencia de dos conexiones con un solo PATCH, selección retirada y conexión cambiada. El transporte estuvo interceptado. La rama se creó localmente sin mover ni publicar la candidata principal.

Si la prioridad es la menor intervención publicable, revisar primero este parche de Notion y verificar su propia imagen/staging. Si la prioridad es consentimiento de Calendar, la corrección exige el par API/frontend y actualizar primero toda la API. Las dos rutas de release son independientes.

## Ensayo de recambio del 10 de diciembre

Código candidato ensayado: `1861aaacb4dea9556a99d6c34cea68fa72061bca`. Orden en loopback con la misma base descartable PostgreSQL 14.17: API `c2045cd`, candidata, API de retorno `e6e92f0`. Salud, proxy, sesión sintética, roster ManageEngine, 23 entradas de catálogo y 11 rutas de laboratorio inaccesibles en las tres versiones. La candidata tuvo 20 banderas fixture apagadas y el fallback 19.

La candidata rechazó consentimiento viejo de correo e invitados. Con Outlook simulado, una respuesta de transporte perdida dejó una operación pendiente. El fallback conservó su estado y digest, rechazó el reintento del titular y devolvió 404 en otro workspace. El formulario nuevo bloqueó el despacho si la API antigua devolvía 404 al solicitar revisión. Durante una promoción, suspender despacho antes de exponer clientes nuevos a API antigua y mantener consumidores de cola pausados durante la reversión. Esperar a que termine el trabajo en curso y conciliar operaciones pendientes antes de reanudar. El ensayo preservó los recibos sin ejecutar un worker antiguo ni certificar el drenaje.

Para repetir, extraer solo `backend/` de `c2045cd` y `e6e92f0` mediante `git archive` hacia directorios temporales separados. Ejecutar en orden `RELEASE_PROBE_VERSION=baseline`, `candidate`, `fallback` con `scripts/check-release-api-loopback.py`, `ENVIRONMENT=production`, `APP_URL=https://voz-smoke.invalid`, un mismo `DATABASE_URL` descartable, `TEST_VOZ_DISPOSABLE_PGDATA`, y una ruta temporal común en `RELEASE_PROBE_RECEIPT`. Para cada versión, poner su directorio `backend/` primero en `PYTHONPATH` y añadir `backend/tests` de la candidata para el guard de PostgreSQL. Mantener la base entre pasos.

Pasaron 33 pruebas PostgreSQL con `scripts/check-studio-postgres.sh`: onboarding Chromium 1280, `test_durable_quote_approval_isolation_and_uncertain_send[postgres]`, `tests/test_connector_release_guards.py` y `tests/test_servicedesk.py`. El worker comercial candidato se probó con Graph interceptado. `node scripts/build-worker.mjs` empaquetó 81 activos frontend ya generados para ese código (SHA-256 `faba7199b819099c904d2bc76a91d1b14f4e94a0f0068b506e1f8ce830c9a7b4`) y pasaron siete pruebas Node del Worker. Quedan pendientes imagen Docker, frontend antiguo compilado, despliegue gradual en hosting y staging privado. El catálogo de gates por proveedor se mantiene en [VOZ-CONNECTOR-RELEASE.md](VOZ-CONNECTOR-RELEASE.md).

## Pausa de escrituras legadas durante la promoción

`LEGACY_ACTION_DISPATCH_PAUSED=true` cierra la admisión de correo Gmail/Outlook y creación de contacto HubSpot en la API. El valor por defecto es `false`. Abrir la compuerta no concede permisos, refresca una confirmación ni transforma una solicitud en un trabajo automático. La compuerta devuelve 503 antes de iniciar autorización o despacho y vuelve a comprobarse antes del claim, después de verificar la conexión vigente bajo bloqueo. El claim ya confirmado en PostgreSQL marca el límite operativo de la admisión. Una pausa no deshace un POST admitido. Calendar y el worker comercial tienen sus propios controles.

El titular puede consultar `GET /api/v1/actions/{id}/status` para Gmail, Outlook y HubSpot y conserva `GET /api/v1/actions/{id}/mail-status` para correo. Los GET presentan solo ID y estado, incluido resultado incierto. Durante la pausa se puede rechazar una aprobación local pendiente. La aceptación se hizo con copias desechables. El rechazo de una operación ya reclamada no cambia su recibo.

1. En staging autorizado y con las banderas de laboratorio apagadas, bloquear temporalmente el POST de ejecución legado en el ingreso, manteniendo salud, GET de recibos y autenticación. El bloqueo de ingreso también cubre instancias anteriores sin esta compuerta. Pausar por separado la admisión de la cola comercial. Esperar el drenaje de solicitudes admitidas y conservar operaciones inciertas.
2. Arrancar primero la API nueva con la pausa explícita, confirmar que **todas** las réplicas estén en el mismo SHA y comprobar la respuesta 503 con una aprobación sintética autorizada. Probar el Worker y frontend del SHA correspondiente antes de mover el tráfico. Para el ensayo sin proveedores, ejecutar el smoke con transporte falso en loopback y la prueba concurrente en PostgreSQL.
3. Retirar el bloqueo de ingreso y reabrir el despacho al completar la revisión de aprobación, identidad, scopes y recibos. Reanudar los workers después de verificar versión y política. Cualquier solicitud retenida requiere otra invocación explícita y, para correo, una prueba vigente. Una operación incierta solo se consulta o se escala para conciliación.
4. Para revertir, volver a bloquear primero en ingreso y pausar consumidores, esperar drenaje y restaurar los artefactos compatibles conservando la base. Si el fallback desconoce `/status`, conservar el acceso de solo lectura por la API candidata hasta resolver la conciliación. Mantener el bloqueo para los clientes antiguos hasta verificar sus garantías. La variable se lee al arrancar cada proceso y no coordina por sí sola un recambio de réplicas.

Smoke reproducible: reutilizar el comando local PostgreSQL de esta guía con `RELEASE_PROBE_VERSION=paused LEGACY_ACTION_DISPATCH_PAUSED=true`. En `ce332cd` pasaron salud, proxy, autenticación, roster, catálogo (23), 11 rutas fixture cerradas y Gmail, Outlook y HubSpot retenidos con cero escrituras simuladas de esos tres proveedores. La prueba parametrizada `tests/test_platform.py::test_legacy_dispatch_pause_transition_and_revocation` ejercita dos sesiones PostgreSQL, pausa entre autorización y claim, revocación en esa ventana, rechazo local y reanudación con un solo POST interceptado.

Preflight de empaquetado: APFS tenía 22.997.968 KiB libres frente al piso de 20.971.520 KiB. Colima informó 25.025.544 KiB libres en el filesystem invitado y 727,8 MB de caché de build total. La etiqueta de Python base estaba presente y no había imagen local etiquetada `ghcr.io/astral-sh/uv:0.9.9`. El presupuesto de escritura adicional del host es de 1,93 GiB y los tamaños actuales no acotan el pico combinado de capa, bytecode y caché. Quedan pendientes una cota fiable y una ventana de carga coordinada. Se exportó el diff mínimo de Notion para revisión sin construir imagen.

## Intento de imagen y artefactos de `10242f7`

SHA de código probado `10242f7d582f947596d23d3a6f5e0ae892e1b61b`. El contexto exacto se generó con `git archive --format=tar 10242f7:backend`, 1.781.760 bytes, SHA-256 `33b475ab92118cf651f6265892cf9bd2842ae0b61454eda251df0c7f5f9f8adf`. Cauce estaba en el bucle de espera de su tanda de las 17:25 UTC. A las 14:22 UTC se observaron 23.806.364 KiB libres en APFS y 25.025.476 KiB en Colima. Se eligió un umbral conservador de corte de 21,25 GiB para preservar el piso de 20 GiB.

Colima aarch64 ejecutó el Dockerfile exacto con `--pull=false`. Reutilizó Python `3.12-slim-bookworm` (ID local abreviado `4eee15a53627`) y la capa que copia `uv:0.9.9`, resuelta a `sha256:f6e3549ed287fee0ddde2460a2a74a2d74366f84b04aaa34c1f19fec40da8652`. El build alcanzó `uv sync --frozen --no-dev` y empezó a resolver ruedas del registro oficial. El guard canceló el intento al bajar del umbral, antes de exportar la imagen. El cierre de la sesión SSH dejó activo el `uv` de ese build. Se verificó su PID y cgroup exactos y se terminó únicamente ese proceso. La lectura posterior de APFS fue 21.823.480 KiB libres. El cambio de espacio de APFS no se atribuye íntegramente al build. La base y los artefactos ajenos se conservaron. No existe ID ni digest de imagen de la candidata y no se hizo prueba de contenedor. Registro local `/private/tmp/voz-10242f7-release.vkOeoN/build.log`, SHA-256 `b356e42e29e2171e768554359aa333bce15e693360b805bf8a6c622979ab15d9`.

El paquete Worker se armó desde el frontend estático que ya estaba generado. Se cotejaron `frontend/`, `worker/`, los PDFs, el empaquetador y la configuración de Sites con el árbol de `1861aaa` que produjo esos activos. Los árboles pertinentes coinciden con `10242f7`. `node scripts/build-worker.mjs` empaquetó 81 activos. `dist/server/index.js` tiene SHA-256 `faba7199b819099c904d2bc76a91d1b14f4e94a0f0068b506e1f8ce830c9a7b4`. Pasaron las siete pruebas de `node --test tests/worker.test.mjs`.

Con el runtime instalado se probó el código de API exacto en PostgreSQL desechable 14.17, en loopback con configuración de producción y transporte interceptado. Ejecutar `scripts/check-release-api-loopback.py` en el orden `paused`, `candidate` y `recovery` usando una ruta compartida `RELEASE_PROBE_RECEIPT`, misma base y `LEGACY_ACTION_DISPATCH_PAUSED=true`, `false`, `true` respectivamente. Cada proceso hizo smoke de salud, sesión, roster, 23 entradas de catálogo y 11 rutas de fixture con 404 y 20 banderas apagadas. El primero retenía correo y CRM; el segundo dejó Outlook incierto tras un acuse perdido; el tercero conservó el digest del recibo, lo mostró solo a su titular y rechazó ejecución y cancelación sin repetir el envío. La verificación de recuperación usa procesos nuevos de la misma candidata. La reversión con `e6e92f0` pertenece al ensayo previo y requiere repetir promoción completa cuando exista staging.

El repo describe un banco privado en `deploy/acceptance.compose.yml`, con API/jobs, PostgreSQL 17.9 separado, frontend de prueba y Caddy. En el checkout no se vio `.env.acceptance` ni `.env.acceptance-auth`. No se verificó host remoto. El siguiente paso requiere una reserva de disco predecible y ventana sin benchmarks, guardar el ID inmutable, y repetir la prueba con volumen nuevo sin datos, sin interfaces de proveedor y con la pausa coordinada entre versiones. Después se necesita autorización específica para el destino privado y verificación de imagen, frontend/Worker y reversión antes de promover.

Pasaron además 35 casos con `scripts/check-studio-postgres.sh` y el mismo PostgreSQL descartable: `../scripts/check-studio-onboarding.py::test_guided_onboarding_browser[1280]`, `tests/test_commerce.py::test_durable_quote_approval_isolation_and_uncertain_send[postgres]`, `tests/test_connector_release_guards.py`, `tests/test_servicedesk.py` y `tests/test_studio.py::test_legacy_calendar_approval_checks_scope_and_requires_invite_opt_in`. Para el selector comercial, establecer `TEST_COMMERCE_DATABASE_URL` a la misma URL de prueba verificada. Chromium usó el panel estático comprobado para el SHA candidato, sin servicio Worker publicado.

## Imagen local con caché temporal de uv

El commit de imagen es `b61dc842960bef152c09e5d9da76c12c37f148bf`. Mantiene las dependencias, el lockfile, la compilación de bytecode, el usuario y el comando de arranque. BuildKit monta `/tmp` en memoria hasta 512 MiB para caché y desempaque. `UV_LINK_MODE=copy` instala los paquetes en `/app/.venv` fuera de ese montaje. La caché y los temporales salen de la capa. [Dockerfile RUN mounts](https://docs.docker.com/reference/dockerfile/#run---mount) · [uv en Docker](https://docs.astral.sh/uv/guides/integration/docker/)

- **ID de imagen local** `sha256:ad2e3264b3b66887f291cb14440e63fc61effbfe70e82650e613005122c113ab`, 399.544.807 bytes. Etiqueta `voz-api-local:b61dc84`, OCI revision con SHA completo. La capa de dependencias mide 206.432.582 bytes. `uv pip check` comprobó 72 paquetes. En un contenedor de auditoría sin red se comprobó que no existían `/root/.cache/uv` ni `/tmp/uv-cache` y que `/app/.venv` ocupaba 222.632 KiB.
- **Insumos observados**. Python base de Docker Hub `sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64`, uv `sha256:f6e3549ed287fee0ddde2460a2a74a2d74366f84b04aaa34c1f19fec40da8652`, ruedas seleccionadas por el lockfile. SHA-256 del tar `e9e06769881313101cfad9137d093cf51152b2994d1350c27874d56bcd36b230`. Registrar estos digests antes de reproducir, dado que las etiquetas de base del Dockerfile pueden cambiar.
- **Recursos**. Cauce estaba en espera. Inicio con 25.664.872 KiB APFS, 25.021.212 KiB en disco invitado y 5.058 MiB de RAM invitada disponible. Mínimos observados de 25.442.408 y 24.793.896 KiB. La variación total observada de disco fue aproximadamente 220 MiB por medición y no representa un máximo garantizado. Para repetir, usar al menos 24 GiB de espacio APFS inicial, 22 GiB en el disco invitado y margen de RAM sobre el tmpfs. Vigilar piso de cancelación de 21,25 GiB APFS y 20 GiB invitado. La medición del host incluye actividad ajena.
- **Prueba de contenedor**. PostgreSQL 17.9 desechable con red `none`, escuchando solo en loopback, sin publicar puertos ni usar volúmenes ajenos. La API compartió su namespace de red. El arranque normal respondió `/health`, con sistema de archivos raíz de solo lectura. El primer intento de arranque detuvo correctamente la API al faltar configuración sintética de cifrado y proxy. Se generaron valores efímeros para el segundo intento. El probe con proveedores falsos pasó pausa, despacho y recuperación en procesos distintos de la misma imagen, con salud, sesión, roster, 23 entradas de catálogo, 11 rutas fixture 404 y 20 banderas apagadas. Se detuvieron los contenedores creados para la prueba. Sin staging ni push.
- **Artefactos**. `/private/tmp/voz-api-b61dc84.51nArV/` contiene contexto, log de build, `image-smoke.sh` y `image-smoke-verified.log`. La huella del log de build es `ad20f64443b354d4d181f40f9375ecaac09be44ba766bf19bee7dac25605be0e` y la del smoke `98ce525840344bd195f5451470b62b0915bb01ac971ce444072083e7bf4e3a74`. El script usa nombres de prueba explícitos. Para repetir, usar nombres nuevos sin reutilizar contenedores previos. Su entrada es el worktree Mac: `colima ssh -- bash -s -- "$PWD" < /private/tmp/voz-api-b61dc84.51nArV/image-smoke.sh`. El tar reproducible se obtiene con `git archive --format=tar b61dc84:backend` y se envía con el control de espacio activo a `colima ssh -- docker build --pull=false --progress=plain --label org.opencontainers.image.revision=b61dc842960bef152c09e5d9da76c12c37f148bf -t voz-api-local:b61dc84 -`.

El árbol de frontend/Worker coincide con `10242f7`. Se conserva la evidencia previa de Chromium y Worker de ese árbol. El cambio independiente de Excel en `3d805cb` es posterior a la imagen. Si entra en release, reconstruir su SHA antes de repetir staging y reversión.

## Manifiesto de promoción de b61dc84

| Superficie | Referencia y evidencia | Condición de promoción |
| --- | --- | --- |
| Git | Fuente candidata `b61dc842960bef152c09e5d9da76c12c37f148bf`. El coordinador verificó main en `c2045cd0209a18c369d93698f830e42a4788babf` y la rama remota de revisión en `66f5909` antes de este corte. La referencia de seguimiento local de main sigue en `becbf43`. | Confirmar de nuevo ambas refs por el canal autorizado. La rama remota de revisión no acredita el SHA desplegado. |
| API | ID local `sha256:ad2e3264b3b66887f291cb14440e63fc61effbfe70e82650e613005122c113ab`, `linux/arm64`. El destino histórico documentado es Lightsail `voz-api-pilot` en `us-east-1a`, plan `micro_3_0`, directorio `/opt/voz`, origen `https://api.voz.oscarbahamonde.com`. Último SHA citado por esa nota histórica: `71f1583`. | Arquitectura vigente y hashes no confirmados. Si el target acredita `linux/arm64`, verificar digest de distribución y compatibilidad de imagen en staging. Si acredita `linux/amd64`, construir desde el mismo SHA para esa plataforma, repetir aceptación y conservar su digest. Si hay mezcla, registrar los digests por plataforma. El ID de Colima es un config digest local. No sustituye el digest de un manifiesto publicado. |
| Sites / Worker | Sitio histórico `https://voz.oscarbahamonde.com/panel/`, proyecto registrado en `.openai/hosting.json`. Paquete `dist/server/index.js` con 81 activos, SHA-256 `faba7199b819099c904d2bc76a91d1b14f4e94a0f0068b506e1f8ce830c9a7b4`. El árbol de frontend, Worker, empaquetador, material público y configuración coincide con `b61dc84`. | Confirmar ID de despliegue vigente y destino exacto del proxy. Conservar paquete anterior. Sin mezclar candidatos ni imprimir valores de entorno. |
| Base y jobs | Compose versiona PostgreSQL 17.9, API y Caddy, con overlays Nitro/OB Auth y comercio. El perfil de aceptación define base separada, migración, jobs, auth y Caddy. | Hace falta host privado identificado, arquitectura, nombre de proyecto Compose aislado, rutas de volumen, base desechable verificada, inventario de jobs, identidad sintética y flags efectivos. No se encontró archivo de configuración local del perfil ni se corroboró un host privado. No reutilizar el host de Lightsail documentado como staging. |

Metadatos que debe devolver el operador autorizado desde el destino sin abrir archivos de credenciales: `uname -m`, arquitectura del motor con `docker info --format '{{.Architecture}}'`, ID/arquitectura/OCI revision de cada imagen activa con `docker image inspect --format '{{.Id}} {{.Os}}/{{.Architecture}} {{index .Config.Labels "org.opencontainers.image.revision"}}' IMAGEN`, versión PostgreSQL vía `SHOW server_version`, y la revisión de `/opt/voz/.release.json` mediante extracción de campos permitidos. Confirmar la versión activa y revertible de Sites por su propio canal. No se ejecutaron estas consultas fuera del Mac.

Orden para ejecutar **solo tras autorización del destino**:

1. Registrar digests anteriores y nuevos. Probar primero imagen por arquitectura contra PostgreSQL desechable, con flags de laboratorio apagados, usuarios sintéticos y proxy aislado. Verificar catálogo, roster, permisos y ausencia de rutas fixture. Dar de alta solo una configuración sintética y validar sesión. Mantener sin ejecutar trabajos con efectos.
2. Bloquear la ejecución legada en el ingreso y parar admisión de los workers comerciales. Drenar trabajo ya admitido, conservando recibos inciertos. Revisar el backup autorizado, verificar tabla y versión, y aplicar migraciones aditivas con `python -m voz.admin init-db`. Actualizar API antes de frontend/Worker. Confirmar revisión en todas las réplicas antes de retirar la pausa.
3. Ante reversión, reactivar primero el bloqueo en el ingreso. Detener el worker que reclama operaciones y esperar a que termine el trabajo en curso. Restaurar los digests anteriores registrados por superficie usando la configuración aprobada de Compose y Sites. Para API, usar un overlay que fije `image: REGISTRO@sha256:DIGEST_PREVIO`, y recrear con `docker compose -f compose.yml -f overlay-aprobado.yml up -d --no-build --no-deps api` en el proyecto que corresponda, con el overlay de rollback como último archivo. No reemplazar el volumen de PostgreSQL. Verificar salud, sesión, catálogo, worker y el recibo incierto por GET antes de reabrir. Si el fallback no sirve el GET nuevo, usar la API candidata de solo lectura para conciliar y conservar bloqueado el POST de ejecución.

El cambio posterior de Excel `3d805cb` no pertenece al manifiesto de imagen `b61dc84`. La nota [Recuperación de VOZ](recuperacion-voz.md) identifica el destino histórico, y [Puesta en marcha](despliegue.md) identifica dominios, proxy y ruta de configuración. Ninguno acredita arquitectura productiva vigente, staging preexistente ni promoción.

El inventario Git local también contiene `release/servicedesk-api-9554341` en `e6ef143` y `release/servicedesk-sites-v35` en `d00db74`. Son referencias de release más recientes que la nota histórica de noviembre, pero no se corroboró que correspondan al servidor ni al Site activos. No se consultó una cuenta de AWS, se abrió una sesión SSH externa ni se consultaron secretos.

### Ensayo emparejado y gate de recursos

El ensayo apuntó al ID inmutable ARM64, Worker del hash anterior y PostgreSQL 17.9 sintético del smoke previo. La red del contenedor de PostgreSQL era `none`. API y Node compartían ese namespace, con listeners de prueba solo en loopback, sin túnel. El emulador reserva `127.0.0.1:8191` para Worker y `127.0.0.1:8192` para API. Conserva estáticos, sesión y proxy del Worker y cambia únicamente el transporte de prueba de su origen HTTPS fijo a loopback. No representa un ensayo de TLS ni de Sites alojado.

El primer intento falló antes de completar el panel. El contenedor Node recibió OOM con su límite inicial de 160 MiB al importar el bundle vía data URI. Se eliminó esa copia del bundle usando importación directa. Quedó preparado un reintento con límite de 224 MiB y comprobación de readiness. Cauce empezó una medición durante el intento. APFS bajó a 21.084.240 KiB libres, solo 112.720 KiB sobre el piso. Se dejaron detenidos todos los contenedores creados, incluida la base de prueba. No se ejecutó el reintento con el benchmark activo y ese margen. Las pruebas de sintaxis JS y Python pasaron; la aceptación emparejada sigue pendiente. No se invalida el smoke anterior de la API empaquetada ni el del Worker por separado.

El reintento usa `scripts/check-release-worker-loopback.mjs` y `RELEASE_PROBE_VIA_WORKER=1`. La secuencia preparada incluye pausa, candidata, recuperación y fallback `e6e92f0c6e9155c383ba198068bbf10ac3c432c7` por código montado de solo lectura. `uv.lock` y `pyproject.toml` coinciden entre ese fallback y la candidata. La prueba, si pasa, acreditará reversión de código con el entorno de dependencias candidato y la misma base. Aún requiere probar una imagen anterior por digest y drenar procesos de cola distintos en staging. Evidencia local `/Users/oscarbahamonde/Desktop/voz-paired-release.1V4ego/`, guion `retry.sh`. Solo repetir con Cauce fuera de medición y margen estable sobre APFS, verificando el namespace aislado antes de arrancar. El cron real y OB Auth remoto quedan fuera.

### Ensayo emparejado completado en loopback

En la continuación de `8a9360d` se verificó el par exacto de la imagen `b61dc84` ARM64 y Worker `faba7199b819099c904d2bc76a91d1b14f4e94a0f0068b506e1f8ce830c9a7b4`, con PostgreSQL 17.9 sintético existente. No se construyó ni copió otra imagen, ni se publicó un puerto. Los tres contenedores compartieron una red `none` y se detuvieron al terminar.

| Fase HTTP a través del Worker | Evidencia en PostgreSQL 17.9 |
| --- | --- |
| Pausa | Panel estático servido, sesión con cookies y CSRF, salud directa, autenticación, roster ManageEngine, 23 entradas de catálogo, 11 rutas fixture con 404 y 20 flags apagados. Confirmar correo o CRM devolvió 503 y el recibo quedó pendiente. Cancelar una revisión pendiente cambió solo su estado local. |
| Candidata | Los POST sintéticos de revisión y confirmación ejercitaron la misma ruta de la interfaz. Gmail simulado aceptado y Outlook con acuse perdido quedaron diferenciados. La confirmación repetida no produjo un segundo envío. |
| Recuperación | Proceso nuevo de la misma imagen y mismo Worker. El titular obtuvo el recibo incierto vía GET. Otra sesión no lo encontró. Ejecución y cancelación quedaron bloqueadas. |
| Fallback | Código exacto `e6e92f0c6e9155c383ba198068bbf10ac3c432c7` montado de solo lectura en el runtime de la candidata. Salud, sesión, roster, catálogo y rutas cerradas permanecieron disponibles. Se preservó el digest del recibo, y el mismo titular no pudo reenviarlo. El fallback carece de la ruta nueva de revisión de correo. Mantener la compuerta de ingreso si se vuelve a esa versión. |

La prueba ejecutó los POST de confirmación por HTTP, sin un clic visual del navegador a través del contenedor. La evidencia Chromium del mismo árbol permanece separada. Tampoco ensayó aquí un drenaje entre dos versiones del worker comercial ni la imagen anterior por digest. Esos gates y staging autorizado siguen abiertos.

Se redujo la memoria de carga del bundle importándolo por ruta. El reintento de pausa pasó, pero se corrigió la reutilización del socket loopback para permitir reinicios consecutivos. La pasada final tuvo límites de 224 MiB para Node y 320 MiB para la API. Ambos quedaron con `OOMKilled=false`. Node se detuvo por el teardown. APFS mínimo de 24.269.760 KiB, con corte preventivo de 20,75 GiB. Cauce estaba fuera de medición al iniciar, pero se observó que arrancó una tirada antes del final. No utilizar ese intervalo como medición comparativa de rendimiento ni repetir mientras esté activa.

Guion y log en `/Users/oscarbahamonde/Desktop/voz-paired-release.1V4ego/`: `paired-r3.sh` (SHA-256 `ed528654d4fd318cbc804a31b17b4e191873b779934cb0fdf6626201714ee144`) y `paired-r3.log` (`dede2ae7645e26dd2f265b4b03cb59bd1dd77587a069aa6c1bc3684a14ca8dd0`). Reutiliza la base sintética local y exige nombres de contenedor de prueba nuevos en otra ejecución. Invocar desde el worktree con `colima ssh -- bash -s -- "$PWD" "$EVIDENCE_DIR" < "$EVIDENCE_DIR/paired-r3.sh"`. Mantener los límites y añadir la guardia preventiva de disco del ensayo. El siguiente corte es confirmar plataforma y digests del destino por un canal autorizado, y probar en staging tanto el navegador y autenticación efectivos como el drenaje/rollback con imágenes completas. Ninguna acción del presente ensayo afecta al SHA de la imagen, al cambio Excel separado ni a las refs remotas.

## Manifiesto verificable y puerta de navegador

[Manifiesto JSON de b61dc84](VOZ-RELEASE-MANIFEST-b61dc84.json). Se cotejaron los árboles Git de backend, frontend y Worker, hashes del tar, bundle y log emparejado, ID/plataforma/revisión OCI de imagen local y SHA del código de fallback. La cobertura declarada en [el inventario funcional](VOZ-CONNECTOR-COVERAGE.md) corresponde al worktree de revisión y se registra por nivel. El total de Configuración incluye la evidencia de Excel del commit posterior excluido de esta imagen. Los smoke locales quedan separados de staging y proveedor.

La inspección permitida de imágenes anteriores devolvió:

| Etiqueta local histórica | Plataforma | ID y alcance comprobable |
| --- | --- | --- |
| `voz-api:recovery-local` | `linux/arm64` | `sha256:9fe97e90ad273b7f4ef92d4e9992772efaf21f45fbc9923e2122f0dc37fd9d73`; sin revisión OCI ni registro que la vincule al despliegue anterior. |
| `voz-api:acceptance` | `linux/arm64` | `sha256:853096ab0b89eb76030f82580cf9c1c0b72b60fb3588a93416e1be57c8e121be`; sin revisión OCI; etiqueta de aceptación, sin acreditación para restauración. |
| `voz-api-itdesk:4ee3ee2-stage` | `linux/arm64` | `sha256:f3255c8b841d8af5411c15dbc512879f13778b73265c7bc6a1e2db9885635b77`; capa intermedia etiquetada con SHA `4ee3ee2`. |
| Código `e6e92f0` | Runtime candidato `linux/arm64` | Probado como código montado sobre la candidata. No hay imagen anterior completa verificada por digest. |

El modo `RELEASE_PROBE_VERSION=browser RELEASE_PROBE_VIA_WORKER=1` reutiliza el probe y la sesión sintética de la aceptación conjunta. Requiere `VOZ_BROWSER_EXECUTABLE` absoluto y Playwright ya instalados **en el mismo namespace aislado**. Con la API y Worker en los puertos privados ya documentados, abre Conexiones, muestra el cuerpo esperado, pulsa Confirmar y ejecutar, comprueba revisión antes de ejecución, cierre de la tarjeta, persistencia del recibo y una sola llamada al transporte falso. Solo admite solicitudes de navegador al Worker de loopback. El runner no instala navegador, inicia otro finalizador ni repite los pasos HTTP de Calendar.

No se ejecutó el recorrido visual emparejado. Chromium está instalado en macOS, pero Colima no cuenta con Chromium/Chrome accesible en el guest y no hay una imagen de navegador local apta en ese namespace. El benchmark ordinario estaba activo durante el primer preflight. Después se aprovechó un intervalo libre para una prueba acotada PostgreSQL de Ajustes y voz. El siguiente paso, si se autoriza conseguir un navegador en el runtime aislado, es ejecutar solo el modo `browser` contra el par exacto, manteniendo la guardia de recursos y sin puente externo. Staging mantiene además identidad efectiva, navegador gestionado, digest de fallback anterior y drenaje de workers por verificar.

## QA mínimo para el destino privado

1. El responsable de release identifica en el canal oficial protegido el proyecto, URL privada, arquitectura del ejecutor, versión PostgreSQL y huellas de API, frontend y Worker desplegados. Guardar también las huellas del par restaurable. La API local ARM64 se construyó desde `b61dc84`. La arquitectura y la imagen del destino publicado siguen sin verificar.
2. Confirmar dos workspaces sintéticos. Para QA se propone `qa-rehearsal@example.test` como titular y `qa-observer@example.test` como observador en el otro workspace. Son identificadores propuestos; el responsable confirma sus equivalentes en la autenticación oficial. Registrar rol, workspace y resultado sin registrar credenciales ni datos de sesión.
3. Verificar borradores y simulación de Gmail y Slack apagados, y comprobar ausencia de controles y respuesta 404 de esas rutas. Con la herramienta de release autorizada, verificar salud, login, roster, catálogo y lectura de ManageEngine sintética. El clic debe usar el par de artefactos y el origen efectivo del staging privado.
4. Durante el recambio, pausar admisión de operaciones, esperar las activas y separar resultados inciertos. Consultar sus recibos de solo lectura durante la pausa. Promover primero API y después frontend/Worker del mismo SHA; probar compatibilidad y reanudar tras verificar permisos. Si falla, restaurar las huellas anteriores preservando la base y los recibos. Revisar las operaciones inciertas sin reenviar.
5. Guardar SHA, digests por arquitectura, fecha UTC, códigos HTTP de las guardas y evidencia del clic. El acceso al destino, su arquitectura y las huellas para rollback quedan como verificaciones del responsable antes de producción. El ensayo de entrega requiere su propio entorno local de desarrollo y conserva el rótulo «Simulación: no enviado».

### Preflight del clic emparejado desde e6253c2

El Mac confirmó 23.799.672 KiB libres en APFS al iniciar. Las siguientes comprobaciones son de solo lectura y no resuelven dependencias ni arrancan contenedores:

```sh
df -k .
ps -axo comm= | awk -F/ '$NF ~ /^(plow|wrk|k6)$/'
docker_bin=/Applications/Docker.app/Contents/Resources/bin/docker
"$docker_bin" --context colima image inspect voz-api-local:b61dc84 \
  --format '{{.Id}} {{.Architecture}} {{index .Config.Labels "org.opencontainers.image.revision"}}'
"$docker_bin" --context colima image ls --format '{{.Repository}}:{{.Tag}}'
shasum -a 256 dist/server/index.js
test -x /Applications/Chromium.app/Contents/MacOS/Chromium
```

Se confirmó `sha256:ad2e3264b3b66887f291cb14440e63fc61effbfe70e82650e613005122c113ab` (ARM64, revisión `b61dc842960bef152c09e5d9da76c12c37f148bf`) y Worker `faba7199b819099c904d2bc76a91d1b14f4e94a0f0068b506e1f8ce830c9a7b4`. El Chromium disponible es un ejecutable de macOS y el inventario no incluye una imagen de navegador apta para compartir el namespace `none` de la pareja. El loopback del host no alcanza ese namespace. La comprobación no abrió un puente ni hizo inspección por SSH.

El gate queda pendiente hasta tener un Chromium ARM64 y Playwright ya disponibles dentro del mismo namespace, además de PostgreSQL sintético, Cauce sin medición y margen físico verificado. En ese caso se usa el probe existente con `RELEASE_PROBE_VERSION=browser RELEASE_PROBE_VIA_WORKER=1`. Se debe registrar por separado el clic local, la identidad y arquitectura de staging real y el rollback por digest. No se repitió el smoke HTTP ni se volvió a empaquetar la candidata.
