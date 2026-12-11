import hashlib
import json
import re
import time
from typing import Literal
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.parse import quote as urlquote
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from cryptography.fernet import InvalidToken
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as DB

from . import preview, servicedesk, servicedesk_voice
from .auth import oauth_config
from .config import settings
from .continuity import add_continuity, number_service
from .db import (
    Call,
    Connection,
    Lead,
    Number,
    NumberRenewal,
    NumberTariff,
    OAuthState,
    Operation,
    PreviewSession,
    ToolCredential,
    WalletEntry,
    Workspace,
    get_db,
    uid,
)
from .documents import document_list
from .metering import next_month, rates
from .providers import agent_config, cents, eleven, remote, twilio
from .retail import customer_cents, customer_rates, minute_pen
from .security import current_user, seal, throttle, unseal, workspace_for
from .voice_catalog import language_code, voice_card
from .welcome import current_grant, promotion_status, trial_applicable, trial_for_number
from .welcome_phone import agent_audio, verify_relay_number, welcome_urls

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
    language: str = Field(default="es", pattern=r"^(es|en|pt)$")
    hours: str = Field(default="", max_length=1000)
    fallback: str = Field(default="Toma un mensaje para el equipo.", max_length=1000)
    voiceId: str = Field(default="", max_length=120)

    model: Literal["default", "gpt-4o-mini", "gpt-4.1-mini"] = "default"
    turnPace: Literal["default", "patient", "normal", "eager"] = "default"
    ignoreAcknowledgements: bool = False
    reviewNumber: str = Field(default="", max_length=32)
    calendarRead: bool = False
    allowMeeting: bool = False
    allowMail: bool = False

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


def require_entitlement(workspace, db):
    if not workspace.purchase_enabled and not trial_applicable(current_grant(db, workspace.id)):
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


def simulated_providers():
    """The fixture that installs synthetic providers overrides this dependency."""
    return False


@router.get("/state")
def state(user=Depends(current_user), db: DB = Depends(get_db), request: Request = None,
          simulation: bool = Depends(simulated_providers)):
    from . import (
        studio_crm_note_fixture,
        studio_delivery_rehearsal,
        studio_gmail_draft_fixture,
        studio_slack_draft_fixture,
        voice_calendar_fixture,
        voice_notion_fixture,
    )

    w = workspace_for(db, user)
    connected = {c.provider:c for c in db.scalars(select(Connection).where(Connection.workspace_id == w.id))}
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
                "canPreview": provider == "calendar" and preview.calendar_permitted(connected.get(provider)),
                "canBook": preview.permits_google_action(connected.get(provider), "meeting"),
                "canNotify": preview.permits_google_action(connected.get(provider), "email"),
                "tokenExpired": provider in connected and connected[provider].expires <= time.time(),
            }
        )
    numbers = [
        {"number": n.number, "status": n.status, "monthlyCents": customer_cents(n.monthly_cents),
         "service": number_service(db, n, w)}
        for n in db.scalars(select(Number).where(Number.workspace_id == w.id))
    ]
    return {
        "user": {"name": user.name, "email": user.email, "googleLinked": bool(user.google_sub),
                 "emailVerified": getattr(request.state, "ob_email_verified", user.email_verified) if request else user.email_verified},
        "obAuth": settings().ob_auth_enabled,
        "googleLoginReady": not settings().ob_auth_enabled and bool(
            settings().google_client_id and settings().google_client_secret and settings().encryption_key
        ),
        "workspaceId": w.id,
        "profile": get_profile(w),
        "draftVersion": draft_version(w),
        "canPublish": bool((w.purchase_enabled or trial_applicable(current_grant(db, w.id)))
                           and settings().providers_ready and settings().encryption_key),
        "studioModels": approved_models(),
        "studioSimulation": simulation,
        "calendarFixture": settings().calendar_fixture_enabled,
        "driveFixture": settings().drive_fixture_enabled,
        "notionFixture": settings().notion_fixture_enabled,
        "woocommerceFixture": studio_crm_note_fixture.enabled(db, "woocommerce"),
        "shopifyFixture": studio_crm_note_fixture.enabled(db, "shopify"),
        "zendeskFixture": studio_crm_note_fixture.enabled(db, "zendesk"),
        "composerDelivery": (settings().studio_composer_delivery and not settings().acceptance_environment
                             and not settings().legacy_action_dispatch_paused),
        "voiceNotionFixture": simulation and voice_notion_fixture.mutations.enabled(db),
        "voiceCalendarMoveFixture": simulation and voice_calendar_fixture.available(db),
        "voiceZendeskFixture": (simulation and settings().studio_zendesk_fixture_note
                                and studio_crm_note_fixture.enabled(db, "zendesk")),
        "hubspotFixture": studio_crm_note_fixture.enabled(db, "hubspot"),
        "gmailDraftFixture": studio_gmail_draft_fixture.enabled(db),
        "slackDraftFixture": studio_slack_draft_fixture.enabled(db),
        "deliveryRehearsalFixtures": [
            provider for provider in ("gmail", "slack")
            if studio_delivery_rehearsal.enabled(db, provider)
            and studio_delivery_rehearsal.configured_grant(w.id, user.id, provider)
        ],
        "crmLab": settings().studio_crm_lab and settings().acceptance_environment and not settings().secure,
        "retailLab": settings().studio_retail_lab and settings().acceptance_environment and not settings().secure,
        "b2bLab": settings().studio_b2b_lab and not settings().secure,
        "workspaceLab": simulation or settings().studio_workspace_lab or settings().acceptance_environment,
        "agentReady": bool(w.agent_id),
        "knowledgeReady": bool(w.knowledge_id),
        "platformReady": settings().providers_ready,
        "activated": w.purchase_enabled,
        "balanceCents": w.balance_cents,
        "balancePenCents": customer_cents(w.balance_cents),
        "promotion": promotion_status(db, w.id),
        "rates": customer_rates(),
        "previewBudget": ({"available": False, "maxSeconds": 0, "reason": "Voz real bloqueada en el laboratorio hasta verificar coste cero."}
                          if (settings().studio_workspace_lab or settings().acceptance_environment) and not simulation
                          else preview.budget_status(db, w.id)),
        "telephonyActive": any(n["service"]["state"] in ("active", "promotional") and n["status"] == "active" for n in numbers),
        "connections": integrations,
        "numbers": numbers,
    }


def approved_models():
    return [name for name in ("gpt-4o-mini", "gpt-4.1-mini") if name in settings().studio_voice_models.split(",")]


def require_model(profile):
    if profile.model != "default" and profile.model not in approved_models():
        raise HTTPException(422, "Este modelo no está habilitado para la cuenta de VOZ.")


def draft_version(workspace):
    return int(json.loads(workspace.profile).get("_revision", 0))


class ProfileUpdate(Profile):
    baseVersion: int | None = Field(default=None, ge=0)


def lock_draft(db, user):
    return db.scalars(select(Workspace).where(Workspace.owner_id == user.id)
                      .with_for_update().execution_options(populate_existing=True)).one()


async def write_profile(db, w, profile, version):
    require_model(profile)
    previous = w.profile
    revision = draft_version(w)
    if version is not None and version != revision:
        raise HTTPException(409, "Otra pestaña cambió el borrador. Revisa la versión guardada.")
    if profile.voiceId and (excluded_voice(profile.voiceId) or profile.voiceId != get_profile(w)["voiceId"]):
        await validate_voice(profile.voiceId)
    old = get_profile(w)
    if profile.reviewNumber and profile.reviewNumber != old["reviewNumber"] and not db.scalar(
        select(Number.sid).where(Number.workspace_id == w.id, Number.number == profile.reviewNumber,
                                Number.status == "active")
    ):
        raise HTTPException(422, "Selecciona un número activo de este espacio.")
    data = profile.model_dump()
    if data != get_profile(w):
        revision += 1
        changed = db.execute(update(Workspace).where(Workspace.id == w.id, Workspace.profile == previous)
                             .values(profile=json.dumps({**data, "_revision": revision}))).rowcount
        if changed != 1:
            raise HTTPException(409, "Otra pestaña cambió el borrador. Revisa la versión guardada.")
    return revision


@router.put("/profile")
async def save_profile(body: ProfileUpdate, user=Depends(current_user), db: DB = Depends(get_db)):
    revision = await write_profile(db, lock_draft(db, user), Profile.model_validate(body.model_dump()), body.baseVersion)
    db.commit()
    return {"ok": True, "version": revision}


def excluded_voice(voice_id):
    return voice_id in {value.strip() for value in settings().elevenlabs_excluded_voice_ids.split(",")}


def require_catalog_configuration():
    s = settings()
    if s.secure and not s.elevenlabs_excluded_voice_ids.strip():
        raise HTTPException(503, "VOZ debe completar la configuración del catálogo de voces.")


async def validate_voice(voice_id):
    require_catalog_configuration()
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,120}", voice_id) or excluded_voice(voice_id):
        raise HTTPException(400, "Elige una voz disponible en el catálogo de VOZ.")
    voice = await eleven("voices/" + urlquote(voice_id, safe=""))
    if voice.get("voice_id") != voice_id:
        raise HTTPException(400, "Esa voz no está disponible en la cuenta de VOZ.")
    return voice


@router.get("/voices")
async def voices(search: str = "", language: str = "", cursor: str = "", user=Depends(current_user),
                 db: DB = Depends(get_db)):
    if len(search) > 120 or len(cursor) > 2000 or (language and not language_code(language)):
        raise HTTPException(400, "Búsqueda de voces no válida.")
    require_catalog_configuration()
    key = settings().elevenlabs_api_key
    if not key:
        raise HTTPException(503, "Servicio de voces pendiente de configuración.")
    workspace = workspace_for(db, user)
    name = search.strip().casefold()
    language = language_code(language)
    scope = [workspace.id, name, language]
    offset = 0
    if cursor:
        try:
            page = unseal(cursor)
            snapshot = db.get(Operation, page["snapshot"])
            if (page["scope"] != scope or not snapshot or snapshot.workspace_id != workspace.id
                    or snapshot.kind != "voice-inventory" or snapshot.expires <= time.time()):
                raise ValueError()
            offset = page["offset"]
        except (ValueError, TypeError, KeyError, InvalidToken):
            raise HTTPException(400, "El catálogo venció. Vuelve a la primera página.") from None
        items = json.loads(snapshot.data)
    else:
        inventory = select(Operation).where(Operation.workspace_id == workspace.id, Operation.kind == "voice-inventory")
        snapshot = db.scalar(inventory.where(Operation.expires > time.time()).order_by(Operation.expires.desc()).limit(1))
        if snapshot:
            items = json.loads(snapshot.data)
        else:
            items = await account_voices(key)
            db.execute(delete(Operation).where(Operation.workspace_id == workspace.id, Operation.kind == "voice-inventory",
                                               Operation.expires <= time.time()))
            snapshot = Operation(id=uid(), workspace_id=workspace.id, kind="voice-inventory", status="cached",
                                 expires=int(time.time()) + 900, data=json.dumps(items, ensure_ascii=False))
            db.add(snapshot)
            db.commit()
    items = [item for item in items if not excluded_voice(item["id"])]
    all_languages = sorted({entry["language"].split("-", 1)[0] for item in items for entry in item["languages"]})
    items = [item for item in items if name in item["name"].casefold() and (not language or any(
        language in (entry["language"], entry["language"].split("-", 1)[0], entry["locale"])
        for entry in item["languages"]
    ))]
    following = offset + 20
    return {"voices": items[offset:following], "languages": all_languages,
            "nextCursor": seal({"scope": scope, "snapshot": snapshot.id, "offset": following})
            if following < len(items) else None}


async def account_voices(key):
    # The upstream language parameter only searches labels. The snapshot also searches verified languages.
    query = {"page_size": 100, "include_total_count": "false"}
    items, seen = {}, set()
    while True:
        result = await remote("GET", "https://api.elevenlabs.io/v2/voices?" + urlencode(query),
                              headers={"xi-api-key": key})
        for voice in result.get("voices", []):
            voice_id = voice["voice_id"]
            if not excluded_voice(voice_id):
                items[voice_id] = voice_card(voice)
        if not result.get("has_more"):
            return list(items.values())
        token = result.get("next_page_token")
        if not token or token in seen:
            raise HTTPException(502, "El proveedor no confirmó la página siguiente de voces. Inténtalo de nuevo.")
        seen.add(token)
        query["next_page_token"] = token


@router.get("/voices/{voice_id}")
async def selected_voice(voice_id: str, user=Depends(current_user)):
    return voice_card(await validate_voice(voice_id))


class PublishDraft(BaseModel):
    baseVersion: int | None = None


@router.post("/agent/publish")
async def publish_agent(user=Depends(current_user), db: DB = Depends(get_db), body: PublishDraft | None = None):
    w = workspace_for(db, user)
    require_entitlement(w, db)
    revision = body.baseVersion if body else None
    if revision is not None and revision != draft_version(w):
        raise HTTPException(409, "El borrador cambió antes de publicar.")
    profile = get_profile(w)
    require_model(Profile.model_validate(profile))
    if not profile["voiceId"]:
        voice = next((v for v in settings().voice_ids if not excluded_voice(v)), "")
        if not voice:
            raise HTTPException(400, "Elige una voz antes de publicar el asistente.")
        profile["voiceId"] = voice
    await validate_voice(profile["voiceId"])
    from .actions import provision_tool

    connections = set(db.scalars(select(Connection.provider).where(
        Connection.workspace_id == w.id, Connection.provider.in_(("calendar", "gmail", "microsoft", "hubspot")))))
    allowed = [name for field, name in (("calendarRead", "availability"), ("allowMeeting", "meeting"),
                                         ("allowMail", "email")) if profile[field]]
    policy = db.get(Operation, w.id + ":published-tools")
    studio_policy = revision is not None or policy is not None
    if policy:
        allowed.extend(name for name in json.loads(policy.data) if name.startswith("legacy:"))
    elif studio_policy and w.agent_id and connections.intersection({"microsoft", "hubspot"}):
        # A stored OAuth grant alone does not establish a published capability.
        credential = db.get(ToolCredential, w.id)
        if credential and credential.tool_id:
            live = await eleven("convai/agents/" + w.agent_id)
            if credential.tool_id in live["conversation_config"]["agent"]["prompt"].get("tool_ids", []):
                allowed.extend("legacy:" + provider for provider in sorted(connections & {"microsoft", "hubspot"}))
    tool_id = await provision_tool(db, w) if connections and (allowed or not studio_policy) else None
    from .commerce import pinned_tool

    config = agent_config(profile, w.knowledge_id, tool_id, pinned_tool(db, w))
    grant = current_grant(db, w.id)
    if grant and ((grant.phone_sid and not grant.released_at) or (trial_applicable(grant) and not grant.phone_sid)):
        agent_audio(config)
    if w.agent_id:
        await eleven(f"convai/agents/{w.agent_id}", "PATCH", config)
    else:
        op = op_start(db, w.id, "agent-create", "agent-create")
        result = await eleven("convai/agents/create", "POST", config)
        w.agent_id = result["agent_id"]
        op.status = "done"
        op.data = json.dumps({"agent_id": w.agent_id})
    if studio_policy:
        if not policy:
            policy = Operation(id=w.id + ":published-tools", workspace_id=w.id, kind="published-tools")
            db.add(policy)
        policy.data = json.dumps(allowed)
    db.commit()
    return {"ok": True}


class PreviewDraft(Profile):
    studioAgent: str | None = Field(default=None, min_length=1, max_length=64)
    previewCalendar: bool = False
    previewCalendarMove: preview.CalendarMoveSelection | None = None
    previewNotion: preview.NotionSelection | None = None
    previewZendesk: preview.ZendeskSelection | None = None
    keepTranscript: bool = False
    baseVersion: int | None = None


@router.post("/agent/preview")
async def preview_agent(body: PreviewDraft, user=Depends(current_user), db: DB = Depends(get_db),
                        simulation: bool = Depends(simulated_providers)):
    """Prepare a private conversation without updating the published agent."""
    from . import voice_calendar_fixture, voice_notion_fixture
    if (settings().studio_workspace_lab or settings().acceptance_environment) and not simulation:
        raise HTTPException(409, "Voz real bloqueada en el laboratorio hasta verificar coste cero.")
    w = workspace_for(db, user)
    s = settings()
    require_model(body)
    if body.baseVersion is not None and (body.baseVersion != draft_version(w) or Profile.model_validate(body.model_dump()).model_dump() != get_profile(w)):
        raise HTTPException(409, "Revisa la versión guardada antes de probar.")
    if body.baseVersion is not None and body.previewCalendar and not body.calendarRead:
        raise HTTPException(403, "Habilita la consulta en este borrador.")
    if not body.voiceId:
        raise HTTPException(400, "Elige una voz para conversar con el borrador.")
    if not s.elevenlabs_api_key:
        raise HTTPException(503, "VOZ debe configurar el proveedor de conversación.")
    duration = min(90, max(15, s.preview_max_seconds))
    slot_id = f"{w.id}:preview-agent"
    studio_agent = body.studioAgent or w.id
    if studio_agent != w.id:
        from .integration_catalog import desk_assignment
        desk_assignment(db, w.id, studio_agent)
        slot_id += ":" + studio_agent
    existing = db.get(Operation, slot_id)
    if existing and existing.expires > time.time():
        raise HTTPException(409, "Hay una prueba reciente. Espera dos minutos e inténtalo de nuevo.")
    await validate_voice(body.voiceId)
    throttle(db, "preview-account:" + w.id, limit=s.preview_daily_workspace_limit, seconds=86400,
             detail="Agotaste la cuota de conversación web de hoy. Aún puedes editar y oír muestras.")
    throttle(db, "preview-platform", limit=s.preview_daily_platform_limit, seconds=86400,
             detail="La cuota de conversación de VOZ se agotó hoy. Inténtalo mañana.")
    lock = op_start(db, w.id, "preview-lock", "preview-lock")
    admission = None
    try:
        slot = db.get(Operation, slot_id, populate_existing=True)
        if slot and slot.expires > time.time():
            raise HTTPException(409, "Hay una prueba reciente. Espera dos minutos e inténtalo de nuevo.")
        if slot and slot.status != "done":
            raise HTTPException(409, "VOZ debe conciliar la creación del agente de prueba.")
        stored = json.loads(slot.data) if slot else {}
        docs = document_list(db, w.id)
        knowledge = "\n\n".join(d.markdown for d in docs)
        profile = Profile.model_validate(body.model_dump()).model_dump()
        plan = preview.compile_plan(db, w.id, profile, knowledge, body.previewCalendar)
        try:
            desk = servicedesk_voice.permissions(db, w.id, user.id, studio_agent)
        except HTTPException:
            desk = None
        plan.desk_agent = studio_agent
        if desk:
            plan.desk_actor, plan.desk_requester = user.id, desk["requester"]
            plan.desk_generation, plan.desk_tools = desk["generation"], desk["tools"]
        plan.revision = draft_version(w)
        if body.previewCalendarMove:
            if not simulation:
                raise HTTPException(404, "Prueba no disponible.")
            voice_calendar_fixture.selected_event(db, w.id, user.id, body.previewCalendarMove)
            plan.calendar_move, plan.calendar_move_actor = body.previewCalendarMove, user.id
        if body.previewNotion:
            if not simulation:
                raise HTTPException(404, "Prueba no disponible.")
            voice_notion_fixture.validate_selection(db, user, body.previewNotion)
            plan.notion_selection, plan.notion_actor = body.previewNotion, user.id
        if body.previewZendesk:
            if not simulation:
                raise HTTPException(404, "Prueba no disponible.")
            preview.validate_zendesk_selection(db, user, body.previewZendesk)
            plan.zendesk_selection, plan.zendesk_actor = body.previewZendesk, user.id
        plan.keep_transcript = body.keepTranscript
        admission, ticket = preview.reserve(db, w.id, plan, duration)
        duration = admission.max_seconds
        fingerprint = plan.document_digest
        knowledge_id = stored.get("knowledge_id") if stored.get("fingerprint") == fingerprint else None
        if knowledge and not knowledge_id:
            result = await eleven("convai/knowledge-base/text", "POST",
                                  {"text": knowledge, "name": f"VOZ Preview {w.id} {fingerprint[:10]}"})
            knowledge_id = result["id"]
        config = agent_config(profile, knowledge_id)
        preview.attach_calendar(config, plan)
        preview.attach_zendesk(config, plan)
        voice_calendar_fixture.attach(config, plan)
        voice_notion_fixture.attach(config, plan)
        config["name"] = "VOZ Preview " + w.id
        config["conversation_config"]["conversation"].update(max_duration_seconds=duration, client_events=[
            "conversation_initiation_metadata", "audio", "ping", "interruption", "user_transcript",
            "agent_response", "agent_response_correction", "agent_chat_response_part", "client_tool_call",
        ])
        config["conversation_config"]["agent"]["prompt"]["prompt"] += (
            "\nEsta es una prueba. Simula las escrituras externas y di expresamente que son simuladas. "
            "Para consultas reales, usa solo las herramientas autorizadas disponibles en esta sesión."
        )
        if plan.desk_tools:
            if "create_ticket" in plan.desk_tools:
                config["conversation_config"]["agent"]["prompt"]["prompt"] += " La excepción es el ticket confirmado en ServiceDesk Plus Cloud."
            servicedesk_voice.attach(config, plan.desk_tools, servicedesk.binding(w.id).priorities)
        config["platform_settings"] = {
            "auth": {"enable_auth": True},
            "privacy": {"record_voice": False},
            "call_limits": {"agent_concurrency_limit": 1, "daily_limit": s.preview_daily_workspace_limit},
        }
        if not slot:
            slot = Operation(id=slot_id, workspace_id=w.id, kind="preview-agent")
            db.add(slot)
            db.commit()
            result = await eleven("convai/agents/create", "POST", config)
            agent_id = result["agent_id"]
        else:
            agent_id = stored["agent_id"]
            await eleven(f"convai/agents/{agent_id}", "PATCH", config)
        slot.status = "done"
        slot.expires = 0
        slot.data = json.dumps({"agent_id": agent_id, "knowledge_id": knowledge_id, "fingerprint": fingerprint})
        db.refresh(admission, with_for_update=True)
        if admission.status != "preparing" or admission.expires <= time.time():
            raise HTTPException(409, "Venció la preparación de la prueba.")
        admission.agent_id, admission.status, admission.expires = agent_id, "issued", int(time.time()) + 120
        db.commit()
        return {"sessionId": admission.id, "ticket": ticket, "maxSeconds": duration, "hasDeskTools": bool(plan.desk_tools)}
    finally:
        if admission:
            db.refresh(admission, with_for_update=True)
            if admission.status == "preparing":
                admission.status, admission.cost_cents, admission.seconds = "failed", admission.fixed_cents, 0
        db.delete(lock)
        db.commit()


@router.post("/agent/preview/{session_id}/cancel")
def cancel_preview(session_id: str, user=Depends(current_user), db: DB = Depends(get_db)):
    w = workspace_for(db, user)
    # Competes atomically with claim(). A started call requires provider reconciliation.
    db.execute(update(PreviewSession).where(PreviewSession.id == session_id,
               PreviewSession.workspace_id == w.id, PreviewSession.status == "issued")
               .values(status="cancelled", seconds=0, cost_cents=PreviewSession.fixed_cents))
    db.commit()
    return {"ok": True}


@router.post("/knowledge/publish")
async def publish_knowledge(user=Depends(current_user), db: DB = Depends(get_db)):
    w = workspace_for(db, user)
    require_entitlement(w, db)
    if not w.agent_id:
        raise HTTPException(409, "Publica primero el asistente.")
    p = get_profile(w)
    docs = document_list(db, w.id)
    content = "\n\n".join(filter(None, [p["services"].strip(), *(d.markdown for d in docs)]))
    # A workspace-specific lock prevents duplicate documents on uncertain provider failures.
    key = "knowledge-" + hashlib.sha256(content.encode()).hexdigest()[:32]
    previous = db.get(Operation, f"{w.id}:{key}")
    lock = op_start(db, w.id, "knowledge-lock", "knowledge-lock")
    try:
        knowledge_id = None
        if content:
            if previous and previous.status == "done":
                knowledge_id = json.loads(previous.data)["id"]
            else:
                op = op_start(db, w.id, "knowledge", key)
                result = await eleven(
                    "convai/knowledge-base/text", "POST", {"text": content, "name": f"Servicios de {p['business']}"}
                )
                knowledge_id = result["id"]
                op.status, op.data = "done", json.dumps({"id": knowledge_id})
                db.commit()
        tool = db.get(ToolCredential, w.id)
        from .commerce import pinned_tool

        config = agent_config(p, knowledge_id, tool.tool_id if tool else None, pinned_tool(db, w))
        grant = current_grant(db, w.id)
        if grant and ((grant.phone_sid and not grant.released_at) or (trial_applicable(grant) and not grant.phone_sid)):
            agent_audio(config)
        await eleven(f"convai/agents/{w.agent_id}", "PATCH", config)
        w.knowledge_id = knowledge_id
    finally:
        db.delete(lock)
        db.commit()
    return {"ok": True}


@router.get("/numbers/search")
async def search_numbers(
    area: str = "", country: str = "US", contains: str = "", cursor: str = Query("", max_length=3000),
    user=Depends(current_user), db: DB = Depends(get_db),
):
    w = workspace_for(db, user)
    if not w.purchase_enabled and not settings().registration_enabled:
        raise HTTPException(403, "El inventario está disponible para espacios habilitados.")
    if country != "US" or (area and not re.fullmatch(r"[2-9][0-9]{2}", area)):
        raise HTTPException(400, "Selecciona Estados Unidos y un código de área de tres dígitos.")
    if contains and not re.fullmatch(r"[0-9]{2,10}", contains):
        raise HTTPException(400, "Indica entre 2 y 10 dígitos para buscar por coincidencia.")
    throttle(db, "inventory:" + w.id, limit=35, seconds=300)
    sid = settings().twilio_account_sid
    query = {"VoiceEnabled": "true", "PageSize": 100, "ExcludeAllAddressRequired": "true"}
    if area:
        query["AreaCode"] = area
    if contains:
        query["Contains"] = contains
    scope = [w.id, country, area, contains]
    page = {}
    if cursor:
        try:
            page = unseal(cursor)
            if page["scope"] != scope or page["expires"] <= time.time():
                raise ValueError()
        except (ValueError, TypeError, KeyError, InvalidToken):
            raise HTTPException(400, "La búsqueda venció. Inicia otra búsqueda.") from None
    snapshot_id = page.get("snapshot")
    offset = page.get("offset", 0)
    if snapshot_id:
        snapshot = db.scalar(select(Operation).where(
            Operation.id == snapshot_id, Operation.workspace_id == w.id,
            Operation.kind == "phone-inventory", Operation.expires > time.time(),
        ))
        if not snapshot:
            raise HTTPException(400, "La búsqueda venció. Inicia otra búsqueda.")
        inventory = json.loads(snapshot.data)
    else:
        if page.get("token"):
            query["PageToken"] = page["token"]
        inventory = await twilio(f"Accounts/{sid}/AvailablePhoneNumbers/US/Local.json?" + urlencode(query))
        snapshot_id = uid()
        db.add(Operation(id=snapshot_id, workspace_id=w.id, kind="phone-inventory", status="cached",
                         data=json.dumps(inventory), expires=int(time.time()) + 900))
    provider_cents = await us_number_price()
    monthly = provider_cents + cents(settings().phone_monthly_margin_usd)
    minute = rates()["minuteUsd"]
    expires = int(time.time()) + 900
    included = trial_for_number(current_grant(db, w.id), provider_cents)
    results = []
    items = [item for item in inventory.get("available_phone_numbers", [])
             if item.get("capabilities", {}).get("voice") and item.get("address_requirements") in (None, "none")]
    for item in items[offset:offset + 20]:
        quote = uid()
        data = {"number": item["phone_number"], "providerCents": provider_cents, "monthlyCents": monthly,
                "minuteUsd": minute, "locality": item.get("locality") or item.get("region"), "promotion": included}
        db.add(Operation(id=quote, workspace_id=w.id, kind="phone-quote", status="quoted",
                         data=json.dumps(data), expires=expires))
        results.append({"quote": quote, "number": data["number"], "monthlyCents": customer_cents(monthly),
                        "minutePen": minute_pen(minute), "currency": "PEN", "locality": data["locality"],
                        "expires": expires, "includedInTrial": included, "chargeTodayCents": 0 if included else customer_cents(monthly),
                        "estimatedRenewAt": next_month(expires - 900)})
    token = parse_qs(urlsplit(inventory.get("next_page_uri") or "").query).get("PageToken", [None])[0]
    next_page = None
    if offset + 20 < len(items):
        next_page = {"snapshot": snapshot_id, "offset": offset + 20}
    elif token:
        next_page = {"token": token}
    db.commit()
    return {"numbers": results, "nextCursor": seal({"scope": scope, "expires": expires, **next_page})
            if next_page else None}


async def us_number_price():
    prices = await twilio("PhoneNumbers/Countries/US", pricing=True)
    price = next((x for x in prices.get("phone_number_prices", []) if x.get("number_type") == "local"), None)
    if not price or prices.get("price_unit", "").upper() != "USD":
        raise HTTPException(503, "No pudimos verificar el precio de alquiler.")
    provider_cents = cents(price["current_price"])
    if provider_cents <= 0:
        raise HTTPException(503, "El proveedor devolvió un precio inválido.")
    return provider_cents


class Buy(BaseModel):
    quote: str = Field(max_length=36)
    confirm: bool = False
    usePromotion: bool = False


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
    require_entitlement(w, db)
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
    number_count = db.scalar(select(func.count()).select_from(Number).where(Number.workspace_id == w.id, Number.status != "trial-released"))
    if number_count >= settings().max_numbers_per_workspace:
        raise HTTPException(409, "Alcanzaste el límite de números de tu espacio.")
    if await us_number_price() != data["providerCents"]:
        raise HTTPException(409, "El alquiler cambió. Busca nuevamente para confirmar el precio actual.")
    sid = settings().twilio_account_sid
    params = urlencode({"Contains": data["number"][2:], "VoiceEnabled": "true",
                        "ExcludeAllAddressRequired": "true", "PageSize": 10})
    inventory = await twilio(f"Accounts/{sid}/AvailablePhoneNumbers/US/Local.json?" + params)
    if not any(item["phone_number"] == data["number"] and item.get("capabilities", {}).get("voice")
               and item.get("address_requirements") in (None, "none")
               for item in inventory.get("available_phone_numbers", [])):
        raise HTTPException(409, "El número ya no está disponible. Elige otro.")
    # One durable provisioning lock per workspace; DB uniqueness serializes concurrent quotes.
    lock = op_start(db, w.id, "phone-lock", "phone-lock", {"quote": quote.id})
    number_count = db.scalar(select(func.count()).select_from(Number).where(
        Number.workspace_id == w.id, Number.status != "trial-released",
    ))
    if number_count >= settings().max_numbers_per_workspace:
        db.delete(lock)
        db.commit()
        raise HTTPException(409, "Alcanzaste el límite de números de tu espacio.")
    changed = db.execute(
        update(Operation)
        .where(Operation.id == quote.id, Operation.status == "quoted")
        .values(status="purchasing")
    ).rowcount
    grant = current_grant(db, w.id, for_update=True) if body.usePromotion else None
    promotional = bool(body.usePromotion and data.get("promotion")
                       and trial_for_number(grant, data["providerCents"]))
    if body.usePromotion:
        reserved = int(promotional)
        if promotional:
            grant.phone_quote_id = quote.id
    else:
        reserved = db.execute(
            update(type(w))
            .where(type(w).id == w.id, type(w).balance_cents >= data["monthlyCents"])
            .values(balance_cents=type(w).balance_cents - data["monthlyCents"])
        ).rowcount
    if changed != 1 or reserved != 1:
        db.rollback()
        db.delete(lock)
        db.commit()
        if body.usePromotion:
            raise HTTPException(409, "La oferta de bienvenida para este número ya no está disponible.")
        raise HTTPException(402, "Saldo insuficiente o compra en curso. Actualiza el saldo.")
    db.add(WalletEntry(id="reserve:" + quote.id, workspace_id=w.id,
                       kind="promotion_reservation" if promotional else "reservation",
                       description="Reserva para alquiler", amount_cents=-data["monthlyCents"]))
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
        {"PhoneNumber": data["number"], "FriendlyName": f"VOZ:{w.id}:{quote.id}",
         **(welcome_urls(w.id) if promotional else {})},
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
    db.add(NumberTariff(number_sid=number.sid, country="US", minute_usd=data.get("minuteUsd", rates()["minuteUsd"])))
    if promotional:
        grant.phone_sid = number.sid
        purchased_at = int(time.time())
        grant.release_at = min(grant.expires, purchased_at + min(14, max(1, settings().welcome_phone_retention_days)) * 86400)
        db.flush()
        add_continuity(db, number, grant, purchased_at)
    else:
        db.add(NumberRenewal(number_sid=number.sid, due=next_month(int(time.time()))))
    db.add(WalletEntry(id="settle:" + quote.id, workspace_id=w.id,
                       kind="promotion_reservation_release" if promotional else "reservation_release",
                       description="Aplicación de reserva al alquiler", amount_cents=number.monthly_cents))
    db.add(WalletEntry(id="purchase:" + number.sid, workspace_id=w.id, kind="promotion_number" if promotional else "number",
                       description="Primer mes de alquiler", amount_cents=-number.monthly_cents))
    db.commit()
    if promotional:
        await verify_relay_number(db, w, number)
    else:
        await assign_number(db, w, number)
        quote.status = "done"
        db.delete(lock)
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
    if provider == servicedesk.ID:
        db.execute(delete(OAuthState).where(OAuthState.provider == provider, OAuthState.user_id == user.id))
    if row:
        db.delete(row)
    db.commit()
    return {
        "ok": True,
        "message": "Acceso de VOZ retirado. También puedes revocarlo en tu cuenta del proveedor.",
    }
