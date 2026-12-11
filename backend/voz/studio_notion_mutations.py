"""PostgreSQL-only Notion laboratory mutations. No provider transport."""

import json
import time
from typing import Literal
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import settings
from .db import Operation, Workspace, get_db
from .security import current_user, digest, seal, unseal
from .studio_notion_fixture import BLOCKS_PER_PAGE, PREFIX, Ticket, context, read_authority, visible_blocks
from .studio_receipts import ReceiptSummary

router = APIRouter(prefix=PREFIX + "/mutations")
REVIEW_KIND = "notion-fixture-review"
COPY_KIND = "notion-fixture-copy"
REVIEW_SECONDS = 180
MISSING = "Revisión de laboratorio no disponible."
STALE = "La página cambió. Abre la página y revisa el cambio de nuevo."


class Review(Ticket):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    action: Literal["create-child", "update-title", "update-block"]
    value: str = Field(min_length=1, max_length=400)
    blockId: str | None = Field(default=None, min_length=1, max_length=80)
    content: str | None = Field(default=None, min_length=1, max_length=400)
    revision: str | None = Field(default=None, min_length=1, max_length=100)


class Confirm(BaseModel):
    model_config = ConfigDict(extra="forbid")
    digest: str = Field(pattern=r"^[a-f0-9]{64}$")
    confirm: StrictBool


def enabled(db):
    config = settings()
    url = db.get_bind().url
    return (config.notion_fixture_enabled and config.studio_notion_fixture_write
            and url.get_backend_name() == "postgresql" and url.host in ("127.0.0.1", "::1")
            and url.database == "voz_platform_test")


def scope(db, user, *, lock=False):
    if not enabled(db):
        raise HTTPException(404, MISSING)

    grants, binding = context(db, user)
    if lock:
        db.execute(select(Workspace.id).where(Workspace.id == binding["workspace"]).with_for_update()).one()
        return context(db, user)
    return grants, binding


def copy_key(workspace, page):
    return "notion-copy:" + digest(f"{workspace}/{page}")


def current_copy(db, workspace, page_id, page):
    row = db.get(Operation, copy_key(workspace, page_id))
    data = unseal(row.data) if row else {}
    if data.get("baseRevision") != page.revision:
        data = {"baseRevision": page.revision, "revision": page.revision, "title": page.title,
                "blocks": {}, "children": []}
    return row, data


def selection(db, grants, binding, ticket):
    page_id, page, _ = read_authority(ticket, "notion-read", grants, binding)
    return page_id, page, grants[page_id], current_copy(db, binding["workspace"], page_id, page)


def checked_diff(payload, page, grant, copy):
    action, value, block_id, content = (payload[key] for key in ("action", "value", "blockId", "content"))
    if action == "update-block":
        visible = {block.id: block.text for block in visible_blocks(page, grant)}
        if block_id not in visible or block_id not in grant.editBlocks:
            raise HTTPException(403, "El bloque no está autorizado para editar.")
        if content is not None:
            raise HTTPException(422, "La edición solo admite el texto del bloque.")
        return copy["blocks"].get(block_id, visible[block_id]), value
    if len(value) > 80 or len(value.splitlines()) != 1 or block_id is not None:
        raise HTTPException(422, "Usa un título de una sola línea con hasta 80 caracteres.")
    if action == "create-child":
        if not grant.createChild:
            raise HTTPException(403, "El permiso no permite crear una subpágina aquí.")
        if content is None:
            raise HTTPException(422, "Indica el texto inicial de la subpágina.")
        if len(copy["children"]) >= 8:
            raise HTTPException(409, "El padre alcanzó el límite de subpáginas ficticias.")
        return None, {"title": value, "content": content}
    if not grant.editTitle:
        raise HTTPException(403, "El permiso no permite editar este título.")
    if content is not None:
        raise HTTPException(422, "La edición solo admite el título.")
    return copy["title"], value


def review_row(db, binding, operation, *, lock=False):
    query = select(Operation).where(
        Operation.id == f"notion-review:{operation}", Operation.workspace_id == binding["workspace"],
        Operation.kind == REVIEW_KIND,
    )
    row = db.scalar(query.with_for_update() if lock else query)
    if row is None:
        raise HTTPException(404, MISSING)
    data = unseal(row.data)
    if data["actor"] != binding["actor"]:
        raise HTTPException(404, MISSING)
    return row, data


@router.post("/review", status_code=201)
def review(body: Review, user=Depends(current_user), db: Session = Depends(get_db)):
    return prepare_review(db, user, body)


def voice_operation(session_id):
    return uuid5(NAMESPACE_URL, f"voz:preview:notion:{session_id}")


def prepare_review(db, user, body, *, voice_session=None):
    grants, binding = scope(db, user, lock=voice_session is not None)
    key, page, grant, (_, copy) = selection(db, grants, binding, body.ticket)
    if body.revision is None and copy["revision"] != page.revision:
        raise HTTPException(409, STALE)
    if body.revision is not None and body.revision != copy["revision"]:
        raise HTTPException(409, STALE)
    payload = body.model_dump(exclude={"ticket", "revision"})
    before, after = checked_diff(payload, page, grant, copy)
    operation = voice_operation(voice_session) if voice_session else uuid4()
    if voice_session and (body.action != "create-child" or db.get(Operation, f"notion-review:{operation}")):
        raise HTTPException(409, "La prueba ya tiene una revisión o no admite esa acción.")
    expires = int(time.time()) + REVIEW_SECONDS
    plan = {**binding, "operation": str(operation), "page": key, "revision": copy["revision"],
            "payload": payload, "before": before, "after": after, "expiresAt": expires}
    if voice_session:
        plan["voiceSession"] = voice_session
    fingerprint = digest(json.dumps(plan, sort_keys=True))
    db.add(Operation(id=f"notion-review:{operation}", workspace_id=binding["workspace"], kind=REVIEW_KIND,
                     status="pending", expires=expires, data=seal({**plan, "ticket": body.ticket,
                                                                  "digest": fingerprint})))
    db.commit()
    return {"fixture": True, "operationId": operation, "digest": fingerprint, "expiresAt": expires,
            "parent": {"id": key, "title": copy["title"], "context": page.context},
            "revision": copy["revision"], "action": body.action, "blockId": body.blockId,
            "before": before, "after": after}


@router.get("/{operation}")
def status(operation: UUID, user=Depends(current_user), db: Session = Depends(get_db)):
    _, binding = scope(db, user)
    row, data = review_row(db, binding, operation)
    if row.status == "confirmed":
        return ReceiptSummary(operationId=str(operation), digest=data["digest"], recordedAt=data["recordedAt"])
    state = "expired" if row.status == "pending" and row.expires <= time.time() else row.status
    return {"fixture": True, "operationId": operation, "status": state}


@router.post("/{operation}/cancel")
def cancel(operation: UUID, user=Depends(current_user), db: Session = Depends(get_db)):
    _, binding = scope(db, user, lock=True)
    row, data = review_row(db, binding, operation, lock=True)
    if row.status == "confirmed":
        raise HTTPException(409, "Consulta el recibo existente.")
    row.status = "cancelled"
    row.data = seal({"actor": data["actor"], "digest": data["digest"]})
    db.commit()
    return {"fixture": True, "operationId": operation, "status": "cancelled"}


@router.post("/{operation}/confirm")
def confirm(operation: UUID, body: Confirm, user=Depends(current_user), db: Session = Depends(get_db)):
    grants, binding = scope(db, user, lock=True)
    row, plan = review_row(db, binding, operation, lock=True)
    if not body.confirm or row.status != "pending" or row.expires <= time.time() or plan["digest"] != body.digest:
        raise HTTPException(409, "La revisión venció, cambió o ya fue procesada. Consulta su estado.")
    try:
        if plan.get("voiceSession"):
            from .preview import check_review_session
            check_review_session(db, plan["voiceSession"], user, binding["workspace"], "notion")
        if binding["grant"] != plan["grant"]:
            raise HTTPException(403, "El permiso cambió. Abre la página de nuevo.")
        key, page, grant, (copy_row, copy) = selection(db, grants, binding, plan["ticket"])
        if key != plan["page"] or copy["revision"] != plan["revision"]:
            raise HTTPException(409, STALE)
        payload = plan["payload"]
        before, after = checked_diff(payload, page, grant, copy)
        if before != plan["before"] or after != plan["after"]:
            raise HTTPException(409, STALE)
    except HTTPException as exc:
        row.status = "revoked" if exc.status_code == 403 else "stale"
        row.data = seal({"actor": binding["actor"], "digest": plan["digest"]})
        db.commit()
        raise HTTPException(409, str(exc.detail)) from None
    if payload["action"] == "create-child":
        copy["children"].append({"id": str(operation), **after})
    elif payload["action"] == "update-title":
        copy["title"] = after
    else:
        copy["blocks"][payload["blockId"]] = after
    copy["revision"] = str(uuid4())
    encoded = seal(copy)
    if copy_row is None:
        db.add(Operation(id=copy_key(binding["workspace"], key), workspace_id=binding["workspace"],
                         kind=COPY_KIND, status="done", data=encoded))
    else:
        copy_row.data = encoded
    recorded = int(time.time())
    row.status = "confirmed"
    row.data = seal({"actor": binding["actor"], "digest": body.digest, "recordedAt": recorded})
    db.commit()
    return ReceiptSummary(operationId=str(operation), digest=body.digest, recordedAt=recorded)


@router.post("/copy/view")
def view(body: Ticket, user=Depends(current_user), db: Session = Depends(get_db)):
    grants, binding = scope(db, user)
    key, page, grant, (_, copy) = selection(db, grants, binding, body.ticket)
    blocks = [{"blockId": block.id, "text": copy["blocks"].get(block.id, block.text)}
              for block in visible_blocks(page, grant)[:BLOCKS_PER_PAGE]]
    return {"fixture": True, "page": key, "revision": copy["revision"], "title": copy["title"],
            "blocks": blocks, "createdChildIds": [child["id"] for child in copy["children"]] if grant.createChild else []}
