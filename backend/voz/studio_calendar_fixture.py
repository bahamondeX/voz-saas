"""Local-only Calendar contract fixture. All effects are rows in the disposable VOZ database."""

import json
import time
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .config import settings
from .db import Operation, get_db
from .security import current_user, digest, workspace_for
from .workspaces import draft_version, lock_draft

PREFIX = "/api/v1/studio/fixtures/calendar"
RESOURCE = "calendar-fixture"
PROPOSAL = "studio-calendar-fixture-proposal"
EVENT = "studio-calendar-fixture-event"
TTL = 300


def enabled():
    config = settings()
    if not config.studio_calendar_fixture or config.environment != "development" or config.acceptance_environment:
        raise HTTPException(404, "Laboratorio no disponible.")


router = APIRouter(prefix=PREFIX, dependencies=[Depends(enabled)])


class Appointment(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    resource: Literal["calendar-fixture"]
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


def slot_key(workspace_id, start):
    return f"{workspace_id}:studio-fixture:{int(start.timestamp())}"


@router.get("/availability")
def availability(user=Depends(current_user), db: Session = Depends(get_db)):
    w = workspace_for(db, user)
    available = [slot for slot in slots() if not db.get(Operation, slot_key(w.id, slot))]
    return {"fixture": True, "resource": RESOURCE, "durationMinutes": 30, "slots": available}


@router.post("/proposals", status_code=201)
def propose(body: Appointment, user=Depends(current_user), db: Session = Depends(get_db)):
    w = lock_draft(db, user)
    if draft_version(w) != body.baseVersion:
        raise HTTPException(409, "Revisa la versión guardada del borrador.")
    try:
        zone = ZoneInfo(body.timezone)
    except (ZoneInfoNotFoundError, ValueError):
        raise HTTPException(422, "Usa una zona horaria IANA válida.") from None
    start = body.start.astimezone(UTC)
    if start not in slots() or db.get(Operation, slot_key(w.id, start)):
        raise HTTPException(409, "El intervalo simulado ya no está disponible.")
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
    fingerprint = digest(json.dumps({
        "proposalId": proposal_id, "payload": payload, "workspace": w.id, "expires": expires,
    }, sort_keys=True))
    review = {"payload": payload, "digest": fingerprint, "expires": expires}
    row = Operation(id=proposal_id, workspace_id=w.id, kind=PROPOSAL, data=json.dumps(review), expires=expires)
    db.add(row)
    db.commit()
    return {"id": row.id, "fixture": True, **review}


def fake_calendar_write(db, workspace_id, start, payload):
    key = slot_key(workspace_id, start)
    if db.get(Operation, key):
        raise HTTPException(409, "El intervalo simulado ya no está disponible.")
    receipt = {"fixture": True, "eventId": str(uuid4()), "chargeCents": 0}
    db.add(Operation(id=key, workspace_id=workspace_id, kind=EVENT, status="done",
                     data=json.dumps({"receipt": receipt, "payload": payload})))
    return receipt


@router.post("/proposals/{proposal_id}/confirm")
def confirm(proposal_id: UUID, body: Confirmation, user=Depends(current_user), db: Session = Depends(get_db)):
    w = lock_draft(db, user)
    row = db.scalar(select(Operation).where(
        Operation.id == str(proposal_id), Operation.workspace_id == w.id, Operation.kind == PROPOSAL,
    ).with_for_update())
    if not row:
        raise HTTPException(404, "Propuesta simulada no encontrada.")
    review = json.loads(row.data)
    if body.digest != review["digest"]:
        raise HTTPException(409, "La confirmación no coincide con la propuesta.")
    if row.status == "done":
        return review["receipt"]
    payload = review["payload"]
    if row.expires <= time.time() or payload["baseVersion"] != draft_version(w):
        raise HTTPException(409, "La autorización simulada venció o cambió el borrador.")
    start = datetime.fromisoformat(payload["start"])
    if start not in slots():
        raise HTTPException(409, "El intervalo simulado ya no está disponible.")
    receipt = fake_calendar_write(db, w.id, start, payload)
    row.data = json.dumps({**review, "receipt": receipt})
    row.status = "done"
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        refreshed = db.get(Operation, str(proposal_id))
        if refreshed and refreshed.status == "done":
            return json.loads(refreshed.data)["receipt"]
        raise HTTPException(409, "El intervalo simulado ya no está disponible.") from None
    return receipt
