"""Voice proposals for moving an explicitly selected local Calendar event."""

import json
import time
from datetime import UTC, datetime
from typing import Literal
from uuid import NAMESPACE_URL, uuid5
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from sqlalchemy import select

from . import studio_calendar_fixture as calendar
from .calendar_booking import Booking, BookingPayload, BookingReceipt
from .db import Operation, PreviewSession, SessionLocal, User, get_db
from .security import current_user, digest, workspace_for
from .workspaces import draft_version, lock_draft, simulated_providers

router = APIRouter(prefix="/api/v1/agent/preview")
TOOL = "proponer_reprogramacion_calendar"
KIND = "studio-calendar-voice-move"


class Move(BaseModel):
    model_config = ConfigDict(extra="forbid")
    start: AwareDatetime
    timezone: str = Field(min_length=1, max_length=80)


class Confirmation(calendar.Confirmation):
    confirm: Literal[True]


def available(db):
    url = db.get_bind().url
    from .config import settings
    return (settings().calendar_fixture_enabled and url.get_backend_name() == "postgresql"
            and url.host in ("127.0.0.1", "::1") and url.database == "voz_platform_test")


def require_fixture(db):
    if not available(db):
        raise HTTPException(404, "Laboratorio no disponible.")


def grant_for(workspace_id, resource):
    grant = calendar.grants_for(workspace_id).get(resource)
    if not grant or not grant.availability or not grant.reschedule or not {"start", "end", "timezone"} <= set(grant.fields):
        raise HTTPException(403, "El calendario no permite reprogramar esta cita.")
    return calendar.grant_identity(grant)


def choices(db, workspace_id, actor):
    uncertain = {
        json.loads(row.data)["source"] for row in db.scalars(select(Operation).where(
            Operation.kind == KIND, Operation.workspace_id == workspace_id, Operation.status == "uncertain",
        ))
    }
    events = db.scalars(select(Operation).where(
        Operation.kind == calendar.EVENT, Operation.workspace_id == workspace_id, Operation.status == "done",
    ).order_by(Operation.id))
    for row in events:
        if row.id in uncertain:
            continue
        evidence = json.loads(row.data)
        original = db.get(Operation, evidence.get("ownerProposal", evidence["proposalId"]))
        if original is None or original.kind != calendar.PROPOSAL or json.loads(original.data).get("actor") != actor:
            continue
        payload = evidence["payload"]
        if datetime.fromisoformat(payload["start"]) <= datetime.now(UTC):
            continue
        try:
            grant = grant_for(workspace_id, payload["resource"])
            receipt = BookingReceipt.model_validate(evidence["receipt"])
        except (HTTPException, ValueError):
            continue
        yield row, payload, receipt, grant


@router.get("/calendar-events")
def list_events(user=Depends(current_user), db=Depends(get_db), simulation=Depends(simulated_providers)):
    if not simulation:
        raise HTTPException(404, "Laboratorio no disponible.")
    require_fixture(db)
    workspace = workspace_for(db, user)
    return {"events": [
        {"eventId": receipt.eventId, "revision": digest(row.data), **payload}
        for row, payload, receipt, _ in choices(db, workspace.id, user.id)
    ], "slots": calendar.slots()}


def selected_event(db, workspace_id, actor, selection):
    require_fixture(db)
    for row, payload, receipt, grant in choices(db, workspace_id, actor):
        if receipt.eventId == str(selection.eventId) and digest(row.data) == selection.revision:
            return row, payload, receipt, grant
    raise HTTPException(409, "La cita cambió o su permiso ya no está disponible.")


def attach(config, plan):
    if not plan.calendar_move:
        return
    prompt = config["conversation_config"]["agent"]["prompt"]
    prompt["prompt"] += (" Puedes preparar un cambio de horario para la cita ficticia elegida. "
                         "Solicita el inicio con zona horaria. La aprobación ocurre en la interfaz.")
    prompt.setdefault("tools", []).append({
        "type": "client", "name": TOOL, "description": "Prepara un cambio para revisión, sin modificar la cita.",
        "expects_response": True, "response_timeout_secs": 10,
        "parameters": {"type": "object", "required": ["start", "timezone"], "properties": {
            "start": {"type": "string", "description": "Inicio RFC3339 con offset"},
            "timezone": {"type": "string", "description": "Zona IANA"},
        }},
    })


def operation_id(session_id):
    return str(uuid5(NAMESPACE_URL, f"voz/calendar-move/{session_id}"))


def session_plan(db, session_id, workspace, actor, *, active=False):
    from .preview import PreviewPlan

    row = db.get(PreviewSession, session_id, populate_existing=True, with_for_update=active)
    if row is None or row.workspace_id != workspace.id:
        raise HTTPException(404, "Prueba no disponible.")
    plan = PreviewPlan.model_validate_json(row.plan)
    if not plan.calendar_move or plan.calendar_move_actor != actor:
        raise HTTPException(404, "Prueba no disponible.")
    if plan.revision != draft_version(workspace) or (
        active and (row.status != "started" or not row.started or row.started + row.max_seconds <= time.time())
    ):
        raise HTTPException(409, "La prueba terminó o cambió el borrador.")
    return plan


def dispatch(session_id, parameters):
    from .preview import PreviewPlan

    move = Move.model_validate(parameters)
    try:
        zone = ZoneInfo(move.timezone)
    except (ValueError, ZoneInfoNotFoundError):
        raise HTTPException(422, "Usa una zona horaria IANA válida.") from None
    if move.start.utcoffset() != move.start.astimezone(zone).utcoffset():
        raise HTTPException(422, "El offset no coincide con la zona horaria.")
    with SessionLocal.begin() as db:
        row = db.get(PreviewSession, session_id)
        if not row:
            raise HTTPException(404, "Prueba no disponible.")
        actor = PreviewPlan.model_validate_json(row.plan).calendar_move_actor
        user = db.get(User, actor) if actor else None
        if not user:
            raise HTTPException(404, "Prueba no disponible.")
        workspace = lock_draft(db, user)
        plan = session_plan(db, session_id, workspace, user.id, active=True)
        old, before, receipt, grant = selected_event(db, workspace.id, user.id, plan.calendar_move)
        start = move.start.astimezone(zone)
        end = (start.astimezone(UTC) + (
            datetime.fromisoformat(before["end"]) - datetime.fromisoformat(before["start"])
        )).astimezone(zone)
        if start not in calendar.slots() or db.get(Operation, calendar.slot_key(workspace.id, before["resource"], start)):
            raise HTTPException(409, "El horario de prueba no está disponible.")
        key = operation_id(session_id)
        if db.get(Operation, key):
            raise HTTPException(409, "La prueba ya tiene una propuesta.")
        expires = int(time.time()) + calendar.TTL
        proposal = {
            "session": session_id, "workspace": workspace.id, "actor": user.id, "revision": plan.revision,
            "eventId": receipt.eventId, "source": old.id, "eventRevision": digest(old.data), "grant": grant,
            "before": before, "after": {**before, "start": start.isoformat(), "end": end.isoformat(),
                                        "timezone": zone.key}, "expires": expires,
        }
        db.add(Operation(id=key, workspace_id=workspace.id, kind=KIND, status="pending",
                         expires=expires, data=json.dumps(proposal, sort_keys=True)))
    return {"detail": "Cambio preparado para revisión. La cita sigue en su horario original."}


def mock_transport():
    return httpx.MockTransport(lambda _: httpx.Response(204))


def patch_event(proposal, transport):
    if not isinstance(transport, httpx.MockTransport):
        raise TypeError("Calendar fixture requires MockTransport.")
    after = proposal["after"]
    url = httpx.URL("https://www.googleapis.com").copy_with(
        path=f'/calendar/v3/calendars/{after["resource"]}/events/{proposal["eventId"]}',
        params={"sendUpdates": "none"},
    )
    with httpx.Client(transport=transport, trust_env=False, follow_redirects=False) as client:
        client.patch(url, headers={"If-Match": '"' + proposal["eventRevision"] + '"'}, json={
            name: {"dateTime": after[name], "timeZone": after["timezone"]} for name in ("start", "end")
        }).raise_for_status()


def get_proposal(db, workspace, user, session_id):
    require_fixture(db)
    row = db.get(Operation, operation_id(session_id))
    if not row or row.kind != KIND or row.workspace_id != workspace.id:
        raise HTTPException(404, "Propuesta no disponible.")
    proposal = json.loads(row.data)
    if proposal["actor"] != user.id:
        raise HTTPException(404, "Propuesta no disponible.")
    return row, proposal


def review_view(row, proposal):
    status = "expired" if row.status == "pending" and row.expires <= time.time() else row.status
    result = {"fixture": True, "status": status, "operationId": row.id}
    if status in ("pending", "done"):
        result.update(eventId=proposal["eventId"], before=proposal["before"], after=proposal["after"],
                      digest=digest(row.data), expires=proposal["expires"])
    return result


@router.get("/{session_id}/calendar-move")
def review(session_id: str, user=Depends(current_user), db=Depends(get_db)):
    workspace = workspace_for(db, user)
    row, proposal = get_proposal(db, workspace, user, session_id)
    if row.status == "pending":
        plan = session_plan(db, session_id, workspace, user.id)
        selected_event(db, workspace.id, user.id, plan.calendar_move)
    return review_view(row, proposal)


@router.post("/{session_id}/calendar-move/cancel")
def cancel(session_id: str, user=Depends(current_user), db=Depends(get_db)):
    workspace = lock_draft(db, user)
    row, proposal = get_proposal(db, workspace, user, session_id)
    if row.status not in {"pending", "cancelled"}:
        raise HTTPException(409, "Consulta el estado de la propuesta.")
    row.status = "cancelled"
    db.commit()
    return review_view(row, proposal)


@router.post("/{session_id}/calendar-move/confirm")
def confirm(session_id: str, body: Confirmation, user=Depends(current_user),
            db=Depends(get_db), transport=Depends(mock_transport)):
    workspace = lock_draft(db, user)
    row, proposal = get_proposal(db, workspace, user, session_id)
    if digest(row.data) != body.digest:
        raise HTTPException(409, "Cambió la propuesta.")
    if row.status == "done":
        return review_view(row, proposal)
    if row.status != "pending" or row.expires <= time.time():
        raise HTTPException(409, "Consulta el estado de la propuesta.")
    plan = session_plan(db, session_id, workspace, user.id)
    old, _, receipt, grant = selected_event(db, workspace.id, user.id, plan.calendar_move)
    if old.id != proposal["source"] or grant != proposal["grant"]:
        raise HTTPException(409, "Cambió la cita o el permiso.")
    after = BookingPayload.model_validate(proposal["after"])
    key = calendar.slot_key(workspace.id, after.resource, after.start)
    if after.start not in calendar.slots() or db.get(Operation, key):
        raise HTTPException(409, "El horario de prueba no está disponible.")
    # The intercepted request is synchronous and cannot reach Google. Preserve the
    # original slot on uncertain outcomes, and keep the attempted move terminal.
    try:
        patch_event(proposal, transport)
    except (httpx.HTTPError, TypeError):
        row.status = "uncertain"
        db.add(Operation(id=key, workspace_id=workspace.id, kind=calendar.EVENT, status="uncertain",
                         data=json.dumps({"proposalId": row.id})))
        db.commit()
        raise HTTPException(503, "Resultado incierto. Consulta el recibo sin reintentar.") from None
    evidence = json.loads(old.data)
    booking = Booking(row.id, workspace.id, after)
    moved = BookingReceipt(eventId=receipt.eventId, operationId=row.id,
                           resource=after.resource, payloadDigest=booking.payload_digest)
    db.add(Operation(id="calendar-history:" + row.id, workspace_id=workspace.id,
                     kind=calendar.EVENT, status="moved", data=old.data))
    db.delete(old)
    db.add(Operation(id=key, workspace_id=workspace.id, kind=calendar.EVENT, status="done",
                     data=json.dumps({"receipt": moved.model_dump(), "payload": after.model_dump(mode="json"),
                                      "proposalId": row.id,
                                      "ownerProposal": evidence.get("ownerProposal", evidence["proposalId"])})))
    row.status = "done"
    db.commit()
    return review_view(row, proposal)
