"""Local-only review, wire simulation and receipt. No provider egress."""

import json
import time
from typing import Literal
from uuid import UUID, uuid4

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError
from sqlalchemy.orm import Session

from . import studio_delivery_transport as transport
from . import studio_gmail_draft_fixture as gmail
from . import studio_slack_draft_fixture as slack
from .config import settings
from .db import Operation, get_db
from .security import current_user, digest, seal, unseal
from .studio_receipts import finish_fixture_review
from .workspaces import lock_draft

router = APIRouter(prefix="/api/v1/studio/fixtures/delivery-rehearsal/{provider}")
Provider = Literal["gmail", "slack"]
REVIEW = "delivery-rehearsal-review"
RECEIPT = "delivery-rehearsal-receipt"
OBSERVATION = "delivery-rehearsal-observation"
MISSING = "Simulación de entrega no disponible."
LABEL = "Simulación: no enviado"


class Grant(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    actor: str = Field(min_length=1, max_length=64)
    target: str = Field(min_length=1, max_length=254)
    revision: str = Field(min_length=1, max_length=48)
    expiresAt: int = Field(gt=0)


GRANTS = TypeAdapter(dict[str, dict[Provider, Grant]])


class Prepare(BaseModel):
    model_config = ConfigDict(extra="forbid")
    draftId: UUID


def enabled(db, provider):
    fixture = gmail if provider == "gmail" else slack
    return settings().studio_delivery_rehearsal_fixture and fixture.enabled(db)


def configured_grant(wid, actor, provider):
    try:
        permission = GRANTS.validate_json(settings().studio_delivery_rehearsal_fixture_grants).get(wid, {}).get(provider)
    except ValidationError:
        return None
    if permission and permission.actor == actor and permission.expiresAt > time.time():
        return permission


def workspace(db, user, provider):
    if not enabled(db, provider):
        raise HTTPException(404, MISSING)
    return lock_draft(db, user).id


def saved_draft(db, user, provider, draft_id):
    if provider == "gmail":
        grant, wid, actor = gmail.scope(db, user)
        active = db.get(Operation, gmail.active_key(wid, actor))
        fixture = gmail
    else:
        grant, binding = slack.scope(db, user)
        wid, actor = binding["workspace"], binding["actor"]
        active = db.get(Operation, slack.active_review_key(wid, actor))
        fixture = slack
    row = db.get(Operation, f"{provider}-draft:{draft_id}")
    if not row or row.workspace_id != wid or row.kind != fixture.COPY or row.status != "done":
        raise HTTPException(404, MISSING)
    saved = unseal(row.data)
    if saved.pop("actor") != actor:
        raise HTTPException(404, MISSING)
    if not active or active.data != str(draft_id):
        raise HTTPException(409, "El borrador cambió. Guarda y revisa el borrador vigente.")
    if provider == "gmail":
        target = saved["to"]
        draft = gmail.Draft.model_validate({k: v for k, v in saved.items() if k not in {"attachment", "contentType"}})
        allowed = grant and gmail.can_save(grant, target) and gmail.reviewed_draft(draft, grant, actor) == saved
    else:
        channel = slack.authorized(grant).get(saved["channel"]["id"])
        target = f"{saved['channel']['team']}/{saved['channel']['id']}"
        allowed = channel and slack.can_save(grant, channel) and slack.metadata(channel, grant) == saved["channel"]
    permission = configured_grant(wid, actor, provider)
    if not allowed or not permission or permission.target != target:
        raise HTTPException(403, "Este borrador no tiene permiso para simular la entrega.")
    return saved, digest(grant.model_dump_json()), digest(permission.model_dump_json())


def receipt_key(wid, provider):
    return f"delivery-simulation:{wid}:{provider}"


def reconcile(db, wid, actor, provider, identifier, row, plan):
    if row.status != "uncertain":
        return
    reservation = db.get(Operation, receipt_key(wid, provider))
    expected = {"actor": actor, "operationId": str(identifier), "sent": False}
    observed = db.get(Operation, f"delivery-observed:{identifier}")
    if (reservation and reservation.workspace_id == wid and reservation.kind == RECEIPT
            and reservation.status == "uncertain" and unseal(reservation.data) == expected
            and observed and observed.workspace_id == wid and observed.kind == OBSERVATION
            and unseal(observed.data) == expected):
        reservation.status = "simulated"
        finish(row, plan, "simulated")
        db.commit()


def operation(db, wid, actor, provider, identifier):
    row = db.get(Operation, f"delivery-review:{identifier}")
    if not row or row.workspace_id != wid or row.kind != REVIEW:
        raise HTTPException(404, MISSING)
    plan = unseal(row.data)
    if plan["actor"] != actor or plan["provider"] != provider:
        raise HTTPException(404, MISSING)
    return row, plan


def summary(row, identifier):
    status = "expired" if row.status == "pending" and row.expires <= time.time() else row.status
    return {"simulation": True, "sent": False, "label": LABEL, "status": status, "operationId": str(identifier)}


def finish(row, plan, status):
    # Preserve the provider discriminator in this shared review namespace.
    finish_fixture_review(row, plan, status)
    row.data = seal({**unseal(row.data), "provider": plan["provider"]})


@router.post("/reviews", status_code=201)
def prepare(provider: Provider, body: Prepare, user=Depends(current_user), db: Session = Depends(get_db)):
    wid = workspace(db, user, provider)
    if db.get(Operation, receipt_key(wid, provider)):
        raise HTTPException(409, "Ya se registró una simulación para este proveedor.")
    saved, draft_grant, rehearsal_grant = saved_draft(db, user, provider, body.draftId)
    identifier, expires = uuid4(), int(time.time()) + 180
    plan = {"actor": user.id, "workspace": wid, "provider": provider, "operationId": str(identifier),
            "draftId": str(body.draftId), "draftGrant": draft_grant, "rehearsalGrant": rehearsal_grant, "expiresAt": expires, "preview": saved}
    fingerprint = digest(json.dumps(plan, sort_keys=True))
    row = Operation(id=f"delivery-review:{identifier}", workspace_id=wid, kind=REVIEW, status="pending",
                    expires=expires, data=seal({**plan, "digest": fingerprint}))
    db.add(row)
    db.commit()
    return {**summary(row, identifier), "digest": fingerprint, "expiresAt": expires, "preview": saved}


@router.get("/reviews/{identifier}")
def receipt(provider: Provider, identifier: UUID, user=Depends(current_user), db: Session = Depends(get_db)):
    wid = workspace(db, user, provider)
    row, plan = operation(db, wid, user.id, provider, identifier)
    reconcile(db, wid, user.id, provider, identifier, row, plan)
    return summary(row, identifier)


@router.post("/reviews/{identifier}/cancel")
def cancel(provider: Provider, identifier: UUID, user=Depends(current_user), db: Session = Depends(get_db)):
    wid = workspace(db, user, provider)
    row, plan = operation(db, wid, user.id, provider, identifier)
    if row.status not in {"pending", "cancelled"}:
        raise HTTPException(409, "Consulta el estado de la simulación.")
    finish(row, plan, "cancelled")
    db.commit()
    return summary(row, identifier)


@router.post("/reviews/{identifier}/confirm")
def confirm(provider: Provider, identifier: UUID, body: gmail.Confirm, user=Depends(current_user),
            db: Session = Depends(get_db)):
    wid = workspace(db, user, provider)
    row, plan = operation(db, wid, user.id, provider, identifier)
    key = receipt_key(wid, provider)
    if (not body.confirm or row.status != "pending" or row.expires <= time.time()
            or body.digest != plan["digest"] or db.get(Operation, key)):
        raise HTTPException(409, "La revisión cambió, venció o ya fue procesada. Consulta su estado.")
    saved, draft_grant, rehearsal_grant = saved_draft(db, user, provider, UUID(plan["draftId"]))
    payload = {**plan, "preview": saved, "draftGrant": draft_grant, "rehearsalGrant": rehearsal_grant}
    payload.pop("digest")
    if plan["operationId"] != str(identifier) or digest(json.dumps(payload, sort_keys=True)) != body.digest:
        raise HTTPException(409, "Cambió el contenido, adjunto, destino o permiso.")
    request_data = transport.request_for(provider, saved, identifier)
    expected = seal({"actor": user.id, "operationId": str(identifier), "sent": False})
    # Persist the reservation before the fixture call. A retry can only read the receipt.
    db.add(Operation(id=key, workspace_id=wid, kind=RECEIPT, status="uncertain", data=expected))
    finish(row, plan, "uncertain")
    db.commit()

    def observe():
        db.add(Operation(id=f"delivery-observed:{identifier}", workspace_id=wid,
                         kind=OBSERVATION, status="observed", data=expected))
        db.commit()

    try:
        transport.dispatch(provider, request_data, identifier, observe).raise_for_status()
    except httpx.HTTPError:
        return summary(row, identifier)
    # Reacquire the workspace lock for the same transition as GET reconciliation.
    workspace(db, user, provider)
    row, plan = operation(db, wid, user.id, provider, identifier)
    reconcile(db, wid, user.id, provider, identifier, row, plan)
    return summary(row, identifier)
