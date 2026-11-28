# Aceptación de Voz Studio en cinco minutos

El resultado buscado es un borrador que habla en el navegador, una consulta verificable, un único evento del calendario y un único correo recibido. El reloj empieza con el laboratorio preparado. Esta prueba con proveedores queda pendiente de autorización.

## Antes de empezar

- Usar una copia HTTPS de laboratorio, sesión del propietario, micrófono físico y auriculares. El espacio debe tener acceso a una voz de prueba, presupuesto de laboratorio autorizado y un borrador distinto del agente publicado. Registrar la versión de partida.
- Usar un calendario principal exclusivo de laboratorio y un buzón remitente y otro destinatario controlados por el equipo. Verificar de antemano los permisos de disponibilidad, creación de eventos y envío por Gmail. Validar la escritura solo en la sesión expresamente autorizada para ella.
- Elegir un intervalo libre futuro de quince minutos, anotar su zona horaria y generar una referencia única, por ejemplo `LAB-AAAAMMDD-HHMM`. Buscar esa referencia en Calendar, Enviados y Recibidos. Los tres conteos iniciales deben ser cero.
- Preparar en el mismo espacio dos **solicitudes pendientes** para la referencia y el destinatario de prueba, una cita de Google Calendar y un seguimiento de Gmail. El arnés de laboratorio puede usar la herramienta autenticada del agente de laboratorio ya habilitado, `POST /agent-tools/{workspace_id}/request`. Conservar los dos ID devueltos y verificar estado `approval`. Este paso prepara las solicitudes privadas que verá el propietario. La prueba web del borrador solo puede consultar disponibilidad.
- Abrir anticipadamente Calendar, Enviados y Recibidos. El recorrido requiere permisos ya concedidos, un intervalo conocido y las dos solicitudes pendientes. Si falta alguno, registrar ese paso como pendiente.

| Tiempo | Acción del operador | Evidencia para aceptar |
|---|---|---|
| 0:00–1:00 | Panel → Agentes → Crear → Recepción y agenda. Cambiar el nombre, elegir una voz con muestra, marcar disponibilidad y aplicar. | Comparar el nombre y la versión tras recargar. El agente de producción conserva su versión. |
| 1:00–2:00 | Abrir Probar. Elegir el micrófono, iniciar la prueba y permitir su uso. Hablar, silenciar y reactivar. | Oír el saludo por los auriculares. Comprobar transcripción, cambio de estado y actividad de entrada únicamente cuando haya señal. |
| 2:00–3:00 | Preguntar «¿Está libre este intervalo?» con fecha, hora y zona explícitas. Colgar y abrir el historial. | Cotejar el resultado de herramienta con la agenda de laboratorio para ese mismo intervalo. Verificar borrador, versión y fin del uso del micrófono. Una frase del asistente por sí sola es insuficiente. |
| 3:00–4:00 | Agentes → Herramientas. Revisar los datos de la cita pendiente. Marcar **Reservar sin invitar por Calendar** y confirmar la cita una vez. | Buscar la referencia en Calendar. Debe existir exactamente un evento en el intervalo correcto, sin asistentes invitados. Registrar su ID. Ante una respuesta incierta, consultar Calendar antes de continuar. |
| 4:00–5:00 | Solo después de encontrar el evento, confirmar la solicitud de Gmail una vez. Abrir Enviados y el buzón destinatario. | Buscar asunto y destinatario exactos. Debe haber un mensaje enviado y una copia recibida con el mismo Message-ID. Anotar el ID y volver a contar el evento. Si la entrega se demora, dejarla pendiente y conservar la cita. |

**Criterio de salida.** Una cita confirmada y un mensaje recibido. Un acuse del API de Gmail acredita aceptación del envío. La llegada al destinatario se verifica en su buzón. Si Gmail falla o su respuesta es incierta, conservar el ID de la cita, revisar Enviados y abstenerse de repetir la aprobación. El calendario queda reservado aunque falle el seguimiento.

**Activación.** Abrir Activar y cotejar la versión, el número existente y los requisitos indicados. La publicación requiere la confirmación del propietario. El guion termina al revisar esa pantalla. El número elegido en el borrador sirve de referencia y el agente publicado pertenece al espacio.
