# Aceptación de Voz Studio en cinco minutos

El resultado buscado es un borrador que habla en el navegador, una consulta verificable, un único evento del calendario y un único correo recibido. El reloj empieza con el laboratorio preparado. El propietario ha autorizado una ejecución en laboratorio sin gasto. La dirección destinataria y el envío requieren confirmación expresa antes de ejecutar Gmail.

## Antes de empezar

- Usar una copia HTTPS de laboratorio, sesión del propietario, micrófono físico y auriculares. El espacio debe tener acceso a una voz de prueba, evidencia de coste incremental cero para la conversación y el modelo y un borrador distinto del agente publicado. Registrar la versión de partida.
- Usar el calendario secundario **Voz Lab** y fijar su ID exacto en `ACCEPTANCE_CALENDAR_ID` con `ACCEPTANCE_ENVIRONMENT=true`. Mantener el buzón del propietario como remitente. Tras confirmar el destinatario controlado por el propietario, fijar esa dirección en `ACCEPTANCE_GMAIL_RECIPIENT`. Verificar de antemano los permisos de disponibilidad, creación de eventos y envío por Gmail. Validar la escritura solo en la sesión expresamente autorizada para ella.
- Elegir un intervalo libre futuro de quince minutos, anotar su zona horaria y generar una referencia única, por ejemplo `LAB-AAAAMMDD-HHMM`. Buscar esa referencia en el calendario por su ID y buscar únicamente el asunto exacto en Enviados y en el buzón destinatario. Los tres conteos iniciales deben ser cero.
- Preparar en el mismo espacio dos **solicitudes pendientes** para la referencia y el destinatario de prueba, una cita de Google Calendar y un seguimiento de Gmail. El arnés de laboratorio puede usar la herramienta autenticada del agente de laboratorio ya habilitado, `POST /agent-tools/{workspace_id}/request`. Conservar los dos ID devueltos y verificar estado `approval`. Este paso prepara las solicitudes privadas que verá el propietario. La prueba web del borrador solo puede consultar disponibilidad. La preparación de la solicitud de correo se hace una vez confirmada la dirección.
- Abrir anticipadamente Calendar, Enviados y Recibidos. El recorrido requiere permisos ya concedidos, un intervalo conocido y las dos solicitudes pendientes. Si falta alguno, registrar ese paso como pendiente.

| Tiempo | Acción del operador | Evidencia para aceptar |
|---|---|---|
| 0:00–1:00 | Panel → Agentes → Crear → Recepción y agenda. Cambiar el nombre, elegir una voz con muestra, marcar disponibilidad y aplicar. | Comparar el nombre y la versión tras recargar. El agente de producción conserva su versión. |
| 1:00–2:00 | Abrir Probar. Elegir el micrófono, iniciar la prueba y permitir su uso. Hablar, silenciar y reactivar. | Oír el saludo por los auriculares. Comprobar transcripción, cambio de estado y actividad de entrada únicamente cuando haya señal. |
| 2:00–3:00 | Preguntar «¿Está libre este intervalo?» con fecha, hora y zona explícitas. Colgar y abrir el historial. | Cotejar el resultado de herramienta con la agenda de laboratorio para ese mismo intervalo. Verificar borrador, versión y fin del uso del micrófono. Una frase del asistente por sí sola es insuficiente. |
| 3:00–4:00 | Agentes → Herramientas. Revisar los datos de la cita pendiente. Marcar **Reservar sin invitar por Calendar** y confirmar la cita una vez. | Buscar la referencia en Calendar. Debe existir exactamente un evento en el intervalo correcto, sin asistentes invitados. Registrar su ID. Ante una respuesta incierta, consultar Calendar antes de continuar. |
| 4:00–5:00 | Solo después de encontrar el evento, mostrar al propietario el remitente, el destinatario confirmado, el asunto, el cuerpo y la referencia. Con su aprobación específica de ese envío, ejecutar la solicitud de Gmail una vez. Abrir Enviados y el buzón destinatario. | Buscar asunto y destinatario exactos. Debe haber un mensaje enviado y una copia recibida con el mismo Message-ID. Anotar el ID y volver a contar el evento. Si la entrega se demora, dejarla pendiente y conservar la cita. |

**Criterio de salida.** Una cita confirmada y un mensaje recibido. Un acuse del API de Gmail acredita aceptación del envío. La llegada al destinatario se verifica en su buzón. Si Gmail falla o su respuesta es incierta, conservar el ID de la cita, revisar Enviados y abstenerse de repetir la aprobación. El calendario queda reservado aunque falle el seguimiento.

**Activación.** Abrir Activar y cotejar la versión, el número existente y los requisitos indicados. La publicación requiere la confirmación del propietario. El guion termina al revisar esa pantalla. El número elegido en el borrador sirve de referencia y el agente publicado pertenece al espacio.

## Acceso y coste

Para ngrok, usar como upstream únicamente el proxy de la copia aislada en loopback, con la API, el frontend y el WebSocket del mismo laboratorio. Aplicar Google OAuth y denegación por defecto salvo la dirección exacta del propietario en todas las rutas. Desactivar la inspección de peticiones. Antes de entregar la URL, verificar que una sesión anónima recibe el desafío OAuth y que solo la cuenta autorizada alcanza el panel y su API.

Comprobar en la cuenta del proveedor el plan, los minutos incluidos restantes, el coste del modelo y el estado de la facturación por excedentes. Contrastar esos datos con la duración máxima que devuelve Studio para el intento. La cuota interna del backend limita la admisión. El túnel y la facturación de voz son independientes. Hasta acreditar coste cero, usar el SDK con proveedor sintético. [Facturación de ElevenAgents](https://elevenlabs.io/docs/help-center/product/eleven-agents/how-much-does-eleven-agents-cost)

Para Gmail, usar únicamente búsquedas filtradas por la referencia única, el remitente y el destinatario. Cotejar el Message-ID del único resultado en Enviados y en Recibidos. Si el envío queda en revisión, consultar esa misma referencia y conservar la cita. La aplicación bloquea una segunda ejecución de la solicitud incierta.
