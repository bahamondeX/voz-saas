"""Per-workspace agent tools. External writes require the owner's dashboard approval."""

import base64
import hashlib
import hmac
import json
import re
import secrets
import time
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from typing import Literal
from urllib.parse import quote
from uuid import NAMESPACE_URL, uuid5

from cryptography.fernet import InvalidToken
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, EmailStr, Field, StrictBool, ValidationError, model_validator
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as DB

from .auth import connection_token, require_any_scope
from .config import settings
from .db import Connection, MeetingClaim, Operation, ToolCredential, Workspace, get_db
from .providers import eleven, remote
from .security import current_user, digest, seal, throttle, unseal, workspace_for

router = APIRouter()
GOOGLE_CALENDAR_READ = {
    "https://www.googleapis.com/auth/" + suffix
    for suffix in ("calendar", "calendar.readonly", "calendar.events.freebusy", "calendar.freebusy")
}
MICROSOFT_CALENDAR_READ = {
    scope
    for name in ("Calendars.ReadBasic", "Calendars.Read", "Calendars.ReadWrite")
    for scope in (name, "https://graph.microsoft.com/" + name)
}
GOOGLE_CALENDAR_WRITE = {"https://www.googleapis.com/auth/calendar", "https://www.googleapis.com/auth/calendar.events"}
GOOGLE_GMAIL_SEND = {"https://www.googleapis.com/auth/gmail.send"}
MICROSOFT_CALENDAR_WRITE = {"Calendars.ReadWrite", "https://graph.microsoft.com/Calendars.ReadWrite"}
MICROSOFT_MAIL_SEND = {"Mail.Send", "https://graph.microsoft.com/Mail.Send"}
HUBSPOT_CONTACT_WRITE = {"crm.objects.contacts.write"}



class Action(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["availability", "meeting", "email", "contact"]
    provider: Literal["calendar", "gmail", "microsoft", "hubspot"]
    calendarId: str | None = Field(default=None, max_length=512)
    start: datetime | None = None
    end: datetime | None = None
    title: str = Field(default="", max_length=180)
    email: EmailStr | None = None
    name: str = Field(default="", max_length=120)
    message: str = Field(default="", max_length=4000)

    @model_validator(mode="after")
    def validate_action(self):
        if self.action in ("availability", "meeting"):
            if self.provider not in ("calendar", "microsoft") or not self.start or not self.end:
                raise ValueError("Selecciona calendario e intervalo.")
            if self.start.tzinfo is None or self.end.tzinfo is None:
                raise ValueError("Incluye zona horaria en las fechas.")
            if not timedelta(0) < self.end - self.start <= timedelta(hours=8):
                raise ValueError("Intervalo máximo de ocho horas.")
            if self.start < datetime.now(UTC) - timedelta(minutes=5) or self.end > datetime.now(
                UTC
            ) + timedelta(days=90):
                raise ValueError("Elige una fecha dentro de los próximos 90 días.")
        if self.action == "email" and (
            self.provider not in ("gmail", "microsoft")
            or not self.email
            or not self.title
            or not self.message
        ):
            raise ValueError("Faltan destinatario, asunto o mensaje.")
        if self.action == "email" and any(ord(char) < 32 or char in "\x7f\x85\u2028\u2029" for char in self.title):
            raise ValueError("Usa un asunto de una sola línea.")
        if self.action == "contact" and (self.provider != "hubspot" or not self.email or not self.name):
            raise ValueError("Faltan nombre o correo para HubSpot.")
        if self.action == "meeting" and (not self.title or not self.email):
            raise ValueError("Faltan asunto y correo de la cita.")
        return self


async def provision_tool(db, workspace):
    # A scoped token is never exposed in the UI or generated prompt. ElevenLabs stores it as a secret.
    row = db.get(ToolCredential, workspace.id)
    if not row:
        token = secrets.token_urlsafe(48)
        row = ToolCredential(
            workspace_id=workspace.id, token_hash=digest(token), token=seal({"value": token})
        )
        db.add(row)
        db.commit()
    if row.tool_id:
        return row.tool_id
    if not row.secret_id:
        # Persist an operation before creating a provider resource: no blind retry after timeout.
        from .workspaces import op_start

        op = op_start(db, workspace.id, "tool-secret", "tool-secret")
        result = await eleven(
            "convai/secrets",
            "POST",
            {"type": "new", "name": "voz-tool-" + workspace.id, "value": unseal(row.token)["value"]},
        )
        row.secret_id = result["secret_id"]
        op.status = "done"
        db.commit()
    from .workspaces import op_start

    op = op_start(db, workspace.id, "tool-create", "tool-create")
    descriptions = {
        "action": "availability para consultar; meeting/email/contact para preparar solicitudes pendientes de aprobación.",
        "provider": "calendar (Google), gmail, microsoft (Outlook), hubspot.",
        "start": "Inicio ISO 8601 con zona horaria, solo para citas/disponibilidad.",
        "end": "Fin ISO 8601 con zona horaria, solo para citas/disponibilidad.",
        "title": "Asunto de cita o correo, aprobado por quien llama.",
        "email": "Correo confirmado del cliente.",
        "name": "Nombre confirmado del cliente.",
        "message": "Mensaje o descripción confirmada. No incluir secretos ni datos bancarios.",
    }
    result = await eleven(
        "convai/tools",
        "POST",
        {
            "tool_config": {
                "type": "webhook",
                "name": "voz_gestion",
                "description": "Consulta disponibilidad o prepara citas, correos y contactos. Las escrituras requieren aprobación del propietario. Nunca afirmar que una solicitud pendiente ya se ejecutó.",
                "api_schema": {
                    "url": settings().api_url.rstrip("/") + "/agent-tools/" + workspace.id + "/request",
                    "method": "POST",
                    "request_headers": {"X-VOZ-Tool-Key": {"secret_id": row.secret_id}},
                    "request_body_schema": {
                        "type": "object",
                        "description": "Datos confirmados por quien llama.",
                        "required": ["action", "provider"],
                        "properties": {
                            k: {"type": "string", "description": v} for k, v in descriptions.items()
                        },
                    },
                },
            }
        },
    )
    row.tool_id = result["id"]
    op.status = "done"
    db.commit()
    return row.tool_id


def google_calendar_id(requested=None):
    config = settings()
    allowed = "primary"
    if config.restricted_calendar:
        allowed = config.acceptance_calendar_id
        if not re.fullmatch(r"[A-Za-z0-9_.+-]+@group\.calendar\.google\.com", allowed):
            raise HTTPException(503, "Configura el ID del calendario secundario Voz Lab.")
    if requested is not None and requested != allowed:
        raise HTTPException(403, "Este calendario está fuera del alcance autorizado.")
    return allowed


def calendar_target(action):
    if action.provider == "calendar":
        return google_calendar_id(action.calendarId)
    if settings().restricted_calendar and action.action in ("availability", "meeting"):
        raise HTTPException(403, "El laboratorio solo permite el calendario Voz Lab.")
    if action.provider == "microsoft" and action.action in ("availability", "meeting") and action.calendarId is not None:
        raise HTTPException(422, "La solicitud usa el calendario principal de Microsoft.")


def action_write_scope(provider):
    return {"calendar": GOOGLE_CALENDAR_WRITE, "gmail": GOOGLE_GMAIL_SEND, "microsoft": MICROSOFT_CALENDAR_WRITE,
            "hubspot": HUBSPOT_CONTACT_WRITE}.get(provider)


async def availability(db, w, a):
    target = calendar_target(a)
    token = await connection_token(
        db, w.id, a.provider,
        any_scope=GOOGLE_CALENDAR_READ if a.provider == "calendar" else MICROSOFT_CALENDAR_READ,
    )
    headers = {"Authorization": "Bearer " + token}
    if a.provider == "calendar":
        data = await remote(
            "POST",
            "https://www.googleapis.com/calendar/v3/freeBusy",
            headers=headers,
            payload={
                "timeMin": a.start.isoformat(),
                "timeMax": a.end.isoformat(),
                "items": [{"id": target}],
            },
        )
        cal = data.get("calendars", {}).get(target, {})
        if cal.get("errors") or "busy" not in cal:
            raise HTTPException(502, "El calendario no confirmó disponibilidad.")
        free = not cal["busy"]
    else:
        data = await remote(
            "GET",
            "https://graph.microsoft.com/v1.0/me/calendar/calendarView?"
            + __import__("urllib.parse", fromlist=["urlencode"]).urlencode(
                {
                    "startDateTime": a.start.isoformat(),
                    "endDateTime": a.end.isoformat(),
                    "$select": "showAs,isCancelled",
                    "$top": "100",
                }
            ),
            headers=headers,
        )
        free = not data.get("@odata.nextLink") and not any(
            not e.get("isCancelled") and e.get("showAs") != "free" for e in data.get("value", [])
        )
    return {"available": free, "start": a.start.isoformat(), "end": a.end.isoformat()}


@router.post("/agent-tools/{workspace_id}/request")
async def tool_request(workspace_id: str, body: Action, request: Request, db: DB = Depends(get_db)):
    cred = db.get(ToolCredential, workspace_id)
    if not cred or not hmac.compare_digest(
        digest(request.headers.get("x-voz-tool-key", "")), cred.token_hash
    ):
        raise HTTPException(401, "Herramienta no autorizada.")
    w = db.get(Workspace, workspace_id)
    if not w or not w.purchase_enabled:
        raise HTTPException(403, "Espacio inactivo.")
    policy = db.get(Operation, w.id + ":published-tools")
    if policy:
        from .preview import permits_google_action

        connection = db.scalar(select(Connection).where(Connection.workspace_id == w.id,
                               Connection.provider == body.provider))
        allowed = json.loads(policy.data)
        legacy = connection and body.provider in ("microsoft", "hubspot") and "legacy:" + body.provider in allowed
        if not legacy and (body.action not in allowed or not permits_google_action(connection, body.action)):
            raise HTTPException(403, "La capacidad requiere permiso en el agente publicado y en la conexión.")
    target = calendar_target(body)
    if settings().restricted_calendar and target:
        body.calendarId = target
    throttle(db, "tool:" + w.id, 60, 3600)
    if body.action == "availability":
        return await availability(db, w, body)
    # Verify current consent; no external mutation here.
    if body.provider == "gmail" and settings().acceptance_gmail_readonly:
        raise HTTPException(403, "Esta copia de Gmail solo permite lectura.")
    await connection_token(db, w.id, body.provider, any_scope=action_write_scope(body.provider) if body.action != "email" else mail_scope(body.provider))
    # Preserve idempotency keys created before the optional target was introduced.
    payload = body.model_dump_json(exclude={"calendarId"} if body.calendarId is None else set())
    key = w.id + ":action:" + hashlib.sha256(payload.encode()).hexdigest()[:24]
    op = db.get(Operation, key)
    if not op:
        op = Operation(
            id=key,
            workspace_id=w.id,
            kind="action",
            status="approval",
            data=payload,
            expires=int(time.time()) + 86400,
        )
        try:
            db.add(op)
            db.commit()
        except IntegrityError:
            db.rollback()
            op = db.get(Operation, key)
            if not op:
                raise
    message = {
        "approval": "Solicitud recibida. Está pendiente de aprobación del propietario; todavía no se envió ni se agendó.",
        "done": "El proveedor aceptó esta solicitud. Consulta su comprobante en el panel.",
        "rejected": "El propietario canceló esta solicitud.",
    }.get(op.status, "El resultado está por verificar. Consulta el panel; no se repetirá el envío ni la reserva.")
    return {"id": op.id, "status": op.status, "message": message}


@router.get("/api/v1/actions")
def list_actions(user=Depends(current_user), db: DB = Depends(get_db)):
    w = workspace_for(db, user)
    rows = db.scalars(
        select(Operation)
        .where(
            Operation.workspace_id == w.id,
            Operation.kind == "action",
            Operation.status.in_(["approval", "executing"]),
        )
        .limit(50)
    )
    return {
        "actions": [
            {"id": r.id, "status": r.status, "expires": r.expires, "revision": digest(r.data), **json.loads(r.data)}
            for r in rows
        ]
    }


class Approval(BaseModel):
    confirm: bool = False
    calendarInvite: StrictBool | None = None
    calendarInvitationProof: str | None = Field(default=None, max_length=2500)
    mailApprovalProof: str | None = Field(default=None, max_length=2500)


class MailChoice(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirm: StrictBool
    revision: str = Field(pattern=r"^[a-f0-9]{64}$")


MAIL_REVIEW_REQUIRED = "Abre la solicitud actualizada y confirma el destinatario y contenido antes de enviar."


def mail_scope(provider):
    return GOOGLE_GMAIL_SEND if provider == "gmail" else MICROSOFT_MAIL_SEND


def mail_binding(db, op, user, action):
    grant = db.scalar(select(Connection).where(Connection.workspace_id == op.workspace_id,
                                              Connection.provider == action.provider).execution_options(populate_existing=True))
    if not grant or not grant.tokens:
        raise HTTPException(403, "Vuelve a autorizar el permiso de envío.")
    required = mail_scope(action.provider)
    require_any_scope(grant.scopes, required)
    require_any_scope(unseal(grant.tokens).get("scope", grant.scopes), required)
    return {"purpose": "legacy-mail-send-v1", "operation": op.id, "actor": user.id,
            "workspace": op.workspace_id, "installation": grant.id, "credential": digest(grant.tokens),
            "provider": action.provider, "recipient": str(action.email), "revision": digest(op.data)}


@router.post("/api/v1/actions/{action_id}/mail-approval")
def mail_approval(action_id: str, body: MailChoice, user=Depends(current_user), db: DB = Depends(get_db)):
    w = workspace_for(db, user)
    op = db.get(Operation, action_id)
    if not op or op.workspace_id != w.id or op.kind != "action":
        raise HTTPException(404, "Solicitud no encontrada.")
    if not body.confirm or op.status != "approval" or op.expires <= time.time() or body.revision != digest(op.data):
        raise HTTPException(409, MAIL_REVIEW_REQUIRED)
    try:
        action = Action.model_validate_json(op.data)
    except ValidationError:
        raise HTTPException(409, MAIL_REVIEW_REQUIRED) from None
    if action.action != "email" or (action.provider == "gmail" and settings().acceptance_gmail_readonly):
        raise HTTPException(403, "El envío no está habilitado.")
    binding = mail_binding(db, op, user, action)
    return {"proof": seal({**binding, "expires": min(op.expires, int(time.time()) + 120)})}


def require_mail_approval(db, body, op, user, action):
    if not body.mailApprovalProof:
        raise HTTPException(409, MAIL_REVIEW_REQUIRED)
    binding = mail_binding(db, op, user, action)
    try:
        proof = unseal(body.mailApprovalProof)
        if all(proof.get(key) == val for key, val in binding.items()) and proof["expires"] > time.time():
            return
    except (InvalidToken, AttributeError, ValueError, TypeError, KeyError):
        pass
    raise HTTPException(409, MAIL_REVIEW_REQUIRED)


class InvitationChoice(BaseModel):
    invite: StrictBool


INVITATION_REVIEW_REQUIRED = "Para invitar, vuelve a abrir Ajustes y confirma la invitación en el formulario actualizado."


def invitation_binding(db, op, user, action, target):
    binding = {"purpose": "calendar-invitation-v1", "operation": op.id, "actor": user.id,
               "workspace": op.workspace_id, "revision": digest(op.data), "calendar": target}
    if action.provider == "microsoft":
        connection = db.scalar(select(Connection).where(Connection.workspace_id == op.workspace_id,
                               Connection.provider == "microsoft").execution_options(populate_existing=True))
        if not connection or not connection.tokens:
            raise HTTPException(403, "Vuelve a autorizar el calendario principal.")
        binding.update(installation=connection.id, credential=digest(connection.tokens))
    return binding


@router.post("/api/v1/actions/{action_id}/calendar-invitation")
def calendar_invitation(action_id: str, body: InvitationChoice, user=Depends(current_user), db: DB = Depends(get_db)):
    w = workspace_for(db, user)
    op = db.get(Operation, action_id)
    if not op or op.workspace_id != w.id or op.kind != "action":
        raise HTTPException(404, "Solicitud no encontrada.")
    if not body.invite or settings().restricted_calendar or op.status != "approval" or op.expires <= time.time():
        raise HTTPException(409, INVITATION_REVIEW_REQUIRED)
    try:
        action = Action.model_validate_json(op.data)
    except ValidationError:
        raise HTTPException(409, INVITATION_REVIEW_REQUIRED) from None
    if action.action != "meeting" or action.provider not in {"calendar", "microsoft"}:
        raise HTTPException(409, INVITATION_REVIEW_REQUIRED)
    target = calendar_target(action)
    expires = min(op.expires, int(time.time()) + 120)
    return {"proof": seal({**invitation_binding(db, op, user, action, target), "expires": expires})}


def invited(db, body, op, user, action, target, kind):
    if action.provider not in {"calendar", "microsoft"} or action.action != "meeting":
        return False
    proof = getattr(body, "calendarInvitationProof", None)
    if not proof and body.calendarInvite is not True:
        return False
    if not (proof and kind == "action" and body.calendarInvite is not False and not settings().restricted_calendar):
        raise HTTPException(409, INVITATION_REVIEW_REQUIRED)
    try:
        data = unseal(proof)
        binding = invitation_binding(db, op, user, action, target)
        if all(data.get(key) == value for key, value in binding.items()) and data["expires"] > time.time():
            return True
    except (InvalidToken, AttributeError, KeyError, TypeError, ValueError):
        pass
    raise HTTPException(409, INVITATION_REVIEW_REQUIRED)


def require_legacy_dispatch_open():
    if settings().legacy_action_dispatch_paused:
        raise HTTPException(503, "El despacho está en pausa. Puedes consultar el estado de la solicitud.")


@router.get("/api/v1/actions/{action_id}/status")
def action_status(action_id: str, user=Depends(current_user), db: DB = Depends(get_db)):
    return dispatch_status(action_id, user, db)


@router.get("/api/v1/actions/{action_id}/mail-status")
def mail_status(action_id: str, user=Depends(current_user), db: DB = Depends(get_db)):
    return dispatch_status(action_id, user, db, mail_only=True)


def dispatch_status(action_id, user, db, *, mail_only=False):
    w = workspace_for(db, user)
    op = db.get(Operation, action_id)
    if not op or op.workspace_id != w.id or op.kind != "action":
        raise HTTPException(404, "Solicitud no encontrada.")
    action = json.loads(op.data).get("action")
    if action not in ({"email"} if mail_only else {"email", "contact", "meeting"}):
        raise HTTPException(404, "Solicitud no encontrada.")
    status = {"approval": "pending", "executing": "uncertain", "done": "accepted", "rejected": "cancelled"}
    return {"id": action_id, "status": status.get(op.status, "uncertain")}


@router.post("/api/v1/actions/{action_id}/execute")
async def execute_action(
    action_id: str, body: Approval, user=Depends(current_user), db: DB = Depends(get_db)
):
    return await execute_reviewed_action(action_id, body, user, db, kind="action")


async def execute_reviewed_action(action_id, body, user, db, *, kind):
    w = workspace_for(db, user)
    op = db.get(Operation, action_id)
    if not op or op.workspace_id != w.id or op.kind != kind:
        raise HTTPException(404, "Solicitud no encontrada.")
    if not body.confirm or op.expires <= time.time():
        raise HTTPException(400, "Confirma una solicitud vigente.")
    if op.status == "done":
        return {"ok": True}
    if op.status != "approval":
        raise HTTPException(409, "Operación pendiente de revisión. No se repetirá automáticamente.")
    try:
        a = Action.model_validate_json(op.data)
    except ValidationError:
        raise HTTPException(409, "Revisa la solicitud y el horario antes de aprobar.") from None
    if settings().restricted_calendar and a.action == "meeting" and (
        a.provider != "calendar" or not a.calendarId or body.calendarInvite is not False
    ):
        raise HTTPException(403, "Aprueba una reserva de Voz Lab sin invitación de Calendar.")
    if a.provider == "gmail" and settings().acceptance_gmail_readonly:
        raise HTTPException(403, "Esta copia de Gmail solo permite lectura.")
    if settings().acceptance_environment and a.action == "email" and (
        a.provider != "gmail" or str(a.email) != settings().acceptance_gmail_recipient
    ):
        raise HTTPException(403, "El destinatario de laboratorio debe estar confirmado.")
    target = calendar_target(a)
    revision_data = op.data
    send_invitation = invited(db, body, op, user, a, target, kind)
    if a.action == "email":
        require_mail_approval(db, body, op, user, a)
    legacy_dispatch = kind == "action" and a.action in {"email", "contact"}
    if legacy_dispatch:
        require_legacy_dispatch_open()
    required_scope = mail_scope(a.provider) if a.action == "email" else action_write_scope(a.provider)
    token = await connection_token(db, w.id, a.provider, any_scope=required_scope)
    if legacy_dispatch:
        # Refresh can commit and release the connection lock. Reacquire it before
        # claiming the operation, and reject a disconnect or change in the grant.
        grant = db.scalar(
            select(Connection)
            .where(Connection.workspace_id == w.id, Connection.provider == a.provider)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if not grant:
            raise HTTPException(403, "La conexión fue retirada.")
        tokens = unseal(grant.tokens)
        require_any_scope(grant.scopes, required_scope)
        require_any_scope(tokens.get("scope", grant.scopes), required_scope)
        if tokens.get("access_token") != token:
            raise HTTPException(409, "La conexión cambió. Revisa la solicitud.")
        if a.action == "email":
            require_mail_approval(db, body, op, user, a)
        require_legacy_dispatch_open()
    if a.action == "meeting" and not (await availability(db, w, a))["available"]:
        raise HTTPException(409, "El horario ya está ocupado. No se creó la cita.")
    if a.action == "meeting":
        if a.provider == "microsoft":
            # A token refresh during availability can commit and release the first lock.
            db.expire_all()
            if token != await connection_token(db, w.id, a.provider, any_scope=required_scope):
                raise HTTPException(409, "La conexión cambió. Revisa la solicitud.")
        # Serialize local admissions, even across distinct approval IDs. An uncertain
        # provider response retains the claim until the requested interval ends.
        db.scalar(select(Workspace.id).where(Workspace.id == w.id).with_for_update())
        starts, ends = int(a.start.timestamp()), int(a.end.timestamp())
        overlap = db.scalar(select(MeetingClaim.action_id).where(MeetingClaim.workspace_id == w.id,
                            MeetingClaim.provider == a.provider, MeetingClaim.starts < ends,
                            MeetingClaim.ends > starts).limit(1))
        if overlap:
            raise HTTPException(409, "Ya hay una reserva confirmada o en revisión para ese horario.")
        if send_invitation:
            invited(db, body, op, user, a, target, kind)
        db.add(MeetingClaim(action_id=op.id, workspace_id=w.id, provider=a.provider, starts=starts, ends=ends))
    changed = db.execute(
        update(Operation)
        .where(Operation.id == op.id, Operation.status == "approval", Operation.data == revision_data,
               Operation.expires > time.time())
        .values(status="executing")
    ).rowcount
    db.commit()
    if changed != 1:
        raise HTTPException(409, "Esta solicitud ya se está procesando.")
    headers = {"Authorization": "Bearer " + token}
    if a.action == "meeting":
        if a.provider == "calendar":
            receipt = await remote(
                "POST",
                f"https://www.googleapis.com/calendar/v3/calendars/{quote(target, safe='')}/events?sendUpdates="
                + ("all" if send_invitation else "none"),
                headers=headers,
                payload={
                    "id": hashlib.sha256(op.id.encode()).hexdigest(),
                    "summary": a.title,
                    **({"extendedProperties": {"private": {"vozLabBooking": hashlib.sha256(op.id.encode()).hexdigest()}}}
                       if kind == "google-lab-booking" else {}),
                    "description": a.message,
                    "start": {"dateTime": a.start.isoformat()},
                    "end": {"dateTime": a.end.isoformat()},
                    **({"attendees": [{"email": str(a.email)}]} if send_invitation else {}),
                    **({"visibility": "private", "reminders": {"useDefault": False, "overrides": []}}
                       if settings().restricted_calendar and not send_invitation else {}),
                },
            )
        else:
            receipt = await remote(
                "POST",
                "https://graph.microsoft.com/v1.0/me/events",
                headers=headers,
                payload={
                    "transactionId": str(uuid5(NAMESPACE_URL, op.id)),
                    "subject": a.title,
                    "body": {"contentType": "text", "content": a.message},
                    "start": {
                        "dateTime": a.start.astimezone(UTC).replace(tzinfo=None).isoformat(),
                        "timeZone": "UTC",
                    },
                    "end": {
                        "dateTime": a.end.astimezone(UTC).replace(tzinfo=None).isoformat(),
                        "timeZone": "UTC",
                    },
                    **({"attendees": [{"emailAddress": {"address": str(a.email)}, "type": "required"}]}
                       if send_invitation else {}),
                },
            )
        if not receipt.get("id") or receipt.get("status") == "cancelled" or receipt.get("isCancelled"):
            raise HTTPException(502, "El calendario no confirmó la reserva. Revisa la solicitud antes de repetir.")
    elif a.action == "email":
        if a.provider == "gmail":
            msg = EmailMessage()
            msg["To"] = str(a.email)
            msg["Subject"] = a.title
            msg.set_content(a.message)
            receipt = await remote(
                "POST",
                "https://gmail.googleapis.com/gmail/v1/users/me/messages/send",
                headers=headers,
                payload={"raw": base64.urlsafe_b64encode(msg.as_bytes()).decode()},
            )
            if not receipt.get("id"):
                raise HTTPException(502, "Gmail no confirmó el envío. Revisa la solicitud antes de repetir.")
        else:
            await remote(
                "POST",
                "https://graph.microsoft.com/v1.0/me/sendMail",
                headers=headers,
                payload={
                    "message": {
                        "subject": a.title,
                        "body": {"contentType": "text", "content": a.message},
                        "toRecipients": [{"emailAddress": {"address": str(a.email)}}],
                    }
                },
            )
    elif a.action == "contact":
        await remote(
            "POST",
            "https://api.hubapi.com/crm/v3/objects/contacts",
            headers=headers,
            payload={"properties": {"email": str(a.email), "firstname": a.name}},
        )
    op.status = "done"
    db.commit()
    if kind == "google-lab-booking":
        return {"ok": True, "eventId": receipt["id"]}
    return {"ok": True}


@router.delete("/api/v1/actions/{action_id}")
def reject_action(action_id: str, user=Depends(current_user), db: DB = Depends(get_db)):
    w = workspace_for(db, user)
    op = db.get(Operation, action_id)
    if not op or op.workspace_id != w.id or op.kind != "action":
        raise HTTPException(404, "Solicitud no encontrada.")
    if op.status != "approval":
        raise HTTPException(409, "Esta operación ya se procesó o requiere revisión.")
    changed = db.execute(update(Operation).where(Operation.id == op.id, Operation.status == "approval")
                         .values(status="rejected")).rowcount
    if changed != 1:
        raise HTTPException(409, "La operación ya está en curso.")
    db.commit()
    return {"ok": True}
