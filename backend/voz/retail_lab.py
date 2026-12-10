"""Commerce acceptance in the owner workspace. All proposed actions stay local."""

import json
import time
from uuid import uuid4

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field, SecretStr, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .b2b_connectors import ConnectorFailure
from .config import settings
from .db import Operation, Workspace, get_db
from .retail_connectors import Mode, Provider, RetailSandbox, Strict, lookup
from .security import current_user, digest

router = APIRouter(prefix="/api/v1/studio/retail-lab")
READ = "voz-retail-read"
PROPOSAL = "voz-retail-proposal"
PROPOSALS = {
    "Stripe": "Revisar internamente el estado de la factura de prueba del caso.",
    "Shopify": "Revisar la devolución del pedido sintético del caso.",
    "WhatsApp": "Plantilla de seguimiento · Hola, hemos registrado tu consulta de prueba. Te avisaremos cuando haya una actualización.",
}


class Query(Strict):
    provider: Provider
    mode: Mode
    proof: SecretStr | None = Field(default=None, max_length=200)


def scope(db: Session = Depends(get_db), user=Depends(current_user)):
    s = settings()
    if s.secure or not s.studio_retail_lab or not s.acceptance_environment:
        raise HTTPException(404, "Laboratorio no disponible.")
    wid = db.scalars(select(Workspace.id).where(Workspace.owner_id == user.id)).one()
    try:
        lab = RetailSandbox.model_validate_json(s.acceptance_retail_json.get_secret_value())
    except ValidationError:
        raise HTTPException(409, "Falta vincular el laboratorio.") from None
    if wid != lab.workspace:
        raise HTTPException(409, "Este espacio no tiene acceso al laboratorio.")
    return lab


def public(row):
    data = json.loads(row.data)
    data.pop("shopify_binding", None)
    return {"id": row.id, "status": row.status, **data}


def shopify_binding(lab):
    grant = lab.shopify
    if grant is None or grant.proof_expires <= time.time():
        return None
    claims = [
        grant.shop, grant.order, grant.subject_tag, grant.proof_expires,
        digest(grant.identity_proof.get_secret_value()), digest(grant.token.get_secret_value()),
    ]
    return digest(json.dumps(claims))


@router.post("/read", status_code=201)
async def read(body: Query, lab=Depends(scope), db: Session = Depends(get_db)):
    try:
        outcome = await lookup(body.provider, body.mode, lab, body.proof)
        status = "done"
        origin = "Proveedor real" if body.mode == "sandbox" else "Simulación"
    except (
        ConnectorFailure,
        TimeoutError,
        httpx.RequestError,
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
    ):
        outcome = "Consulta sin verificar. Revisa la identidad, el fixture y el acceso al sandbox."
        if body.provider == "WhatsApp" and body.mode == "sandbox":
            outcome = "Falta un evento de entrega verificable de este sandbox."
        if body.provider == "Stripe" and not lab.stripe:
            outcome = "Bloqueada por credencial externa"
        status = "blocked"
        origin = "Sin ejecución verificada"
    data = {"provider": body.provider, "mode": body.mode, "origin": origin, "outcome": outcome}
    if body.provider == "Shopify" and body.mode == "sandbox" and status == "done":
        data["shopify_binding"] = shopify_binding(lab)
    row = Operation(
        id=uuid4().hex,
        workspace_id=lab.workspace,
        kind=READ,
        status=status,
        expires=int(time.time()) + 900,
        data=json.dumps(data),
    )
    db.add(row)
    db.commit()
    return public(row)


@router.post("/{source_id}/prepare", status_code=201)
def prepare(source_id: str, lab=Depends(scope), db: Session = Depends(get_db)):
    row = db.scalar(
        select(Operation).where(
            Operation.workspace_id == lab.workspace, Operation.kind == READ, Operation.id == source_id
        )
    )
    if row is None or row.expires <= time.time():
        raise HTTPException(409, "Vuelve a consultar el caso.")
    data = json.loads(row.data)
    if data["provider"] not in PROPOSALS:
        raise HTTPException(409, "Este servicio ya no está disponible en el laboratorio.")
    if row.status != "done" and data["provider"] != "WhatsApp":
        raise HTTPException(409, "Falta verificar el caso.")
    if data["provider"] == "Shopify" and data["mode"] == "sandbox":
        binding = shopify_binding(lab)
        if not binding or binding != data.get("shopify_binding"):
            raise HTTPException(409, "Cambió el pedido o su permiso. Vuelve a consultar el caso.")
    draft_id = row.id + ":draft"
    existing = db.get(Operation, draft_id)
    if existing:
        return public(existing)
    draft = Operation(
        id=draft_id,
        workspace_id=lab.workspace,
        kind=PROPOSAL,
        status="pending_approval",
        expires=row.expires,
        data=json.dumps(
            {
                "provider": data["provider"],
                "mode": data["mode"],
                "origin": "Borrador local",
                "outcome": PROPOSALS[data["provider"]],
                "sent": False,
                "executed": False,
            }
        ),
    )
    db.add(draft)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = db.get(Operation, draft_id)
        if existing is None or existing.workspace_id != lab.workspace:
            raise
        return public(existing)
    return public(draft)
