# Recepción con Google Workspace

## Demo guiada de cinco minutos

La recepción de un taller atiende a Elena Prado, un personaje ficticio que solicita una revisión de bicicleta de quince minutos. Usar una referencia nueva con prefijo `LAB-` y una hora futura con su zona. Abrir la copia aislada con la cuenta propietaria. Seleccionar **Simulación privada** para repetir el recorrido. La demostración admite las nueve herramientas sin credenciales de Google.

| Tiempo | Acción del operador | Comprobación en pantalla |
|---|---|---|
| 0:00–1:00 | En Configurar, pulsar Crear y elegir Recepción y agenda. Revisar el borrador del agente y las tarjetas de Google. Corregir un dato, elegir las operaciones y guardar. | La referencia y el nombre guardados aparecen en Probar. El editor manual sigue disponible. |
| 1:00–1:40 | En Probar, pulsar **Probar solo mi micrófono**, permitir el acceso, hablar y terminar la prueba local. | Chrome muestra el dispositivo, el nivel cuando recibe señal y la liberación del micrófono. En la copia Google la voz de proveedor queda bloqueada por coste. |
| 1:40–2:30 | Elegir Consultar horario y confirmar la consulta. Después, abrir Reservar sin invitados, revisar intervalo y calendario y confirmar una vez. Volver a abrir la reserva y consultar el horario otra vez. | El horario pasa de libre a ocupado. La segunda apertura devuelve el mismo resultado de reserva. En simulación el destino empieza por `sim-`. |
| 2:30–3:30 | Anexar la fila de recepción y editar el resumen. Preparar el borrador de Gmail y consultar el seguimiento. | Cada pantalla muestra el cambio antes de confirmarlo. El registro de eventos distingue la fila, el párrafo y el estado del borrador. |
| 3:30–4:20 | Crear una ficha en Drive, buscarla por la referencia y generar una diapositiva. | La búsqueda se limita a la carpeta de este laboratorio. El resultado de Slides identifica el recurso afectado. |
| 4:20–5:00 | Abrir Activar y revisar lo pendiente. Mostrar la carpeta privada y el mensaje ya recibido de la aceptación. | El caso real anotado tiene una fila, tres archivos privados y un único correo en Recibidos. El primer correo describe la simulación. Mostrar después la única cita real verificada en el calendario secundario. Finalizar en la revisión de activación. |

El correo de aceptación se muestra desde su enlace directo. La aprobación de su destinatario, asunto y cuerpo correspondió a un único envío ya completado. Un borrador nuevo es una operación independiente.

## Configuración de la copia

Usar el backend, OB Auth y la base de **aceptación**. El propietario entra por el cliente aislado y su identificador está en `ACCEPTANCE_SUBJECTS`. Fijar `ACCEPTANCE_GOOGLE_WORKSPACE` al ID devuelto por el estado de ese workspace. La plantilla privada de la entrega contiene los IDs de Drive, Docs, Sheets, Slides, la pestaña numérica y el destinatario. Fijar `ACCEPTANCE_CALENDAR_ID` al calendario secundario verificado. La copia de aceptación incluye el ID confirmado por el propietario. Mantener las claves de voz y telefonía vacías y el presupuesto de preview a cero.

La simulación local se habilita con `STUDIO_WORKSPACE_LAB=true`. El acceso real exige además `ACCEPTANCE_ENVIRONMENT=true`, el workspace fijado en el servidor, el destino correcto y un consentimiento ya existente en la conexión de Studio. La sesión del conector de escritorio y la sesión OAuth de Studio son independientes.

| Servicio | Consentimiento que comprueba la copia | Límite de la operación |
|---|---|---|
| Calendar | Lectura de disponibilidad, por ejemplo `calendar.freebusy`, y `calendar.events` para reservar. | ID explícito de calendario secundario. Un intervalo de quince minutos, evento privado sin invitados ni recordatorios y `sendUpdates=none`. |
| Drive, Docs, Sheets y Slides | `drive.file` con acceso de la aplicación a los archivos fijados. | Se comprueban carpeta privada, tipo, archivo, papelera y pertenencia. Sheets fija además el ID de la pestaña. La búsqueda devuelve hasta 25 archivos por consulta. |
| Gmail | `gmail.compose` para preparar el borrador y releer su ID. | Destinatario fijado en servidor. El seguimiento consulta el ID del borrador confirmado de este caso. La ausencia de un acuse deja el resultado en revisión. |

El operador aprueba el contenido visible en Probar. El servidor comprueba la revisión, el destino y el workspace otra vez al ejecutar. Un cambio exige revisar la propuesta actual. Si Google devuelve una respuesta incierta, conservar la referencia y comprobar el recurso en Google. Crear otra referencia para repetir una escritura incierta podría duplicarla.

## HTTPS restringido

La superposición `deploy/acceptance.ngrok.compose.yml` se aplica **únicamente** sobre `deploy/acceptance.compose.yml`. En esa configuración se publica exclusivamente `127.0.0.1:19490` hacia Caddy. El hostname de aceptación debe coincidir con el hostname HTTPS reservado y con los callbacks del cliente aislado. ngrok termina TLS, y la política de la entrega exige Google OAuth y deniega cualquier identidad distinta del propietario en todas las rutas. La inspección debe permanecer desactivada (`--inspect=false`). La política se suministra con `--traffic-policy-file`. La validación de Compose se puede hacer con `docker compose config` fuera de línea. La URL y la comprobación del desafío de acceso requieren una sesión del túnel restringido. [Política OAuth de ngrok](https://ngrok.com/docs/traffic-policy/actions/oauth)

## Pruebas reproducibles

Con las dependencias ya disponibles y el frontend compilado, ejecutar desde la raíz de la copia:

```sh
(cd frontend && npm run typecheck && npm run build)
(cd backend && python -m pytest -q tests/test_google_lab.py)
python -m pytest -q scripts/check-google-lab.py
```

Para la concurrencia y Playwright, usar la base PostgreSQL desechable `voz_platform_test` en `TEST_VOZ_PLATFORM_DATABASE_URL`. La fixture reinicializa sus tablas. `VOZ_LAB_CDP` admite un Chrome de laboratorio en loopback y `VOZ_CAPTURE_DIR` indica dónde guardar las capturas. Las pruebas usan una cuenta temporal y bloquean las solicitudes a proveedores externos.

## Aceptación de lectura desde la sesión del propietario

En Configurar → Workspace de esta sesión se ve el ID autenticado y si el servidor lo ha vinculado al laboratorio. La copia necesita un cliente OB Auth de aceptación operativo, un callback de esa copia y un sujeto permitido. El laboratorio P0 del 26 de noviembre se retiró y su cliente quedó desactivado. [Registro del retiro](aceptacion-p0-20261126.md#retiro-del-laboratorio-y-límites)

Para la primera lectura elegir la referencia `LAB-20261128-1312-af4b71`, el inicio `2026-11-30T10:00:00-05:00`, modo real y solamente **Consultar horario**. Cotejar el ID completo del calendario que aparece en la revisión con el inventario. Confirmar la consulta. Registrar el workspace, el destino, el intervalo, el ID del recibo de Studio y el resultado **Horario ocupado**. El cotejo independiente de Calendar debe devolver un solo evento privado, sin asistentes ni recordatorios. El correo anterior describe la simulación realizada antes de esa reserva.

Si Drive pierde la respuesta al crear una ficha nativa, abrir la operación incierta en Probar y elegir **Buscar documento de esta operación**. Studio busca con la propiedad privada de la operación, el título y el tipo nativo en la carpeta aprobada. Comprueba privacidad, pertenencia y una sola coincidencia en un resultado completo. Si hay ambigüedad conserva la operación en revisión. Los documentos creados con versiones anteriores que carecen de esa propiedad requieren revisión manual.

## Aceptación de lectura de Docs y Sheets

Para un caso único de laboratorio, registra una referencia sintética en el
documento privado fijado y en la columna A de la pestaña fijada. **Verificar
referencia del documento** exige que Drive confirme el tipo, padre, privacidad y
estado de papelera antes de consultar Google Docs. El recibo solo incluye si
apareció la referencia; no incorpora el contenido del documento. **Verificar
fila de recepción** consulta una sola columna de las primeras 200 filas por ID
numérico de pestaña, sin devolver el valor calculado de fórmulas. Si existe
exactamente una coincidencia literal, el recibo contiene únicamente el número de
fila y la referencia sintética. Una coincidencia ambigua o una respuesta demasiado
grande no se considera éxito. No se amplía el consentimiento `drive.file` ni se
habilita un acceso universal a los archivos para probar estos casos.

Para cerrar la aceptación real hacen falta archivos privados autorizados para
la app OAuth de Studio y recibos desde la sesión autenticada del workspace
fijado. Las pruebas locales usan respuestas simuladas; no son evidencia de
acceso real de Google.

## Aceptación del ciclo de una reserva real

Usa una referencia `LAB-` nueva y dos ventanas libres de 15 minutos, separadas entre sí.
Nunca uses la reserva histórica de disponibilidad. En el borrador selecciona **Consultar
horario**, **Reservar sin invitados**, **Reprogramar reserva de prueba** y **Eliminar reserva
de prueba**. Los últimos dos controles no se seleccionan por defecto.

1. En **Probar**, verifica disponibilidad de la primera ventana. Revisa/ejecuta la
   reserva, conserva el recibo y vuelve a consultar el horario para comprobar que está ocupado.
2. Conserva la misma referencia y cambia el inicio a la segunda ventana en **Configurar**.
   En **Probar**, revisa el inicio anterior y el nuevo, y confirma la reprogramación.
   Verifica primera ventana libre, segunda ocupada y el mismo ID de Calendar en ambos recibos.
3. Revisa/ejecuta **Eliminar reserva de prueba** y confirma por disponibilidad que la
   segunda ventana quedó libre. No borres ninguna otra cita, ni siquiera en Voz Lab.
4. Comprueba que el segundo workspace no puede ejecutar las propuestas ni acceder al
   calendario fijado. Registra los estados por servicio, con las referencias de recibo
   redactadas y sin credenciales. No cuentes estas pruebas automatizadas con proveedor
   simulado como aceptación real.

Studio limita cada referencia a una creación, una reprogramación y una limpieza. Revalida
propiedad de la reserva con el recibo determinista y un marcador privado de Calendar; usa
la versión vigente del evento como precondición y nunca envía invitaciones ni avisos. Una
respuesta incierta bloquea mutaciones posteriores del caso hasta verificar Google; conserva
las reservas de admisión implicadas en la duda y evita repetir con otra referencia.
