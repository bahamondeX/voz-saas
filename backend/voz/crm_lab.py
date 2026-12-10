"""CRM receipts and idempotent local proposals for Phase 2, batch 2."""

import json
import time
from typing import Literal
from uuid import uuid4

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .b2b_connectors import ConnectorFailure
from .catalog_cases import NO_MATCH
from .config import settings
from .crm_connectors import CATALOG_BATCHES, Case, Provider, fixture_result, lookup
from .db import Operation, Workspace, get_db
from .retail_connectors import Strict
from .security import current_user, digest

router = APIRouter(prefix="/api/v1/studio/crm-lab")
READ = "voz-crm-read"
DRAFT = "voz-crm-draft"
BOUND_CRM = {
    "Salesforce", "Pipedrive", "Intercom", "Freshdesk", "Asana", "Linear",
    "Airtable", "WooCommerce", "Calendly", "DocuSign", "Zoom", "QuickBooks Online", "Telegram",
}
CHANGES = {
    **{key: value for batch in CATALOG_BATCHES for key, value in batch.CHANGES.items()},
    "Salesforce": [
        ("Oportunidad", "Proponer la etapa de cualificación"),
        ("Tarea de cuenta", "Revisar requisitos con el cliente"),
        ("Nota interna", "Registrar la revisión comercial del caso"),
    ],
    "Pipedrive": [
        (
            "Nuevo prospecto",
            "Proponer el alta de un prospecto de seguimiento, sujeto a comprobación de duplicados",
        ),
        ("Negocio relacionado", "Proponer el movimiento a cualificación tras verificar su vinculación"),
        ("Siguiente actividad", "Programar una revisión comercial del prospecto"),
    ],
    "Intercom": [
        ("Nota interna", "Resumir el caso para el equipo de soporte"),
        ("Derivación", "Proponer la transferencia de la conversación a soporte de segundo nivel"),
    ],
    "Freshdesk": [
        ("Nuevo ticket", "Proponer un ticket de seguimiento del caso"),
        ("Clasificación", "Asignar la categoría Consulta de laboratorio"),
        ("Equipo", "Proponer la asignación al equipo de soporte de laboratorio"),
    ],
}


class Query(Strict):
    provider: Provider
    mode: Literal["fixture", "sandbox"]


def scope(db: Session = Depends(get_db), user=Depends(current_user)):
    s = settings()
    if s.secure or not s.acceptance_environment or not s.studio_crm_lab:
        raise HTTPException(404, "Laboratorio no disponible.")
    try:
        case = Case.model_validate_json(s.acceptance_crm_json.get_secret_value())
    except ValidationError:
        raise HTTPException(409, "Falta vincular el inventario de laboratorio.") from None
    owner = db.scalar(select(Workspace.id).where(Workspace.owner_id == user.id))
    if case.workspace != owner:
        raise HTTPException(409, "Este workspace no tiene acceso al laboratorio.")
    return case


def public(row):
    data = json.loads(row.data)
    data.pop("notion_grant", None)
    data.pop("resource_grant", None)
    return {"id": row.id, "status": row.status, **data}


def notion_grant(lab):
    grant = lab.notion
    if grant is None:
        return None
    return digest(f"{grant.parent}/{grant.page}/{sorted(grant.scopes)}/{grant.token.get_secret_value()}")


def resource_grant(lab, provider):
    grant = getattr(lab, provider.lower().replace(" ", "_"))
    if grant is None:
        return None
    binding = grant.model_dump(mode="json", exclude={"token", "scopes"})
    binding["scopes"] = sorted(grant.scopes)
    binding["credential"] = digest(grant.token.get_secret_value())
    return digest(json.dumps(binding, sort_keys=True))


@router.post("/read", status_code=201)
async def read(body: Query, lab=Depends(scope), db: Session = Depends(get_db)):
    status = "done"
    if body.mode == "fixture":
        origin = "Simulación"
        outcome = fixture_result(body.provider, lab.reference)
    else:
        try:
            outcome = await lookup(body.provider, lab)
            origin = "Proveedor real"
        except (
            ConnectorFailure,
            TimeoutError,
            httpx.RequestError,
            ValueError,
            KeyError,
            TypeError,
            AttributeError,
        ) as exc:
            status, origin = "blocked", "Sin ejecución verificada"
            outcome = (
                "Bloqueada por credencial externa"
                if isinstance(exc, ConnectorFailure) and exc.code in {"blocked", "denied"}
                else "No se pudo verificar la referencia en el sandbox."
            )
    row = Operation(
        id=uuid4().hex,
        kind=READ,
        workspace_id=lab.workspace,
        status=status,
        expires=int(time.time()) + 900,
        data=json.dumps(
            {
                "provider": body.provider,
                "mode": body.mode,
                "case": lab.reference,
                "origin": origin,
                "outcome": outcome,
                **({"resource_grant": resource_grant(lab, body.provider)}
                   if body.mode == "sandbox" and body.provider in BOUND_CRM else {}),
                **({"notion_grant": notion_grant(lab)} if body.provider == "Notion" and body.mode == "sandbox" else {}),
            }
        ),
    )
    db.add(row)
    db.commit()
    return public(row)


@router.post("/{source_id}/prepare", status_code=201)
def prepare(source_id: str, lab=Depends(scope), db: Session = Depends(get_db)):
    row = db.scalar(
        select(Operation).where(
            Operation.id == source_id, Operation.workspace_id == lab.workspace, Operation.kind == READ
        )
    )
    if not row or row.status != "done" or row.expires <= time.time():
        raise HTTPException(409, "Se requiere una consulta verificada o simulada en este workspace.")
    data = json.loads(row.data)
    if data["case"] != lab.reference:
        raise HTTPException(409, "La referencia del caso cambió.")
    if data["provider"] == "Notion" and data["mode"] == "sandbox":
        current = notion_grant(lab)
        if not current or current != data.get("notion_grant"):
            raise HTTPException(409, "La página o el permiso de Notion cambió. Vuelve a consultar el caso.")
    if data["mode"] == "sandbox" and data["provider"] in BOUND_CRM:
        current = resource_grant(lab, data["provider"])
        if not current or current != data.get("resource_grant"):
            raise HTTPException(409, "Cambió el recurso o su permiso. Vuelve a consultar el caso.")
    key = row.id + ":draft"
    if draft := db.get(Operation, key):
        return public(draft)
    proposals = CHANGES[data["provider"]]
    if data["provider"] == "Linear" and data["outcome"] == NO_MATCH:
        proposals = [("Equipo del caso", "Proponer una nueva incidencia para la referencia consultada.")]
    changes = [{"target": target, "proposal": proposal} for target, proposal in proposals]
    draft = Operation(
        id=key,
        workspace_id=row.workspace_id,
        kind=DRAFT,
        status="pending_approval",
        expires=row.expires,
        data=json.dumps(
            {
                "provider": data["provider"],
                "mode": data["mode"],
                "case": data["case"],
                "origin": "Borrador local",
                "changes": changes,
                "read_outcome": data["outcome"],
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
        draft = db.get(Operation, key)
        if not draft or draft.workspace_id != lab.workspace:
            raise
    return public(draft)
