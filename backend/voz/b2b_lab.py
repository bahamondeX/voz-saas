"""Voz Studio Phase 1A: direct sandbox reads and a reviewed local proposals."""

import asyncio
import json
import time
from typing import Literal
from uuid import uuid4

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, ValidationError
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .b2b_connectors import CONNECTORS, ConnectorFailure, ReadResult, Sandbox, SandboxOwner
from .config import settings
from .db import Operation, User, get_db
from .security import current_user, digest, workspace_for

router = APIRouter(prefix="/api/v1/studio/b2b-lab")
READ = "voz-b2b-read"
DRAFT = "voz-b2b-escalation"
CASE = "B2B-LAB-1A"
Provider = Literal["HubSpot", "Zendesk", "Slack"]
PREVIEWS = {
    "HubSpot": "Revisar el seguimiento del contacto de prueba verificado.",
    "Zendesk": "Preparar una nota interna para revisar el ticket de prueba.",
    "Slack": "Atención B2B: revisar el caso de soporte verificado.",
}
FAILURES = {
    "blocked": "Falta una credencial o un recurso del sandbox.",
    "denied": "El proveedor no autorizó esta consulta.",
    "limit": "El proveedor alcanzó su límite de consultas.",
    "unavailable": "El proveedor no está disponible en este momento.",
    "protocol": "La respuesta del proveedor no coincide con el contrato.",
    "timeout": "El proveedor superó el tiempo de respuesta.",
}


class Run(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["simulation", "sandbox"]


class Confirm(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirm: Literal[True]


def workspace(db, user):
    s = settings()
    if not s.studio_b2b_lab or s.secure:
        raise HTTPException(404, "Laboratorio no disponible.")
    return workspace_for(db, user)


def inventory_for(wid, *, reject_foreign=False):
    s = settings()
    if not s.acceptance_environment:
        return None
    raw = s.acceptance_b2b_json.get_secret_value()
    if not raw:
        return None
    try:
        binding = SandboxOwner.model_validate_json(raw)
    except ValidationError:
        return None
    # Resolve the binding before deserializing provider grants.
    if binding.workspace == wid:
        return raw
    if reject_foreign:
        raise HTTPException(409, "Este workspace no tiene acceso al laboratorio B2B.")
    return None


def load_grant(inventory):
    if not inventory:
        return None
    try:
        return Sandbox.model_validate_json(inventory)
    except ValidationError:
        return None


def public(row):
    data = json.loads(row.data)
    data.pop("read_bindings", None)
    if row.kind == DRAFT:
        data.setdefault("executed", False)
    return {"id": row.id, "status": row.status, **data}


def read_binding(lab, provider):
    if not lab:
        return None
    if provider == "HubSpot":
        target, grant = (lab.hubspot_portal, lab.hubspot_contact), lab.hubspot_contacts
        if not grant or grant.portal != lab.hubspot_portal:
            return None
    elif provider == "Zendesk":
        target, grant = (lab.zendesk_subdomain, lab.zendesk_ticket), lab.zendesk
    else:
        target, grant = (lab.slack_channel,), lab.slack
    if not grant or not all(target):
        return None
    return digest(json.dumps([target, sorted(grant.scopes), digest(grant.token.get_secret_value())]))


def require_read_bindings(data, inventory, provider):
    if data["mode"] != "sandbox":
        return
    grant = load_grant(inventory)
    required = ("HubSpot", "Zendesk", "Slack") if provider == "Slack" else (provider,)
    bindings = data.get("read_bindings", {})
    for item in required:
        binding = read_binding(grant, item)
        if not binding or bindings.get(item) != binding:
            raise HTTPException(409, "Cambió el recurso o su permiso. Vuelve a consultar el caso.")


def owned(db, wid, key, kind):
    row = db.scalar(
        select(Operation).where(Operation.id == key, Operation.workspace_id == wid, Operation.kind == kind)
    )
    if row is None:
        raise HTTPException(404, "Recibo no disponible.")
    return row


def label(connector, mode, *, result=None, error=None):
    row = {
        "provider": connector.provider,
        "kind": "read",
        "transport": connector.transport if mode == "sandbox" else "fixture",
        "provenance": "Proveedor real"
        if mode == "sandbox" and result
        else "Simulación"
        if mode == "simulation"
        else "Sin ejecución verificada",
        "status": "Completada" if result else "Bloqueada" if error == "blocked" else "No completada",
    }
    return row | ({"outcome": result.outcome} if result else {"outcome": FAILURES[error]})


async def read_one(connector, lab):
    if not lab:
        return label(connector, "sandbox", error="blocked")
    try:
        async with asyncio.timeout(2.5):
            async with httpx.AsyncClient(timeout=2, follow_redirects=False, trust_env=False) as client:
                result = await connector.read(client, lab)
    except ConnectorFailure as exc:
        return label(connector, "sandbox", error=exc.code)
    except (TimeoutError, httpx.TimeoutException):
        return label(connector, "sandbox", error="timeout")
    except httpx.RequestError:
        return label(connector, "sandbox", error="unavailable")
    except (ValueError, TypeError, AttributeError, KeyError):
        return label(connector, "sandbox", error="protocol")
    return label(connector, "sandbox", result=result)


@router.get("")
def state(user: User = Depends(current_user), db: Session = Depends(get_db)):
    w = workspace(db, user)
    rows = db.scalars(
        select(Operation)
        .where(
            Operation.workspace_id == w.id,
            Operation.kind.in_((READ, DRAFT)),
            Operation.expires > int(time.time()),
        )
        .order_by(Operation.expires.desc())
        .limit(12)
    )
    return {"sandbox": load_grant(inventory_for(w.id)) is not None, "history": [public(row) for row in rows]}


@router.post("/read", status_code=201)
async def read_case(body: Run, user: User = Depends(current_user), db: Session = Depends(get_db)):
    w = workspace(db, user)
    inventory = inventory_for(w.id, reject_foreign=True)
    bindings = {}
    if body.mode == "simulation":
        receipts = [
            label(
                connector,
                body.mode,
                result=ReadResult(
                    outcome=("Canal habilitado" if connector.provider == "Slack" else "Encontrado")
                ),
            )
            for connector in CONNECTORS
        ]
    else:
        grant = load_grant(inventory)
        receipts = await asyncio.gather(*(read_one(c, grant) for c in CONNECTORS))
        bindings = {
            provider: read_binding(grant, provider)
            for provider in ("HubSpot", "Zendesk", "Slack")
        }
    ready = [receipt["outcome"] for receipt in receipts] == ["Encontrado", "Encontrado", "Canal habilitado"]
    row = Operation(
        id=uuid4().hex,
        workspace_id=w.id,
        kind=READ,
        expires=int(time.time()) + 900,
        status="done" if ready else "incomplete",
        data=json.dumps({"mode": body.mode, "kind": "read", "receipts": receipts, "case": CASE, "read_bindings": bindings}),
    )
    db.add(row)
    db.commit()
    return public(row)


@router.post("/{read_id}/prepare", status_code=201)
def prepare(
    read_id: str,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    provider: Provider = "Slack",
):
    w = workspace(db, user)
    inventory = inventory_for(w.id, reject_foreign=True)
    source = owned(db, w.id, read_id, READ)
    data = json.loads(source.data)
    verified = (
        source.status == "done"
        if provider == "Slack"
        else any(
            receipt["provider"] == provider
            and receipt["status"] == "Completada"
            and receipt["outcome"] == "Encontrado"
            for receipt in data["receipts"]
        )
    )
    if not verified or source.expires <= time.time():
        raise HTTPException(409, "Vuelve a consultar el caso antes de preparar el borrador.")
    require_read_bindings(data, inventory, provider)
    key = source.id + ":" + provider.lower()
    if row := db.get(Operation, key):
        return public(row)
    payload = {
        "mode": data["mode"],
        "kind": "side_effect",
        "provider": provider,
        "provenance": "Borrador local",
        "case": CASE,
        "preview": f"{CASE} · {PREVIEWS[provider]}",
        "sent": False,
        "executed": False,
    }
    row = Operation(
        id=key,
        workspace_id=w.id,
        kind=DRAFT,
        status="pending_approval",
        data=json.dumps(payload),
        expires=source.expires,
    )
    db.add(row)
    try:
        db.commit()
    except IntegrityError:
        # A concurrent identical prepare can only recover the same owned record.
        db.rollback()
        return public(owned(db, w.id, key, DRAFT))
    return public(row)


@router.post("/{draft_id}/approve")
def approve(draft_id: str, body: Confirm, user: User = Depends(current_user), db: Session = Depends(get_db)):
    w = workspace(db, user)
    row = owned(db, w.id, draft_id, DRAFT)
    if row.expires <= time.time():
        raise HTTPException(409, "Este borrador venció.")
    # This read-only sandbox never posts to Slack. Approval exercises the review step only.
    data = json.loads(row.data)
    if data["provider"] != "Slack":
        raise HTTPException(409, "El borrador requiere revisión.")
    status = "approved_simulation" if data["mode"] == "simulation" else "approved_local"
    if row.status == status:
        return public(row)
    if data["mode"] == "sandbox":
        source = owned(db, w.id, row.id.removesuffix(":slack"), READ)
        if source.status != "done" or source.expires <= time.time():
            raise HTTPException(409, "Vuelve a consultar el caso antes de aprobar.")
        require_read_bindings(json.loads(source.data), inventory_for(w.id, reject_foreign=True), "Slack")
    db.execute(
        update(Operation)
        .where(
            Operation.id == row.id,
            Operation.workspace_id == w.id,
            Operation.kind == DRAFT,
            Operation.status == "pending_approval",
        )
        .values(status=status)
    )
    db.commit()
    return public(row)
