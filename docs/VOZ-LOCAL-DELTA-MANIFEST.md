# Manifiesto incremental de Voz Studio

## Artefactos congelados y alcance de la evidencia

| Artefacto | Identidad verificada | Evidencia |
| --- | --- | --- |
| API Linux ARM64 | Fuente `b61dc842960bef152c09e5d9da76c12c37f148bf`, ID local `sha256:ad2e3264b3b66887f291cb14440e63fc61effbfe70e82650e613005122c113ab` | Arranque e integración HTTP local en loopback con PostgreSQL sintético 17.9. |
| Worker y frontend empaquetados | SHA-256 `faba7199b819099c904d2bc76a91d1b14f4e94a0f0068b506e1f8ce830c9a7b4` | Par local HTTP con la API anterior. El clic en el navegador del mismo namespace sigue pendiente. |
| Código local posterior | `git log --reverse --first-parent --format='%h %s' b61dc84..HEAD` | Commits de producto, pruebas y documentación. Su ejecución en el Mac no modifica la imagen ni el Worker. |

El ID local de imagen no acredita un digest desplegado en un registro. La [evidencia del release local](VOZ-RELEASE-READINESS-LOCAL.md) separa la prueba del par, la arquitectura de destino y las imágenes históricas. El [handoff](VOZ-SAAS-HANDOFF.md) conserva los comandos y resultados por cambio previo. La [matriz](VOZ-CONNECTOR-COVERAGE.md) asigna cada prueba a su superficie y mantiene el contrato Gmail interceptado fuera de la cobertura funcional de entrega.

## Lotes de este checkpoint

| Lote | Commit local | Suite | Resultado |
| --- | --- | --- | --- |
| Soporte WooCommerce en Ajustes | `5e3dc45` | `test_crm_lab.py::test_woocommerce_support_draft_is_bound_to_the_verified_order_and_sku`, `test_catalog_http.py`, `test_b2b_lab.py` | 38 aprobadas, 5,84 s. Dos filas nuevas; GET interceptado y propuesta local. |
| Edición y conciliación de Slides en Ajustes | `cd06b1f` | `test_google_lab.py`, `test_google_lab_calendar.py` | 57 aprobadas, 14,26 s. Una fila nueva; mismo lote de edición y consulta de página exacta sin reenvío. |
| Cambio y cancelación desde voz comercial | `eb30544` | `test_commerce.py -k 'postgres and (voice or durable_quote_approval_isolation_and_uncertain_send)'` | 14 aprobadas, 7,85 s. Dos filas nuevas, sin audio ni Graph real. |
| Ampliación de Ajustes | `033ddbc` | `test_google_lab.py`, `test_google_lab_calendar.py`, `test_crm_lab.py`, `test_catalog_http.py` | 137 aprobadas, 28,61 s. Diez filas nuevas de Calendly, DocuSign, Zoom, Google Drive y Calendar. |
| Seguimiento Excel en Ajustes | `6fdc1f4` | `test_commerce.py -k 'postgres and (excel_settings_reconciles or durable_quote_approval_isolation_and_uncertain_send)'` | 3 aprobadas, 3,32 s. Una fila nueva; verificación de contenido exacto y reconciliación sin segundo POST. |
| Word y OneDrive en Ajustes | `6a862b5` | `test_commerce.py -k 'postgres and (word_and_onedrive or durable_quote_approval_isolation_and_uncertain_send or excel_settings_reconciles or voice_appointment)'` | 7 aprobadas, 7,45 s. Dos filas nuevas; nombre, carpeta y bytes antes de reconocer la persistencia. |
| Meet en Ajustes | `7cd8c09` | `test_google_lab.py::test_meet_settings_requires_effective_grant_and_confirms_only_issued_space`, `test_google_lab.py::test_tasks_and_meet_use_pinned_workspace_and_scopes` | 3 aprobadas, 3,01 s. Una fila nueva; scope efectivo y lectura del enlace exacto sin repetir creación. |
| Guardas de Composer e inventario | Delta hasta `6fdc1f4` | `test_connector_inventory.py`, `test_connector_release_guards.py`, `test_studio_delivery_rehearsal.py`, `test_composer_gmail_send_contract.py` | 29 aprobadas, 10,70 s. Las pruebas negativas no suman cobertura de entrega. |
| Inventario final | Delta hasta `7cd8c09` | `test_connector_inventory.py` | 7 aprobadas. Manifiesto y reporte reproducibles con Ajustes 74/83, voz 19/24 y Composer 27/29. |

Los lotes y la ampliación se probaron secuencialmente con el runner PostgreSQL, descartando ejecución durante mediciones de Cauce. Los contratos HTTP unitarios no abren una base; los flujos de aplicación usan PostgreSQL desechable. La imagen congelada conserva su código de conciliación hasta que se empaquete y pruebe un SHA nuevo. Las pruebas del delta no autorizan promoverlo como si fuera la misma imagen.

### Inventario de bloques posteriores al artefacto

- `3d805cb` y los commits de `f11fff1` a `3fd35bc` contienen cambios de producto y evidencia sobre cabeceras Excel, límites de Ajustes/voz, ensayo Gmail y Slack, y revisión Outlook. El handoff conserva los comandos, las pruebas PostgreSQL y los recorridos Chromium de desarrollo de esas revisiones. La prueba de navegador de desarrollo nunca sirvió ambos binarios del par ARM64.
- `54600cc..03016e2` registra empaquetado, par HTTP, guardas y modo de navegador. El preflight posterior quedó asentado en `3fd35bc`. Solo se puede reutilizar ese resultado para el SHA y las huellas que se listan arriba.
- Los commits de `5e3dc45` a `7cd8c09` añaden los tres lotes y la ampliación de este checkpoint. Los comandos de Git y el handoff permiten separar cambios de producto de pruebas y evidencia.

Para obtener el inventario completo sin rebuild ni conexión remota, ejecutar desde el worktree local:

```sh
git merge-base --is-ancestor b61dc84 HEAD
git rev-list --count b61dc84..HEAD
git log --reverse --first-parent --format='%h %s' b61dc84..HEAD
git diff --name-only b61dc84..HEAD -- backend/Dockerfile backend/uv.lock backend/pyproject.toml \
  deploy backend/voz/db.py backend/voz/commerce_migration.py
shasum -a 256 dist/server/index.js
```

El último `git diff` se usa para advertir cambios en dependencias, deploy o esquema; una salida vacía no certifica compatibilidad operativa ni rollback. Para un release, verificar destino privado, navegador del par exacto, identidad sintética, arquitectura y huellas restaurables, y probar el drenaje y la recuperación sin repetir efectos. No se identificó un digest verificable del despliegue anterior.

### Próxima prueba local reversible

Para `commerce / voice / meeting_create`, publicar en PostgreSQL una receta sintética con calendario fijado y sin preautorizaciones. Proponer dos veces la misma cita desde `/agent-tools/{workspace}/commercial/meeting_create` y comprobar una sola operación. Confirmar con `/api/v1/commerce/jobs/{id}/decision` como titular, verificar por contrato si el permiso de crear y el de invitar comparten o separan el mismo acto de aprobación, y comprobar que el transporte interceptado nunca recibe otro calendario ni otro destinatario. Probar retiro de permiso antes del worker y acuse perdido sin reenvío. Consultar el resultado desde `/agent-tools/{workspace}/commercial/status` con conversación exacta y denegar otra conversación. Mantener cualquier invitación real fuera del ensayo.

## Recomendación para una candidata posterior a b61dc84

El delta incluye tres tipos de cambio que requieren aceptación diferente:

| Grupo | Qué cambia | Gate |
| --- | --- | --- |
| Backend y Worker de producto | Revalidación de grants, estado y recibos en Outlook, voz comercial y Ajustes; nuevas reglas de cita por voz y verificación posterior de Graph. | Pruebas de integración de la pareja del mismo SHA y worker consumidor controlado. Verificar que un trabajo con resultado incierto se consulte y que el titular no pueda producir un segundo efecto. |
| Interfaz | La aprobación de citas por voz presenta calendario, intervalo, destinatario y dos decisiones separadas. Los cambios de frontend son fuentes locales; el Worker congelado carece de esa interfaz. | Probar el clic con la API emparejada. Un cliente anterior no puede emitir la prueba de revisión nueva; un proveedor de pruebas debe estar interceptado. |
| Catálogo y evidencia | Los archivos de inventario/cobertura, fixtures y pruebas ejercitan límites; el adaptador Gmail de prueba queda fuera del contexto Docker. | Las pruebas no habilitan Gmail enviar ni Slack publicar en Composer. Mantener sus flags de laboratorio apagados en staging. |

Recomiendo empaquetar una futura candidata de seguridad con las guardas de Outlook y voz, la UI de revisión del mismo SHA y las comprobaciones de alcance y acuse. Conservar como evidencia separada los cambios que solo corresponden a pruebas, documentación e inventario. Mantener cualquier ampliación de piloto de envío o publicación fuera del primer par promovido.

**Migración y compatibilidad.** El delta reutiliza `operations` y `commerce_jobs`; no modifica esquema, Dockerfile, lockfile ni manifiestos de despliegue. Las aprobaciones de cita por voz anteriores carecen de la prueba nueva. Deben revisarse o descartarse sin convertirlas en autorización implícita. Los recibos Gmail anteriores sin vínculo de buzón conservan su estado histórico, pero no autorizan volver a consultar desde una conexión diferente.

**Promoción y rollback.** Antes de ensayar recambio en el entorno privado, identificar arquitectura y digests de API y Worker/frontend anteriores y verificar la versión PostgreSQL. Suspender la admisión y el consumo de trabajos de calendario y correo comercial, identificar pendientes y separar resultados inciertos. Mantener esa pausa hasta que ambos artefactos nuevos se hayan verificado juntos. En una reversión, restaurar el par por digest y conservar la base y recibos; impedir que un worker anterior consuma aprobaciones nuevas. Ese worker ignora la elección sin invitados y podría volver a incluir al destinatario. Los resultados inciertos se conservan y se concilian por lectura antes de reabrir la admisión. Ensayar el drenaje, la recuperación y la visibilidad por titular con datos sintéticos. Continúan pendientes destino privado, clic exacto y digest restaurable. No se ejecutó ninguna parte de ese despliegue.

### Evidencia del cierre de las 16:55 UTC

| Cambio | Commit | Casos aprobados |
| --- | --- | --- |
| Cita de voz con revisión e invitación explícitas | `36401a7` | 11 en 7,04 s con las regresiones de voz. Cubre retiro del scope antes de escribir, cambio del tenant, acuse perdido y descarte. |
| QuickBooks, Telegram y Gmail desde Ajustes | `a257e53` | 20 en 12,47 s. Son lecturas, borradores o verificaciones en laboratorio. |
| Cotización de voz y guardas de entrega | `d9d8c0d` | 14 en 12,49 s. Documentos del caso exacto y cancelación antes de correo. |
| Verificación de la matriz resultante | Delta hasta `d9d8c0d` | 7 en 1,24 s. Ajustes 81/83, voz 21/24, Composer 27/29. |

El pase ampliado que coincidió con el inicio de una medición de Cauce se detuvo y se excluyó. El pase focalizado posterior tuvo guardia de disco y de medición durante su ejecución. El [handoff](VOZ-SAAS-HANDOFF.md) conserva los selectores, la plataforma y las diferencias de compatibilidad de los recibos.
