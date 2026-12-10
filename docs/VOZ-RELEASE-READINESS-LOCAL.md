# Evaluación local de la candidata de Voz Studio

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
