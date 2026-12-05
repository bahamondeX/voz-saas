"""Voz Studio tools for a verified participant in an authenticated web conversation."""

import json
import logging
import re
import unicodedata

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import IntegrityError

from . import servicedesk as sdp
from .db import Operation, Workspace
from .security import digest

logger = logging.getLogger(__name__)
CREATE, STATUS = "create_ticket", "get_ticket_status"


class Draft(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    subject: str = Field(min_length=1, max_length=120)
    summary: str = Field(min_length=1, max_length=500)
    priority: str | None = Field(default=None, min_length=1, max_length=64)

    @property
    def readback(self):
        priority = f" Prioridad: {self.priority}." if self.priority else ""
        return f"Asunto: {self.subject}. Resumen: {self.summary}.{priority} ¿Confirmas que cree este ticket?"


class Lookup(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reference: sdp.Numeric


def spoken(text):
    plain = "".join(c for c in unicodedata.normalize("NFD", text.casefold()) if not unicodedata.combining(c))
    return " ".join(re.findall(r"\w+", plain))


class Confirmation:
    """Only ordered, provider-originated speech events can approve the current draft."""

    def __init__(self):
        self.prompt = None
        self.draft = None
        self.stage = "idle"

    def prepare(self, draft):
        self.draft = draft
        self.prompt, self.stage = " ".join(draft.readback.split()), "waiting"

    def observe(self, role, text=""):
        if self.stage == "idle":
            return
        if (
            role == "assistant"
            and self.stage in {"waiting", "asked"}
            and " ".join(text.split()) == self.prompt
        ):
            self.stage = "asked"
        elif (
            role == "user"
            and self.stage == "asked"
            and "?" not in text
            and "¿" not in text
            and spoken(text) in {"si", "confirmo", "si confirmo", "si confirmo la creacion del ticket"}
        ):
            self.stage = "confirmed"
        else:
            self.stage = "idle"


def permissions(db, wid, actor, agent=None):
    from . import integration_catalog as catalog

    workspace = db.get(Workspace, wid)
    if not actor or not workspace or workspace.owner_id != actor:
        return None
    agent = agent or wid
    assignment = catalog.desk_assignment(db, wid, agent)
    if not assignment or assignment.workspace_id != wid:
        return None
    record = json.loads(assignment.data)
    config = sdp.binding(wid)
    row = sdp.connection(db, wid)
    generation = sdp.grant(row, config)["generation"]
    requester = config.requesters.get(actor)
    if not requester or record.get("agent") != agent or record.get("resource") != generation:
        return None
    scopes = row.scopes.split()
    assigned = record["operations"]
    return {"generation": generation, "requester": requester, "assigned": assigned, "scopes": scopes,
            "tools": [tool for tool in assigned if sdp.TOOL_SCOPES.get(tool) in scopes]}


def attach(config, tools, priorities):
    prompt = config["conversation_config"]["agent"]["prompt"]
    entries = prompt.setdefault("tools", [])
    if CREATE in tools:
        properties = {
            "subject": {"type": "string", "description": "Asunto breve del ticket."},
            "summary": {"type": "string", "description": "Resumen breve del problema, sin transcripción."},
        }
        if priorities:
            properties["priority"] = {"type": "string", "enum": sorted(priorities)}
        entries.append(
            {
                "type": "client",
                "name": CREATE,
                "expects_response": True,
                "response_timeout_secs": 25,
                "description": "Prepara el ticket. Lee readback literalmente, espera un sí explícito y repite los mismos parámetros.",
                "parameters": {
                    "type": "object",
                    "required": ["subject", "summary"],
                    "properties": properties,
                },
            }
        )
        prompt["prompt"] += (
            " Para soporte pregunta el asunto y una descripción breve. Usa solo los datos que te indique "
            "el usuario. Prepara el borrador con create_ticket. "
            "Lee readback literalmente y espera la respuesta. Solo tras confirmación repite la herramienta "
            "con los mismos datos. Ante un cambio, lee el nuevo resumen y vuelve a pedir confirmación. "
            "Ante rechazo cancela. Si el resultado es incierto, indica que está pendiente de conciliación. "
            "Anuncia la creación solo cuando recibas la referencia."
        )
    if STATUS in tools:
        entries.append(
            {
                "type": "client",
                "name": STATUS,
                "expects_response": True,
                "response_timeout_secs": 25,
                "description": "Consulta el estado por referencia para el interlocutor autorizado.",
                "parameters": {
                    "type": "object",
                    "required": ["reference"],
                    "properties": {
                        "reference": {"type": "string", "description": "Referencia numérica del ticket."}
                    },
                },
            }
        )


def outcome(db, row, status, reference=None):
    row.status = status
    row.data = json.dumps({"reference": reference} if reference else {})
    db.commit()
    logger.info("servicedesk action=%s outcome=%s", row.id, status)


async def create(db, desk, requester, actor, session_id, draft, confirmation, *, authorize_read=None):
    if draft.priority and draft.priority not in desk.config.priorities:
        raise HTTPException(422, "Prioridad no autorizada.")
    key = digest(json.dumps([session_id, desk.generation, actor, requester, draft.model_dump()]))
    row = db.get(Operation, key)
    if row is None:
        if confirmation.stage != "confirmed" or confirmation.draft != draft:
            confirmation.prepare(draft)
            return {"readback": draft.readback}
        confirmation.stage = "idle"
        # Commit the claim before any network write. A crashed worker leaves a read-only recovery path.
        row = Operation(id=key, workspace_id=desk.wid, kind="servicedesk-create", status="uncertain")
        db.add(row)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            row = db.get(Operation, key)
        else:
            try:
                ticket = await desk.create(draft, requester, key)
            except HTTPException as exc:
                if exc.status_code in (403, 404, 409, 429):
                    outcome(
                        db,
                        row,
                        {403: "denied", 404: "denied", 409: "reconnect", 429: "limited"}[exc.status_code],
                    )
                    raise
                ticket = None
            ref = ticket.get("display_id") if isinstance(ticket, dict) else None
            returned_requester = ticket.get("requester") if isinstance(ticket, dict) else None
            if not isinstance(returned_requester, dict) or str(returned_requester.get("id")) != requester:
                ref = None
            if ref is not None and re.fullmatch(r"[0-9]{1,32}", str(ref)):
                outcome(db, row, "created", str(ref))
            else:
                # Keep a successful concurrent reconciliation if one already completed.
                db.refresh(row)
                logger.info("servicedesk action=%s outcome=%s", row.id, row.status)
    if row.status == "uncertain" and authorize_read and desk.config.correlation_field:
        try:
            authorize_read()
            ticket = await desk.match(requester, "udf_fields." + desk.config.correlation_field, key)
            if re.fullmatch(r"[0-9]{1,32}", str(ticket.get("display_id", ""))):
                outcome(db, row, "created", str(ticket["display_id"]))
        except HTTPException:
            pass
    if row.status == "created":
        return json.loads(row.data)
    if row.status == "limited":
        raise HTTPException(429, sdp.LIMIT)
    if row.status == "reconnect":
        raise HTTPException(409, sdp.RECONNECT)
    if row.status == "denied":
        raise HTTPException(403, sdp.DENIED)
    return {
        "outcome": "incierto",
        "detail": "El proveedor no confirmó la creación. No vuelvas a crear este ticket.",
    }


def authorize_tool(db, session, plan, name):
    if not session or session.status != "started" or name not in plan.desk_tools:
        raise HTTPException(403, sdp.HIDDEN)
    allowed = permissions(db, session.workspace_id, plan.desk_actor, plan.desk_agent)
    if (
        not allowed
        or allowed["generation"] != plan.desk_generation
        or name not in allowed["assigned"]
        or allowed["requester"] != plan.desk_requester
    ):
        raise HTTPException(403, sdp.HIDDEN)
    sdp.require_scopes(allowed["scopes"], [sdp.TOOL_SCOPES[name]])
    return allowed


async def dispatch(db, session, plan, name, params, confirmation):
    allowed = authorize_tool(db, session, plan, name)
    desk = sdp.Desk(db, session.workspace_id, allowed["generation"])
    requester = allowed["requester"]
    if name == CREATE:
        return await create(
            db, desk, requester, plan.desk_actor, session.id, Draft.model_validate(params), confirmation,
            authorize_read=lambda: authorize_tool(db, session, plan, STATUS),
        )
    reference = Lookup.model_validate(params).reference
    ticket = await desk.match(requester, "display_id", reference)
    status_field = ticket.get("status")
    status = status_field.get("name") if isinstance(status_field, dict) else None
    if not isinstance(status, str) or not status.strip():
        raise HTTPException(503, sdp.UNAVAILABLE)
    update = ticket.get("last_updated_time")
    result = {"reference": reference, "status": status}
    if isinstance(update, dict):
        latest = update.get("display_value") or update.get("value")
        if isinstance(latest, (str, int)) and latest not in ("", "null"):
            result["last_updated"] = str(latest)
    return result
