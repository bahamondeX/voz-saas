import hashlib
import json
import time
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as DB

from .auth import oauth_config
from .config import settings
from .db import Call, Connection, Lead, Number, Operation, ToolCredential, get_db, uid
from .providers import agent_config, cents, eleven, twilio
from .security import current_user, seal, unseal, workspace_for

router = APIRouter(prefix="/api/v1")


class Profile(BaseModel):
    business: str = Field(default="Mi negocio", min_length=1, max_length=120)
    assistant: str = Field(default="Mi asistente", min_length=1, max_length=80)
    segment: str = Field(default="Servicios profesionales", max_length=80)
    greeting: str = Field(
        default="Hola, soy el asistente virtual de tu negocio. ¿Cómo puedo ayudarte?",
        min_length=1,
        max_length=600,
    )
    services: str = Field(default="", max_length=24000)
    instructions: str = Field(
        default="Pregunta el nombre, motivo y contacto. Confirma los datos antes de despedirte.",
        max_length=8000,
    )
    timezone: str = "America/Lima"
    voiceId: str = Field(default="", max_length=120)

    @field_validator("timezone")
    @classmethod
    def timezone_valid(cls, value):
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError("Zona horaria no válida")
        return value


def get_profile(workspace):
    return Profile.model_validate(json.loads(workspace.profile)).model_dump()


def require_entitlement(workspace):
    if not workspace.purchase_enabled:
        raise HTTPException(
            403, "Tu espacio está pendiente de activación por VOZ. Puedes guardar la configuración."
        )
    if not settings().providers_ready or not settings().encryption_key:
        raise HTTPException(503, "VOZ debe completar la activación del servicio de voz y telefonía.")


def op_start(db, workspace_id, kind, key, data=None):
    operation = Operation(
        id=f"{workspace_id}:{key}", workspace_id=workspace_id, kind=kind, data=json.dumps(data or {})
    )
    try:
        db.add(operation)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            409, "Hay una operación anterior pendiente de revisión. No se repetirá automáticamente."
        )
    return operation


@router.get("/state")
def state(user=Depends(current_user), db: DB = Depends(get_db)):
    w = workspace_for(db, user)
    connected = {c.provider for c in db.scalars(select(Connection).where(Connection.workspace_id == w.id))}
    integrations = []
    for provider, title, description in [
        ("calendar", "Google Calendar", "Consultar disponibilidad y crear citas confirmadas."),
        ("gmail", "Gmail", "Preparar y enviar confirmaciones autorizadas."),
        ("microsoft", "Microsoft 365", "Conectar Outlook y el calendario de Microsoft."),
        ("hubspot", "HubSpot", "Sincronizar los contactos de tu negocio."),
    ]:
        try:
            oauth_config(provider)
            available = True
        except HTTPException:
            available = False
        integrations.append(
            {
                "id": provider,
                "name": title,
                "description": description,
                "available": available,
                "connected": provider in connected,
            }
        )
    return {
        "user": {"name": user.name, "email": user.email, "googleLinked": bool(user.google_sub)},
        "obAuth": settings().ob_auth_enabled,
        "googleLoginReady": not settings().ob_auth_enabled and bool(
            settings().google_client_id and settings().google_client_secret and settings().encryption_key
        ),
        "workspaceId": w.id,
        "profile": get_profile(w),
        "agentReady": bool(w.agent_id),
        "knowledgeReady": bool(w.knowledge_id),
        "platformReady": settings().providers_ready,
        "activated": w.purchase_enabled,
        "balanceCents": w.balance_cents,
        "connections": integrations,
        "numbers": [
            {"number": n.number, "status": n.status, "monthlyCents": n.monthly_cents}
            for n in db.scalars(select(Number).where(Number.workspace_id == w.id))
        ],
    }


@router.put("/profile")
def save_profile(body: Profile, user=Depends(current_user), db: DB = Depends(get_db)):
    w = workspace_for(db, user)
    if body.voiceId and body.voiceId not in settings().voice_ids:
        raise HTTPException(400, "Elige una voz del catálogo de VOZ.")
    w.profile = body.model_dump_json()
    db.commit()
    return {"ok": True}


@router.get("/voices")
async def voices(user=Depends(current_user)):
    approved = settings().voice_ids
    if not approved:
        return {"voices": []}
    data = await eleven("voices")
    return {
        "voices": [
            {"id": v["voice_id"], "name": v["name"]}
            for v in data.get("voices", [])
            if v["voice_id"] in approved
        ]
    }


@router.post("/agent/publish")
async def publish_agent(user=Depends(current_user), db: DB = Depends(get_db)):
    w = workspace_for(db, user)
    require_entitlement(w)
    profile = get_profile(w)
    if not profile["voiceId"]:
        if not settings().voice_ids:
            raise HTTPException(503, "VOZ debe habilitar al menos una voz para tu asistente.")
        profile["voiceId"] = settings().voice_ids[0]
    from .actions import provision_tool

    tool_id = await provision_tool(db, w)
    from .commerce import pinned_tool

    config = agent_config(profile, w.knowledge_id, tool_id, pinned_tool(db, w))
    if w.agent_id:
        await eleven(f"convai/agents/{w.agent_id}", "PATCH", config)
    else:
        op = op_start(db, w.id, "agent-create", "agent-create")
        result = await eleven("convai/agents/create", "POST", config)
        w.agent_id = result["agent_id"]
        op.status = "done"
        op.data = json.dumps({"agent_id": w.agent_id})
    w.profile = json.dumps(profile)
    db.commit()
    return {"ok": True}


@router.post("/knowledge/publish")
async def publish_knowledge(user=Depends(current_user), db: DB = Depends(get_db)):
    w = workspace_for(db, user)
    require_entitlement(w)
    if not w.agent_id:
        raise HTTPException(409, "Publica primero el asistente.")
    p = get_profile(w)
    if not p["services"].strip():
        raise HTTPException(400, "Añade la información de tu negocio.")
    # A workspace-specific lock prevents duplicate documents on uncertain provider failures.
    key = "knowledge-" + hashlib.sha256(p["services"].encode()).hexdigest()[:32]
    previous = db.get(Operation, f"{w.id}:{key}")
    if previous and previous.status == "done":
        return {"ok": True}
    lock = op_start(db, w.id, "knowledge-lock", "knowledge-lock")
    op = op_start(db, w.id, "knowledge", key)
    result = await eleven(
        "convai/knowledge-base/text", "POST", {"text": p["services"], "name": f"Servicios de {p['business']}"}
    )
    w.knowledge_id = result["id"]
    db.commit()
    tool = db.get(ToolCredential, w.id)
    from .commerce import pinned_tool

    await eleven(
        f"convai/agents/{w.agent_id}",
        "PATCH",
        agent_config(p, w.knowledge_id, tool.tool_id if tool else None, pinned_tool(db, w)),
    )
    op.status = "done"
    db.delete(lock)
    db.commit()
    return {"ok": True}


@router.get("/numbers/search")
async def search_numbers(area: str = "", user=Depends(current_user), db: DB = Depends(get_db)):
    w = workspace_for(db, user)
    require_entitlement(w)
    if area and (not area.isdigit() or len(area) != 3):
        raise HTTPException(400, "El código de área debe tener tres dígitos.")
    sid = settings().twilio_account_sid
    inventory = await twilio(
        f"Accounts/{sid}/AvailablePhoneNumbers/US/Local.json?VoiceEnabled=true&PageSize=6"
        + (f"&AreaCode={area}" if area else "")
    )
    prices = await twilio("PhoneNumbers/Countries/US", pricing=True)
    price = next((x for x in prices.get("phone_number_prices", []) if x["number_type"] == "local"), None)
    if not price or prices.get("price_unit", "").upper() != "USD":
        raise HTTPException(503, "No pudimos verificar el precio del número en dólares.")
    provider_cents = cents(price["current_price"])
    if provider_cents <= 0:
        raise HTTPException(503, "Precio de telefonía no válido.")
    total = provider_cents + cents(settings().phone_monthly_margin_usd)
    results = []
    for item in inventory.get("available_phone_numbers", []):
        quote = uid()
        data = {
            "number": item["phone_number"],
            "providerCents": provider_cents,
            "monthlyCents": total,
            "currency": "USD",
            "locality": item.get("locality"),
        }
        db.add(
            Operation(
                id=quote,
                workspace_id=w.id,
                kind="phone-quote",
                status="quoted",
                data=json.dumps(data),
                expires=int(time.time()) + 300,
            )
        )
        results.append({"quote": quote, **{k: v for k, v in data.items() if k != "providerCents"}})
    db.commit()
    return {"numbers": results}


class Buy(BaseModel):
    quote: str = Field(max_length=36)
    confirm: bool = False


async def assign_number(db, w, number):
    if not number.eleven_id:
        result = await eleven(
            "convai/phone-numbers",
            "POST",
            {
                "provider": "twilio",
                "label": f"VOZ {w.id}",
                "phone_number": number.number,
                "sid": w.twilio_sid,
                "token": unseal(w.twilio_token)["token"],
            },
        )
        number.eleven_id = result["phone_number_id"]
        db.commit()
    await eleven(f"convai/phone-numbers/{number.eleven_id}", "PATCH", {"agent_id": w.agent_id})
    number.status = "active"
    db.commit()


@router.post("/numbers/buy")
async def buy_number(body: Buy, user=Depends(current_user), db: DB = Depends(get_db)):
    w = workspace_for(db, user)
    require_entitlement(w)
    if not body.confirm or not w.agent_id:
        raise HTTPException(400, "Publica el asistente y confirma el alquiler mensual.")
    quote = db.scalar(
        select(Operation).where(
            Operation.id == body.quote, Operation.workspace_id == w.id, Operation.kind == "phone-quote"
        )
    )
    if not quote:
        raise HTTPException(404, "Cotización no encontrada.")
    if quote.status == "done":
        return {"ok": True, "message": "Esta compra ya fue procesada."}
    if quote.status != "quoted":
        raise HTTPException(
            409, "Esta compra está pendiente de revisión. No se cobrará otra vez automáticamente."
        )
    if quote.expires <= time.time():
        raise HTTPException(400, "La cotización venció. Busca nuevamente.")
    data = json.loads(quote.data)
    number_count = db.scalar(select(func.count()).select_from(Number).where(Number.workspace_id == w.id))
    if number_count >= settings().max_numbers_per_workspace:
        raise HTTPException(409, "Alcanzaste el límite de números de tu espacio.")
    # Compare current cost before spending the platform account's balance.
    price = await twilio("PhoneNumbers/Countries/US", pricing=True)
    current = next((p for p in price.get("phone_number_prices", []) if p["number_type"] == "local"), None)
    if (
        not current
        or price.get("price_unit", "").upper() != "USD"
        or cents(current["current_price"]) != data["providerCents"]
    ):
        raise HTTPException(409, "El alquiler cambió. Busca nuevamente para confirmar el precio actual.")
    # One durable provisioning lock per workspace; DB uniqueness serializes concurrent quotes.
    lock = op_start(db, w.id, "phone-lock", "phone-lock")
    changed = db.execute(
        update(Operation)
        .where(Operation.id == quote.id, Operation.status == "quoted")
        .values(status="purchasing")
    ).rowcount
    reserved = db.execute(
        update(type(w))
        .where(type(w).id == w.id, type(w).balance_cents >= data["monthlyCents"])
        .values(balance_cents=type(w).balance_cents - data["monthlyCents"])
    ).rowcount
    if changed != 1 or reserved != 1:
        db.rollback()
        db.delete(lock)
        db.commit()
        raise HTTPException(402, "Saldo insuficiente o compra en curso. Contacta a VOZ para activar saldo.")
    db.commit()
    # Reserve before provisioning; leave uncertain operations locked for reconciliation.
    if not w.twilio_sid:
        account = await twilio("Accounts.json", "POST", {"FriendlyName": f"VOZ:{w.id}"})
        w.twilio_sid = account["sid"]
        w.twilio_token = seal({"token": account["auth_token"]})
        db.commit()
    result = await twilio(
        f"Accounts/{w.twilio_sid}/IncomingPhoneNumbers.json",
        "POST",
        {"PhoneNumber": data["number"], "FriendlyName": f"VOZ:{w.id}:{quote.id}"},
    )
    number = Number(
        sid=result["sid"],
        workspace_id=w.id,
        number=result["phone_number"],
        monthly_cents=data["monthlyCents"],
        status="connecting",
    )
    db.add(number)
    quote.status = "purchased"
    db.commit()
    await assign_number(db, w, number)
    quote.status = "done"
    lock.status = "done"
    db.commit()
    return {"ok": True, "message": "Número adquirido y asignado. Realiza una llamada para probarlo."}


@router.get("/calls")
async def calls(user=Depends(current_user), db: DB = Depends(get_db)):
    w = workspace_for(db, user)
    saved = list(
        db.scalars(select(Call).where(Call.workspace_id == w.id).order_by(Call.created.desc()).limit(30))
    )
    live = []
    if w.agent_id and settings().elevenlabs_api_key:
        result = await eleven(f"convai/conversations?agent_id={w.agent_id}&page_size=30")
        live = [
            {
                "id": c["conversation_id"],
                "summary": c.get("call_summary_title") or "Conversación",
                "duration": c.get("call_duration_secs", 0),
                "created": c.get("start_time_unix_secs", 0),
                "status": c.get("status", "done"),
            }
            for c in result.get("conversations", [])
        ]
    known = {c["id"] for c in live}
    live.extend(
        {"id": c.id, "summary": c.summary, "duration": c.duration, "created": c.created, "status": "done"}
        for c in saved
        if c.id not in known
    )
    return {"calls": live}


@router.get("/leads")
def leads(user=Depends(current_user), db: DB = Depends(get_db)):
    w = workspace_for(db, user)
    return {
        "leads": [
            {"id": l.id, "name": l.name, "contact": l.contact, "reason": l.reason}
            for l in db.scalars(select(Lead).where(Lead.workspace_id == w.id).limit(50))
        ]
    }


@router.delete("/connections/{provider}")
def disconnect(provider: str, user=Depends(current_user), db: DB = Depends(get_db)):
    w = workspace_for(db, user)
    row = db.scalar(
        select(Connection).where(Connection.workspace_id == w.id, Connection.provider == provider)
    )
    if row:
        db.delete(row)
        db.commit()
    return {
        "ok": True,
        "message": "Acceso de VOZ retirado. También puedes revocarlo en tu cuenta del proveedor.",
    }
