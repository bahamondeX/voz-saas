"""Review and apply bounded changes to selected files in disposable PostgreSQL."""

import json
import time
from typing import Literal
from uuid import UUID, uuid4

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field, ValidationError
from sqlalchemy.orm import Session

from . import studio_google_write_wire as wire
from .config import settings
from .db import Operation, get_db
from .security import current_user, digest, seal, unseal, workspace_for
from .studio_drive_fixture import (
    DRAFT_GRANTS,
    PREFIX,
    DiffRequest,
    FixtureConfirmation,
    Input,
    boundary,
    can_draft,
    chosen,
    metadata,
    selection_row,
    state,
)
from .studio_receipts import ReceiptSummary, finish_fixture_review
from .workspaces import lock_draft

router = APIRouter(prefix=PREFIX + "/file-writes")
KIND = "google-file-fixture-review"
MISSING = "Escritura ficticia no disponible."


class Rename(Input):
    operation: Literal["rename"]
    ticket: str = Field(min_length=1, max_length=2000)
    name: str = Field(min_length=1, max_length=120)


class Edit(DiffRequest):
    operation: Literal["replace-line"]


def enabled(db):
    config, url = settings(), db.get_bind().url
    return (config.drive_fixture_enabled and config.studio_drive_fixture_file_write
            and url.get_backend_name() == "postgresql" and url.host in ("127.0.0.1", "::1")
            and url.database == "voz_platform_test")


def scope(db):
    if not enabled(db):
        raise HTTPException(404, MISSING)


def copy_key(workspace, file, operation):
    return "file-fixture:" + digest(f"{workspace}/{file}/{operation}")


def can_rename(w, doc):
    try:
        grants = DRAFT_GRANTS.validate_json(settings().studio_drive_fixture_rename_grants)
    except ValidationError:
        return False
    return UUID(doc.file_id(w.id)) in grants.get(w.id, [])


def snapshot(db, w, doc, body):
    file_id = doc.file_id(w.id)
    key = copy_key(w.id, file_id, body.operation)
    row = db.get(Operation, key)
    data = unseal(row.data) if row else {}
    if data.get("base") != doc.revision:
        data = {"base": doc.revision, "revision": doc.revision, "name": doc.title, "lines": list(doc.text)}
    if isinstance(body, Edit):
        if doc.kind != "doc" or not can_draft(w, doc):
            raise HTTPException(403, MISSING)
        if data.get("uncertain"):
            raise HTTPException(409, "Consulta el comprobante pendiente de este archivo.")
        if body.line > len(data["lines"]):
            raise HTTPException(422, "Selecciona una línea disponible.")
        before, after = data["lines"][body.line - 1], body.replacement
        start = 1 + sum(len((segment + "\n").encode("utf-16-le")) // 2 for segment in data["lines"][:body.line - 1])
        fields = {"line": body.line, "start": start, "end": start + len(before.encode("utf-16-le")) // 2}
    else:
        if not can_rename(w, doc):
            raise HTTPException(403, MISSING)
        before, after = data["name"], body.name.strip()
        fields = {}
        if not after or any(ord(char) < 32 or char in "/\\\x7f" for char in after):
            raise HTTPException(422, "Usa un nombre de archivo de una sola línea.")
    change = {"file": metadata(doc, w.id), "before": before, "after": after, "revision": data["revision"], **fields}
    return key, row, data, change


@router.post("/reviews", status_code=201)
def review(body: Rename | Edit, user=Depends(current_user), db: Session = Depends(get_db)):
    scope(db)
    w, binding, doc = chosen(db, user, body.ticket, "read")
    _, _, _, change = snapshot(db, w, doc, body)
    if change["before"] == change["after"]:
        raise HTTPException(422, "El cambio coincide con el valor actual.")
    operation = str(uuid4())
    expires = int(time.time()) + 180
    plan = {"actor": user.id, "binding": binding, "body": body.model_dump(), "change": change, "operation": operation, "expiresAt": expires}
    fingerprint = digest(json.dumps(plan, sort_keys=True))
    db.add(Operation(id="file-review:" + operation, workspace_id=w.id, kind=KIND, status="pending",
                     data=seal({**plan, "digest": fingerprint}), expires=expires))
    db.commit()
    return {"fixture": True, "operationId": operation, "confirmation": operation,
            "digest": fingerprint, "expiresAt": expires, "change": change}


def protected_review(db, user, workspace, operation):
    row = db.get(Operation, "file-review:" + str(operation))
    if not row or row.workspace_id != workspace or row.kind != KIND:
        raise HTTPException(404, MISSING)
    data = unseal(row.data)
    if data["actor"] != user.id:
        raise HTTPException(404, MISSING)
    return row, data


def view_receipt(operation, row, data):
    if row.status != "confirmed":
        return {"fixture": True, "operationId": str(operation), "status": "uncertain" if row.status == "dispatching" else row.status}
    return ReceiptSummary(operationId=str(operation), digest=data["digest"], recordedAt=data["recordedAt"])


@router.get("/reviews/{operation}")
def receipt(operation: UUID, user=Depends(current_user), db: Session = Depends(get_db)):
    scope(db)
    return view_receipt(operation, *protected_review(db, user, workspace_for(db, user).id, operation))


def save_copy(db, workspace_id, key, row, copy):
    if row:
        row.data = seal(copy)
    else:
        db.add(Operation(id=key, workspace_id=workspace_id, kind="google-file-fixture-copy",
                         status="done", data=seal(copy)))


def unresolved(db, row, plan):
    finish_fixture_review(row, plan, "uncertain")
    db.commit()
    raise HTTPException(502, "Consulta el comprobante antes de decidir.") from None


def prepare_attempt(db, user, body, operation):
    scope(db)
    w = lock_draft(db, user)
    row, plan = protected_review(db, user, w.id, operation)
    if plan["digest"] != body.digest or row.status not in {"pending", "reserved"} or row.expires <= time.time():
        raise HTTPException(409, "La revisión cambió, venció o ya fue procesada.")
    if plan["binding"] != boundary(w, user, state(selection_row(db, w))):
        raise HTTPException(409, "Cambió la selección del archivo.")
    action = Edit if plan["body"]["operation"] == "replace-line" else Rename
    selected = action.model_validate(plan["body"])
    _, _, doc = chosen(db, user, selected.ticket, "read")
    key, copy_row, copy, change = snapshot(db, w, doc, selected)
    if change != plan["change"]:
        raise HTTPException(409, "Cambió la revisión del archivo.")
    return w, row, plan, selected, key, copy_row, copy, change


def admit_docs_attempt(db, user, body, operation):
    # Reacquire all current authorization after the reservation commits.
    db.expire_all()
    w, row, plan, selected, key, copy_row, copy, change = prepare_attempt(db, user, body, operation)
    if row.status != "reserved" or not isinstance(selected, Edit):
        raise HTTPException(409, "La edición requiere una reserva vigente.")
    row.status = "dispatching"
    save_copy(db, w.id, key, copy_row, {**copy, "uncertain": True, "attempt": str(operation)})
    db.commit()
    return plan, selected, key, copy, change


@router.post("/confirm")
def confirm(body: FixtureConfirmation, user=Depends(current_user), db: Session = Depends(get_db),
            transport=Depends(wire.fixture_transport)):
    scope(db)
    try:
        operation = UUID(body.confirmation)
    except ValueError:
        raise HTTPException(404, MISSING) from None
    w, row, plan, selected, key, copy_row, copy, change = prepare_attempt(db, user, body, operation)
    is_docs = isinstance(selected, Edit)
    if is_docs:
        if row.status == "pending":
            row.status = "reserved"
            db.commit()
        plan, selected, key, copy, change = admit_docs_attempt(db, user, body, operation)

    error_status = None
    response = None
    try:
        response = wire.request("docs" if is_docs else "drive", change["file"]["id"],
                                change, transport)
    except httpx.HTTPStatusError as exc:
        error_status = exc.response.status_code
    except (httpx.HTTPError, ValueError):
        pass

    if is_docs:
        db.expire_all()
        w = lock_draft(db, user)
        row, _ = protected_review(db, user, w.id, operation)
        copy_row = db.get(Operation, key, populate_existing=True)
        if row.status != "dispatching" or not copy_row or unseal(copy_row.data).get("attempt") != str(operation):
            raise HTTPException(409, "Consulta el comprobante de la edición.")
        if error_status in {400, 403, 409, 429}:
            save_copy(db, w.id, key, copy_row, copy)
            finish_fixture_review(row, plan, "stale" if error_status in {400, 409} else "rejected")
            db.commit()
            raise HTTPException(error_status, "La edición fue rechazada. Revisa el comprobante.")

    if not isinstance(response, dict) or response.get("fixture") is not True:
        unresolved(db, row, plan)
    if is_docs:
        if response.get("documentId") != change["file"]["id"] or response.get("replies") != [{}, {}]:
            unresolved(db, row, plan)
        copy["lines"][selected.line - 1] = change["after"]
    else:
        copy["name"] = change["after"]
    copy["revision"] = str(uuid4())
    save_copy(db, w.id, key, copy_row, copy)
    now = int(time.time())
    finish_fixture_review(row, plan, "confirmed", recorded_at=now)
    db.commit()
    return ReceiptSummary(operationId=str(operation), digest=body.digest, recordedAt=now)
