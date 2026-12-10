"""Review and save plain-text fixture drafts in local PostgreSQL only."""

import json
import time
from hashlib import sha256
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictBool, TypeAdapter, ValidationError, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import settings
from .db import Operation, Workspace, get_db
from .security import current_user, digest, seal, unseal, workspace_for
from .studio_receipts import ReceiptSummary, finish_fixture_review

PREFIX = "/api/v1/studio/fixtures/gmail"
router = APIRouter(prefix=PREFIX)
REVIEW = "gmail-fixture-draft-review"
COPY = "gmail-fixture-draft"
ACTIVE = "gmail-fixture-active-review"
MISSING = "Borrador de laboratorio no disponible."
Recipient = Literal["resumen-taller@example.test", "resumen-recepcion@example.test"]
FixtureFileId = Literal["resumen-fixture", "turnos-fixture"]
FILES = {
    "resumen-fixture": ("resumen-taller.txt", "text/plain", b"Resumen sintetico de un taller de laboratorio.\n"),
    "turnos-fixture": ("turnos-recepcion.csv", "text/csv", b"turno,estado\n1,disponible\n"),
}


class Grant(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    revision: str = Field(min_length=1, max_length=48)
    expiresAt: int = Field(gt=0)
    preview: list[Recipient] = Field(max_length=2)
    save: list[Recipient] = Field(default_factory=list, max_length=2)
    attach: dict[str, dict[Recipient, list[FixtureFileId]]] = Field(default_factory=dict, max_length=16)


GRANTS = TypeAdapter(dict[str, Grant])


class Draft(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    to: str = Field(min_length=1, max_length=254)
    subject: str = Field(min_length=1, max_length=120)
    body: str = Field(min_length=1, max_length=1200)
    attachmentId: FixtureFileId | None = None

    @field_validator("subject")
    @classmethod
    def plain_subject(cls, value):
        if not value.strip() or any(ord(char) < 32 or char in "\x7f\x85\u2028\u2029" for char in value):
            raise ValueError("Usa un asunto de una sola línea.")
        return value

    @field_validator("body")
    @classmethod
    def plain_body(cls, value):
        if not value.strip() or any((ord(char) < 32 and char not in "\n\t") or ord(char) == 127 for char in value):
            raise ValueError("Usa un cuerpo de texto simple.")
        return value


class Confirm(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirm: StrictBool
    digest: str = Field(pattern=r"^[0-9a-f]{64}$")


def enabled(db):
    config = settings()
    url = db.get_bind().url
    return (config.studio_gmail_draft_fixture and config.environment == "development"
            and not config.acceptance_environment and url.get_backend_name() == "postgresql"
            and url.host in ("127.0.0.1", "::1") and url.database == "voz_platform_test")


def scope(db, user, *, lock=False):
    if not enabled(db):
        raise HTTPException(404, MISSING)
    workspace = workspace_for(db, user)
    if lock:
        db.execute(select(Workspace.id).where(Workspace.id == workspace.id).with_for_update()).one()
    try:
        grant = GRANTS.validate_json(settings().studio_gmail_draft_fixture_grants).get(workspace.id)
    except ValidationError:
        grant = None
    if grant and grant.expiresAt <= time.time():
        grant = None
    return grant, workspace.id, user.id


def can_save(grant, recipient):
    return settings().studio_gmail_draft_fixture_save and recipient in grant.preview and recipient in grant.save


def permitted_files(grant, actor, recipient):
    if not settings().studio_gmail_draft_fixture_attach:
        return ()
    return tuple(dict.fromkeys(grant.attach.get(actor, {}).get(recipient, ())))


def attachment(file_id):
    name, mime, contents = FILES[file_id]
    return {"id": file_id, "name": name, "mime": mime, "size": len(contents), "sha256": sha256(contents).hexdigest()}


def reviewed_draft(message, grant, actor):
    draft = {**message.model_dump(exclude_none=True), "contentType": "text/plain"}
    if message.attachmentId:
        if message.attachmentId not in permitted_files(grant, actor, message.to):
            raise HTTPException(403, "El archivo ficticio no está autorizado para este destinatario.")
        draft["attachment"] = attachment(message.attachmentId)
    return draft


def active_key(workspace, actor):
    return "gmail-active:" + digest(f"{workspace}/{actor}")


def stored_review(db, workspace, actor, operation, *, lock=False):
    query = select(Operation).where(Operation.id == f"gmail-review:{operation}",
                                    Operation.workspace_id == workspace, Operation.kind == REVIEW)
    row = db.scalar(query.with_for_update() if lock else query)
    if row is None:
        raise HTTPException(404, MISSING)
    data = unseal(row.data)
    if data["actor"] != actor:
        raise HTTPException(404, MISSING)
    return row, data


@router.get("/recipients")
def recipients(user=Depends(current_user), db: Session = Depends(get_db)):
    grant, _, actor = scope(db, user)
    result = []
    for address in dict.fromkeys(grant.preview) if grant else ():
        item = {"address": address, "canSave": can_save(grant, address)}
        files = permitted_files(grant, actor, address)
        if files:
            item["attachments"] = [attachment(file_id) for file_id in files]
        result.append(item)
    return {"recipients": result}


@router.post("/reviews", status_code=201)
def preview(body: Draft, user=Depends(current_user), db: Session = Depends(get_db)):
    grant, workspace, actor = scope(db, user, lock=True)
    if grant is None or body.to not in grant.preview:
        raise HTTPException(403, "Este destinatario de laboratorio no está autorizado.")
    draft = reviewed_draft(body, grant, actor)
    key = active_key(workspace, actor)
    active = db.get(Operation, key)
    if active is not None:
        previous, data = stored_review(db, workspace, actor, active.data, lock=True)
        if previous.status == "pending":
            finish_fixture_review(previous, data, "superseded")
    operation = uuid4()
    expires = int(time.time()) + 180
    plan = {"actor": actor, "workspace": workspace, "grant": digest(grant.model_dump_json()),
            "operationId": str(operation), "expiresAt": expires, "action": "save-local-draft", "draft": draft}
    fingerprint = digest(json.dumps(plan, sort_keys=True))
    db.add(Operation(id=f"gmail-review:{operation}", workspace_id=workspace, kind=REVIEW, status="pending",
                     expires=expires, data=seal({**plan, "digest": fingerprint})))
    if active is None:
        db.add(Operation(id=key, workspace_id=workspace, kind=ACTIVE, data=str(operation)))
    else:
        active.data = str(operation)
    db.commit()
    return {"fixture": True, "operationId": operation, "digest": fingerprint, "expiresAt": expires,
            "draft": draft, "canSave": can_save(grant, body.to)}


@router.get("/reviews/{operation}")
def receipt(operation: UUID, user=Depends(current_user), db: Session = Depends(get_db)):
    _, workspace, actor = scope(db, user)
    row, plan = stored_review(db, workspace, actor, operation)
    if row.status == "confirmed":
        return ReceiptSummary(operationId=str(operation), digest=plan["digest"], recordedAt=plan["recordedAt"])
    status = "expired" if row.status == "pending" and row.expires <= time.time() else row.status
    return {"fixture": True, "operationId": operation, "status": status}


@router.post("/reviews/{operation}/cancel")
def cancel(operation: UUID, user=Depends(current_user), db: Session = Depends(get_db)):
    _, workspace, actor = scope(db, user, lock=True)
    row, plan = stored_review(db, workspace, actor, operation, lock=True)
    if row.status not in ("pending", "cancelled"):
        raise HTTPException(409, "Consulta el estado de la revisión existente.")
    finish_fixture_review(row, plan, "cancelled")
    db.commit()
    return {"fixture": True, "operationId": operation, "status": "cancelled"}


@router.post("/reviews/{operation}/confirm")
def confirm(operation: UUID, body: Confirm, user=Depends(current_user), db: Session = Depends(get_db)):
    grant, workspace, actor = scope(db, user, lock=True)
    row, plan = stored_review(db, workspace, actor, operation, lock=True)
    active = db.get(Operation, active_key(workspace, actor))
    if (not body.confirm or row.status != "pending" or row.expires <= time.time()
            or body.digest != plan["digest"] or not active or active.data != str(operation)):
        raise HTTPException(409, "La revisión venció, cambió o ya fue procesada. Consulta su estado.")
    signed_payload = {key: value for key, value in plan.items() if key != "digest"}
    if digest(json.dumps(signed_payload, sort_keys=True)) != body.digest:
        raise HTTPException(409, "La revisión ya no coincide con el borrador.")
    draft = plan["draft"]
    if (grant is None or digest(grant.model_dump_json()) != plan["grant"] or not can_save(grant, draft["to"])):
        finish_fixture_review(row, plan, "revoked")
        db.commit()
        raise HTTPException(409, "El permiso cambió. No se guardó el borrador.")
    message = Draft.model_validate({key: value for key, value in draft.items() if key not in {"contentType", "attachment"}})
    if message.attachmentId and message.attachmentId not in permitted_files(grant, actor, message.to):
        finish_fixture_review(row, plan, "revoked")
        db.commit()
        raise HTTPException(409, "El permiso cambió. No se guardó el borrador.")
    if (draft != reviewed_draft(message, grant, actor) or plan["action"] != "save-local-draft"
            or plan["workspace"] != workspace or plan["operationId"] != str(operation)):
        raise HTTPException(409, "La revisión ya no coincide con el borrador.")
    now = int(time.time())
    db.add(Operation(id=f"gmail-draft:{operation}", workspace_id=workspace, kind=COPY, status="done",
                     data=seal({"actor": actor, **draft})))
    finish_fixture_review(row, plan, "confirmed", recorded_at=now)
    db.commit()
    return ReceiptSummary(operationId=str(operation), digest=body.digest, recordedAt=now)
