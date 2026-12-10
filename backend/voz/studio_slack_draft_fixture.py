"""Review and save literal Slack fixture drafts. No Slack API transport."""

import json
import re
import time
import unicodedata
from dataclasses import dataclass
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, StrictBool, TypeAdapter, ValidationError, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import settings
from .db import Operation, Workspace, get_db
from .security import current_user, digest, seal, unseal, workspace_for
from .studio_drive_fixture import issue, verify
from .studio_receipts import ReceiptSummary, finish_fixture_review

PREFIX = "/api/v1/studio/fixtures/slack"
REVIEW = "slack-fixture-draft-review"
COPY = "slack-fixture-draft"
ACTIVE = "slack-fixture-active-review"
MISSING = "Canal o borrador de laboratorio no disponible."
MENTION = re.compile(r"@(here|channel|everyone)\b|<(?:@|#|!)", re.IGNORECASE)


@dataclass(frozen=True)
class Channel:
    id: str
    name: str
    visibility: str
    revision: str


CHANNELS = {
    "taller": {
        "C-FIX-1": Channel("C-FIX-1", "mantenimiento", "private", "t1"),
        "C-FIX-2": Channel("C-FIX-2", "avisos", "public", "t2"),
        "C-FIX-9": Channel("C-FIX-9", "fuera-del-piloto", "private", "t9"),
    },
    "recepcion": {"C-FIX-1": Channel("C-FIX-1", "recepcion", "private", "r1")},
}


class Grant(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    team: Literal["taller", "recepcion"]
    revision: str = Field(min_length=1, max_length=48)
    expiresAt: int = Field(gt=0)
    read: list[str] = Field(max_length=8)
    member: list[str] = Field(max_length=8)
    save: list[str] = Field(default_factory=list, max_length=8)


GRANTS = TypeAdapter(dict[str, Grant])


class Choice(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    channelId: str = Field(pattern=r"^C-FIX-[0-9]{1,4}$")


class Draft(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    ticket: str = Field(min_length=1, max_length=2500)
    text: str = Field(min_length=1, max_length=800)

    @field_validator("text")
    @classmethod
    def literal_text(cls, value):
        if not value.strip() or MENTION.search(unicodedata.normalize("NFKC", value)):
            raise ValueError("Usa texto simple sin menciones de Slack.")
        if any((ord(char) < 32 and char not in "\n\t") or char == "\x7f" for char in value):
            raise ValueError("Usa texto simple sin caracteres de control.")
        return value


class Confirmation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirm: StrictBool
    digest: str = Field(pattern=r"^[0-9a-f]{64}$")


def enabled(db):
    config = settings()
    url = db.get_bind().url
    return (config.studio_slack_draft_fixture and config.environment == "development"
            and not config.acceptance_environment and url.get_backend_name() == "postgresql"
            and url.host in ("127.0.0.1", "::1") and url.database == "voz_platform_test")


def require_enabled(db: Session = Depends(get_db)):
    if not enabled(db):
        raise HTTPException(404, MISSING)


router = APIRouter(prefix=PREFIX, dependencies=[Depends(require_enabled)])


def scope(db, user, *, lock=False):
    workspace = workspace_for(db, user)
    if lock:
        db.execute(select(Workspace.id).where(Workspace.id == workspace.id).with_for_update()).one()
    try:
        grant = GRANTS.validate_json(settings().studio_slack_draft_fixture_grants).get(workspace.id)
    except ValidationError:
        grant = None
    if grant and grant.expiresAt <= time.time():
        grant = None
    return grant, {"workspace": workspace.id, "actor": user.id}


def selection_scope(grant, binding):
    return {**binding, "team": grant.team, "grant": digest(grant.model_dump_json())}


def authorized(grant):
    if grant is None:
        return {}
    return {key: channel for key, channel in CHANNELS[grant.team].items()
            if key in grant.read and key in grant.member}


def can_save(grant, channel):
    return settings().studio_slack_draft_fixture_save and channel.id in grant.save


def metadata(channel, grant):
    return {"id": channel.id, "name": channel.name, "visibility": channel.visibility,
            "team": grant.team, "revision": channel.revision}


def selected(ticket, grant, binding):
    if grant is None:
        raise HTTPException(409, "El canal o el permiso cambió.")
    claim = verify(ticket, "slack-draft-channel", selection_scope(grant, binding))
    channel = authorized(grant).get(claim["channelId"])
    if channel is None or channel.revision != claim["revision"]:
        raise HTTPException(409, "El canal o el permiso cambió.")
    return channel


@router.get("/channels")
def channels(q: str = Query("", max_length=64), user=Depends(current_user), db: Session = Depends(get_db)):
    grant, _ = scope(db, user)
    query = unicodedata.normalize("NFKC", q).strip().casefold()
    if query and not re.fullmatch(r"#?[a-z0-9_-]{1,64}", query):
        return {"channels": []}
    name = query.removeprefix("#")
    scoped = authorized(grant).values()
    return {"channels": [metadata(channel, grant) for channel in scoped if not query or (
        channel.id.casefold() == query if query.startswith("c-fix-") else name in channel.name.casefold()
    )]}


@router.post("/channels/choose")
def choose(body: Choice, user=Depends(current_user), db: Session = Depends(get_db)):
    grant, binding = scope(db, user)
    channel = authorized(grant).get(body.channelId)
    if channel is None:
        raise HTTPException(404, MISSING)
    return {"channel": metadata(channel, grant), "canSave": can_save(grant, channel),
            "ticket": issue("slack-draft-channel", selection_scope(grant, binding),
                            channelId=channel.id, revision=channel.revision)}


def active_review_key(workspace, actor):
    return "slack-active:" + digest(f"{workspace}/{actor}")


@router.post("/reviews", status_code=201)
def preview(body: Draft, user=Depends(current_user), db: Session = Depends(get_db)):
    grant, binding = scope(db, user, lock=True)
    channel = selected(body.ticket, grant, binding)
    active_key = active_review_key(binding["workspace"], binding["actor"])
    active = db.get(Operation, active_key)
    if active:
        old, plan = get_review(db, binding, UUID(active.data), lock=True)
        if old.status == "pending":
            finish_fixture_review(old, plan, "superseded")
    operation = uuid4()
    if active is None:
        db.add(Operation(id=active_key, workspace_id=binding["workspace"], kind=ACTIVE, data=str(operation)))
    else:
        active.data = str(operation)
    expires = int(time.time()) + 180
    plan = {**selection_scope(grant, binding), "operationId": str(operation), "expiresAt": expires,
            "action": "save-local-channel-draft", "channel": metadata(channel, grant), "text": body.text}
    fingerprint = digest(json.dumps(plan, sort_keys=True))
    db.add(Operation(id=f"slack-review:{operation}", workspace_id=binding["workspace"], kind=REVIEW,
                     status="pending", expires=expires, data=seal({**plan, "digest": fingerprint})))
    db.commit()
    return {"fixture": True, "operationId": operation, "digest": fingerprint, "expiresAt": expires,
            "channel": plan["channel"], "text": body.text, "canSave": can_save(grant, channel)}


def get_review(db, binding, operation, *, lock=False):
    query = select(Operation).where(Operation.id == f"slack-review:{operation}",
                                    Operation.workspace_id == binding["workspace"], Operation.kind == REVIEW)
    row = db.scalar(query.with_for_update() if lock else query)
    if row is None:
        raise HTTPException(404, MISSING)
    plan = unseal(row.data)
    if plan["actor"] != binding["actor"]:
        raise HTTPException(404, MISSING)
    return row, plan


@router.get("/reviews/{operation}")
def receipt(operation: UUID, user=Depends(current_user), db: Session = Depends(get_db)):
    _, binding = scope(db, user)
    row, plan = get_review(db, binding, operation)
    if row.status == "confirmed":
        return ReceiptSummary(operationId=str(operation), digest=plan["digest"], recordedAt=plan["recordedAt"])
    status = "expired" if row.status == "pending" and row.expires <= time.time() else row.status
    return {"fixture": True, "operationId": operation, "status": status}


@router.post("/reviews/{operation}/cancel")
def cancel(operation: UUID, user=Depends(current_user), db: Session = Depends(get_db)):
    _, binding = scope(db, user, lock=True)
    row, plan = get_review(db, binding, operation, lock=True)
    if row.status not in ("pending", "cancelled"):
        raise HTTPException(409, "Consulta el estado de la revisión existente.")
    finish_fixture_review(row, plan, "cancelled")
    db.commit()
    return {"fixture": True, "operationId": operation, "status": "cancelled"}


@router.post("/reviews/{operation}/confirm")
def confirm(operation: UUID, body: Confirmation, user=Depends(current_user), db: Session = Depends(get_db)):
    grant, binding = scope(db, user, lock=True)
    row, plan = get_review(db, binding, operation, lock=True)
    if not body.confirm or row.status != "pending" or row.expires <= time.time() or body.digest != plan["digest"]:
        raise HTTPException(409, "La revisión venció, cambió o ya fue procesada. Consulta su estado.")
    payload = {key: value for key, value in plan.items() if key != "digest"}
    if (digest(json.dumps(payload, sort_keys=True)) != body.digest or plan["workspace"] != binding["workspace"]
            or plan["operationId"] != str(operation) or plan["action"] != "save-local-channel-draft"):
        raise HTTPException(409, "La revisión ya no coincide con el borrador.")
    channel = authorized(grant).get(plan["channel"]["id"])
    if (channel is None or selection_scope(grant, binding)["grant"] != plan["grant"]
            or not can_save(grant, channel)):
        finish_fixture_review(row, plan, "revoked")
        db.commit()
        raise HTTPException(409, "El permiso cambió. No se guardó el borrador.")
    if metadata(channel, grant) != plan["channel"]:
        finish_fixture_review(row, plan, "stale")
        db.commit()
        raise HTTPException(409, "El canal cambió. No se guardó el borrador.")
    text = Draft.literal_text(plan["text"])
    now = int(time.time())
    db.add(Operation(id=f"slack-draft:{operation}", workspace_id=binding["workspace"], kind=COPY, status="done",
                     data=seal({"actor": binding["actor"], "channel": plan["channel"], "text": text})))
    finish_fixture_review(row, plan, "confirmed", recorded_at=now)
    db.commit()
    return ReceiptSummary(operationId=str(operation), digest=body.digest, recordedAt=now)
