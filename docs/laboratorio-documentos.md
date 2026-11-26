# Laboratorio de documentos de VOZ

Abre el panel y entra en **Herramientas comerciales → Documentos**. La Academia incluye guías y un kit con archivos de ejemplo. Para preparar borradores basta una sesión VOZ vinculada a tu espacio.

| Formato | Contenido y plantillas |
| --- | --- |
| Word | Cliente, conceptos, cantidades, precios en PEN y política de impuestos elegida por el usuario. Variables: `{{cliente}}`, `{{fecha}}`, `{{referencia}}`, `{{detalle}}`, `{{subtotal}}`, `{{impuesto}}`, `{{total}}`. |
| PowerPoint | Negocio, cliente, servicios, propuesta y próximos pasos. Variables: `{{negocio}}`, `{{cliente}}`, `{{servicios}}`, `{{propuesta}}`, `{{proximos_pasos}}`. |
| Excel | `CatalogoPrecios` con SKU, Precio, Stock y Actualizado. `SeguimientoComercial` con Referencia, Nombre, Correo y Motivo. Fechas en texto ISO y precios/stock numéricos. Incluye CSV con los encabezados del importador. |

Word acepta marcadores en párrafos y celdas de tablas simples del cuerpo. PowerPoint acepta marcadores en cuadros de texto y celdas editables de las diapositivas. Incluye todos los marcadores del formato. Cada marcador debe quedar en un solo párrafo. Si la plantilla asigna varios estilos a un marcador, el texto insertado usa el estilo del primer fragmento. Revisa el espacio disponible si sustituyes contenido largo en un cuadro de texto propio.

Indica «Sin impuesto», «Impuesto incluido» o «Impuesto añadido» y, cuando corresponda, una tasa. Los cálculos reutilizan el redondeo de VOZ en centavos de PEN. Los documentos muestran «BORRADOR DE PRUEBA» y se descargan para revisión comercial.

El laboratorio procesa los datos en memoria. La vista previa no crea un trabajo comercial, no consume créditos ni envía datos a Microsoft. La carga acepta hasta 220.000 bytes por plantilla y 256.000 bytes por solicitud en la API. Las plantillas admiten texto e imágenes PNG/JPEG dentro de los límites del paquete. El laboratorio rechaza macros, objetos incrustados, contenido activo, relaciones externas y paquetes Office que excedan los límites descomprimidos. La API atiende un render a la vez y admite ocho solicitudes por minuto por espacio.

## Matriz P1 revisada

| Acción | Avance y condición de aceptación |
| --- | --- |
| PowerPoint | Generación y descarga editable implementadas con python-pptx. El guardado en OneDrive y el envío por Outlook esperan validación con una carpeta y un buzón autorizados. |
| SharePoint y Lists | Requieren biblioteca o lista autorizada, verificación de permisos y pruebas de revocación. La sincronización de biblioteca necesita gestionar cursores y bajas. Lists necesita mapeo de columnas y aprobación de escrituras. |
| Teams | Requiere canal o cuenta con política de reuniones y licencia compatibles. Cada escritura requerirá aprobación y verificación del recurso. |
| Planner y To Do | Requieren un plan/bucket o una lista autorizada. La creación debe guardar el ID remoto y conciliar reintentos antes de repetir. |
| Bookings | Requiere un negocio de prueba, licencia y permisos delegados comprobados. Las reservas requieren control de ventanas, aprobaciones y deduplicación. |
| OneNote | Requiere una sección autorizada y una prueba de escritura y visibilidad. |
| Power Automate | Requiere un flujo de laboratorio y un desencadenador OAuth de audiencia y tenant verificables. |

Los controles y permisos del [plan maestro](microsoft-expansion-plan.md) siguen aplicando a cada acción del proveedor. La generación de PowerPoint del laboratorio trabaja sobre el formato Open XML mediante [python-pptx](https://python-pptx.readthedocs.io/en/latest/). Los alcances dependen de la acción y el tipo de cuenta. [Referencia de permisos de Microsoft Graph](https://learn.microsoft.com/en-us/graph/permissions-reference)
