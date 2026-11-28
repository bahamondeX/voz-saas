"""Voz Studio Phase 1A: direct sandbox reads and a reviewed local escalation."""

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

from .b2b_connectors import CONNECTORS, ConnectorFailure, ReadResult, Sandbox
from .config import settings
from .db import Operation, User, Workspace, get_db
from .security import current_user

router = APIRouter(prefix="/api/v1/studio/b2b-lab")
READ = "voz-b2b-read"
DRAFT = "voz-b2b-escalation"
CASE = "B2B-LAB-1A"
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
    return db.scalars(select(Workspace).where(Workspace.owner_id == user.id)).one()


def grant_for(wid):
    raw = settings().acceptance_b2b_json.get_secret_value()
    if not (settings().acceptance_environment and raw):
        return None
    try:
        grant = Sandbox.model_validate_json(raw)
    except ValidationError:
        return None
    return grant if grant.workspace == wid else None


def public(row):
    return {"id": row.id, "status": row.status, **json.loads(row.data)}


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
    return {"sandbox": grant_for(w.id) is not None, "history": [public(row) for row in rows]}


@router.post("/read", status_code=201)
async def read_case(body: Run, user: User = Depends(current_user), db: Session = Depends(get_db)):
    w = workspace(db, user)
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
        receipts = await asyncio.gather(*(read_one(c, grant_for(w.id)) for c in CONNECTORS))
    ready = [receipt["outcome"] for receipt in receipts] == ["Encontrado", "Encontrado", "Canal habilitado"]
    row = Operation(
        id=uuid4().hex,
        workspace_id=w.id,
        kind=READ,
        expires=int(time.time()) + 900,
        status="done" if ready else "incomplete",
        data=json.dumps({"mode": body.mode, "kind": "read", "receipts": receipts, "case": CASE}),
    )
    db.add(row)
    db.commit()
    return public(row)


@router.post("/{read_id}/prepare", status_code=201)
def prepare(read_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    w = workspace(db, user)
    source = owned(db, w.id, read_id, READ)
    if source.status != "done" or source.expires <= time.time():
        raise HTTPException(409, "Vuelve a consultar el caso antes de preparar la escalación.")
    key = source.id + ":slack"
    if row := db.get(Operation, key):
        return public(row)
    preview = f"{CASE} · Atención B2B: revisar el caso de soporte verificado."
    payload = {
        "mode": json.loads(source.data)["mode"],
        "kind": "side_effect",
        "provider": "Slack",
        "provenance": "Borrador local",
        "case": CASE,
        "preview": preview,
        "sent": False,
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
    status = "approved_simulation" if json.loads(row.data)["mode"] == "simulation" else "approved_local"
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
