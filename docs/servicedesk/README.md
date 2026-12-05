# ServiceDesk Plus Cloud en Voz Studio

El propietario del espacio conecta su portal desde **Configurar → Herramientas → ServiceDesk Plus Cloud**. En **Probar**, el agente puede crear un ticket con confirmación hablada y consultar el estado de un ticket del solicitante. La identidad procede de la sesión web autenticada y de la vinculación del solicitante en el servidor. Las llamadas telefónicas anónimas carecen de estas herramientas.

## Configuración local

1. En **ESM Directory → Service Desk Instances**, identifica el nombre URL del portal y su centro de datos. Comprueba por separado si el portal es de pruebas y si sus reglas de notificación están deshabilitadas antes de cualquier demo con escritura real. [Portales](https://www.manageengine.com/products/service-desk/sdpod-v3-api/getting-started/portals.html) · [Centros de datos](https://www.manageengine.com/products/service-desk/sdpod-v3-api/getting-started/data-centers.html)
2. Registra una aplicación **Server-based** en la consola regional de Zoho. Para el origen local predeterminado registra exactamente `http://localhost:3000/api/v1/servicedesk/oauth/callback`. Con otro origen, el redirect URI es `${APP_URL}/api/v1/servicedesk/oauth/callback`, sin barra final. Solicita `SDPOnDemand.requests.READ,SDPOnDemand.requests.CREATE`. El servidor usa código de autorización con PKCE, consentimiento offline y renovación en el centro de datos configurado. [OAuth de ManageEngine](https://www.manageengine.com/products/service-desk/sdpod-v3-api/getting-started/oauth-2.0.html) · [OAuth de Zoho](https://www.zoho.com/developer/oauth/web-server-apps/overview.html)
3. En el backend configura `ENCRYPTION_KEY` con el mecanismo Fernet existente y `SERVICEDESK_WORKSPACES` mediante el almacén de secretos del entorno. Esta es la **forma del JSON**, con valores de ejemplo. Sustituye las claves de espacio y de usuario por sus IDs internos de Voz y los IDs de solicitante y prioridad por los autorizados en el portal.

```json
{
  "ID_DEL_ESPACIO": {
    "region": "EU",
    "portal": "soporte-pruebas",
    "client_id": "ID_DEL_CLIENTE_ZOHO",
    "client_secret": "SECRETO_DEL_CLIENTE_ZOHO",
    "requesters": {"ID_DEL_USUARIO_VOZ": "801"},
    "priorities": {"Baja": "2"}
  }
}
```

Elige la región real entre `US`, `EU`, `IN`, `CN`, `AU`, `JP`, `CA`, `UK` y `SA`. Los tokens quedan cifrados en `Connection`. El servidor fija el destino `/app/{portal}/api/v3/requests` y envía el alta como formulario con el JSON en `input_data`. Solo envía asunto, resumen, solicitante, prioridad opcional y, si está configurada, correlación. [Requests v3](https://www.manageengine.com/products/service-desk/sdpod-v3-api/requests/request.html)

## Demo

1. En la tarjeta de ServiceDesk selecciona **Añadir integración → Conectar**. Tras el consentimiento, comprueba el portal, pulsa **Verificar conexión**, abre **Permisos del agente** y guarda la selección. Para un agente nuevo, **Leer tickets** y **Crear tickets** aparecen marcados antes de guardar. Un portal conectado por sí solo no asigna herramientas. Puedes configurar otro agente web del mismo workspace con **Nuevo agente**. En **Probar**, selecciona el agente que quieras usar.
2. En **Probar → Iniciar prueba web**, pide un ticket sobre la impresora de prueba. Al oír el asunto, el resumen y la prioridad, responde «Sí, confirmo». El agente devuelve la referencia visible del portal. Pide «Consulta el estado del ticket» con esa referencia.
3. Para retirar el acceso de un agente, desmarca las dos herramientas y guarda. El portal continúa conectado. El servidor revalida la selección y el scope correspondiente en cada uso. Un agente con solo creación puede anunciar la referencia, pero carece de consulta de estado y de conciliación automática por lectura.

**Demo reproducible sin servicios externos.** Con las dependencias del repo instaladas y Chromium disponible, ejecuta desde la raíz:

```sh
npm run build
uv run --directory backend --with playwright pytest -q ../scripts/check-servicedesk.py
```

Instala el Chromium de Playwright o indica un ejecutable instalado con `VOZ_TEST_CHROMIUM`. La demo usa el panel compilado, el SDK web, audio de micrófono sintético y el WebSocket de Voz. Emula el consentimiento, los turnos del proveedor de voz y la API de ServiceDesk. `VOZ_SDP_CAPTURE` indica el archivo de captura de la conversación. La demo guarda en el mismo directorio las cuatro vistas del catálogo. [Permisos del agente](evidencia/permisos-agente.png) · [Conversación simulada](evidencia/demo.png) · [Catálogo de escritorio](evidencia/catalogo-escritorio-desconectado.png) · [Catálogo móvil](evidencia/catalogo-movil-conectado.png)

## Garantías y verificación

- Una respuesta afirmativa solo vale tras la lectura del borrador exacto. Un rechazo, una interrupción o un cambio de contenido requiere otra lectura. Un registro persistente de la acción confirmada evita duplicar el POST.
- Si el portal ya tiene un campo de texto consultable para correlación, indica su nombre API en la opción `correlation_field`, por ejemplo `udf_sline_7`. Ante un resultado incierto, si el agente también tiene lectura autorizada, Voz busca la correlación y comprueba el solicitante y el valor devuelto. Sin una coincidencia comprobable conserva el resultado incierto. [Criterios de búsqueda](https://www.manageengine.com/products/service-desk/sdpod-v3-api/getting-started/search-criteria.html)
- La consulta filtra por solicitante y referencia visible, lee el detalle por ID interno y vuelve a comprobar que la referencia y el solicitante coinciden. Solo devuelve el estado y la última actualización disponible.
- **Verificado localmente con Chromium y proveedores simulados.** En un mismo workspace, el agente original conserva su selección al reabrirla. Guardar las dos casillas vacías retira sus herramientas. Un segundo agente recibe los dos permisos seleccionados y usa el mismo grant. La cancelación hace cero POST. Tras una nueva lectura del resumen y confirmación explícita se registra un único POST, se devuelve la referencia `42` y se consulta ese mismo ticket en estado `Abierto`. La suite cubre rechazo, cambio de borrador, expiración y renovación, 403, 429, timeout con o sin conciliación, reintento y accesos ajenos dentro y fuera del espacio.
- **Piloto en producción según el recibo del operador.** Sites v36 y FastAPI `4ee3ee2`. Voz conservó el grant, renovó el token y leyó una única coincidencia de una solicitud autorizada. El recibo registró cero escrituras. La creación por voz descrita aquí se ha probado con proveedores simulados.

## Habilitación posterior del piloto

1. Antes de asignar escritura, el administrador del portal piloto comprueba con las reglas efectivas de enrutamiento qué cola recibiría una solicitud presentada por el requester piloto con los campos que envía Voz. Verificar reglas de asignación, notificaciones de creación, copias, automatizaciones y webhooks. La herramienta deja la selección de cola al portal. La prueba real requiere un destino acreditado sin efectos sobre terceros.
2. En una ventana de release autorizada, comprobar que el mapa de ServiceDesk contiene únicamente el workspace piloto, la región y el portal autorizados y el requester de su propietario. El despliegue conserva el grant y los permisos existentes. El propietario entra en **Configurar → Herramientas → ServiceDesk Plus Cloud → Gestionar conexión** y selecciona el recurso autorizado. Para una prueba que incluya creación y consulta, el propietario selecciona **Crear tickets** y **Leer tickets** en el agente piloto y guarda la asignación. Al reabrir la tarjeta deben aparecer marcados los dos permisos. Una asignación anterior de solo lectura conserva únicamente el permiso de consulta.
3. Solo con autorización para la prueba real, abrir **Probar → Iniciar prueba web** con la sesión del propietario y solicitar un único **[VOZ TEST]**. Escuchar asunto y descripción completos. Si son correctos, confirmar una vez. Consultar por voz la referencia visible que devuelva Voz y verificar que número, requester e ID interno correspondan al mismo ticket. Registrar únicamente el resultado y la referencia autorizada.
4. Si el alta queda incierta, detener el ensayo. Conservar la reserva persistente y conciliar por el campo de correlación configurado y el requester autorizado, o pedir al administrador del portal que reconcilie la operación. No repetir el POST, abrir otra conversación para eludir la reserva ni anunciar éxito sin una coincidencia válida.
5. Tras la prueba, el agente conserva los permisos seleccionados hasta que el administrador los cambie. Las sesiones de voz ya iniciadas también respetan las revocaciones.

El transporte y OAuth están en `backend/voz/servicedesk.py`. Las herramientas están en `backend/voz/servicedesk_voice.py` y se conectan al catálogo y al relay en `integration_catalog.py`, `workspaces.py` y `preview.py`. La UI está en `frontend/app/components/VozAppCatalog.vue`. Las pruebas están en `backend/tests/test_servicedesk.py` y `scripts/check-servicedesk.py`.
