# HubSpot · nota de CRM en un contacto seleccionado

Microcorte implementado en la copia local. Reutiliza la consulta B2B por ID exacto y el patrón de revisión/recibo de Zendesk. Trabaja con dos portales ficticios y un conjunto autorizado de contactos sintéticos por actor. Buscar por alias de prueba, mostrar hasta tres candidatos con referencia y contexto mínimos, y exigir selección explícita. No incluir correo, teléfono, notas anteriores ni asociaciones ajenas. La selección debe quedar ligada al portal y al ID interno del contacto. [Contacts API](https://developers.hubspot.com/docs/api-reference/legacy/crm/objects/contacts/guide)

| Capacidad | Recurso y límite |
| --- | --- |
| Seleccionar y leer | Cuenta vinculada, ID de contacto numérico exacto, permiso VOZ para consultar y `crm.objects.contacts.read` para la futura lectura real. Sin búsqueda global. |
| Revisar la nota | Mostrar alias, referencia, portal de prueba, relación nota → contacto y texto de hasta 400 caracteres. El texto se trata como datos. La fecha UTC la fija el servidor al preparar. Sin envíos, propietarios, archivos, deals o actualización de propiedades del contacto. |
| Confirmar en copia ficticia | Permiso VOZ separado para añadir nota al contacto, ligado al actor, portal, contacto, versión, texto, fecha y expiración. Confirmar en una sola transacción la nota, su única asociación y el recibo. |
| Contrato futuro | La API actual permite crear una nota con `hs_timestamp`, `hs_note_body` y una asociación provista en el mismo POST. Para este caso, verificar `crm.objects.contacts.write` y la asociación direccional HubSpot definida de nota a contacto (202), sin pedir permisos de otros objetos. Antes de integrar, verificar versión API y visibilidad en el portal elegido. [Create note](https://developers.hubspot.com/docs/api-reference/latest/crm/activities/notes/create-note) · [Notes API](https://developers.hubspot.com/docs/api-reference/latest/crm/activities/notes/guide) · [Association types](https://developers.hubspot.com/docs/api-reference/legacy/crm/associations/associate-records/guide) |
| Conciliar | GET por actor e ID de operación con recibo redactado. Si se pierde la confirmación y no se conoce de forma inequívoca la nota asociada, mantener resultado incierto. |

«Interna» aquí significa una actividad en la ficha del CRM. Su visibilidad real depende de los permisos del portal. Probar el cruce de portales incluso con IDs iguales, denegación de lectura y nota, alias ambiguo, revisión obsoleta, revocación, cancelación, rollback y timeout posterior al commit. El piloto queda detrás de flags apagadas y con PostgreSQL desechable. Este documento no habilita conexiones ni transportes.

## Copia local implementada

`STUDIO_HUBSPOT_FIXTURE` y `STUDIO_HUBSPOT_FIXTURE_NOTE` quedan apagadas por defecto. Ambas rutas de laboratorio exigen desarrollo, PostgreSQL de loopback y la base `voz_platform_test`. El grant HubSpot requiere vencimiento y separa los IDs consultables de los que admiten notas. Los portales sintéticos pueden repetir un ID de contacto. La operación liga cuenta, actor, workspace, revisión y un único destino. No acepta asociaciones, propietario, email ni destinatarios en el cuerpo de la solicitud.

La nota persistida contiene ID de operación, texto, fecha del servidor expresada en segundos y una sola asociación derivada por el servidor. La entrega de proveedor tendría que convertir la fecha a UTC o milisegundos de acuerdo con su contrato. La consulta histórica del recibo es mínima y el conteo de notas solo aparece al elegir un contacto con permiso de nota vigente. La interfaz mantiene el ID durante la sesión del componente para conciliar por GET. El adaptador real y la visibilidad en HubSpot siguen sin verificar.
