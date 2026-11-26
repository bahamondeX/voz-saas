"""Product catalogue and release status for every requested application."""

from dataclasses import dataclass

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session as DB

from . import notion
from .auth import oauth_config
from .db import Connection, get_db
from .security import current_user, workspace_for

router = APIRouter(prefix="/api/v1")


@dataclass(frozen=True)
class Application:
    id: str
    title: str
    capability: str
    implementation: str = "pending"
    connection: str = ""
    requirement: str = ""


APPLICATIONS = (
    Application("gmail", "Gmail", "Enviar seguimiento tras tu aprobación.", "existing", "gmail"),
    Application("google-calendar", "Google Calendar", "Consultar disponibilidad y gestionar citas.", "existing", "calendar"),
    Application("google-drive", "Google Drive", "Consultar archivos elegidos y guardar resultados.",
                requirement="Selección por archivo con Google Picker y permiso drive.file."),
    Application("google-sheets", "Google Sheets", "Consultar tablas y guardar solicitudes.",
                requirement="Selección de hoja y rango, y permiso de lectura o escritura correspondiente."),
    Application("google-docs", "Google Docs", "Preparar documentos comerciales.",
                requirement="Selección de documentos y permisos para crearlos o editarlos."),
    Application("google-slides", "Google Slides", "Preparar presentaciones.",
                requirement="Consentimiento de Slides y almacenamiento en Drive."),
    Application("google-contacts", "Google Contacts", "Buscar y guardar contactos.",
                requirement="People API y revisión de permisos de contactos."),
    Application("outlook-mail", "Outlook · Correo", "Enviar seguimiento tras tu aprobación.", "shared", "microsoft",
                "Outlook y el calendario usan la misma conexión de Microsoft 365."),
    Application("outlook-calendar", "Outlook · Calendario", "Consultar disponibilidad y gestionar citas.", "shared", "microsoft",
                "Outlook y el calendario usan la misma conexión de Microsoft 365."),
    Application("onedrive", "OneDrive", "Consultar y guardar archivos.", "advanced", requirement="Piloto comercial Microsoft y Files.ReadWrite."),
    Application("excel", "Microsoft Excel", "Consultar tablas y registrar seguimientos.", "advanced",
                requirement="Piloto comercial y libro compatible con sesiones de Graph."),
    Application("word", "Microsoft Word", "Generar y guardar DOCX.", "advanced",
                requirement="Generación local disponible. Guardado sujeto al piloto OneDrive."),
    Application("powerpoint", "Microsoft PowerPoint", "Generar y guardar PPTX.", "partial",
                requirement="Generación local disponible. Falta el guardado integrado en Microsoft."),
    Application("sharepoint", "SharePoint", "Consultar bibliotecas autorizadas.",
                requirement="Sitios y bibliotecas seleccionados, con autorización de la organización."),
    Application("microsoft-lists", "Microsoft Lists", "Registrar y actualizar solicitudes.",
                requirement="Lista seleccionada, campos admitidos y permisos de escritura."),
    Application("teams", "Microsoft Teams", "Enviar avisos a un canal o conversación.",
                requirement="Permisos delegados de envío y destino elegido por el usuario."),
    Application("bookings", "Microsoft Bookings", "Gestionar reservas compartidas.",
                requirement="Reserva compartida compatible, licencia y consentimiento de la organización."),
    Application("notion", "Notion", "Consultar páginas elegidas y guardar notas confirmadas.", "implemented", "notion",
                "Aplicación pública de Notion y selección de páginas durante el consentimiento."),
    Application("whatsapp", "WhatsApp Business", "Enviar mensajes y documentos permitidos.",
                requirement="Registro de WhatsApp Business y plantillas aprobadas según la ventana de atención."),
    Application("hubspot", "HubSpot", "Consultar y registrar contactos.", "partial", "hubspot",
                "El conector existente trabaja con contactos. Oportunidades y actividades están pendientes."),
    Application("google-tasks", "Google Tasks", "Gestionar pendientes personales.",
                requirement="Consentimiento de Tasks y selección de lista."),
    Application("google-forms", "Google Forms", "Consultar respuestas.",
                requirement="Acceso a respuestas y formulario seleccionado."),
    Application("google-chat", "Google Chat", "Avisar al equipo.",
                requirement="Consentimiento de Chat y acceso al espacio elegido."),
    Application("google-meet", "Google Meet", "Crear enlaces de reunión.",
                requirement="Aplicación habilitada para crear espacios de Google Meet."),
    Application("planner", "Microsoft Planner", "Gestionar tareas en planes básicos.",
                requirement="Cuenta de trabajo, plan básico y conjunto de permisos delegado compatible."),
    Application("microsoft-todo", "Microsoft To Do", "Gestionar pendientes personales.",
                requirement="Permisos de Tasks y lista seleccionada."),
    Application("onenote", "Microsoft OneNote", "Consultar notas y guardar resúmenes.",
                requirement="Bloc y sección autorizados por Microsoft Graph."),
    Application("slack", "Slack", "Enviar avisos a conversaciones autorizadas.",
                requirement="Instalación OAuth en el espacio y consentimiento de envío."),
    Application("zoom", "Zoom", "Crear y consultar reuniones.",
                requirement="Aplicación OAuth de Zoom y permisos para gestionar reuniones."),
    Application("calendly", "Calendly", "Consultar citas y ofrecer reservas.",
                requirement="OAuth y plan compatible con consulta y creación de reservas."),
    Application("dropbox", "Dropbox", "Consultar y guardar archivos elegidos.",
                requirement="Aplicación Dropbox, alcance de archivos y carpeta autorizada."),
    Application("mercado-libre", "Mercado Libre", "Consultar pedidos del comerciante.",
                requirement="OAuth del vendedor y autorización de pedidos en el sitio correspondiente."),
    Application("asana", "Asana", "Crear tareas y consultar avances.",
                requirement="Consentimiento de Asana y proyecto seleccionado."),
    Application("monday", "monday.com", "Actualizar elementos de un tablero.",
                requirement="Instalación de la aplicación y tablero autorizado."),
    Application("clickup", "ClickUp", "Crear y consultar tareas.",
                requirement="Autorización de ClickUp y lista seleccionada."),
    Application("jira", "Jira Cloud", "Crear incidencias y conocer su estado.",
                requirement="OAuth de Atlassian, sitio y proyecto con permisos."),
    Application("salesforce", "Salesforce", "Consultar clientes y registrar actividad.",
                requirement="Aplicación autorizada por el administrador y permiso de objetos."),
    Application("pipedrive", "Pipedrive", "Gestionar contactos, oportunidades y actividades.",
                requirement="OAuth de Marketplace y cuenta con permisos para cada objeto."),
    Application("shopify", "Shopify", "Consultar productos, existencias y pedidos.",
                requirement="Aplicación instalada por el comerciante y aprobación de datos protegidos si corresponde."),
    Application("mercado-pago-negocio", "Mercado Pago del negocio", "Preparar cobros y consultar pagos autorizados.",
                requirement="Aplicación OAuth independiente de las recargas y consentimiento del comerciante."),
)


@router.get("/apps")
def catalog(user=Depends(current_user), db: DB = Depends(get_db)):
    w = workspace_for(db, user)
    connected = {row.provider for row in db.scalars(select(Connection).where(Connection.workspace_id == w.id))}
    apps = []
    for item in APPLICATIONS:
        configured = False
        url = None
        if item.connection == "notion":
            configured = notion.configured()
            url = "/api/v1/apps/notion/start"
        elif item.connection:
            try:
                oauth_config(item.connection)
                configured = True
            except HTTPException:
                pass
            url = f"/api/v1/oauth/{item.connection}/start"
        apps.append({
            "id": item.id, "name": item.title, "description": item.capability,
            "implementation": item.implementation, "configured": configured,
            "connected": item.connection in connected, "requirement": item.requirement,
            "connectUrl": url if configured and item.implementation not in ("shared", "partial") else None,
        })
    return {"apps": apps}
