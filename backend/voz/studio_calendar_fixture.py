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

from .calendar_booking import (
    Booking,
    BookingPayload,
    BookingReceipt,
    CalendarBookingAdapter,
    Rejected,
    Reserved,
    Uncertain,
)
from .config import settings
from .db import Operation, get_db
from .security import current_user, digest, workspace_for
from .studio_receipts import ReviewState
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
    reschedule: bool = False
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
    available = fixture_adapter(db).available(w.id, resource)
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
        "actor": user.id, "grant": grant_identity(grant), "bookingContract": 1,
    }
    fingerprint = review_digest(proposal_id, w.id, review)
    review["digest"] = fingerprint
    row = Operation(id=proposal_id, workspace_id=w.id, kind=PROPOSAL, data=json.dumps(review), expires=expires)
    db.add(row)
    db.commit()
    return {"id": row.id, "fixture": True, "payload": payload, "digest": fingerprint, "expires": expires}


def review_digest(proposal_id, workspace_id, review):
    binding = {key: review.get(key) for key in ("payload", "expires", "generation", "actor", "grant")}
    if "bookingContract" in review:
        binding["bookingContract"] = review["bookingContract"]
    return digest(json.dumps({"proposalId": proposal_id, "workspace": workspace_id, **binding}, sort_keys=True))


def fixture_receipt(receipt: BookingReceipt) -> dict:
    return {"fixture": True, "eventId": receipt.eventId, "chargeCents": 0}


class LocalCalendarFixture:
    def __init__(self, db: Session):
        self.db = db

    def available(self, workspace_id: str, resource: str) -> tuple[datetime, ...]:
        return tuple(slot for slot in slots() if not self.db.get(Operation, slot_key(workspace_id, resource, slot)))

    def reserve(self, booking: Booking) -> Reserved | Rejected | Uncertain:
        payload = booking.payload
        key = slot_key(booking.workspace_id, payload.resource, payload.start)
        if self.db.get(Operation, key):
            return Rejected(409)
        receipt = BookingReceipt(
            eventId=booking.event_id, operationId=booking.operation_id,
            resource=payload.resource, payloadDigest=booking.payload_digest,
        )
        self.db.add(Operation(id=key, workspace_id=booking.workspace_id, kind=EVENT, status="done",
                              data=json.dumps({
                                  "receipt": receipt.model_dump(), "payload": payload.model_dump(mode="json"),
                                  "proposalId": booking.operation_id,
                              })))
        return Reserved(receipt)

    def reconcile(self, booking: Booking) -> Reserved | Uncertain:
        payload = booking.payload
        row = self.db.get(Operation, slot_key(booking.workspace_id, payload.resource, payload.start))
        if not row or row.kind != EVENT or row.status != "done" or row.workspace_id != booking.workspace_id:
            return Uncertain()
        try:
            evidence = json.loads(row.data)
            if evidence.get("proposalId") != booking.operation_id:
                return Uncertain()
            if BookingPayload.model_validate(evidence.get("payload")) != payload:
                return Uncertain()
            receipt = BookingReceipt.model_validate(evidence.get("receipt"))
        except (ValueError, TypeError):
            return Uncertain()
        return Reserved(receipt) if receipt.matches(booking) else Uncertain()


def fixture_adapter(db: Session) -> CalendarBookingAdapter:
    return LocalCalendarFixture(db)


def confirmed_receipt(db, w, row, review):
    if "bookingContract" in review and review.get("digest") != review_digest(row.id, w.id, review):
        return None
    booking = Booking(row.id, w.id, BookingPayload.model_validate(review["payload"]))
    result = fixture_adapter(db).reconcile(booking)
    if isinstance(result, Reserved) and result.receipt.matches(booking):
        return fixture_receipt(result.receipt)
    if "bookingContract" in review:
        historical = db.scalars(select(Operation).where(
            Operation.workspace_id == w.id, Operation.kind == EVENT, Operation.status == "moved",
        ))
        for event in historical:
            evidence = json.loads(event.data)
            if evidence.get("proposalId") != row.id:
                continue
            receipt = BookingReceipt.model_validate(evidence["receipt"])
            if receipt.matches(booking):
                return fixture_receipt(receipt)
    # Pre-contract receipts retained an opaque ID and their binding in the event row.
    if "bookingContract" in review:
        return None
    key = slot_key(w.id, booking.payload.resource, booking.payload.start)
    event = db.get(Operation, key)
    if not event or event.kind != EVENT or event.status != "done" or event.workspace_id != w.id:
        return None
    evidence = json.loads(event.data)
    receipt = evidence.get("receipt", {})
    if (evidence.get("proposalId") != row.id or evidence.get("payload") != review["payload"]
            or not isinstance(receipt, dict) or set(receipt) != {"fixture", "chargeCents", "eventId"}
            or receipt["fixture"] is not True or receipt["chargeCents"] != 0
            or (row.status == "done" and receipt != review.get("receipt"))):
        return None
    try:
        UUID(receipt["eventId"])
    except (ValueError, TypeError, AttributeError):
        return None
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
    result = {"status": row.status, "receipt": None}
    if row.status in ("done", "uncertain"):
        receipt = confirmed_receipt(db, w, row, review)
        return {"status": "done" if receipt else "uncertain", "receipt": receipt}
    if row.status == "pending":
        grant = write_grant(w.id, payload["resource"])
        if not grant or review.get("grant") != grant_identity(grant) or review.get("generation") != GENERATION:
            result["status"] = "revoked"
        elif row.expires <= time.time():
            result["status"] = "expired"
        elif payload["baseVersion"] != draft_version(w):
            result["status"] = "stale"
    return result


class CalendarReceiptSummary(BaseModel):
    fixture: Literal[True]
    eventId: str
    chargeCents: Literal[0]


class CalendarStatus(BaseModel):
    status: ReviewState | Literal["done"]
    receipt: CalendarReceiptSummary | None


@router.get("/proposals/{proposal_id}", response_model=CalendarStatus)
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
        if receipt := confirmed_receipt(db, w, row, review):
            return receipt
        raise fixture_error(503, "outcome_uncertain", "Resultado incierto. Consulta el estado de la operación.")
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
        if row.status == "done" and (receipt := confirmed_receipt(db, w, row, json.loads(row.data))):
            return receipt
        raise fixture_error(409, "operation_closed", "Consulta el resultado de la operación existente.")
    booking = Booking(row.id, w.id, BookingPayload.model_validate(payload))
    try:
        adapter = fixture_adapter(db)
        outcome = adapter.reserve(booking)
        if isinstance(outcome, Reserved) and outcome.receipt.matches(booking):
            evidence = adapter.reconcile(booking)
            if isinstance(evidence, Reserved) and evidence.receipt.matches(booking):
                row.status = "done"
                db.commit()
                return fixture_receipt(evidence.receipt)
        if isinstance(outcome, Rejected):
            row.status = "rejected"
            db.commit()
            raise fixture_error(
                outcome.status, "adapter_rejected", "El adaptador rechazó la cita de prueba. Revisa una nueva propuesta.",
                retry_after=outcome.retry_after,
            )
        # Reserve an uncertain slot even when the fixture returned no evidence.
        key = slot_key(w.id, payload["resource"], start)
        if not db.get(Operation, key):
            db.add(Operation(id=key, workspace_id=w.id, kind=EVENT, status="uncertain",
                             data=json.dumps({"proposalId": row.id})))
        row.status = "uncertain"
        db.commit()
        raise fixture_error(503, "outcome_uncertain", "Resultado incierto. Consulta el estado de la operación.")
    except IntegrityError:
        db.rollback()
        refreshed = db.get(Operation, str(proposal_id))
        if refreshed and refreshed.status == "done" and (
            receipt := confirmed_receipt(db, w, refreshed, json.loads(refreshed.data))
        ):
            return receipt
        raise fixture_error(409, "slot_unavailable", "El intervalo simulado ya no está disponible.") from None
