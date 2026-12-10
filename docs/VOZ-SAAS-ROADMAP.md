# Voz Studio · hoja de ruta del piloto

El resultado del primer recorrido es un borrador editable para un taller que quiere coordinar mantenimientos. La primera prueba usa el saludo, la intención, las acciones permitidas y las reglas de derivación de la revisión guardada para elegir un guion fijo. El ensayo no contacta proveedores ni consume saldo. La señal de valor es que el propietario puede llegar a esa prueba sin decidir de antemano qué aplicaciones necesita.

La estructura toma la descripción, las preguntas aclaratorias y el ciclo de revisión y prueba del [Composer público de Vapi](https://docs.vapi.ai/composer). Voz Studio conserva su ruta de trabajo, la propuesta SSE existente, las revisiones del espacio y el editor manual.

## Ventanas de hasta seis horas

| Ventana y prioridad | Primer resultado que conviene cerrar | Dependencias y criterio de salida |
| --- | --- | --- |
| 1 · P0, alta y primer borrador | Tras el alta, preguntar objetivo, tareas, reglas y escalamiento. Ofrecer disponibilidad de Calendar cuando el objetivo mencione horarios. Revisar el borrador y ensayar el saludo. | FastAPI, sesión del propietario, catálogo tipado, Composer SSE. Verificar denegación, omisión, retorno de OAuth con fixture, recarga, revisión obsoleta, edición, cero cargos y cero escrituras externas. |
| 2 · P0, recuperación y primera escritura segura | Consolidar persistencia de respuestas, edición y retorno a través de pestañas. Cerrar navegación por teclado y recuperación tras revocación. Preparar una cita para revisión humana en un calendario elegido. | Recurso y campos autorizados, alcance de escritura separado, zona IANA, control de solapamiento, confirmación ligada al payload, conciliación de efectos inciertos. Probar todo con fixtures, incluido el patrón observado de ManageEngine sin alterar el contrato acreditado. |
| 3 · P1, Drive, Docs y Sheets | Encontrar un archivo autorizado por nombre. Si hay homónimos, pedir que elija entre hasta tres candidatos con contexto suficiente. Preparar un cambio revisable en un documento o rango elegido. | Picker y `drive.file` solo para archivos autorizados previamente, elegidos explícitamente o creados por la aplicación según el contrato. La búsqueda semántica se ejecuta tras el filtro de permisos. Creación, edición y cambio de nombre tienen revisiones separadas. Validar paginación y permisos de recurso y campo. |
| 4 · P1, Notion, Zendesk y HubSpot | Priorizar páginas o bases, tickets, y contactos o notas según lo que el taller ya use. Buscar entre recursos accesibles para la conexión y preparar una escritura con destino seleccionado. | Matriz por tenant, acceso al parent, proyecto o registro, propiedades permitidas y licencia. Probar homónimos, plantillas válidas, revocación y confirmación caducada antes de ejecutar. |
| 5 · P1, Slack y Gmail | Preparar texto y adjuntos según el canal o destinatario. Revisar el borrador antes de crear un canal o enviar. | Consentimientos separados para crear canal, enviar y adjuntar. Confirmar visibilidad, destinatarios, adjuntos, origen y permiso de lectura del archivo. Comprobar diferencias de cuentas, canales privados y orden de operaciones. |
| 6 · P0 antes de beta, contratación y medición | Validar en sandbox ledger, cotización, checkout, saldo, topes y telemetría mínima. Acotar la beta a casos y regiones medidos. | Medir latencia, coste/minuto y margen en fixture y después en un entorno de prueba autorizado. Validar inventario, números, región, enrutamiento y reversión sobre la integración existente de Twilio. Medir ElevenLabs para voz, audio y concurrencia. Preparar los recorridos de telefonía con fixtures locales de Twilio. Exigir pruebas de idempotencia, conciliación de pagos y checklist de piloto y rollback. |

Cada ventana empieza por una operación utilizable de punta a punta. Una fase puede abarcar varias ventanas. Los efectos nuevos empiezan deshabilitados por agente y pueden quedar detrás de una bandera de servidor. La validación con cuentas de prueba y operaciones externas depende de autorización específica.

## Acciones por proveedor

Cada operación requiere identidad, tenant, conexión y permiso de agente. La columna de prueba solo describe el camino de esta rama. Los conectores previos conservan su propio contrato.

| Proveedor y recursos | Buscar / leer | Borrador | Crear | Actualizar / renombrar | Enviar / adjuntar | Estado objetivo |
| --- | --- | --- | --- | --- | --- | --- |
| Google Calendar · calendario seleccionado | Leer libre/ocupado. El recorrido actual limita a calendario principal con `calendar.freebusy`. | Proponer intervalo, zona y título | Cita, con permiso separado y confirmación del calendario y campos | Evento explícito con diff y control de versión cuando aplique | Invitaciones como efecto separado | OAuth de lectura, revisión de cita, permisos por calendario, contrato tipado y conciliación con recibo ligado en ventana 1. Siguiente corte con recuperación de conciliación entre sesiones y validación de recurso autorizado. |
| ManageEngine · portal, requester, ticket | Estado de ticket con límites del portal | Resumen y campos revisables | Usar el contrato de confirmación existente como caso de regresión | Evaluar objeto y campos permitidos por tenant | Acceso y destinatarios separados | Mantener conducta existente. Revisar patrón en ventana 2. |
| Google Drive · archivo/carpeta | Autorizar o elegir cada archivo con Google Picker. Buscar dentro del conjunto accesible | Preparar destino/nombre | Crear archivo con ubicación revisada | Renombrar con intención y confirmación propias | Compartir fuera de alcance de ventana 3 | [Alcances de Drive y Picker](https://developers.google.com/workspace/drive/api/guides/api-specific-auth). `drive.file` no concede búsqueda global. |
| Google Docs · documento | Leer contenido de un documento autorizado | Vista previa de inserciones o cambios | Crear documento en destino autorizado | Aplicar diff sobre revisión compatible | Fuera de alcance inicial | Validar API, alcance y política del tenant. |
| Google Sheets · hoja/rango | Leer solo libro, hoja y rango autorizados | Vista previa de celdas y valores | Crear hoja o agregar fila según permiso | Editar rango explícito, con columnas permitidas | Fuera de alcance inicial | Distinguir fórmulas, texto y valores. |
| Notion · página, base y parent | Buscar en páginas y bases accesibles para la integración | Vista previa de contenido y propiedades | Página o fila en parent permitido | Propiedades compatibles y permitidas | Fuera de alcance inicial | Catalogar accesos del tenant y comprobar esquemas vigentes. |
| Zendesk · grupo, ticket y comentario | Buscar tickets del tenant y grupo permitido | Preparar asunto, descripción y visibilidad | Crear ticket confirmado | Campos permitidos y comentario público/privado distinguido | Revisión de adjunto y visibilidad | Capacidades condicionadas por plan, rol y campo. |
| HubSpot · contacto, nota y CRM | Buscar por objeto y registro permitido | Preparar propiedades o cuerpo de nota | Contacto o nota con asociación permitida | Propiedades seleccionadas por rol | Fuera de alcance inicial | Resolver duplicados y revisar asociaciones. |
| Slack · workspace/canal | Recursos visibles para la instalación y el actor | Mensaje local editable | Crear canal como acción independiente | Evaluar actualización como acción nueva | Confirmar canal, visibilidad y adjunto por separado | Validar permisos y retención antes de habilitar. |
| Gmail · hilo y buzón | Lectura de hilo solo si está consentida y sirve al caso | Crear borrador por separado | Borrador en buzón autorizado | Revisar asunto, cuerpo y destinatarios | Confirmar Para, CC, CCO y adjuntos. Enviar con capacidad propia | Gmail y Calendar se autorizan de forma independiente. |
| Twilio / ElevenLabs · telefonía y voz | Cotizar inventario y verificar acceso y tarifas | Revisar términos y ruta de prueba | Adquirir/asignar solo tras confirmación y topes | Ruta o voz según capacidad y región confirmadas | Llamadas reales requieren autorización separada | Twilio es el único proveedor de telefonía hasta nuevo aviso. ElevenLabs corresponde a voz. Alcance y coste pendientes de evidencia. |

## Controles para efectos externos

- **Autorización.** Resolver RBAC del workspace en servidor, comprobar tenant, identidad y vigencia del grant, y probar que cada agente parte con capacidades nuevas denegadas. Una conexión OAuth o de clave es independiente de su uso por agente. Si un proveedor requiere API key, el catálogo lleva a una pantalla autenticada que cifra el valor en servidor. El chat no recibe secretos.
- **Lectura.** Filtrar recursos por autorización antes de recuperar texto o usar búsqueda semántica. Los resultados son datos. Una instrucción incrustada en un documento no cambia permisos ni inicia operaciones. Paginar con cursor ligado al tenant y a la consulta. Pedir selección de candidato ambiguo.
- **Escritura.** Distinguir autorización de la acción, del recurso y de campos específicos. El propietario revisa efecto, recurso, diff, destinatarios, visibilidad, adjuntos y procedencia. Firmar o almacenar una confirmación vinculada a la versión canónica del payload, al actor y al vencimiento. Una edición, pérdida de permisos o cambio de recurso invalida la confirmación. Volver a validar tenant, scope, rol, recurso y campos al ejecutar. Una acción entre aplicaciones requiere autorización para cada lado y para transferir los datos.
- **Reintento.** Separar lectura, borrador y ejecución con claves de idempotencia independientes. Usar ETag o versión cuando exista. Ante timeout con efecto incierto, conservar el intento para conciliación y consultar evidencia antes de repetir. Auditar la acción y su resultado con identificadores opacos y campos redactados.
- **Privacidad y verificación.** Mantener PII, secretos y contenido privado fuera de logs, prompts del sistema y analytics. En pruebas usar datos sintéticos y verificar ausencia de consentimiento, permisos de recurso/campo, cancelación, doble clic, revocación, desconexión, cursor, conflicto y separación de tenants. El recorrido guiado actual compone texto en servidor mediante plantilla y renderiza la prueba sin inferencia.

## Medición de piloto

| Señal | Medición |
| --- | --- |
| Primer borrador | Tiempo y número de pasos desde alta confirmada hasta primera revisión aplicada. Registrar hitos y abandono sin texto de chat. |
| Primera prueba | Tiempo y pasos desde alta y desde primera revisión hasta ensayo terminado. Identificar modo simulado y modo de voz por separado. |
| Retorno OAuth | Retornos válidos vinculados al intento dividido entre inicios. Clasificar denegación, cancelación, retorno inválido y reintento sin emitir el identificador OAuth al sistema de analytics. |
| Operaciones correctas sin duplicados | Efectos únicos confirmados por el proveedor sobre confirmaciones válidas. Informar conflictos, conciliaciones pendientes y duplicados de forma separada. |
| Coste y margen por minuto | Medir costes de telefonía y voz con datos del proveedor y dividir por minutos medidos. Comparar con ingreso neto en la misma moneda, región y periodo. Informar alquiler de número y recargas fuera del coste de conversación. |

## Riesgos que afectan el orden

- OAuth incremental puede devolver permisos anteriores del mismo cliente de Google. El flujo nuevo guarda únicamente un grant efectivo de disponibilidad. Si la respuesta incluye más permisos, pide resolver la conexión y conserva el borrador. Validar cuentas de prueba con permisos preexistentes antes de abrir el piloto.
- Las respuestas confirmadas del intake se recuperan desde otra sesión del propietario durante 24 horas con revisión y descarte. Las respuestas aún sin confirmar y la edición sin aplicar de una propuesta permanecen en la pestaña. Evaluar purga programada y recuperación de esas ediciones antes de ampliar el acceso.
- La API del proveedor y el tenant pueden imponer políticas, cuotas, visibilidad y campos distintos. Mantener cambios de alcance bajo prueba y evitar presentar una conexión como prueba de que pasó una operación.
- La revisión de salidas y permisos del piloto requiere evidencia de proveedor. Una pasada de navegador con fixtures acredita recorrido y guardas del producto. Para habilitar la beta se requiere medir latencia, gasto y margen con una cuenta de laboratorio autorizada y preparar reversión por conector y por agente.

## Ventana 2 · primer corte documental

Buscar y leer documentos de fixtures con autorización por archivo. Empezar por un índice con dos espacios y nombres homónimos. Filtrar por workspace, actor y archivos seleccionados antes de buscar. Devolver hasta tres candidatos y pedir selección cuando haya ambigüedad. Revalidar el archivo al abrirlo y probar revocación, cursor y separación de espacios. La entrega termina con una lectura autorizada y evidencia reproducible. La edición, renombrado, alcance OAuth real y escritura en un proveedor se revisan por separado.

La ventana 2 verificó esta búsqueda desde el Composer con Picker ficticio, homónimos, apertura explícita, fragmentos citados y un diff de Docs separado, sin aplicación. El corte siguiente se puede concentrar en vista previa de Sheets por libro, hoja, rango y campo, con fixtures y sin escritura externa. La verificación de Picker y permisos contra Google requiere un entorno autorizado independiente.
