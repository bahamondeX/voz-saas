"""Authorized Zendesk ticket selection and private notes on a local PostgreSQL copy."""

import json
import time
from dataclasses import dataclass
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictBool, TypeAdapter, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import settings
from .db import Operation, Workspace, get_db
from .security import current_user, digest, seal, unseal, workspace_for
from .studio_drive_fixture import issue, verify, words
from .studio_receipts import ReceiptSummary

PREFIX = "/api/v1/studio/fixtures/zendesk"
router = APIRouter(prefix=PREFIX)
REVIEW = "zendesk-fixture-review"
COPY = "zendesk-fixture-copy"
MISSING = "Ticket o revisión de laboratorio no disponible."


@dataclass(frozen=True)
class Ticket:
    id: int
    reference: str
    subject: str
    context: str
    revision: str


TICKETS = {
    "taller": (
        Ticket(1101, "LAB-TALLER-1", "Seguimiento de mantenimiento", "Recepción", "t1"),
        Ticket(1102, "LAB-TALLER-2", "Seguimiento de mantenimiento", "Inspección", "t2"),
        Ticket(1103, "LAB-TALLER-3", "Seguimiento de mantenimiento", "Planificación", "t3"),
        Ticket(1104, "LAB-TALLER-4", "Seguimiento de mantenimiento", "Almacén", "t4"),
        Ticket(1199, "LAB-TALLER-99", "Seguimiento privado fuera del piloto", "Oculto", "t9"),
    ),
    "recepcion": (Ticket(2101, "LAB-RECEP-1", "Seguimiento de mantenimiento", "Otra sede", "r1"),),
}


class Grant(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    account: Literal["taller", "recepcion"]
    role: Literal["viewer", "agent"]
    revision: str = Field(min_length=1, max_length=48)
    read: list[int] = Field(max_length=20)
    note: list[int] = Field(default_factory=list, max_length=20)


GRANTS = TypeAdapter(dict[str, Grant])


class Search(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    query: str = Field(min_length=1, max_length=120)


class Selected(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ticket: str = Field(min_length=1, max_length=2500)


class Note(Selected):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    revision: str = Field(min_length=1, max_length=80)
    text: str = Field(min_length=1, max_length=400)


class Confirmation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirm: StrictBool
    digest: str = Field(pattern=r"^[0-9a-f]{64}$")


def enabled(db):
    config = settings()
    url = db.get_bind().url
    return (config.studio_zendesk_fixture and config.environment == "development"
            and not config.acceptance_environment and url.get_backend_name() == "postgresql"
            and url.host in ("127.0.0.1", "::1") and url.database == "voz_platform_test")


def scope(db, user, *, lock=False):
    if not enabled(db):
        raise HTTPException(404, MISSING)
    workspace = workspace_for(db, user)
    if lock:
        db.execute(select(Workspace.id).where(Workspace.id == workspace.id).with_for_update()).one()
    try:
        grant = GRANTS.validate_json(settings().studio_zendesk_fixture_grants).get(workspace.id)
    except ValidationError:
        grant = None
    binding = {"workspace": workspace.id, "actor": user.id}
    return grant, binding


def issued_scope(grant, binding):
    return {**binding, "account": grant.account, "grant": digest(grant.model_dump_json())}


def allowed(grant):
    if grant is None:
        return []
    return [ticket for ticket in TICKETS[grant.account] if ticket.id in grant.read]


def find_ticket(grant, ticket_id):
    for ticket in allowed(grant):
        if ticket.id == ticket_id:
            return ticket
    raise HTTPException(409, "El ticket o el permiso cambió.")


def metadata(ticket):
    return {"id": ticket.id, "reference": ticket.reference, "subject": ticket.subject, "context": ticket.context}


def get_copy(db, binding, grant, ticket):
    key = "zendesk-copy:" + digest(f"{binding['workspace']}/{grant.account}/{ticket.id}")
    row = db.get(Operation, key)
    data = unseal(row.data) if row else {}
    if data.get("baseRevision") != ticket.revision:
        data = {"baseRevision": ticket.revision, "revision": ticket.revision, "notes": []}
    return key, row, data


def can_note(grant, ticket):
    return settings().studio_zendesk_fixture_note and grant.role == "agent" and ticket.id in grant.note


def selected(body, kind, grant, binding):
    if grant is None:
        raise HTTPException(409, "El ticket o el permiso cambió.")
    claim = verify(body, kind, issued_scope(grant, binding))
    ticket = find_ticket(grant, claim["ticketId"])
    if ticket.revision != claim["baseRevision"]:
        raise HTTPException(409, "El ticket o el permiso cambió.")
    return ticket


@router.post("/search")
def search(body: Search, user=Depends(current_user), db: Session = Depends(get_db)):
    grant, binding = scope(db, user)
    query = words(body.query)
    tickets = allowed(grant)
    ranked = sorted(
        ((-len(words(f"{t.reference} {t.subject}") & query), t.id, t) for t in tickets),
        key=lambda row: row[:2],
    )
    return {"results": [
        {**metadata(ticket), "ticket": issue("zendesk-candidate", issued_scope(grant, binding),
                                           ticketId=ticket.id, baseRevision=ticket.revision)}
        for score, _, ticket in ranked[:3] if score < 0
    ]}


@router.post("/choose")
def choose(body: Selected, user=Depends(current_user), db: Session = Depends(get_db)):
    grant, binding = scope(db, user)
    ticket = selected(body.ticket, "zendesk-candidate", grant, binding)
    _, _, copy = get_copy(db, binding, grant, ticket)
    return {"target": metadata(ticket), "revision": copy["revision"], "canNote": can_note(grant, ticket),
            "ticket": issue("zendesk-selected", issued_scope(grant, binding),
                            ticketId=ticket.id, baseRevision=ticket.revision)}


def private_note(text):
    if not 1 <= len(text.strip()) <= 400 or "{{" in text or "{%" in text:
        raise HTTPException(422, "Usa texto simple de hasta 400 caracteres, sin expresiones de plantilla.")
    return {"body": text, "public": False}


@router.post("/review", status_code=201)
def review(body: Note, user=Depends(current_user), db: Session = Depends(get_db)):
    grant, binding = scope(db, user)
    ticket = selected(body.ticket, "zendesk-selected", grant, binding)
    if not can_note(grant, ticket):
        raise HTTPException(403, "El permiso no permite añadir una nota interna a este ticket.")
    _, _, copy = get_copy(db, binding, grant, ticket)
    if copy["revision"] != body.revision:
        raise HTTPException(409, "El ticket cambió. Elige el ticket y revisa la nota de nuevo.")
    note = private_note(body.text)
    operation = uuid4()
    expires = int(time.time()) + 180
    plan = {
        **issued_scope(grant, binding), "operationId": str(operation), "ticketId": ticket.id,
        "revision": body.revision, "action": "append-internal-note", "note": note, "expiresAt": expires,
    }
    fingerprint = digest(json.dumps(plan, sort_keys=True))
    db.add(Operation(id=f"zendesk-review:{operation}", workspace_id=binding["workspace"], kind=REVIEW,
                     status="pending", expires=expires,
                     data=seal({**plan, "digest": fingerprint, "selection": body.ticket})))
    db.commit()
    return {"fixture": True, "operationId": operation, "revision": body.revision, "expiresAt": expires,
            "digest": fingerprint, "target": metadata(ticket), "note": note, "action": plan["action"]}


def get_review(db, binding, operation, *, lock=False):
    stmt = select(Operation).where(Operation.id == f"zendesk-review:{operation}",
                                   Operation.workspace_id == binding["workspace"], Operation.kind == REVIEW)
    row = db.scalar(stmt.with_for_update() if lock else stmt)
    if row is None:
        raise HTTPException(404, MISSING)
    record = unseal(row.data)
    if record["actor"] != binding["actor"]:
        raise HTTPException(404, MISSING)
    return row, record


def finish(row, record, state, *, recorded_at=None):
    summary = {"actor": record["actor"], "digest": record["digest"]}
    if recorded_at is not None:
        summary["recordedAt"] = recorded_at
    row.data = seal(summary)
    row.status = state


@router.get("/reviews/{operation}")
def receipt(operation: UUID, user=Depends(current_user), db: Session = Depends(get_db)):
    _, binding = scope(db, user)
    row, record = get_review(db, binding, operation)
    if row.status == "confirmed":
        return ReceiptSummary(operationId=str(operation), digest=record["digest"], recordedAt=record["recordedAt"])
    status = "expired" if row.status == "pending" and row.expires <= time.time() else row.status
    return {"fixture": True, "operationId": operation, "status": status}


@router.post("/reviews/{operation}/cancel")
def cancel(operation: UUID, user=Depends(current_user), db: Session = Depends(get_db)):
    _, binding = scope(db, user, lock=True)
    row, record = get_review(db, binding, operation, lock=True)
    if row.status not in ("pending", "cancelled"):
        raise HTTPException(409, "Consulta el estado de la revisión existente.")
    finish(row, record, "cancelled")
    db.commit()
    return {"fixture": True, "operationId": operation, "status": "cancelled"}


@router.post("/reviews/{operation}/confirm")
def confirm(operation: UUID, body: Confirmation, user=Depends(current_user), db: Session = Depends(get_db)):
    grant, binding = scope(db, user, lock=True)
    row, plan = get_review(db, binding, operation, lock=True)
    if not body.confirm or row.status != "pending" or row.expires <= time.time() or plan["digest"] != body.digest:
        raise HTTPException(409, "La revisión venció, cambió o ya fue procesada. Consulta su estado.")
    if grant is None or issued_scope(grant, binding)["grant"] != plan["grant"] or not settings().studio_zendesk_fixture_note:
        finish(row, plan, "revoked")
        db.commit()
        raise HTTPException(409, "El permiso cambió. No se aplicó la nota.")
    try:
        ticket = selected(plan["selection"], "zendesk-selected", grant, binding)
        if not can_note(grant, ticket) or ticket.id != plan["ticketId"]:
            raise HTTPException(409, "El ticket o el permiso cambió.")
        key, copy_row, copy = get_copy(db, binding, grant, ticket)
        note = private_note(plan["note"]["body"])
        if copy["revision"] != plan["revision"] or note != plan["note"] or len(copy["notes"]) >= 12:
            raise HTTPException(409, "El ticket cambió o alcanzó el límite de notas ficticias.")
    except HTTPException:
        finish(row, plan, "stale")
        db.commit()
        raise
    copy["revision"] = str(uuid4())
    copy["notes"].append({"id": str(operation), **note})
    if copy_row is None:
        db.add(Operation(id=key, workspace_id=binding["workspace"], kind=COPY, status="done", data=seal(copy)))
    else:
        copy_row.data = seal(copy)
    now = int(time.time())
    finish(row, plan, "confirmed", recorded_at=now)
    db.commit()
    return ReceiptSummary(operationId=str(operation), digest=body.digest, recordedAt=now)
