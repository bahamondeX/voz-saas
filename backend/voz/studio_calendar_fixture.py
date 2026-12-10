"""Local-only Calendar contract fixture. All effects are rows in the disposable VOZ database."""

import json
import time
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, TypeAdapter, ValidationError
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .config import settings
from .db import Operation, get_db
from .security import current_user, digest, workspace_for
from .workspaces import draft_version, lock_draft

PREFIX = "/api/v1/studio/fixtures/calendar"
RESOURCE = "calendar-fixture"
CALENDARS = {RESOURCE: "Calendario de prueba", "calendar-overflow": "Calendario de apoyo"}
CalendarId = Literal["calendar-fixture", "calendar-overflow"]
WriteField = Literal["start", "end", "timezone", "summary"]
WRITE_FIELDS = frozenset({"start", "end", "timezone", "summary"})
PROPOSAL = "studio-calendar-fixture-proposal"
EVENT = "studio-calendar-fixture-event"
TTL = 300
# A restarted local fixture cannot reuse an outstanding confirmation from an earlier run.
GENERATION = uuid4().hex


def enabled():
    if not settings().calendar_fixture_enabled:
        raise HTTPException(404, "Laboratorio no disponible.")


router = APIRouter(prefix=PREFIX, dependencies=[Depends(enabled)])


class Grant(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    revision: str = Field(min_length=1, max_length=80)
    availability: bool = False
    create: bool = False
    fields: list[WriteField] = Field(default_factory=list, max_length=4)


GRANTS = TypeAdapter(dict[str, dict[CalendarId, Grant]])


def grants_for(workspace_id):
    try:
        return GRANTS.validate_json(settings().studio_calendar_fixture_grants).get(workspace_id, {})
    except ValidationError:
        return {}


def write_grant(workspace_id, resource):
    grant = grants_for(workspace_id).get(resource)
    if grant and grant.create and WRITE_FIELDS <= set(grant.fields):
        return grant
    return None


def grant_identity(grant):
    return {"revision": grant.revision, "fields": sorted(grant.fields)}


def fixture_error(status, code, message, *, retry_after=None):
    headers = {"X-VOZ-Calendar-Code": code}
    if retry_after is not None:
        headers["Retry-After"] = str(retry_after)
    return HTTPException(status, message, headers=headers)


class FixtureRejected(Exception):
    """A definitive fixture rejection before creating a simulated event."""

    def __init__(self, status: Literal[403, 409, 429]):
        self.status = status
        super().__init__(status)


class Appointment(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    resource: CalendarId
    start: AwareDatetime
    timezone: str = Field(min_length=1, max_length=80)
    summary: str = Field(min_length=1, max_length=120)
    baseVersion: int = Field(ge=0)


class Confirmation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    digest: str = Field(pattern=r"^[a-f0-9]{64}$")


def slots():
    tomorrow = datetime.now(UTC).replace(hour=15, minute=0, second=0, microsecond=0) + timedelta(days=1)
    return [tomorrow + timedelta(minutes=i) for i in (0, 30, 60)]


def slot_key(workspace_id, resource, start):
    suffix = "" if resource == RESOURCE else resource + ":"
    return f"{workspace_id}:studio-fixture:{suffix}{int(start.timestamp())}"


@router.get("/calendars")
def calendars(user=Depends(current_user), db: Session = Depends(get_db)):
    w = workspace_for(db, user)
    grants = grants_for(w.id)
    return {"calendars": [
        {"id": resource, "name": name, "availability": grant.availability,
         "create": grant.create and WRITE_FIELDS <= set(grant.fields)}
        for resource, name in CALENDARS.items()
        if (grant := grants.get(resource)) and (grant.availability or grant.create)
    ]}


@router.get("/availability")
def availability(resource: CalendarId = RESOURCE, user=Depends(current_user), db: Session = Depends(get_db)):
    w = workspace_for(db, user)
    grant = grants_for(w.id).get(resource)
    if not grant or not grant.availability:
        raise fixture_error(403, "availability_denied", "La lectura de este calendario no está autorizada.")
    available = [slot for slot in slots() if not db.get(Operation, slot_key(w.id, resource, slot))]
    return {"fixture": True, "resource": resource, "durationMinutes": 30, "slots": available}


@router.post("/proposals", status_code=201)
def propose(body: Appointment, user=Depends(current_user), db: Session = Depends(get_db)):
    w = lock_draft(db, user)
    grant = write_grant(w.id, body.resource)
    if not grant:
        raise fixture_error(403, "create_denied", "La creación y los campos no están autorizados en este calendario.")
    if draft_version(w) != body.baseVersion:
        raise HTTPException(409, "Revisa la versión guardada del borrador.")
    try:
        zone = ZoneInfo(body.timezone)
    except (ZoneInfoNotFoundError, ValueError):
        raise HTTPException(422, "Usa una zona horaria IANA válida.") from None
    start = body.start.astimezone(UTC)
    if start not in slots() or db.get(Operation, slot_key(w.id, body.resource, start)):
        raise fixture_error(409, "slot_unavailable", "El intervalo simulado ya no está disponible.")
    payload = {
        "resource": body.resource,
        "summary": body.summary,
        "start": start.astimezone(zone).isoformat(),
        "end": (start + timedelta(minutes=30)).astimezone(zone).isoformat(),
        "timezone": zone.key,
        "baseVersion": body.baseVersion,
    }
    proposal_id = str(uuid4())
    expires = int(time.time()) + TTL
    review = {
        "payload": payload, "expires": expires, "generation": GENERATION,
        "actor": user.id, "grant": grant_identity(grant),
    }
    fingerprint = review_digest(proposal_id, w.id, review)
    review["digest"] = fingerprint
    row = Operation(id=proposal_id, workspace_id=w.id, kind=PROPOSAL, data=json.dumps(review), expires=expires)
    db.add(row)
    db.commit()
    return {"id": row.id, "fixture": True, "payload": payload, "digest": fingerprint, "expires": expires}


def review_digest(proposal_id, workspace_id, review):
    binding = {key: review.get(key) for key in ("payload", "expires", "generation", "actor", "grant")}
    return digest(json.dumps({"proposalId": proposal_id, "workspace": workspace_id, **binding}, sort_keys=True))


def fake_calendar_write(db, workspace_id, start, payload, proposal_id):
    key = slot_key(workspace_id, payload["resource"], start)
    if db.get(Operation, key):
        raise FixtureRejected(409)
    receipt = {"fixture": True, "eventId": str(uuid4()), "chargeCents": 0}
    db.add(Operation(id=key, workspace_id=workspace_id, kind=EVENT, status="done",
                     data=json.dumps({"receipt": receipt, "payload": payload, "proposalId": proposal_id})))
    return receipt


def proposal_for(db, workspace_id, actor_id, proposal_id, *, lock=False):
    query = select(Operation).where(
        Operation.id == str(proposal_id), Operation.workspace_id == workspace_id, Operation.kind == PROPOSAL,
    )
    row = db.scalar(query.with_for_update() if lock else query)
    if not row or json.loads(row.data).get("actor") not in (None, actor_id):
        raise fixture_error(404, "proposal_not_found", "Propuesta simulada no encontrada.")
    return row


def status_view(db, w, row):
    review = json.loads(row.data)
    payload = review["payload"]
    result = {"status": row.status, "receipt": review.get("receipt")}
    if row.status == "uncertain":
        start = datetime.fromisoformat(payload["start"])
        event_row = db.get(Operation, slot_key(w.id, payload["resource"], start))
        if event_row and event_row.kind == EVENT:
            evidence = json.loads(event_row.data)
            if evidence.get("proposalId") == row.id and evidence.get("receipt"):
                return {"status": "done", "receipt": evidence["receipt"]}
    if row.status == "pending":
        grant = write_grant(w.id, payload["resource"])
        if not grant or review.get("grant") != grant_identity(grant) or review.get("generation") != GENERATION:
            result["status"] = "revoked"
        elif row.expires <= time.time():
            result["status"] = "expired"
        elif payload["baseVersion"] != draft_version(w):
            result["status"] = "stale"
    return result


@router.get("/proposals/{proposal_id}")
def status(proposal_id: UUID, user=Depends(current_user), db: Session = Depends(get_db)):
    w = workspace_for(db, user)
    return status_view(db, w, proposal_for(db, w.id, user.id, proposal_id))


@router.post("/proposals/{proposal_id}/cancel")
def cancel(proposal_id: UUID, user=Depends(current_user), db: Session = Depends(get_db)):
    w = lock_draft(db, user)
    row = proposal_for(db, w.id, user.id, proposal_id, lock=True)
    changed = db.execute(update(Operation).where(
        Operation.id == row.id, Operation.status == "pending",
    ).values(status="cancelled")).rowcount
    if changed == 0:
        db.refresh(row)
        if row.status != "cancelled":
            raise fixture_error(409, "operation_closed", "Consulta el resultado de la operación existente.")
    db.commit()
    return {"status": "cancelled"}


@router.post("/proposals/{proposal_id}/confirm")
def confirm(proposal_id: UUID, body: Confirmation, user=Depends(current_user), db: Session = Depends(get_db)):
    w = lock_draft(db, user)
    row = proposal_for(db, w.id, user.id, proposal_id, lock=True)
    review = json.loads(row.data)
    if body.digest != review["digest"]:
        raise fixture_error(409, "review_mismatch", "La confirmación no coincide con la propuesta.")
    if row.status == "done":
        return review["receipt"]
    if row.status != "pending":
        raise fixture_error(409, "operation_closed", "Consulta el resultado de la operación existente.")
    payload = review["payload"]
    if review.get("generation") != GENERATION:
        raise fixture_error(409, "review_revoked", "El laboratorio se reinició. Revisa de nuevo la cita.")
    grant = write_grant(w.id, payload["resource"])
    if not grant or review.get("grant") != grant_identity(grant):
        raise fixture_error(403, "create_revoked", "La autorización de la cita cambió. Revisa de nuevo la cita.")
    if body.digest != review_digest(row.id, w.id, review):
        raise fixture_error(409, "review_mismatch", "La confirmación no coincide con la propuesta.")
    if row.expires <= time.time() or payload["baseVersion"] != draft_version(w):
        raise fixture_error(409, "review_stale", "La autorización simulada venció o cambió el borrador.")
    start = datetime.fromisoformat(payload["start"])
    if start not in slots() or db.get(Operation, slot_key(w.id, payload["resource"], start)):
        raise fixture_error(409, "slot_unavailable", "El intervalo simulado ya no está disponible.")
    claimed = db.execute(update(Operation).where(
        Operation.id == row.id, Operation.status == "pending",
    ).values(status="sent")).rowcount
    if not claimed:
        db.refresh(row)
        if row.status == "done":
            return json.loads(row.data)["receipt"]
        raise fixture_error(409, "operation_closed", "Consulta el resultado de la operación existente.")
    try:
        receipt = fake_calendar_write(db, w.id, start, payload, row.id)
        row.data = json.dumps({**review, "receipt": receipt})
        row.status = "done"
        db.commit()
    except FixtureRejected as error:
        row.status = "rejected"
        db.commit()
        raise fixture_error(
            error.status, "adapter_rejected", "El adaptador rechazó la cita de prueba. Revisa una nueva propuesta.",
            retry_after=30 if error.status == 429 else None,
        ) from None
    except TimeoutError:
        # The fixture may have staged its effect before losing the acknowledgement.
        # Keep any evidence, or reserve the slot without a receipt if no effect is known.
        key = slot_key(w.id, payload["resource"], start)
        event_staged = any(isinstance(entry, Operation) and entry.id == key for entry in db.new)
        if not event_staged and not db.get(Operation, key):
            db.add(Operation(id=key, workspace_id=w.id, kind=EVENT, status="uncertain",
                             data=json.dumps({"proposalId": row.id})))
        row.status = "uncertain"
        db.commit()
        raise fixture_error(503, "outcome_uncertain", "Resultado incierto. Consulta el estado de la operación.") from None
    except IntegrityError:
        db.rollback()
        refreshed = db.get(Operation, str(proposal_id))
        if refreshed and refreshed.status == "done":
            return json.loads(refreshed.data)["receipt"]
        raise fixture_error(409, "slot_unavailable", "El intervalo simulado ya no está disponible.") from None
    return receipt
