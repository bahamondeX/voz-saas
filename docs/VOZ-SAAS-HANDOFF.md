# Voz Studio · entrega de la ventana 1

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

## Caso recorrido

1. Alta ficticia desde Acceder y entrada a Agentes. Studio pide objetivo, tareas, reglas y escalamiento en turnos separados.
2. El objetivo de agendar mantenimientos activa la recomendación de Calendar. La tarjeta del servidor explica la consulta de libre/ocupado del calendario principal. El teclado abre y cierra el modal y recupera el foco.
3. Tras denegar, el usuario retoma sus respuestas. En móvil se omite. En escritorio se reintenta y se acepta un grant ficticio. El grant y el permiso de lectura para el agente se deciden por separado.
4. El Composer prepara y recupera la propuesta de servidor. Antes de aplicar se puede corregir saludo e instrucciones. Una revisión obsoleta devuelve 409. Se descarta, se crea otra a partir de la revisión actual, se edita y se vuelve a cargar.
5. El ensayo lee el saludo de la revisión guardada y muestra una conversación de ejemplo etiquetada. Usa un guion fijo para el taller y no evalúa el razonamiento de un modelo. La voz, una consulta real de disponibilidad y respuestas generadas permanecen fuera de esta evidencia.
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

- Las respuestas previas a la propuesta y las ediciones sin aplicar se recuperan por espacio en la pestaña. La propuesta y la revisión aplicada permanecen en servidor. Se eligió un recorrido autenticado y se postergó la vista de invitado.
- La detección de agenda parte de objetivo y tareas. La propuesta guiada compone instrucciones directamente desde las cuatro respuestas. La edición manual y las plantillas anteriores siguen disponibles.
- Calendar solicita solo `calendar.freebusy` en el flujo nuevo. Se rechaza la acumulación de scopes más amplios que devuelva Google y se preservan conexiones existentes. El callback oficial coincide con el de Calendar del proyecto. El paso de revisar permite habilitar la lectura de forma explícita si el grant sigue vigente.
- El estimado usa 30–60 llamadas entrantes de 5 minutos a un número estadounidense, con fecha de cálculo, tarifa de plataforma configurada y redondeo por llamada. La medición deshabilitada se muestra como estimación no disponible. El alquiler del número va separado. El consumo registrado sale de movimientos `usage` del workspace y muestra segundos y cargos contabilizados.
- La rama se ejecutó localmente con datos ficticios. No se hizo push, despliegue, adquisición, envío, escritura remota de negocio ni cambio de permisos del equipo.

## Siguiente prompt

> Continúa en la rama local `studio/voz-saas-window-1` en el MacBook desde el último commit de esta entrega. Dentro de una ventana de hasta seis horas, consolida recuperación del intake y edición entre recargas y pestañas, con expiración y descarte, y vuelve a probar el alta. Implementa detrás de una bandera la primera propuesta de cita de Calendar para un calendario de fixture explícito. Liga la confirmación al calendario, zona IANA, intervalo, campos permitidos, payload y vencimiento. Bloquea doble clic, falta de scope, revocación, conflicto y timeout incierto. Valida el patrón con la regresión de ManageEngine sin cambiar su conducta. Usa solo fixtures. Actualiza este handoff y la matriz de la [hoja de ruta](VOZ-SAAS-ROADMAP.md).
