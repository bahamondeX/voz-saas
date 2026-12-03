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

1. En la tarjeta de ServiceDesk selecciona **Añadir integración → Conectar**. Tras el consentimiento, comprueba el portal, pulsa **Verificar conexión**, selecciona las dos operaciones y guarda los permisos en el agente.
2. En **Probar → Iniciar prueba web**, pide un ticket sobre la impresora de prueba. Al oír el asunto, el resumen y la prioridad, responde «Sí, confirmo». El agente devuelve la referencia visible del portal. Pide «Consulta el estado del ticket» con esa referencia.
3. Para retirar el acceso local, abre **Gestionar conexión → Desconectar**. La asignación de voz se revalida en cada uso.

**Demo reproducible sin servicios externos.** Con las dependencias del repo instaladas y Chromium disponible, ejecuta desde la raíz:

```sh
npm run build
uv run --directory backend --with playwright pytest -q ../scripts/check-servicedesk.py
```

Instala el Chromium de Playwright o indica un ejecutable instalado con `VOZ_TEST_CHROMIUM`. La demo usa el panel compilado, el SDK web, audio de micrófono sintético y el WebSocket de Voz. Emula el consentimiento, los turnos del proveedor de voz y la API de ServiceDesk. La captura se puede guardar con `VOZ_SDP_CAPTURE`.

## Garantías y verificación

- Una respuesta afirmativa solo vale tras la lectura del borrador exacto. Un rechazo, una interrupción o un cambio de contenido requiere otra lectura. Un registro persistente de la acción confirmada evita duplicar el POST.
- Si el portal ya tiene un campo de texto consultable para correlación, indica su nombre API en la opción `correlation_field`, por ejemplo `udf_sline_7`. Ante un resultado incierto, Voz busca la correlación y comprueba el solicitante y el valor devuelto. Sin una coincidencia comprobable conserva el resultado incierto. [Criterios de búsqueda](https://www.manageengine.com/products/service-desk/sdpod-v3-api/getting-started/search-criteria.html)
- La consulta filtra por solicitante y referencia visible, lee el detalle por ID interno y vuelve a comprobar que la referencia y el solicitante coinciden. Solo devuelve el estado y la última actualización disponible.
- **Verificado localmente** con Chromium y mocks: conexión, asignación, confirmación, un solo POST, referencia `42` y estado `Abierto`. La suite cubre rechazo, cambio de borrador, expiración y renovación, 403, 429, timeout con o sin conciliación, reintento y accesos ajenos dentro y fuera del espacio.
- **Pendiente en vivo**: identificar el portal, región y condición de prueba en una sesión autorizada, completar el consentimiento con el redirect URI y los scopes anteriores y ejecutar **Verificar conexión**. Se crearon cero tickets reales. Solo en un portal confirmado de pruebas con notificaciones deshabilitadas corresponde crear un único `[VOZ TEST]` y leer su estado.

El transporte y OAuth están en `backend/voz/servicedesk.py`. Las herramientas están en `backend/voz/servicedesk_voice.py` y se conectan al catálogo y al relay en `integration_catalog.py`, `workspaces.py` y `preview.py`. La UI está en `frontend/app/components/VozAppCatalog.vue`. Las pruebas están en `backend/tests/test_servicedesk.py` y `scripts/check-servicedesk.py`.
