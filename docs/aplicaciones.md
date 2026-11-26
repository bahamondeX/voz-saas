# Aplicaciones de VOZ

Estado de la candidata. **Configurada** indica que se detectó configuración de servidor. **Probada** indica el alcance exacto de la prueba. **Operativa** exige consentimiento real, recurso autorizado y efecto de la capacidad inicial comprobado. El catálogo del panel ofrece 40 entradas y solo presenta autorización donde existe un flujo de ejecución.

Las 30 entradas de catálogo sin flujo de VOZ quedan en P1 y P2. El único conector incorporado a la aceptación del preview P0 es la lectura opcional de disponibilidad de Google Calendar. Su aceptación con audio y consentimiento real está pendiente.

| # | Aplicación | Implementación disponible | Configuración y prueba | Operativa y trabajo pendiente |
|---:|---|---|---|---|
| 1 | Gmail | Seguimiento con aprobación, OAuth existente | Cliente Google presente. Contrato de envío simulado | Pendiente, prueba de buzón y envío autorizado |
| 2 | Google Calendar | Disponibilidad, creación de cita con aprobación y lectura opcional desde el preview mediante LangGraph | Cliente Google observado en producción. Prueba de relay y FreeBusy con proveedor simulado | Pendiente, consentimiento y consulta a un calendario autorizado desde una conversación real |
| 3 | Google Drive | Catálogo | Sin flujo de VOZ | Pendiente, Picker, `drive.file` y acceso real |
| 4 | Google Sheets | Catálogo | Sin flujo de VOZ | Pendiente, selector de hoja y rango, consulta y registro |
| 5 | Google Docs | Catálogo | Sin flujo de VOZ | Pendiente, creación y actualización con permiso de documentos |
| 6 | Google Slides | Catálogo | Sin flujo de VOZ | Pendiente, crear presentación y guardar en Drive |
| 7 | Google Contacts | Catálogo | Sin flujo de VOZ | Pendiente, People API y permisos de contactos |
| 8 | Outlook · Correo | Envío aprobado mediante la conexión Microsoft 365 y piloto comercial | Cliente Entra configurado. Contrato simulado | Pendiente, validar buzón y separar gestión de tarjeta |
| 9 | Outlook · Calendario | Disponibilidad y citas mediante Microsoft 365 y piloto comercial | Cliente Entra configurado. Contrato simulado | Pendiente, validar calendarios y separar gestión de tarjeta |
| 10 | OneDrive | Selección y almacenamiento mediante piloto comercial Microsoft | Requiere cuenta y permiso `Files.ReadWrite`. Contrato simulado | Pendiente, selección y guardado reales |
| 11 | Microsoft Excel | Selección de tabla, consulta y registro mediante piloto comercial | Requiere libro compatible con sesiones Graph. Contrato simulado | Pendiente, comprobar licencia, lectura y escritura real |
| 12 | Microsoft Word | DOCX local, guardado en flujo comercial Microsoft | Generación probada, Graph simulado | Descarga local verificada en laboratorio. Falta validar guardado Microsoft |
| 13 | Microsoft PowerPoint | Generación de PPTX en laboratorio | Generación probada | Descarga local verificada en laboratorio. Falta guardado en Graph |
| 14 | SharePoint | Catálogo | Sin flujo de VOZ | Pendiente, bibliotecas y acceso empresarial |
| 15 | Microsoft Lists | Catálogo | Sin flujo de VOZ | Pendiente, selección de listas y campos |
| 16 | Microsoft Teams | Catálogo | Sin flujo de VOZ | Pendiente, permisos delegados y destinatarios permitidos |
| 17 | Microsoft Bookings | Catálogo | Sin flujo de VOZ | Pendiente, licencia, reservas compartidas y permiso delegado |
| 18 | Notion | OAuth, selección de páginas, consulta y notas confirmadas | Implementación nueva, contrato simulado. Requiere aplicación pública, callback y capacidades | Pendiente, consentimiento y acciones con página real |
| 19 | WhatsApp Business | Catálogo | Sin flujo de VOZ | Pendiente, alta de negocio Meta, remitente y plantillas aprobadas |
| 20 | HubSpot | Consentimiento de contactos y escritura aprobada | Contrato de contactos existente | Pendiente, confirmación de CRM y capacidades de oportunidades y actividades |
| 21 | Google Tasks | Catálogo | Sin flujo de VOZ | Pendiente, permiso y lista elegida |
| 22 | Google Forms | Catálogo | Sin flujo de VOZ | Pendiente, permiso de respuestas y formulario elegido |
| 23 | Google Chat | Catálogo | Sin flujo de VOZ | Pendiente, consentimiento y espacio elegido |
| 24 | Google Meet | Catálogo | Sin flujo de VOZ | Pendiente, permisos para crear espacios |
| 25 | Microsoft Planner | Catálogo | Sin flujo de VOZ | Pendiente, cuenta empresarial y planes básicos compatibles |
| 26 | Microsoft To Do | Catálogo | Sin flujo de VOZ | Pendiente, permiso Tasks y selección de listas |
| 27 | Microsoft OneNote | Catálogo | Sin flujo de VOZ | Pendiente, autorización del bloc y de la sección |
| 28 | Slack | Catálogo | Sin flujo de VOZ | Pendiente, instalación, alcance de envío y canal elegido |
| 29 | Zoom | Catálogo | Sin flujo de VOZ | Pendiente, OAuth y permisos de reunión |
| 30 | Calendly | Catálogo | Sin flujo de VOZ | Pendiente, plan y capacidades Scheduling API |
| 31 | Dropbox | Catálogo | Sin flujo de VOZ | Pendiente, aplicación, archivos y ruta autorizada |
| 32 | Mercado Libre | Catálogo | Sin flujo de VOZ | Pendiente, OAuth de vendedor, sitio y permisos de pedidos |
| 33 | Asana | Catálogo | Sin flujo de VOZ | Pendiente, consentimiento y proyecto seleccionado |
| 34 | monday.com | Catálogo | Sin flujo de VOZ | Pendiente, instalación y tablero, columnas y elementos elegidos |
| 35 | ClickUp | Catálogo | Sin flujo de VOZ | Pendiente, autorización y lista seleccionada |
| 36 | Jira Cloud | Catálogo | Sin flujo de VOZ | Pendiente, OAuth y proyecto autorizado |
| 37 | Salesforce | Catálogo | Sin flujo de VOZ | Pendiente, Connected App y acceso de objetos |
| 38 | Pipedrive | Catálogo | Sin flujo de VOZ | Pendiente, aplicación OAuth y módulos autorizados |
| 39 | Shopify | Catálogo | Sin flujo de VOZ | Pendiente, instalación por tienda y aprobación de datos protegidos cuando aplique |
| 40 | Mercado Pago del negocio | Catálogo | Sin flujo de VOZ para comerciantes | Pendiente, OAuth separado, preferencias y consulta de pagos del comerciante |

Contratos de base de esta actualización. [Google OAuth para aplicaciones web](https://developers.google.com/identity/protocols/oauth2/web-server) · [Scopes de Google Drive](https://developers.google.com/workspace/drive/api/guides/api-specific-auth) · [Microsoft Graph](https://learn.microsoft.com/en-us/graph/overview) · [OAuth Notion](https://developers.notion.com/guides/authorization/overview) · [Mercado Pago OAuth](https://www.mercadopago.com.pe/developers/es/docs/security/oauth/introduction)
