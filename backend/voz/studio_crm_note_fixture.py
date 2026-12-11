"""Reviewed operational notes on disposable PostgreSQL copies."""

import json
import time
from dataclasses import dataclass
from typing import Literal
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictBool, TypeAdapter, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import settings
from .db import Operation, Workspace, get_db
from .security import current_user, digest, seal, unseal, workspace_for
from .studio_drive_fixture import issue, verify, words
from .studio_receipts import ReceiptSummary

PREFIX = "/api/v1/studio/fixtures"
Provider = Literal["zendesk", "hubspot", "woocommerce", "shopify"]
router = APIRouter(prefix=PREFIX + "/{provider}")
MISSING = "Recurso o revisión de laboratorio no disponible."


@dataclass(frozen=True)
class Resource:
    id: int
    reference: str
    subject: str
    context: str
    revision: str


ZENDESK_TICKETS = {
    "taller": (
        Resource(1101, "LAB-TALLER-1", "Seguimiento de mantenimiento", "Recepción", "t1"),
        Resource(1102, "LAB-TALLER-2", "Seguimiento de mantenimiento", "Inspección", "t2"),
        Resource(1103, "LAB-TALLER-3", "Seguimiento de mantenimiento", "Planificación", "t3"),
        Resource(1104, "LAB-TALLER-4", "Seguimiento de mantenimiento", "Almacén", "t4"),
        Resource(1199, "LAB-TALLER-99", "Seguimiento privado fuera del piloto", "Oculto", "t9"),
    ),
    "recepcion": (Resource(2101, "LAB-RECEP-1", "Seguimiento de mantenimiento", "Otra sede", "r1"),),
}


HUBSPOT_CONTACTS = {
    "taller": (
        Resource(301, "CRM-TALLER-1", "Recepción taller", "Mantenimiento", "c1"),
        Resource(302, "CRM-TALLER-2", "Recepción taller", "Repuestos", "c2"),
        Resource(399, "CRM-TALLER-99", "Contacto fuera del piloto", "Reservado", "c9"),
    ),
    "recepcion": (Resource(301, "CRM-RECEP-1", "Recepción taller", "Otra sede", "c3"),),
}
ORDERS = {"taller": (
    Resource(723, "LAB-PEDIDO-1", "Incidencia de repuesto", "SKU-FILTRO", "o1"),
    Resource(724, "LAB-PEDIDO-2", "Incidencia de repuesto", "SKU-CORREA", "o2"),
    Resource(729, "LAB-PEDIDO-9", "Incidencia fuera del piloto", "SKU-OCULTO", "o9"),
), "recepcion": (
    Resource(723, "LAB-OTRA-TIENDA", "Incidencia de repuesto", "SKU-OTRO", "u1"),
)}
COMMERCE = {"woocommerce", "shopify"}
RESOURCES = {"zendesk": ZENDESK_TICKETS, "hubspot": HUBSPOT_CONTACTS,
             "woocommerce": ORDERS, "shopify": ORDERS}


def woo_transport():
    return httpx.MockTransport(lambda request: httpx.Response(
        201, json={"id": 281, **json.loads(request.content)},
    ))


def append_woo_note(transport, order, text):
    if not isinstance(transport, httpx.MockTransport):
        raise TypeError("WooCommerce fixture requires MockTransport")
    with httpx.Client(transport=transport, trust_env=False) as client:
        response = client.post(f"https://woo.example.invalid/wp-json/wc/v3/orders/{order}/notes",
                               json={"note": text, "customer_note": False})
        response.raise_for_status()
    note = response.json()
    if (not isinstance(note, dict) or type(note.get("id")) is not int or note["id"] <= 0
            or note.get("customer_note") is not False or note.get("note") != text):
        raise ValueError("Unexpected WooCommerce fixture receipt")



class Grant(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    account: Literal["taller", "recepcion"]
    role: Literal["viewer", "agent"]
    revision: str = Field(min_length=1, max_length=48)
    expiresAt: int | None = Field(default=None, gt=0)
    read: list[int] = Field(max_length=20)
    note: list[int] = Field(default_factory=list, max_length=20)


GRANTS = TypeAdapter(dict[str, Grant])


class Search(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    query: str = Field(min_length=1, max_length=120)


class Selected(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ticket: str = Field(min_length=1, max_length=2500)


class Note(Selected):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    revision: str = Field(min_length=1, max_length=80)
    text: str = Field(min_length=1, max_length=400)


class Confirmation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirm: StrictBool
    digest: str = Field(pattern=r"^[0-9a-f]{64}$")


def enabled(db, provider: Provider):
    config = settings()
    url = db.get_bind().url
    return (getattr(config, f"studio_{provider}_fixture") and config.environment == "development"
            and not config.acceptance_environment and url.get_backend_name() == "postgresql"
            and url.host in ("127.0.0.1", "::1") and url.database == "voz_platform_test")


def scope(db, user, provider, *, lock=False):
    if not enabled(db, provider):
        raise HTTPException(404, MISSING)
    workspace = workspace_for(db, user)
    if lock:
        db.execute(select(Workspace.id).where(Workspace.id == workspace.id).with_for_update()).one()
    try:
        grant = GRANTS.validate_json(getattr(settings(), f"studio_{provider}_fixture_grants")).get(workspace.id)
    except ValidationError:
        grant = None
    if grant and (
        (provider in COMMERCE | {"hubspot"} and grant.expiresAt is None)
        or (grant.expiresAt is not None and grant.expiresAt <= time.time())
    ):
        grant = None
    binding = {"workspace": workspace.id, "actor": user.id, "provider": provider}
    return grant, binding


def issued_scope(grant, binding):
    return {**binding, "account": grant.account, "grant": digest(grant.model_dump_json())}


def allowed(grant, provider):
    if grant is None:
        return []
    return [ticket for ticket in RESOURCES[provider][grant.account] if ticket.id in grant.read]


def find_ticket(grant, ticket_id, provider):
    for ticket in allowed(grant, provider):
        if ticket.id == ticket_id:
            return ticket
    raise HTTPException(409, "El ticket o el permiso cambió.")


def metadata(ticket, grant, provider):
    target = {"id": ticket.id, "reference": ticket.reference, "subject": ticket.subject, "context": ticket.context}
    if provider in COMMERCE:
        target["store"] = grant.account
    return target


def get_copy(db, binding, grant, ticket):
    key = binding["provider"] + "-copy:" + digest(f"{binding['workspace']}/{grant.account}/{ticket.id}")
    row = db.get(Operation, key)
    data = unseal(row.data) if row else {}
    if data.get("baseRevision") != ticket.revision:
        data = {"baseRevision": ticket.revision, "revision": ticket.revision, "notes": []}
    return key, row, data


def can_note(grant, ticket, provider):
    return getattr(settings(), f"studio_{provider}_fixture_note") and grant.role == "agent" and ticket.id in grant.note


def selected(body, kind, grant, binding):
    if grant is None:
        raise HTTPException(409, "El ticket o el permiso cambió.")
    claim = verify(body, f"{binding['provider']}-{kind}", issued_scope(grant, binding))
    ticket = find_ticket(grant, claim["ticketId"], binding["provider"])
    if ticket.revision != claim["baseRevision"]:
        raise HTTPException(409, "El ticket o el permiso cambió.")
    return ticket


@router.post("/search")
def search(provider: Provider, body: Search, user=Depends(current_user), db: Session = Depends(get_db)):
    grant, binding = scope(db, user, provider)
    query = words(body.query)
    tickets = allowed(grant, provider)
    if provider in COMMERCE and body.query.upper().startswith("SKU-"):
        tickets = [ticket for ticket in tickets if ticket.context == body.query.upper()]
    ranked = sorted(
        ((-len(words(f"{t.reference} {t.subject} {t.context}" if provider in COMMERCE else f"{t.reference} {t.subject}") & query), t.id, t) for t in tickets),
        key=lambda row: row[:2],
    )
    return {"results": [
        {**metadata(ticket, grant, provider), "ticket": issue(f"{provider}-candidate", issued_scope(grant, binding),
                                           ticketId=ticket.id, baseRevision=ticket.revision)}
        for score, _, ticket in ranked[:3] if score < 0
    ]}


@router.post("/choose")
def choose(provider: Provider, body: Selected, user=Depends(current_user), db: Session = Depends(get_db)):
    grant, binding = scope(db, user, provider)
    ticket = selected(body.ticket, "candidate", grant, binding)
    _, _, copy = get_copy(db, binding, grant, ticket)
    response = {"target": metadata(ticket, grant, provider), "revision": copy["revision"], "canNote": can_note(grant, ticket, provider),
                "ticket": issue(f"{provider}-selected", issued_scope(grant, binding),
                                ticketId=ticket.id, baseRevision=ticket.revision)}
    if provider == "hubspot":
        response["target"]["portal"] = grant.account
        if response["canNote"]:
            response["noteCount"] = len(copy["notes"])
    return response


def note_payload(text, provider, target_id, timestamp):
    if not 1 <= len(text.strip()) <= 400 or "{{" in text or "{%" in text:
        raise HTTPException(422, "Usa texto simple de hasta 400 caracteres, sin expresiones de plantilla.")
    if provider == "hubspot":
        return {"body": text, "timestamp": timestamp, "association": {"contactId": target_id, "typeId": 202}}
    if provider == "woocommerce":
        return {"body": text, "customer_note": False}
    if provider == "shopify":
        return {"body": text, "visibility": "internal-local-draft"}
    return {"body": text, "public": False}


@router.post("/review", status_code=201)
def review(provider: Provider, body: Note, user=Depends(current_user), db: Session = Depends(get_db)):
    return prepare_note(provider, body, user, db)


def voice_operation(session_id):
    return uuid5(NAMESPACE_URL, f"voz:preview:zendesk:{session_id}")


def prepare_note(provider, body, user, db, *, voice_session=None):
    grant, binding = scope(db, user, provider, lock=voice_session is not None)
    ticket = selected(body.ticket, "selected", grant, binding)
    if not can_note(grant, ticket, provider):
        raise HTTPException(403, "El permiso no permite añadir una nota interna a este ticket.")
    _, _, copy = get_copy(db, binding, grant, ticket)
    if copy["revision"] != body.revision:
        raise HTTPException(409, "El ticket cambió. Elige el ticket y revisa la nota de nuevo.")
    now = int(time.time())
    note = note_payload(body.text, provider, ticket.id, now)
    operation = voice_operation(voice_session.id) if voice_session else uuid4()
    if voice_session and (voice_session.workspace_id != binding["workspace"]
                          or db.get(Operation, f"{provider}-review:{operation}")):
        raise HTTPException(409, "La prueba ya tiene una revisión o no pertenece a este espacio.")
    expires = now + 180
    plan = {
        **issued_scope(grant, binding), "operationId": str(operation), "ticketId": ticket.id,
        "revision": body.revision, "action": {"hubspot": "create-contact-note", "shopify": "save-internal-draft"}.get(provider, "append-internal-note"),
        "note": note, "expiresAt": expires, "reviewedAt": now,
    }
    if provider in COMMERCE:
        plan["sku"] = ticket.context
    if voice_session:
        plan["voiceSession"] = voice_session.id
    fingerprint = digest(json.dumps(plan, sort_keys=True))
    db.add(Operation(id=f"{provider}-review:{operation}", workspace_id=binding["workspace"], kind=f"{provider}-fixture-review",
                     status="pending", expires=expires,
                     data=seal({**plan, "digest": fingerprint, "selection": body.ticket})))
    db.commit()
    target = metadata(ticket, grant, provider)
    if provider == "hubspot":
        target["portal"] = grant.account
    return {"fixture": True, "operationId": operation, "revision": body.revision, "expiresAt": expires,
            "digest": fingerprint, "target": target, "note": note, "action": plan["action"]}


def get_review(db, binding, operation, *, lock=False):
    provider = binding["provider"]
    stmt = select(Operation).where(Operation.id == f"{provider}-review:{operation}",
                                   Operation.workspace_id == binding["workspace"],
                                   Operation.kind == f"{provider}-fixture-review")
    row = db.scalar(stmt.with_for_update() if lock else stmt)
    if row is None:
        raise HTTPException(404, MISSING)
    record = unseal(row.data)
    if record["actor"] != binding["actor"]:
        raise HTTPException(404, MISSING)
    return row, record


def finish(row, record, state, *, recorded_at=None):
    summary = {"actor": record["actor"], "digest": record["digest"]}
    if recorded_at is not None:
        summary["recordedAt"] = recorded_at
    row.data = seal(summary)
    row.status = state


@router.get("/reviews/{operation}")
def receipt(provider: Provider, operation: UUID, user=Depends(current_user), db: Session = Depends(get_db)):
    _, binding = scope(db, user, provider)
    row, record = get_review(db, binding, operation)
    if row.status == "confirmed":
        return ReceiptSummary(operationId=str(operation), digest=record["digest"], recordedAt=record["recordedAt"])
    status = "expired" if row.status == "pending" and row.expires <= time.time() else row.status
    return {"fixture": True, "operationId": operation, "status": status}


@router.post("/reviews/{operation}/cancel")
def cancel(provider: Provider, operation: UUID, user=Depends(current_user), db: Session = Depends(get_db)):
    _, binding = scope(db, user, provider, lock=True)
    row, record = get_review(db, binding, operation, lock=True)
    if row.status not in ("pending", "cancelled"):
        raise HTTPException(409, "Consulta el estado de la revisión existente.")
    finish(row, record, "cancelled")
    db.commit()
    return {"fixture": True, "operationId": operation, "status": "cancelled"}


@router.post("/reviews/{operation}/confirm")
def confirm(provider: Provider, operation: UUID, body: Confirmation, user=Depends(current_user),
            db: Session = Depends(get_db), transport=Depends(woo_transport)):
    grant, binding = scope(db, user, provider, lock=True)
    row, plan = get_review(db, binding, operation, lock=True)
    if not body.confirm or row.status != "pending" or row.expires <= time.time() or plan["digest"] != body.digest:
        raise HTTPException(409, "La revisión venció, cambió o ya fue procesada. Consulta su estado.")
    if plan.get("voiceSession"):
        from .preview import check_zendesk_session
        check_zendesk_session(db, plan["voiceSession"], user, binding["workspace"])
    if (grant is None or issued_scope(grant, binding)["grant"] != plan["grant"]
            or not getattr(settings(), f"studio_{provider}_fixture_note")):
        finish(row, plan, "revoked")
        db.commit()
        raise HTTPException(409, "El permiso cambió. No se aplicó la nota.")
    try:
        ticket = selected(plan["selection"], "selected", grant, binding)
        if not can_note(grant, ticket, provider) or ticket.id != plan["ticketId"]:
            raise HTTPException(409, "El ticket o el permiso cambió.")
        if provider in COMMERCE and ticket.context != plan["sku"]:
            raise HTTPException(409, "El SKU del pedido cambió.")
        key, copy_row, copy = get_copy(db, binding, grant, ticket)
        note = note_payload(plan["note"]["body"], provider, ticket.id, plan.get("reviewedAt"))
        if copy["revision"] != plan["revision"] or note != plan["note"] or len(copy["notes"]) >= 12:
            raise HTTPException(409, "El ticket cambió o alcanzó el límite de notas ficticias.")
    except HTTPException:
        finish(row, plan, "stale")
        db.commit()
        raise
    if provider == "woocommerce":
        try:
            append_woo_note(transport, ticket.id, note["body"])
        except (httpx.HTTPError, ValueError):
            finish(row, plan, "uncertain")
            db.commit()
            raise HTTPException(502, "Consulta el recibo de la nota ficticia.") from None
    copy["revision"] = str(uuid4())
    copy["notes"].append({"id": str(operation), **note})
    if copy_row is None:
        db.add(Operation(id=key, workspace_id=binding["workspace"], kind=f"{provider}-fixture-copy", status="done", data=seal(copy)))
    else:
        copy_row.data = seal(copy)
    now = int(time.time())
    finish(row, plan, "confirmed", recorded_at=now)
    db.commit()
    return ReceiptSummary(operationId=str(operation), digest=body.digest, recordedAt=now)
