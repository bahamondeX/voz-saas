"""Explicitly reviewed Composer delivery through a tenant-owned connection."""

import base64
import json
import re
import time
from email.message import EmailMessage
from email.policy import SMTP
from typing import Literal
from uuid import UUID, uuid4

import httpx
from cryptography.fernet import InvalidToken
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, EmailStr, Field, TypeAdapter, ValidationError, field_validator
from sqlalchemy import select

from .auth import GOOGLE_IDENTITY_SCOPES
from .config import settings
from .db import Connection, Operation, get_db
from .security import current_user, digest, seal, unseal, workspace_for
from .studio_delivery_transport import GMAIL_URL, SLACK_URL
from .studio_gmail_draft_fixture import Confirm, Draft
from .workspaces import draft_version, lock_draft

router = APIRouter(prefix="/api/v1/studio/delivery")
Provider = Literal["gmail", "slack"]
SCOPE = {"gmail": "https://www.googleapis.com/auth/gmail.send", "slack": "chat:write"}
REVIEW = "composer-delivery-review"
CLAIM = "composer-delivery-claim"
LATEST = "composer-delivery-latest"
UNCERTAIN = "composer-delivery-uncertain"
MISSING = "Entrega de Composer no disponible."
SLACK_REJECTIONS = frozenset({
    "invalid_auth", "not_authed", "token_revoked", "account_inactive", "missing_scope",
    "channel_not_found", "not_in_channel", "is_archived", "restricted_action", "no_permission",
    "posting_to_channel_denied", "invalid_arguments", "no_text", "msg_too_long", "rate_limited", "ratelimited",
})


class Grant(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    actor: str = Field(min_length=1, max_length=64)
    connection: UUID
    target: str = Field(min_length=1, max_length=254)
    expiresAt: int = Field(gt=0)
    revision: str = Field(min_length=1, max_length=64)


GRANTS = TypeAdapter(dict[str, dict[Provider, Grant]])
ADDRESS = TypeAdapter(EmailStr)


class DeliveryDraft(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    revision: int = Field(ge=0)
    target: str = Field(min_length=1, max_length=254)
    subject: str | None = Field(default=None, max_length=120)
    text: str = Field(min_length=1, max_length=1200)

    @field_validator("text")
    @classmethod
    def plain_body(cls, value):
        return Draft.plain_body(value)


def permitted(db, workspace, actor, provider):
    s = settings()
    if (not s.studio_composer_delivery or s.legacy_action_dispatch_paused or s.acceptance_environment
            or db.get_bind().dialect.name != "postgresql"):
        raise HTTPException(404, MISSING)
    try:
        grant = GRANTS.validate_json(s.studio_composer_delivery_grants).get(workspace, {}).get(provider)
    except ValidationError:
        grant = None
    if not grant or grant.actor != actor or grant.expiresAt <= time.time():
        raise HTTPException(404, MISSING)
    connection = db.scalar(select(Connection).where(
        Connection.id == str(grant.connection), Connection.workspace_id == workspace,
        Connection.provider == provider,
    ).with_for_update())
    if not connection or connection.expires <= time.time():
        raise HTTPException(409, "Conecta de nuevo la cuenta antes de revisar el envío.")
    try:
        token_data = unseal(connection.tokens)
        token = token_data["access_token"]
        effective = set(token_data["scope"].split())
    except (InvalidToken, KeyError, TypeError, AttributeError, ValueError):
        raise HTTPException(403, MISSING) from None
    ignored = GOOGLE_IDENTITY_SCOPES if provider == "gmail" else set()
    if (not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9._~+/=-]{1,4096}", token)
            or set(connection.scopes.split()) - ignored != {SCOPE[provider]}
            or effective - ignored != {SCOPE[provider]}):
        raise HTTPException(403, MISSING)
    identity = token_data.get("verified_sender" if provider == "gmail" else "team_id")
    if provider == "gmail":
        try:
            canonical_sender = str(ADDRESS.validate_python(identity))
            if canonical_sender != identity or not canonical_sender.isascii():
                raise HTTPException(403, MISSING)
            if str(ADDRESS.validate_python(grant.target)) != grant.target or not grant.target.isascii():
                raise HTTPException(403, MISSING)
        except ValidationError:
            raise HTTPException(403, MISSING) from None
    else:
        team, _, channel = grant.target.partition("/")
        if (identity != team or not re.fullmatch(r"T[A-Z0-9]{2,32}", team)
                or not re.fullmatch(r"[CG][A-Z0-9]{2,32}", channel)):
            raise HTTPException(403, MISSING)
    return grant, token, digest(connection.tokens), identity


def plan_key(wid, actor, provider):
    return f"delivery-active:{digest(f'{wid}/{actor}/{provider}')}"


def latest_key(wid, actor, provider):
    return f"delivery-latest:{digest(f'{wid}/{actor}/{provider}')}"


def key_for(identifier):
    return f"composer-delivery:{identifier}"


def own_review(db, wid, actor, provider, identifier):
    row = db.get(Operation, key_for(identifier))
    if not row or row.workspace_id != wid or row.kind != REVIEW:
        raise HTTPException(404, MISSING)
    plan = unseal(row.data)
    if plan["actor"] != actor or plan["provider"] != provider:
        raise HTTPException(404, MISSING)
    return row, plan


def summary(row, identifier):
    state = "expired" if row.status == "pending" and row.expires <= time.time() else row.status
    return {"status": state, "operationId": str(identifier)}


def http_transport():
    return httpx.HTTPTransport(retries=0, trust_env=False)


def send(provider, target, draft, identifier, token, identity, wire):
    if provider == "gmail":
        email = EmailMessage()
        email["From"] = identity
        email["To"] = target
        email["Subject"] = draft.subject
        email["Message-ID"] = f"<{identifier}@composer.voz.invalid>"
        email.set_content(draft.text, cte="quoted-printable")
        url = GMAIL_URL
        payload = {"raw": base64.urlsafe_b64encode(email.as_bytes(policy=SMTP)).decode("ascii")}
    else:
        channel = target.split("/", 1)[1]
        url = SLACK_URL
        payload = {
            "channel": channel, "text": draft.text, "mrkdwn": False, "parse": "none",
            "unfurl_links": False, "unfurl_media": False,
        }
    try:
        with httpx.Client(transport=wire, timeout=10, follow_redirects=False, trust_env=False) as client:
            reply = client.post(url, headers={"Authorization": f"Bearer {token}"}, json=payload)
        if reply.status_code in {400, 401, 403, 404, 413, 422, 429}:
            return "rejected", None
        if not reply.is_success:
            return "uncertain", None
        data = reply.json()
    except (httpx.HTTPError, ValueError):
        return "uncertain", None
    if not isinstance(data, dict):
        return "uncertain", None
    if provider == "slack":
        if (data.get("ok") is False and isinstance(data.get("error"), str)
                and data["error"] in SLACK_REJECTIONS):
            return "rejected", None
        if data.get("ok") is not True or data.get("channel") != channel:
            return "uncertain", None
        receipt = data.get("ts")
        pattern = r"[0-9]{1,14}\.[0-9]{1,12}"
    else:
        receipt = data.get("id")
        pattern = r"[A-Za-z0-9_-]{1,160}"
    if not isinstance(receipt, str) or not re.fullmatch(pattern, receipt):
        return "uncertain", None
    return "accepted", receipt


@router.get("/capabilities")
def capabilities(user=Depends(current_user), db=Depends(get_db)):
    w = workspace_for(db, user)
    available = {}
    for provider in SCOPE:
        try:
            grant, _, _, _ = permitted(db, w.id, user.id, provider)
        except HTTPException:
            continue
        available[provider] = grant.target
    return available


@router.post("/{provider}/reviews", status_code=201)
def prepare(provider: Provider, body: DeliveryDraft, user=Depends(current_user), db=Depends(get_db)):
    w = lock_draft(db, user)
    grant, _, credential_version, identity = permitted(db, w.id, user.id, provider)
    if body.target != grant.target or body.revision != draft_version(w):
        raise HTTPException(409, "Cambió el destino o la revisión.")
    if provider == "gmail":
        if body.subject is None:
            raise HTTPException(422, "Indica el asunto del correo.")
        try:
            Draft.plain_subject(body.subject)
        except ValueError:
            raise HTTPException(422, "Usa un asunto de una sola línea.") from None
    elif body.subject is not None or re.search(r"[<>]|@(channel|here|everyone)\b", body.text, re.IGNORECASE):
        raise HTTPException(422, "Usa texto simple sin menciones de difusión.")
    identifier, expires = uuid4(), int(time.time()) + 180
    plan = {"actor": user.id, "workspace": w.id, "provider": provider, "operationId": str(identifier),
            "grant": grant.model_dump(mode="json"), "credentialVersion": credential_version,
            "identity": identity, "draft": body.model_dump(), "expiresAt": expires}
    fingerprint = digest(json.dumps(plan, sort_keys=True))
    row = Operation(id=key_for(identifier), workspace_id=w.id, kind=REVIEW, status="pending",
                    expires=expires, data=seal({**plan, "digest": fingerprint}))
    key = plan_key(w.id, user.id, provider)
    active = db.get(Operation, key)
    if active:
        active.data = str(identifier)
    else:
        db.add(Operation(id=key, workspace_id=w.id, kind="composer-delivery-active", data=str(identifier)))
    db.add(row)
    db.commit()
    return {**summary(row, identifier), "digest": fingerprint, "expiresAt": expires, "preview": {**body.model_dump(), "identity": identity}}


@router.get("/{provider}/receipts/latest")
def latest_receipt(provider: Provider, user=Depends(current_user), db=Depends(get_db)):
    w = workspace_for(db, user)
    latest = db.get(Operation, latest_key(w.id, user.id, provider))
    if not latest or latest.workspace_id != w.id or latest.kind != LATEST:
        return None
    identifier = UUID(latest.data)
    row, _ = own_review(db, w.id, user.id, provider, identifier)
    return summary(row, identifier)


@router.get("/{provider}/reviews/{identifier}")
def receipt(provider: Provider, identifier: UUID, user=Depends(current_user), db=Depends(get_db)):
    # Reconciliation reads our durable acknowledgement; it never resends a message
    # or requests additional provider read scopes.
    w = workspace_for(db, user)
    row, _ = own_review(db, w.id, user.id, provider, identifier)
    return summary(row, identifier)


@router.post("/{provider}/reviews/{identifier}/cancel")
def cancel(provider: Provider, identifier: UUID, user=Depends(current_user), db=Depends(get_db)):
    w = lock_draft(db, user)
    row, plan = own_review(db, w.id, user.id, provider, identifier)
    if row.status not in {"pending", "cancelled"}:
        raise HTTPException(409, "Consulta el estado de la entrega.")
    row.status = "cancelled"
    row.data = seal({"actor": user.id, "provider": provider, "digest": plan["digest"]})
    db.commit()
    return summary(row, identifier)


@router.post("/{provider}/reviews/{identifier}/confirm")
def confirm(provider: Provider, identifier: UUID, body: Confirm, user=Depends(current_user), db=Depends(get_db),
            wire=Depends(http_transport)):
    w = lock_draft(db, user)
    wid = w.id
    row, plan = own_review(db, wid, user.id, provider, identifier)
    if not body.confirm or body.digest != plan["digest"]:
        raise HTTPException(409, "La confirmación no coincide con la revisión.")
    if row.status in {"accepted", "uncertain", "rejected"}:
        return summary(row, identifier)
    active = db.get(Operation, plan_key(wid, user.id, provider))
    if (row.status != "pending" or row.expires <= time.time() or not active or active.data != str(identifier)):
        raise HTTPException(409, "La revisión cambió o venció.")
    grant, token, credential_version, identity = permitted(db, wid, user.id, provider)
    draft = DeliveryDraft.model_validate(plan["draft"])
    rebound = {**plan, "grant": grant.model_dump(mode="json"), "credentialVersion": credential_version,
               "identity": identity}
    rebound.pop("digest")
    if (plan["operationId"] != str(identifier) or draft.revision != draft_version(w) or draft.target != grant.target
            or digest(json.dumps(rebound, sort_keys=True)) != body.digest):
        raise HTTPException(409, "Cambió el destino, contenido o permiso revisado.")
    fingerprint = digest(json.dumps([wid, provider, draft.target, draft.subject, draft.text]))
    claim_key = f"composer-claim:{fingerprint}"
    target_key = f"composer-target:{digest(json.dumps([wid, provider, draft.target]))}"
    if db.get(Operation, target_key) or db.get(Operation, claim_key):
        raise HTTPException(409, "Ya hay un recibo para este contenido y destino. Consulta la operación anterior.")
    marker = {"actor": user.id, "provider": provider, "digest": body.digest}
    row.status = "uncertain"
    row.data = seal(marker)
    claim = Operation(id=claim_key, workspace_id=wid, kind=CLAIM, status="uncertain",
                      data=seal({"operationId": str(identifier)}))
    guard = Operation(id=target_key, workspace_id=wid, kind=UNCERTAIN, status="uncertain",
                      data=str(identifier))
    latest = db.get(Operation, latest_key(wid, user.id, provider))
    if latest is None:
        latest = Operation(id=latest_key(wid, user.id, provider), workspace_id=wid, kind=LATEST)
        db.add(latest)
    latest.data = str(identifier)
    db.add_all([claim, guard])
    db.commit()
    state, acknowledgment = send(provider, draft.target, draft, identifier, token, identity, wire)
    # Store both state and acknowledgment atomically. A crash before this commit
    # leaves an uncertain receipt and a durable claim that prevents another POST.
    row.status = claim.status = state
    claim.data = seal({"operationId": str(identifier), "acknowledgment": acknowledgment})
    if state != "uncertain":
        db.delete(guard)
    db.commit()
    return summary(row, identifier)
