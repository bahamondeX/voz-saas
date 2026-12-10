"""The local integration catalog and read-only verification of operator-bound grants."""

import json
import re
import time
from dataclasses import dataclass
from hashlib import sha256
from uuid import NAMESPACE_URL, uuid4, uuid5

import httpx
from cryptography.fernet import InvalidToken
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import b2b_lab, crm_connectors, crm_lab, google_lab, notion, retail_connectors, retail_lab, servicedesk
from .app_catalog import catalog
from .auth import connection_token, workspace_lab_consent
from .b2b_connectors import CONNECTORS, ConnectorFailure
from .config import settings
from .db import AppResource, Connection, Operation, get_db
from .security import current_user, seal, unseal, workspace_for

router = APIRouter(prefix="/api/v1/studio/integrations")
VERIFICATION = "integration-verification"
ASSIGNMENT = "integration-assignment"
CREDENTIAL = "integration-credential"


@dataclass(frozen=True)
class Entry:
    id: str
    name: str
    category: str
    family: str
    resource: str
    read: str
    approval: str = ""
    tool: str = ""
    auth: str = "token"


def google(id, name, resource, read, tool, approval=""):
    return Entry(id, name, "Google Workspace", "google", resource, read, approval, tool, "oauth")


ENTRIES = {
    item.id: item
    for item in (
        google(
            "google-calendar",
            "Google Calendar",
            "Calendario de prueba",
            "Consultar disponibilidad",
            "availability",
            "Preparar reserva, cambio o cancelación",
        ),
        google(
            "google-sheets",
            "Google Sheets",
            "Hoja y pestaña autorizadas",
            "Buscar referencia de una fila",
            "read-row",
            "Preparar una fila nueva",
        ),
        google(
            "gmail",
            "Gmail",
            "Hilo sintético autorizado",
            "Consultar el hilo de prueba",
            "mail_thread",
            "Preparar una respuesta",
        ),
        google("google-drive", "Google Drive", "Carpeta autorizada", "Buscar fichas por referencia", "find"),
        google("google-docs", "Google Docs", "Documento autorizado", "Verificar una referencia", "read-doc"),
        google(
            "google-slides",
            "Google Slides",
            "Presentación autorizada",
            "",
            "slide",
            "Añadir una diapositiva con aprobación",
        ),
        google("google-tasks", "Google Tasks", "Lista autorizada", "Consultar una tarea", "tasks-read"),
        google(
            "google-meet",
            "Google Meet",
            "Espacio de prueba del workspace",
            "",
            "meet-create",
            "Crear un espacio sin invitados con aprobación",
        ),
        Entry(
            "hubspot",
            "HubSpot",
            "CRM y Ventas",
            "b2b",
            "Contacto de prueba",
            "Consultar un contacto",
            "Preparar seguimiento",
        ),
        Entry(servicedesk.ID, "ServiceDesk Plus Cloud", "Soporte", "servicedesk", "Portal autorizado",
              "Leer tickets", "Crear tickets", auth="oauth"),
        Entry(
            "zendesk",
            "Zendesk",
            "Soporte",
            "b2b",
            "Ticket de prueba",
            "Consultar un ticket",
            "Preparar nota interna",
        ),
        Entry(
            "slack",
            "Slack",
            "Comunicación",
            "b2b",
            "Canal autorizado",
            "Consultar datos del canal",
            "Preparar escalación",
        ),
        Entry(
            "shopify",
            "Shopify",
            "E-commerce",
            "retail",
            "Tienda y pedido autorizados",
            "Consultar un pedido",
            "Preparar devolución",
        ),
        Entry(
            "pipedrive",
            "Pipedrive",
            "CRM y Ventas",
            "crm",
            "Prospecto de prueba",
            "Consultar prospecto",
            "Preparar etapa o actividad",
        ),
        Entry(
            "intercom",
            "Intercom",
            "Soporte",
            "crm",
            "Contacto y conversación",
            "Consultar contacto y conversación",
            "Preparar nota o derivación",
        ),
        Entry(
            "freshdesk",
            "Freshdesk",
            "Soporte",
            "crm",
            "Ticket de prueba",
            "Consultar un ticket",
            "Preparar seguimiento",
        ),
        Entry(
            "notion",
            "Notion",
            "Productividad",
            "crm",
            "Página autorizada",
            "Consultar página y texto",
            "Preparar nota o cambio de estado",
            auth="oauth",
        ),
        Entry(
            "linear",
            "Linear",
            "Productividad",
            "crm",
            "Incidencia del equipo",
            "Buscar una incidencia",
            "Preparar escalación",
        ),
        Entry(
            "airtable",
            "Airtable",
            "Productividad",
            "crm",
            "Base y registros de prueba",
            "Consultar inventario y solicitudes",
            "Preparar alta o actualización",
        ),
        Entry(
            "asana",
            "Asana",
            "Productividad",
            "crm",
            "Proyecto y tarea autorizados",
            "Consultar proyecto y tarea",
            "Preparar tarea",
        ),
        Entry(
            "calendly",
            "Calendly",
            "Productividad",
            "crm",
            "Tipo de evento y cita",
            "Consultar cita y disponibilidad",
            "Preparar reprogramación",
        ),
        Entry(
            "zoom",
            "Zoom",
            "Comunicación",
            "crm",
            "Reunión privada",
            "Consultar datos de reunión",
            "Preparar seguimiento",
        ),
        Entry(
            "woocommerce",
            "WooCommerce",
            "E-commerce",
            "crm",
            "Tienda, pedido y producto",
            "Consultar pedido y stock",
            "Preparar incidencia o devolución",
        ),
    )
}
UPCOMING = (
    ("stripe", "Stripe", "E-commerce"),
    ("telegram", "Telegram", "Comunicación"),
    ("salesforce", "Salesforce", "CRM y Ventas"),
    ("quickbooks-online", "QuickBooks Online", "E-commerce"),
    ("docusign", "DocuSign", "Productividad"),
    ("whatsapp", "WhatsApp Business", "Comunicación"),
)


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    workspace: str = Field(max_length=64)
    resource: str = Field(max_length=64)


class Verify(Selection):
    proof: SecretStr | None = Field(default=None, max_length=200)
    token: SecretStr | None = Field(default=None, min_length=1, max_length=4096)


class Assignment(Selection):
    verification: str = Field(default="", max_length=100)
    newAgentName: str | None = Field(default=None, min_length=1, max_length=80)
    agent: str = Field(max_length=64)
    operations: set[str] = Field(max_length=4)


async def verify_input(request: Request):
    try:
        return Verify.model_validate(await request.json())
    except ValueError as error:
        raise HTTPException(422, "Revisa el recurso y la credencial de la conexión.") from error


def entry_for(id):
    if id not in ENTRIES:
        raise HTTPException(404, "Integración no disponible.")
    return ENTRIES[id]


def google_target(db, wid, tool):
    if tool != "mail_thread":
        return google_lab.destination(db, wid, "real", tool)
    s = settings()
    recipient = google_lab.targets(wid, "real").get("recipient")
    if not recipient or s.acceptance_availability_only:
        raise HTTPException(409, "Falta el hilo de Gmail autorizado para este workspace.")
    google_lab.fixture_signature(s, s.acceptance_gmail_case)
    google_lab.grant(db, wid, tool)
    return recipient


def binding(db, user, w, entry):
    if entry.family == "google":
        target = google_target(db, w.id, entry.tool)
        if entry.tool == "mail_thread":
            current = settings()
            row = db.scalar(select(Connection).where(
                Connection.workspace_id == w.id, Connection.provider == "calendar",
            ))
            readonly_scope = google_lab.PREFIX + "gmail.readonly"
            if not row or readonly_scope not in row.scopes.split():
                raise HTTPException(409, "Falta consentimiento para este hilo de Gmail.")
            try:
                effective = unseal(row.tokens).get("scope", row.scopes)
            except (InvalidToken, AttributeError, ValueError):
                raise HTTPException(409, "Falta consentimiento para este hilo de Gmail.") from None
            if not isinstance(effective, str) or readonly_scope not in effective.split():
                raise HTTPException(409, "Falta consentimiento para este hilo de Gmail.")
            pinned = google_lab.fixture_signature(current, current.acceptance_gmail_case)
            return f"{pinned}:{row.id}:{active_credential_tag(row.tokens)}"
        return target
    if entry.family == "b2b":
        if not settings().studio_b2b_lab or settings().secure:
            raise HTTPException(409, "Habilita la conexión local del proveedor para este workspace.")
        inventory = b2b_lab.inventory_for(w.id, reject_foreign=True)
        lab = b2b_lab.load_grant(inventory)
        grant = getattr(lab, "hubspot_contacts" if entry.id == "hubspot" else entry.id, None)
        if lab and grant and (entry.id != "slack" or (lab.slack_channel and grant.scopes == {"channels:read"})):
            return inventory
    else:
        scope = crm_lab.scope if entry.family == "crm" else retail_lab.scope
        lab = scope(db, user)
        grant = getattr(lab, entry.id, None)
        if grant:
            return (
                settings().acceptance_crm_json if entry.family == "crm" else settings().acceptance_retail_json
            ).get_secret_value()
    raise HTTPException(409, "Falta un acceso de solo lectura y un recurso autorizado para este workspace.")


def local_key(wid, id, kind):
    return f"{wid}:integration:{kind}:{id}"


def resources(db, user, w, entry):
    def identifier(value):
        return sha256(f"{w.id}:{entry.id}:{value}".encode()).hexdigest()

    if entry.id == servicedesk.ID:
        generation, portal = servicedesk.resource(db, w.id)
        return {generation: (portal, None)}
    if entry.id == "notion" and notion.connection(db, w.id):
        chosen = db.scalars(
            select(AppResource)
            .where(
                AppResource.workspace_id == w.id,
                AppResource.app == "notion",
            )
            .order_by(AppResource.label, AppResource.resource_id)
        )
        options = {identifier(row.resource_id): (row.label, row.resource_id) for row in chosen}
        if options:
            return options
    configured = binding(db, user, w, entry)
    return {identifier(configured): (entry.resource, None)}


def stored_credential(db, wid, id):
    row = db.get(Operation, local_key(wid, id, CREDENTIAL))
    return row.data if row and row.workspace_id == wid and row.kind == CREDENTIAL else ""


def active_credential_tag(ciphertext):
    return sha256(ciphertext.encode()).hexdigest() if ciphertext else ""


def credential(ciphertext, resource, replacement):
    if replacement:
        return replacement
    if ciphertext:
        contents = unseal(ciphertext)
        if contents["resource"] == resource:
            return SecretStr(contents["token"])
    return None


def commit(db):
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(409, "Otra pestaña cambió la configuración. Vuelve a verificarla.") from error


def with_token(lab, key, token):
    if token is None:
        return lab
    grant = getattr(lab, key)
    return lab.model_copy(update={key: grant.model_copy(update={"token": token})})


def operations(entry):
    result = []
    if entry.read:
        result.append(
            {
                "id": "read",
                "name": entry.read,
                "description": f"Consulta el recurso autorizado. {entry.resource}.",
                "type": "read",
            }
        )
    if entry.id == "google-calendar":
        for id, name, description in (
            (
                "book",
                "Preparar una reserva",
                "Propone un horario y deja la reserva pendiente de confirmación.",
            ),
            ("reschedule", "Preparar una reprogramación", "Propone mover una reserva a un horario distinto."),
            (
                "cleanup",
                "Preparar una cancelación",
                "Identifica la reserva de prueba que se quiere cancelar.",
            ),
        ):
            result.append({"id": id, "name": name, "description": description, "type": "approval"})
        return result
    if entry.approval:
        result.append(
            {
                "id": "approval",
                "name": entry.approval,
                "description": (
                    "Guarda la asignación como borrador local. No concede permiso para enviar ni publicar."
                    if entry.id in {"gmail", "slack"}
                    else "El operador revisa el cambio antes de cualquier ejecución."
                ),
                "type": "approval",
            }
        )
    if entry.id == servicedesk.ID:
        result[0]["id"], result[1]["id"] = "get_ticket_status", "create_ticket"
        result[1]["description"] = "Lee el resumen y pide confirmación antes de crear el ticket."
    return result


DESK_AGENT = "servicedesk-agent"


def desk_assignment(db, wid, agent):
    if agent == wid:
        row = db.get(Operation, local_key(wid, servicedesk.ID, ASSIGNMENT), populate_existing=True)
        if row and (row.kind != ASSIGNMENT or row.workspace_id != wid):
            raise HTTPException(403, servicedesk.HIDDEN)
        return row
    row = db.get(Operation, agent, populate_existing=True)
    if not row or row.kind != DESK_AGENT or row.workspace_id != wid:
        raise HTTPException(403, "Agente no disponible en este workspace.")
    return row


def desk_agents(db, w, resource):
    primary = desk_assignment(db, w.id, w.id)
    roster = [(w.id, json.loads(w.profile).get("assistant") or "Agente de este espacio", primary)]
    rows = db.scalars(select(Operation).where(Operation.workspace_id == w.id, Operation.kind == DESK_AGENT)
                      .order_by(Operation.id))
    for row in rows:
        roster.append((row.id, json.loads(row.data)["name"], row))
    result = []
    for agent, name, row in roster:
        record = json.loads(row.data) if row else {}
        selected = record.get("operations", []) if record.get("resource") == resource else []
        result.append({"id": agent, "name": name, "selected": selected if row else None})
    return result


@router.get("/servicedesk/agents")
def list_desk_agents(user=Depends(current_user), db: Session = Depends(get_db)):
    return [{"id": agent["id"], "name": agent["name"]}
            for agent in desk_agents(db, workspace_for(db, user), None)]


def save_desk_assignment(db, user, body):
    w = workspace_for(db, user)
    if body.workspace != w.id:
        raise HTTPException(409, "El recurso autorizado pertenece a otro workspace.")
    if body.operations - servicedesk.TOOL_SCOPES.keys():
        raise HTTPException(422, "Operación de ServiceDesk no válida.")
    if body.operations or body.newAgentName is not None:
        config = servicedesk.binding(w.id)
        row = servicedesk.connection(db, w.id)
        generation = servicedesk.grant(row, config)["generation"]
        if generation != body.resource or not config.requesters.get(user.id):
            raise HTTPException(403, servicedesk.HIDDEN)
        servicedesk.require_scopes(row.scopes.split(),
                                   [servicedesk.TOOL_SCOPES[op] for op in body.operations])
    if body.newAgentName is not None:
        name = body.newAgentName.strip()
        if body.agent or not name:
            raise HTTPException(422, "Indica el nombre del agente nuevo.")
        agent = uuid5(NAMESPACE_URL, f"voz:{w.id}:{DESK_AGENT}:{name.casefold()}").hex
        if db.get(Operation, agent):
            raise HTTPException(409, "Este agente ya existe. Selecciónalo para cambiar sus permisos.")
        row = Operation(id=agent, workspace_id=w.id, kind=DESK_AGENT)
    else:
        agent = body.agent
        row = desk_assignment(db, w.id, agent)
        name = json.loads(row.data).get("name") if row else None
        if not row:
            row = Operation(id=local_key(w.id, servicedesk.ID, ASSIGNMENT), workspace_id=w.id, kind=ASSIGNMENT)
    row.status = "draft"
    row.data = json.dumps({"agent": agent, "name": name, "resource": body.resource,
                           "credential": active_credential_tag(""), "operations": sorted(body.operations),
                           "sent": False, "executed": False})
    db.add(row)
    commit(db)
    return {"saved": True, "agent": agent, "sent": False, "executed": False}


@router.get("")
def list_integrations(user=Depends(current_user), db: Session = Depends(get_db)):
    w = workspace_for(db, user)
    apps = []
    legacy = {item["id"]: item for item in catalog(user, db)["apps"]}
    for entry in ENTRIES.values():
        try:
            options = resources(db, user, w, entry)
        except HTTPException:
            options = {}
        row = db.get(Operation, local_key(w.id, entry.id, ASSIGNMENT))
        bound = json.loads(row.data) if row and options else {}
        active_credential = stored_credential(db, w.id, entry.id) if bound else ""
        connected = bound.get("resource") in options and bound.get("credential") == active_credential_tag(
            active_credential
        )
        if entry.family == "google":
            connect = (
                legacy.get("google-calendar", {}).get("connectUrl")
                if workspace_lab_consent(settings()) and google_lab.targets(w.id, "real")
                else None
            )
        else:
            connect = legacy.get(entry.id, {}).get("connectUrl") if entry.id == "notion" else None
        desk_details = {}
        if entry.id == servicedesk.ID:
            grant = servicedesk.connection(db, w.id)
            desk_details = {
                "agents": desk_agents(db, w, next(iter(options), None)),
                "availableScopes": sorted(grant.scopes.split()) if grant and options else [],
                "health": servicedesk.health(db, w.id, options),
                "hasGrant": bool(grant),
            }
            connected = connected and bool(bound.get("operations"))
            connect = None
            try:
                servicedesk.binding(w.id)
                connect = "/api/v1/servicedesk/oauth/start"
            except HTTPException:
                pass
        apps.append(
            {
                "id": entry.id,
                "name": entry.name,
                "category": entry.category,
                "resources": [{"id": id, "label": value[0]} for id, value in options.items()],
                "resourceLabel": entry.resource,
                "operations": operations(entry),
                "auth": entry.auth,
                "connectUrl": connect,
                "connected": connected,
                "selected": bound.get("operations", []) if connected else [],
                "proof": entry.id == "shopify",
                **desk_details,
                "scope": ", ".join(sorted(servicedesk.SCOPES)) if entry.id == servicedesk.ID else google_lab.tool_scope(entry.tool)
                if entry.tool
                else "Solo lectura del recurso fijado",
            }
        )
    return {
        "workspace": w.id,
        "apps": apps,
        "upcoming": UPCOMING,
        "agent": {"id": w.id, "name": json.loads(w.profile).get("assistant") or "Agente de este espacio"},
    }


def require_selection(db, user, entry, body):
    w = workspace_for(db, user)
    if w.id != body.workspace:
        raise HTTPException(409, "El recurso autorizado pertenece a otro workspace.")
    try:
        options = resources(db, user, w, entry)
    except HTTPException as error:
        raise HTTPException(409, "El acceso o el recurso autorizado ya no están disponibles.") from error
    if body.resource not in options:
        raise HTTPException(409, "El recurso autorizado cambió o pertenece a otro workspace.")
    return w, options[body.resource][1]


async def verify_google(db, w, entry):
    tool = entry.tool
    pins = google_lab.targets(w.id, "real")
    target = google_target(db, w.id, tool)
    if tool == "slide":
        provider = google_lab.grant(db, w.id, tool)
        headers = {"Authorization": "Bearer " + await connection_token(db, w.id, provider)}
        await google_lab.check_file(target, "slides", pins["folder"], headers)
        document = await google_lab.remote(
            "GET",
            f"https://slides.googleapis.com/v1/presentations/{target}?fields=presentationId",
            headers=headers,
        )
        if document.get("presentationId") != target:
            raise ValueError("Presentación distinta del recurso autorizado")
        return
    if tool == "meet-create":
        rows = db.scalars(
            select(Operation)
            .where(
                Operation.workspace_id == w.id,
                Operation.kind == "google-lab-run",
                Operation.status == "done",
            )
            .order_by(Operation.expires.desc())
        )
        for row in rows:
            prior = json.loads(row.data)
            if prior.get("tool") == tool and prior.get("mode") == "real":
                code = prior.get("result", "").rsplit("/", 1)[-1]
                if not re.fullmatch(r"[a-z]{3}-[a-z]{4}-[a-z]{3}", code):
                    continue
                token = await connection_token(db, w.id, google_lab.grant(db, w.id, tool))
                result = await google_lab.remote(
                    "GET",
                    f"https://meet.googleapis.com/v2/spaces/{code}",
                    headers={"Authorization": "Bearer " + token},
                )
                if result.get("meetingCode") != code:
                    raise ValueError
                return
        raise HTTPException(409, "Crea primero un espacio de prueba desde Google Workspace.")
    draft = google_lab.config(db, w.id)["draft"].copy()
    data = {"tool": tool, "target": target, "pins": pins, "draft": draft}
    if tool == "mail_thread":
        s = settings()
        draft["case"] = s.acceptance_gmail_case
        data["case"] = draft["case"]
        data["mailFixture"] = google_lab.fixture_signature(s, draft["case"])
    await google_lab.real(db, w.id, data, "")


@router.post("/{id}/verify")
async def verify(
    id: str, user=Depends(current_user), db: Session = Depends(get_db), body: Verify = Depends(verify_input)
):
    entry = entry_for(id)
    w, page = require_selection(db, user, entry, body)
    if body.token and entry.auth != "token":
        raise HTTPException(422, "Esta integración usa autorización OAuth.")
    encrypted_token = (
        seal({"resource": body.resource, "token": body.token.get_secret_value()}) if body.token else None
    )
    ciphertext = stored_credential(db, w.id, id) if entry.auth == "token" else ""
    try:
        token = credential(ciphertext, body.resource, body.token) if entry.auth == "token" else None
        if entry.family == "google":
            await verify_google(db, w, entry)
            if entry.tool == "mail_thread":
                require_selection(db, user, entry, body)
        elif id == servicedesk.ID:
            desk = servicedesk.Desk(db, w.id, body.resource)
            requester = desk.config.requesters.get(user.id)
            if not requester:
                raise HTTPException(403, "Falta vincular un solicitante autorizado a tu usuario.")
            try:
                await desk.search(requester)
            except HTTPException as exc:
                servicedesk.record_health(db, w.id, body.resource, servicedesk.health_code(exc.status_code))
                raise
            servicedesk.record_health(db, w.id, body.resource, "verified")
        elif page:
            await notion.read_page(page, "", user, db)
        elif entry.family == "b2b":
            connector = next(c for c in CONNECTORS if c.provider == entry.name)
            lab = b2b_lab.load_grant(b2b_lab.inventory_for(w.id))
            result = await b2b_lab.read_one(
                connector, with_token(lab, "hubspot_contacts" if entry.id == "hubspot" else entry.id, token)
            )
            if result["status"] != "Completada" or result["outcome"] == "Sin coincidencia":
                raise HTTPException(502, result["outcome"])
        elif entry.family == "retail":
            lab = with_token(retail_lab.scope(db, user), entry.id, token)
            await retail_connectors.lookup(entry.name, "sandbox", lab, body.proof)
        else:
            lab = with_token(crm_lab.scope(db, user), entry.id, token)
            await crm_connectors.lookup(entry.name, lab)
    except (ConnectorFailure, TimeoutError, httpx.HTTPError, ValueError, KeyError, TypeError) as error:
        raise HTTPException(
            502, "El proveedor no confirmó la lectura. Revisa el permiso y el recurso fijado."
        ) from error
    if encrypted_token:
        db.merge(
            Operation(
                id=local_key(w.id, entry.id, CREDENTIAL),
                workspace_id=w.id,
                kind=CREDENTIAL,
                status="active",
                data=encrypted_token,
            )
        )
    row = Operation(
        id=uuid4().hex,
        workspace_id=w.id,
        kind=VERIFICATION,
        status="done",
        data=json.dumps(
            {
                "id": id,
                "resource": body.resource,
                "credential": active_credential_tag(encrypted_token or ciphertext),
            }
        ),
        expires=int(time.time()) + 900,
    )
    db.add(row)
    commit(db)
    return {"id": row.id}


@router.put("/{id}/assignment")
def assign(id: str, body: Assignment, user=Depends(current_user), db: Session = Depends(get_db)):
    entry = entry_for(id)
    if id == servicedesk.ID:
        return save_desk_assignment(db, user, body)
    if body.newAgentName is not None:
        raise HTTPException(422, "Selecciona un agente del workspace.")
    w, _ = require_selection(db, user, entry, body)
    receipt = db.get(Operation, body.verification)
    credential_tag = active_credential_tag(stored_credential(db, w.id, id))
    if (
        body.agent != w.id
        or not receipt
        or receipt.workspace_id != w.id
        or receipt.kind != VERIFICATION
        or receipt.expires <= time.time()
        or json.loads(receipt.data) != {"id": id, "resource": body.resource, "credential": credential_tag}
    ):
        raise HTTPException(409, "Vuelve a verificar la conexión en este workspace antes de guardar.")
    if not body.operations or body.operations - {item["id"] for item in operations(entry)}:
        raise HTTPException(422, "Selecciona al menos una operación válida.")
    db.merge(
        Operation(
            id=local_key(w.id, id, ASSIGNMENT),
            workspace_id=w.id,
            kind=ASSIGNMENT,
            status="draft",
            data=json.dumps(
                {
                    "agent": w.id,
                    "resource": body.resource,
                    "credential": credential_tag,
                    "operations": sorted(body.operations),
                    "sent": False,
                    "executed": False,
                }
            ),
        )
    )
    commit(db)
    return {"saved": True, "sent": False, "executed": False}
