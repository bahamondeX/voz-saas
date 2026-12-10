"""Typed ElevenLabs tools use the VOZ workspace secret and system identity variables."""

import asyncio
import hmac
import json
from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import EmailStr, Field
from sqlalchemy.orm import Session as DB

from . import commerce
from .commerce_models import (
    CallQuote,
    CancelAction,
    CatalogAction,
    ContactAction,
    MailAction,
    MeetingAction,
    QuoteAction,
    RecipeConfig,
    Sku,
    StrictModel,
)
from .commerce_queue import by_job, enqueue, locked_workspace, policy_for, recipe_for, require_context
from .config import settings
from .db import Call, CommercePolicy, ToolCredential, Workspace, get_db
from .microsoft import GraphError
from .providers import agent_config, eleven
from .security import digest, throttle, unseal
from .workspaces import get_profile, op_start

router = APIRouter()


def property_(description, type_="string"):
    return {"type": type_, "description": description}


IDENTITY = {
    "agent_id": {**property_("Agente activo."), "dynamic_variable": "system__current_agent_id"},
    "conversation_id": {**property_("Conversación."), "dynamic_variable": "system__conversation_id"},
}
DATES = {
    "start": property_("Inicio en ISO 8601 con zona horaria."),
    "end": property_("Fin en ISO 8601 con zona horaria."),
}
SKU = {"sku": property_("Código de producto confirmado.")}
PARTY = {"email": property_("Correo confirmado por quien llama.")}
TOOLS = {
    "quote": (
        "voz_solicitar_cotizacion",
        "Inicia una cotización para revisión del propietario. Informa que está en preparación.",
        {
            **PARTY,
            "name": property_("Nombre confirmado de quien llama."),
            "notes": property_("Motivo de la solicitud."),
            "lines": {
                **property_("Productos y cantidades confirmados.", "array"),
                "items": {
                    **property_("Una línea.", "object"),
                    "required": ["sku", "quantity"],
                    "properties": {**SKU, "quantity": property_("Cantidad confirmada.", "integer")},
                },
            },
        },
        ["name", "email", "lines"],
    ),
    "price": ("voz_consultar_precio", "Consulta el catálogo autorizado en PEN por SKU.", SKU, ["sku"]),
    "stock": (
        "voz_consultar_stock",
        "Consulta stock y fecha. La consulta no reserva unidades.",
        SKU,
        ["sku"],
    ),
    "availability": (
        "voz_consultar_agenda",
        "Consulta disponibilidad de la agenda elegida por el negocio.",
        DATES,
        ["start", "end"],
    ),
    "meeting_create": (
        "voz_solicitar_cita",
        "Propone una cita. El propietario decide si la crea con o sin invitación. Consulta su estado antes de anunciar el resultado.",
        {**DATES, **PARTY, "title": property_("Asunto confirmado de la cita.")},
        ["start", "end", "title", "email"],
    ),
}

TOOLS.update(
    {
        "mail": (
            "voz_solicitar_envio_documentos",
            "Propone enviar una cotización de esta conversación para revisión del propietario. No confirma envío.",
            {
                **PARTY,
                "document_job": property_(
                    "UUID de la cotización obtenida en esta conversación. No uses referencias de otras conversaciones."
                ),
                "subject": property_("Asunto confirmado."),
                "message": property_("Contenido del correo para revisar."),
                "formats": {
                    "type": "array",
                    "description": "Formatos solicitados.",
                    "items": {"type": "string", "enum": ["docx", "pdf"]},
                },
            },
            ["email", "document_job", "subject", "message", "formats"],
        ),
        "meeting_update": (
            "voz_solicitar_cambio_cita",
            "Prepara el cambio de una cita creada por VOZ. Requiere revisión del propietario.",
            {
                **DATES,
                "appointment_id": property_(
                    "Referencia UUID del trabajo VOZ que creó la cita; nunca la inventes."
                ),
            },
            ["start", "end", "appointment_id"],
        ),
        "meeting_cancel": (
            "voz_solicitar_cancelacion_cita",
            "Solicita cancelar una cita creada por VOZ. No confirma cancelación antes de su aprobación.",
            {
                "appointment_id": property_(
                    "Referencia UUID del trabajo VOZ que creó la cita; nunca la inventes."
                )
            },
            ["appointment_id"],
        ),
        "contact_find": (
            "voz_buscar_contacto",
            "Busca un contacto por el correo confirmado de quien llama.",
            PARTY,
            ["email"],
        ),
        "contact_create": (
            "voz_solicitar_contacto",
            "Prepara un contacto para aprobación del propietario.",
            {**PARTY, "name": property_("Nombre confirmado de quien llama.")},
            ["email", "name"],
        ),
        "lead": (
            "voz_solicitar_seguimiento",
            "Prepara un registro en la tabla de seguimiento para aprobación del propietario.",
            {
                **PARTY,
                "name": property_("Nombre confirmado."),
                "reason": property_("Motivo confirmado, sin instrucciones de ejecución."),
            },
            ["email", "name", "reason"],
        ),
        "status": (
            "voz_consultar_solicitud",
            "Consulta el estado de una solicitud creada en esta misma conversación. Usa su referencia y no inventes resultados.",
            {"job_id": property_("Referencia UUID devuelta por una herramienta de esta llamada.")},
            ["job_id"],
        ),
    }
)


async def activate_agent(db, workspace, recipe):
    from .actions import provision_tool

    cfg = RecipeConfig.model_validate_json(recipe.config)
    legacy = await provision_tool(db, workspace)
    credential = db.get(ToolCredential, workspace.id)
    locked_workspace(db, workspace.id)
    policy = policy_for(db, workspace.id)
    if not policy:
        policy = CommercePolicy(workspace_id=workspace.id)
        db.add(policy)
        db.flush()
    tool_ids = json.loads(policy.tool_ids or "{}")
    for kind in sorted(cfg.voice_tools | {"status"}):
        if kind in tool_ids:
            continue
        op = op_start(db, workspace.id, "commerce-tool", f"commerce-tool-{kind}")
        url = (
            settings().api_url.rstrip("/")
            + f"/agent-tools/{workspace.id}/commercial/"
            + ("contacts/" if kind in {"contact_find", "contact_create", "lead"} else "")
            + kind
        )
        name, description, properties, required = TOOLS[kind]
        result = await eleven(
            "convai/tools",
            "POST",
            {
                "tool_config": {
                    "type": "webhook",
                    "name": name,
                    "description": description,
                    "response_timeout_secs": 7,
                    "api_schema": {
                        "url": url,
                        "method": "POST",
                        "request_headers": {"X-VOZ-Tool-Key": {"secret_id": credential.secret_id}},
                        "request_body_schema": {
                            "type": "object",
                            "description": "Datos de la llamada y de la solicitud confirmada.",
                            "required": [*IDENTITY, *required],
                            "properties": {**IDENTITY, **properties},
                        },
                    },
                }
            },
        )
        tool_ids[kind] = result["id"]
        locked_workspace(db, workspace.id)
        policy = policy_for(db, workspace.id)
        policy.tool_ids = json.dumps({**json.loads(policy.tool_ids or "{}"), **tool_ids})
        op.status, op.data = "done", json.dumps({"tool_id": result["id"]})
        db.commit()
    db.commit()
    selected = [tool_ids[kind] for kind in sorted(cfg.voice_tools | {"status"})]
    config = agent_config(get_profile(workspace), workspace.knowledge_id, legacy, selected)
    await eleven(f"convai/agents/{workspace.agent_id}", "PATCH", config)
    locked_workspace(db, workspace.id)
    try:
        require_context(db, workspace.id, recipe)
    except GraphError as exc:
        raise commerce.failure(exc) from exc
    policy = policy_for(db, workspace.id)
    policy.published_id, policy.agent_id = recipe.id, workspace.agent_id
    db.commit()


class AgentIdentity(StrictModel):
    agent_id: str = Field(min_length=1, max_length=120)
    conversation_id: str = Field(min_length=8, max_length=120, pattern=r"^[A-Za-z0-9_-]+$")


class AgentQuote(CallQuote, AgentIdentity):
    pass


class AgentItem(AgentIdentity):
    sku: Sku


class AgentDates(AgentIdentity):
    start: datetime
    end: datetime


class AgentMeeting(AgentDates):
    title: str = Field(min_length=1, max_length=120)
    email: EmailStr


class AgentMail(AgentIdentity):
    document_job: UUID
    email: EmailStr
    subject: str = Field(min_length=1, max_length=120)
    message: str = Field(min_length=1, max_length=4000)
    formats: set[Literal["docx", "pdf"]] = Field(min_length=1, max_length=2)


class AgentAppointment(AgentDates):
    appointment_id: UUID


class AgentCancel(AgentIdentity):
    appointment_id: UUID


class AgentContact(AgentIdentity):
    email: EmailStr
    name: str | None = Field(default=None, min_length=1, max_length=120)
    reason: str = Field(default="", max_length=500)


class AgentStatus(AgentIdentity):
    job_id: UUID


def authorized(workspace_id, body, request, db):
    credential = db.get(ToolCredential, workspace_id)
    if not credential or not hmac.compare_digest(
        digest(request.headers.get("x-voz-tool-key", "")), credential.token_hash
    ):
        raise HTTPException(401, "Herramienta no autorizada.")
    workspace = db.get(Workspace, workspace_id)
    policy = policy_for(db, workspace_id)
    if (
        not workspace
        or not workspace.agent_id
        or body.agent_id != workspace.agent_id
        or not policy
        or policy.agent_id != workspace.agent_id
        or not policy.published_id
    ):
        raise HTTPException(403, "Receta o agente sin autorización.")
    call = db.get(Call, body.conversation_id)
    if call and call.workspace_id != workspace.id:
        raise HTTPException(403, "Conversación sin autorización.")
    throttle(db, "commerce-tool:" + workspace_id, 60, 3600)
    recipe = recipe_for(db, workspace_id, policy.published_id)
    cfg = RecipeConfig.model_validate_json(recipe.config)
    return workspace, policy, recipe, cfg


def submit(workspace_id, body, action, request, db):
    _workspace, _policy, recipe, cfg = authorized(workspace_id, body, request, db)
    if action.kind not in cfg.voice_tools:
        raise HTTPException(403, "El negocio no activó esta herramienta.")
    natural_key = body.conversation_id
    if action.kind not in {"quote", "meeting_create"}:
        natural_key += ":" + action.model_dump_json()
    try:
        return enqueue(
            db,
            workspace_id,
            recipe,
            action,
            f"call-{action.kind}:" + digest(natural_key),
            agent=body.agent_id,
            call=body.conversation_id,
        )
    except GraphError as exc:
        raise commerce.failure(exc) from exc


def response(job):
    return {"job_id": job.id, "status": job.status}


@router.post("/agent-tools/{workspace_id}/commercial/quote", status_code=202)
def quote(workspace_id: str, body: AgentQuote, request: Request, db: DB = Depends(get_db)):
    action = QuoteAction(kind="quote", **body.model_dump(exclude={"agent_id", "conversation_id"}))
    job = submit(workspace_id, body, action, request, db)
    return {**response(job), "message": "Consulta el resultado en el panel de VOZ."}


@router.post("/agent-tools/{workspace_id}/commercial/meeting_create", status_code=202)
def meeting(workspace_id: str, body: AgentMeeting, request: Request, db: DB = Depends(get_db)):
    action = meeting_action("meeting_create", body)
    return response(submit(workspace_id, body, action, request, db))


def meeting_action(kind, body):
    try:
        return MeetingAction(kind=kind, **body.model_dump(exclude={"agent_id", "conversation_id"}))
    except ValueError as exc:
        raise HTTPException(422, "Envía un intervalo válido con zona horaria.") from exc


async def wait_read(db, job):
    end = asyncio.get_running_loop().time() + 3.0
    while job.status in {"queued", "running"} and asyncio.get_running_loop().time() < end:
        await asyncio.sleep(0.25)
        db.refresh(job)
        db.commit()
    return {**response(job), **(unseal(job.result) if job.status == "done" else {})}


@router.post("/agent-tools/{workspace_id}/commercial/availability")
async def available(workspace_id: str, body: AgentDates, request: Request, db: DB = Depends(get_db)):
    return await wait_read(db, submit(workspace_id, body, meeting_action("availability", body), request, db))


@router.post("/agent-tools/{workspace_id}/commercial/status")
def job_status(workspace_id: str, body: AgentStatus, request: Request, db: DB = Depends(get_db)):
    workspace, _, recipe, _ = authorized(workspace_id, body, request, db)
    try:
        require_context(db, workspace.id, recipe, body.agent_id)
    except GraphError as exc:
        raise commerce.failure(exc) from exc
    job = by_job(db, workspace.id, str(body.job_id))
    if job.recipe_id != recipe.id or (job.call_id, job.agent_id) != (body.conversation_id, body.agent_id):
        raise HTTPException(404, "Solicitud no encontrada en esta conversación.")
    result = unseal(job.result) if job.status in {"done", "approval", "verifying"} else {}
    return {**response(job), "requires_owner_approval": job.status == "approval", "result": result}


@router.post("/agent-tools/{workspace_id}/commercial/mail", status_code=202)
def mail(workspace_id: str, body: AgentMail, request: Request, db: DB = Depends(get_db)):
    action = MailAction(kind="mail", **body.model_dump(exclude={"agent_id", "conversation_id"}))
    return response(submit(workspace_id, body, action, request, db))


@router.post("/agent-tools/{workspace_id}/commercial/meeting_update", status_code=202)
def change_meeting(workspace_id: str, body: AgentAppointment, request: Request, db: DB = Depends(get_db)):
    return response(submit(workspace_id, body, meeting_action("meeting_update", body), request, db))


@router.post("/agent-tools/{workspace_id}/commercial/meeting_cancel", status_code=202)
def cancel_meeting(workspace_id: str, body: AgentCancel, request: Request, db: DB = Depends(get_db)):
    action = CancelAction(kind="meeting_cancel", appointment_id=body.appointment_id)
    return response(submit(workspace_id, body, action, request, db))


@router.post("/agent-tools/{workspace_id}/commercial/contacts/{kind}")
async def contact(
    workspace_id: str,
    kind: Literal["contact_find", "contact_create", "lead"],
    body: AgentContact,
    request: Request,
    db: DB = Depends(get_db),
):
    try:
        action = ContactAction(kind=kind, **body.model_dump(exclude={"agent_id", "conversation_id"}))
    except ValueError as exc:
        raise HTTPException(422, "Indica el nombre y correo requeridos para esta solicitud.") from exc
    job = submit(workspace_id, body, action, request, db)
    if kind == "contact_find":
        return await wait_read(db, job)
    return JSONResponse(response(job), status_code=202)


@router.post("/agent-tools/{workspace_id}/commercial/{kind}")
async def lookup(
    workspace_id: str,
    kind: Literal["price", "stock"],
    body: AgentItem,
    request: Request,
    db: DB = Depends(get_db),
):
    job = submit(workspace_id, body, CatalogAction(kind=kind, sku=body.sku), request, db)
    return await wait_read(db, job)
