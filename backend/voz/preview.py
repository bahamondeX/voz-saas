"""Single-use preview admission, a bounded relay, and read-only draft tools."""

import asyncio
import hmac
import json
import re
import secrets
import time
from datetime import UTC, datetime, timedelta
from decimal import ROUND_CEILING, Decimal
from urllib.parse import urlencode, urlsplit
from uuid import UUID

from cryptography.fernet import InvalidToken
from fastapi import APIRouter, Depends, HTTPException, Request, WebSocket, WebSocketDisconnect
from langgraph.graph import END, START, StateGraph
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError, model_validator
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from starlette.concurrency import run_in_threadpool
from websockets.asyncio.client import connect
from websockets.exceptions import WebSocketException

from . import servicedesk, servicedesk_voice
from .actions import GOOGLE_CALENDAR_READ, GOOGLE_CALENDAR_WRITE, google_calendar_id
from .config import settings
from .db import (
    Connection,
    Operation,
    PreviewBudgetLock,
    PreviewSession,
    SessionLocal,
    StudioEvent,
    User,
    Workspace,
    get_db,
    uid,
)
from .providers import eleven
from .security import current_user, digest, unseal, workspace_for

router = APIRouter(prefix="/api/v1/agent/preview")
TOOL = "consultar_disponibilidad"
ZENDESK_NOTE = "proponer_nota_interna_zendesk"


class CalendarMoveSelection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    eventId: UUID
    revision: str = Field(pattern=r"^[a-f0-9]{64}$")


class ZendeskSelection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ticket: str = Field(min_length=1, max_length=2500)
    revision: str = Field(min_length=1, max_length=80)


class NotionSelection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ticket: str = Field(min_length=1, max_length=2500)
    revision: str = Field(min_length=1, max_length=100)


class ZendeskText(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    text: str = Field(min_length=1, max_length=400)
IN_USE = ("preparing", "issued", "started", "uncertain")


class PreviewPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int = 1
    revision: int = 0
    keep_transcript: bool = False
    draft_digest: str
    document_digest: str
    calendar_connection: str | None = None
    calendar_id: str | None = None
    desk_agent: str | None = None
    desk_actor: str | None = None
    desk_requester: str | None = None
    desk_generation: str | None = None
    desk_tools: list[str] = Field(default_factory=list)
    zendesk_selection: ZendeskSelection | None = None
    zendesk_actor: str | None = None
    calendar_move: CalendarMoveSelection | None = None
    calendar_move_actor: str | None = None
    notion_selection: NotionSelection | None = None
    notion_actor: str | None = None


class Window(BaseModel):
    model_config = ConfigDict(extra="forbid")
    calendarId: str | None = Field(default=None, max_length=512)
    start: AwareDatetime
    end: AwareDatetime

    @model_validator(mode="after")
    def window_is_bounded(self):
        if not timedelta(0) < self.end - self.start <= timedelta(days=7):
            raise ValueError("Usa un intervalo de hasta siete días.")
        if self.end > datetime.now(UTC) + timedelta(days=90):
            raise ValueError("Consulta hasta 90 días por adelantado.")
        return self


def calendar_scopes(connection):
    if not connection or connection.provider != "calendar" or not connection.tokens:
        return set()
    try:
        cached = unseal(connection.tokens)
        effective = cached.get("scope", connection.scopes)
    except (InvalidToken, ValueError, AttributeError):
        return set()
    return set(connection.scopes.split()).intersection(effective.split()) if isinstance(effective, str) else set()


def calendar_permitted(row):
    return bool(GOOGLE_CALENDAR_READ.intersection(calendar_scopes(row)))


def permits_google_action(connection, action):
    if not connection:
        return False
    if action == "availability":
        return calendar_permitted(connection)
    if action == "meeting":
        return bool(GOOGLE_CALENDAR_WRITE.intersection(calendar_scopes(connection)))
    return (action == "email" and connection.provider == "gmail"
            and "https://www.googleapis.com/auth/gmail.send" in connection.scopes.split())


def compile_plan(db, workspace_id, profile, knowledge, calendar_enabled):
    row = db.scalar(select(Connection).where(Connection.workspace_id == workspace_id,
                                             Connection.provider == "calendar")) if calendar_enabled else None
    if calendar_enabled and not calendar_permitted(row):
        raise HTTPException(409, "Conecta Google Calendar con acceso a disponibilidad para incluirlo en la prueba.")
    return PreviewPlan(draft_digest=digest(json.dumps(profile, sort_keys=True)), document_digest=digest(knowledge),
                       calendar_connection=row.id if row else None,
                       calendar_id=google_calendar_id() if row else None)


def attach_calendar(config, plan):
    if not plan.calendar_connection:
        return
    prompt = config["conversation_config"]["agent"]["prompt"]
    prompt["prompt"] += (" Para comprobar disponibilidad, llama a consultar_disponibilidad. "
                         "Es una consulta real al calendario autorizado. Las escrituras son simuladas.")
    prompt["tools"] = [{
        "type": "client", "name": TOOL, "description": "Consulta disponibilidad real. No crea ni modifica eventos.",
        "expects_response": True, "response_timeout_secs": 10,
        "parameters": {"type": "object", "required": ["start", "end"], "properties": {
            "start": {"type": "string", "description": "Inicio RFC3339 con zona horaria"},
            "end": {"type": "string", "description": "Fin RFC3339 con zona horaria"},
        }},
    }]


def attach_zendesk(config, plan):
    if not plan.zendesk_selection:
        return
    prompt = config["conversation_config"]["agent"]["prompt"]
    prompt["prompt"] += (" Puedes proponer una nota interna de laboratorio para el ticket elegido en la interfaz. "
                         "Pide el texto de la nota. Solo la interfaz puede confirmarla.")
    prompt.setdefault("tools", []).append({
        "type": "client", "name": ZENDESK_NOTE,
        "description": "Prepara una nota interna para revisión. No modifica el ticket.",
        "expects_response": True, "response_timeout_secs": 10,
        "parameters": {"type": "object", "required": ["text"], "properties": {
            "text": {"type": "string", "description": "Texto solicitado para la nota interna"},
        }},
    })


def validate_zendesk_selection(db, user, selection):
    from . import studio_crm_note_fixture as fixture

    grant, binding = fixture.scope(db, user, "zendesk")
    target = fixture.selected(selection.ticket, "selected", grant, binding)
    if not fixture.can_note(grant, target, "zendesk"):
        raise HTTPException(403, "El ticket no permite notas internas.")
    _, _, copy = fixture.get_copy(db, binding, grant, target)
    if copy["revision"] != selection.revision:
        raise HTTPException(409, "El ticket cambió. Vuelve a elegirlo.")


def check_zendesk_session(db, session_id, user, workspace_id, *, active=False):
    return check_review_session(db, session_id, user, workspace_id, "zendesk", active=active)


def check_review_session(db, session_id, user, workspace_id, connector, *, active=False):
    from .workspaces import draft_version

    row = db.get(PreviewSession, session_id, populate_existing=True, with_for_update=active)
    if row is None or row.workspace_id != workspace_id:
        raise HTTPException(404, "Prueba no disponible.")
    plan = PreviewPlan.model_validate_json(row.plan)
    if getattr(plan, f"{connector}_actor") != user.id or getattr(plan, f"{connector}_selection") is None:
        raise HTTPException(404, "Prueba no disponible.")
    if (active and (row.status != "started" or not row.started
                    or row.started + row.max_seconds <= time.time())):
        raise HTTPException(409, "La prueba ya terminó.")
    if draft_version(db.get(Workspace, workspace_id, populate_existing=True)) != plan.revision:
        raise HTTPException(409, "El borrador cambió. Inicia otra prueba.")
    return row, plan


def dispatch_zendesk(session_id, parameters):
    from . import studio_crm_note_fixture as fixture

    body = ZendeskText.model_validate(parameters)
    with SessionLocal() as db:
        row = db.get(PreviewSession, session_id)
        if row is None:
            raise HTTPException(404, "Prueba no disponible.")
        plan = PreviewPlan.model_validate_json(row.plan)
        user = db.get(User, plan.zendesk_actor) if plan.zendesk_actor else None
        if user is None:
            raise HTTPException(404, "Prueba no disponible.")
        _, binding = fixture.scope(db, user, "zendesk", lock=True)
        row, plan = check_zendesk_session(db, session_id, user, binding["workspace"], active=True)
        fixture.prepare_note("zendesk", fixture.Note(**plan.zendesk_selection.model_dump(), text=body.text),
                             user, db, voice_session=row)
    return {"detail": "Nota preparada para revisar en la interfaz. El ticket sigue intacto."}


@router.get("/{session_id}/zendesk-review")
def zendesk_review(session_id: str, user=Depends(current_user), db=Depends(get_db)):
    from . import studio_crm_note_fixture as fixture

    grant, binding = fixture.scope(db, user, "zendesk")
    check_zendesk_session(db, session_id, user, binding["workspace"])
    operation = fixture.voice_operation(session_id)
    row, plan = fixture.get_review(db, binding, operation)
    if row.status != "pending" or row.expires <= time.time():
        return fixture.receipt("zendesk", operation, user, db)
    target = fixture.selected(plan["selection"], "selected", grant, binding)
    if not fixture.can_note(grant, target, "zendesk"):
        raise HTTPException(403, "El ticket no permite notas internas.")
    _, _, copy = fixture.get_copy(db, binding, grant, target)
    if copy["revision"] != plan["revision"]:
        raise HTTPException(409, "El ticket cambió. Vuelve a elegirlo.")
    return {"fixture": True, "operationId": operation, "digest": plan["digest"], "expiresAt": row.expires,
            "revision": plan["revision"], "target": fixture.metadata(target, grant, "zendesk"),
            "note": plan["note"], "action": plan["action"]}


def quote_units(seconds, per_minute, fixed):
    return fixed + int((Decimal(per_minute) * seconds * 100 / 60).to_integral_value(rounding=ROUND_CEILING))


def funded_seconds(db, workspace_id, minute, maximum):
    s = settings()
    total = select(func.coalesce(func.sum(PreviewSession.cost_cents), 0))
    remaining = min(s.preview_budget_cents - db.scalar(total),
                    s.preview_workspace_budget_cents - db.scalar(total.where(PreviewSession.workspace_id == workspace_id)))
    return min(maximum, max(0, int(Decimal(remaining - s.preview_fixed_cents) * 60 / (minute * 100))))


def session_quota_exhausted(db):
    limit = settings().preview_total_session_limit
    return limit > 0 and db.scalar(select(func.count()).select_from(PreviewSession)) >= limit


def budget_status(db, workspace_id):
    s = settings()
    if session_quota_exhausted(db):
        return {"available": False, "maxSeconds": 0}
    minute = Decimal(s.preview_voice_usd_per_minute) + Decimal(s.preview_model_usd_per_minute)
    duration = 0
    if minute.is_finite() and minute >= Decimal("0.16") and s.preview_fixed_cents >= 0:
        duration = funded_seconds(db, workspace_id, minute, min(90, max(15, s.preview_max_seconds)))
    return {"available": duration >= 15, "maxSeconds": duration}


def expire_unclaimed(db, now):
    # No provider conversation can start before a ticket has been consumed by this server.
    for row in db.scalars(select(PreviewSession).where(PreviewSession.status.in_(("preparing", "issued")),
                                                     PreviewSession.expires <= now).with_for_update()):
        row.status, row.cost_cents, row.seconds = "expired", row.fixed_cents, 0


def reserve(db, workspace_id, plan, duration):
    s = settings()
    minute = Decimal(s.preview_voice_usd_per_minute) + Decimal(s.preview_model_usd_per_minute)
    if not minute.is_finite() or minute < Decimal("0.16") or s.preview_fixed_cents < 0:
        raise HTTPException(503, "La tarifa de prueba requiere configuración.")
    if min(s.preview_budget_cents, s.preview_workspace_budget_cents) < quote_units(15, minute, s.preview_fixed_cents):
        raise HTTPException(429, "La prueba web está temporalmente sin presupuesto.")
    if not db.get(PreviewBudgetLock, 1):
        try:
            with db.begin_nested():
                db.add(PreviewBudgetLock(id=1))
        except IntegrityError:
            pass
    db.scalar(select(PreviewBudgetLock).where(PreviewBudgetLock.id == 1).with_for_update())
    now = int(time.time())
    expire_unclaimed(db, now)
    # Admission is serialized by PreviewBudgetLock; partial/expired attempts also count.
    if session_quota_exhausted(db):
        raise HTTPException(429, "Se agotaron las pruebas web de esta beta.")
    duration = funded_seconds(db, workspace_id, minute, duration)
    active = select(func.count()).select_from(PreviewSession).where(PreviewSession.status.in_(IN_USE))
    if db.scalar(active.where(PreviewSession.workspace_id == workspace_id)):
        raise HTTPException(409, "Hay una prueba del espacio pendiente de conciliación.")
    if db.scalar(active) >= s.preview_platform_concurrency or duration < 15:
        raise HTTPException(429, "La prueba web alcanzó el límite de presupuesto o concurrencia.")
    units = quote_units(duration, minute, s.preview_fixed_cents)
    ticket = secrets.token_urlsafe(32)
    row = PreviewSession(workspace_id=workspace_id, ticket_hash=digest(ticket), max_seconds=duration, cost_cents=units,
                         per_minute=str(minute), fixed_cents=s.preview_fixed_cents, expires=now + 180,
                         plan=plan.model_dump_json())
    db.add(row)
    db.commit()
    return row, ticket


def claim(db, session_id, workspace_id, ticket):
    now = int(time.time())
    row = db.scalar(select(PreviewSession).where(PreviewSession.id == session_id,
                      PreviewSession.workspace_id == workspace_id).with_for_update().execution_options(populate_existing=True))
    if not row or row.status != "issued" or row.expires <= now or not hmac.compare_digest(row.ticket_hash, digest(ticket)):
        return None
    row.status, row.started = "started", now
    db.commit()
    return row


def owned_workspace(socket):
    # Revalidate the actual browser session. A ticket alone grants no access.
    request = Request({**socket.scope, "type": "http", "method": "GET"})
    with SessionLocal() as db:
        return workspace_for(db, current_user(request, db)).id


async def dispatch_calendar(session_id, params):
    with SessionLocal() as db:
        row = db.get(PreviewSession, session_id)
        result = await calendar_graph.ainvoke({"db": db, "session": row, "params": params})
        return result["result"]


def authorized_calendar(state):
    row = state["session"]
    if not row or row.status != "started":
        raise HTTPException(403, "La prueba no está activa.")
    plan = PreviewPlan.model_validate_json(row.plan)
    connection = state["db"].scalar(select(Connection).where(
        Connection.id == plan.calendar_connection, Connection.workspace_id == row.workspace_id,
    ).with_for_update()) if plan.calendar_connection else None
    if not calendar_permitted(connection) or connection.workspace_id != row.workspace_id or plan.version != 1:
        raise HTTPException(403, "Calendario no autorizado.")
    if settings().restricted_calendar and not plan.calendar_id:
        raise HTTPException(403, "La prueba carece del ID de Voz Lab.")
    target = google_calendar_id(plan.calendar_id)
    window = Window.model_validate(state["params"])
    google_calendar_id(window.calendarId)
    window.calendarId = target
    return {"workspace_id": row.workspace_id, "window": window}


async def query_calendar(state):
    from .actions import availability
    from .db import Workspace

    db = state["db"]
    window = state["window"]
    result = await availability(db, db.get(Workspace, state["workspace_id"]),
                                CalendarRequest(provider="calendar", **window.model_dump()))
    session = state["session"]
    db.add(Operation(id="preview-read:" + uid(), workspace_id=session.workspace_id, kind="preview-read",
                     status="done", data=json.dumps({"preview": session.id, "version": 1,
                                                    "capability": TOOL, **result}),
                     expires=int(time.time()) + 86400 * 7))
    db.commit()
    return {"result": {"type": "consulta_real", **result}}


class CalendarRequest(Window):
    provider: str


calendar_builder = StateGraph(dict)
# With dict state, nodes pass the entire mapping along.
def validate_node(state):
    return {**state, **authorized_calendar(state)}


calendar_builder.add_node("validate_calendar", validate_node)
calendar_builder.add_node("read_availability", query_calendar)
calendar_builder.add_edge(START, "validate_calendar")
calendar_builder.add_edge("validate_calendar", "read_availability")
calendar_builder.add_edge("read_availability", END)
calendar_graph = calendar_builder.compile()


def client_message(raw, initialized):
    parsed = json.loads(raw)
    if not isinstance(parsed, dict):
        return None
    kind = parsed.get("type")
    if not initialized:
        return {"type": "conversation_initiation_client_data"} if kind == "conversation_initiation_client_data" else None
    if isinstance(parsed.get("user_audio_chunk"), str):
        return {"user_audio_chunk": parsed["user_audio_chunk"]}
    if kind == "pong" and isinstance(parsed.get("event_id"), int):
        return {"type": kind, "event_id": parsed["event_id"]}
    if kind == "user_activity":
        return {"type": kind}
    return None


async def from_browser(socket, provider):
    initialized = False
    while True:
        raw = await socket.receive_text()
        if len(raw) > 131072:
            return
        message = client_message(raw, initialized)
        if message:
            await provider.send(json.dumps(message))
            initialized = True


def history_text(text):
    # Drop the entire line when it resembles contact details, links or credentials.
    if re.search(r"[@<>]|(?:https?://|www\.|bearer |token|password|contraseña|clave|cookie|secret|\d{3}|\+\d|[A-Za-z0-9_-]{26,})", text, re.IGNORECASE):
        return "Fragmento omitido por privacidad."
    return " ".join(text.split())[:320]


def record_event(session_id, kind, summary, elapsed=None, original=None):
    with SessionLocal.begin() as db:
        row = db.get(PreviewSession, session_id)
        if not row:
            return
        if kind in ("assistant", "user") and not PreviewPlan.model_validate_json(row.plan).keep_transcript:
            return
        if original is not None:
            previous = db.scalar(select(StudioEvent).where(StudioEvent.session_id == session_id,
                                 StudioEvent.kind == "assistant", StudioEvent.summary == history_text(original))
                                 .order_by(StudioEvent.id.desc()).limit(1))
            if previous:
                previous.summary = history_text(summary)
            return
        count = db.scalar(select(func.count()).select_from(StudioEvent).where(StudioEvent.session_id == session_id))
        if count < 80:
            db.add(StudioEvent(session_id=session_id, kind=kind, summary=history_text(summary), elapsed_ms=elapsed))


async def desk_tool(session_id, call, confirmation):
    correlation = uid()
    try:
        with SessionLocal() as db:
            session = db.get(PreviewSession, session_id)
            if not session:
                raise HTTPException(403, servicedesk.HIDDEN)
            plan = PreviewPlan.model_validate_json(session.plan)
            result = await servicedesk_voice.dispatch(db, session, plan, call["tool_name"],
                                                     call.get("parameters"), confirmation)
        if result.get("outcome") == "incierto":
            label = "resultado incierto"
        elif "readback" in result:
            label = "confirmación pendiente"
        elif "status" in result:
            label = "consulta completada"
        else:
            label = "ticket creado"
        failed = result.get("outcome") == "incierto"
    except (HTTPException, ValidationError) as exc:
        detail = exc.detail if isinstance(exc, HTTPException) else "Parámetros del ticket no válidos."
        result, label, failed = {"detail": detail}, "operación rechazada", True
    servicedesk_voice.logger.info("servicedesk call=%s outcome=%s", correlation, label)
    return result, failed, "ServiceDesk Plus Cloud · " + label


async def from_provider(socket, provider, session_id):
    from . import voice_calendar_fixture, voice_notion_fixture

    confirmation = servicedesk_voice.Confirmation()
    tool_count = 0
    async for raw in provider:
        if not isinstance(raw, str):
            continue
        event = json.loads(raw)
        if event.get("type") == "conversation_initiation_metadata":
            cid = event.get("conversation_initiation_metadata_event", {}).get("conversation_id", "")
            if re.fullmatch(r"[A-Za-z0-9_-]{1,120}", cid):
                with SessionLocal.begin() as db:
                    row = db.get(PreviewSession, session_id)
                    if not row.conversation_id:
                        row.conversation_id = cid
        speech = {"agent_response": ("agent_response_event", "agent_response", "assistant"),
                  "user_transcript": ("user_transcription_event", "user_transcript", "user")}
        if fields := speech.get(event.get("type")):
            text = event.get(fields[0], {}).get(fields[1])
            if isinstance(text, str):
                confirmation.observe(fields[2], text)
                await run_in_threadpool(record_event, session_id, fields[2], text)
        if event.get("type") == "agent_response_correction":
            confirmation.observe("correction")
            correction = event.get("agent_response_correction_event", {})
            before, after = correction.get("original_agent_response"), correction.get("corrected_agent_response")
            if isinstance(before, str) and isinstance(after, str):
                await run_in_threadpool(record_event, session_id, "assistant", after, None, before)
        if event.get("type") == "interruption":
            confirmation.observe("interruption")
            await run_in_threadpool(record_event, session_id, "interruption", "El agente cedió el turno.")
        if event.get("type") == "client_tool_call":
            call = event.get("client_tool_call") or {}
            tool_count += 1
            started = time.monotonic()
            await run_in_threadpool(record_event, session_id, "tool.started", "Consulta de herramienta")
            failed = True
            result = {"detail": "Acción fuera de la política de la prueba."}
            if tool_count <= 3 and call.get("tool_name") == TOOL:
                try:
                    async with asyncio.timeout(7):
                        result = await dispatch_calendar(session_id, call.get("parameters"))
                    failed = False
                except (HTTPException, ValidationError, TimeoutError):
                    result = {"detail": "No se pudo consultar el calendario autorizado."}
            summary = "Consulta rechazada o sin confirmar." if failed else (
                "Calendario consultado · disponible." if result.get("available") else "Calendario consultado · ocupado.")
            if call.get("tool_name") in {servicedesk_voice.CREATE, servicedesk_voice.STATUS} and tool_count <= 12:
                result, failed, summary = await desk_tool(session_id, call, confirmation)
            if call.get("tool_name") == voice_calendar_fixture.TOOL and tool_count <= 3:
                try:
                    result = await run_in_threadpool(voice_calendar_fixture.dispatch, session_id, call.get("parameters"))
                    failed, summary = False, "Calendar · reprogramación pendiente de revisión."
                except (HTTPException, ValidationError):
                    result = {"detail": "No se pudo preparar el cambio."}
                    failed, summary = True, "Calendar · propuesta rechazada."
            if call.get("tool_name") == voice_notion_fixture.TOOL and tool_count <= 3:
                try:
                    result = await run_in_threadpool(voice_notion_fixture.dispatch, session_id, call.get("parameters"))
                    failed, summary = False, "Notion · subpágina pendiente de revisión."
                except (HTTPException, ValidationError):
                    result = {"detail": "No se pudo preparar la subpágina."}
                    failed, summary = True, "Notion · propuesta rechazada."
            if call.get("tool_name") == ZENDESK_NOTE and tool_count <= 3:
                try:
                    result = await run_in_threadpool(dispatch_zendesk, session_id, call.get("parameters"))
                    failed, summary = False, "Zendesk · nota interna pendiente de revisión."
                except (HTTPException, ValidationError):
                    result, failed, summary = {"detail": "No se pudo preparar la nota."}, True, "Zendesk · propuesta rechazada."
            await run_in_threadpool(record_event, session_id, "tool.failed" if failed else "tool.done",
                                    summary, int((time.monotonic() - started) * 1000))
            await provider.send(json.dumps({"type": "client_tool_result", "tool_call_id": call.get("tool_call_id"),
                                            "result": json.dumps(result), "is_error": failed}))
        else:
            await socket.send_text(raw)


@router.websocket("/stream/{session_id}")
async def stream(socket: WebSocket, session_id: str):
    s = settings()
    if (socket.headers.get("origin") != s.app_url.rstrip("/")
            or (s.secure and not hmac.compare_digest(socket.headers.get("x-voz-proxy-secret", ""), s.proxy_secret))):
        await socket.close(1008)
        return
    protocols = socket.scope.get("subprotocols", [])
    ticket = next((proto[7:] for proto in protocols if proto.startswith("bearer.")), "")
    if "convai" not in protocols or not re.fullmatch(r"[A-Za-z0-9_-]{43}", ticket):
        await socket.close(1008)
        return
    try:
        wid = await run_in_threadpool(owned_workspace, socket)
    except HTTPException:
        await socket.close(1008)
        return
    with SessionLocal() as db:
        row = claim(db, session_id, wid, ticket)
    if not row:
        await socket.close(1008)
        return
    await socket.accept(subprotocol="convai")
    attempted_provider = False
    close_code = 1000
    try:
        async with asyncio.timeout(row.max_seconds):
            url = (await eleven("convai/conversation/get_signed_url?" + urlencode({"agent_id": row.agent_id})))["signed_url"]
            target = urlsplit(url)
            if target.scheme != "wss" or target.netloc != "api.elevenlabs.io" or target.path != "/v1/convai/conversation":
                raise ValueError("Unexpected conversation endpoint")
            attempted_provider = True
            async with connect(url, subprotocols=["convai"], open_timeout=8, close_timeout=2, max_size=512_000) as provider:
                browser = asyncio.create_task(from_browser(socket, provider))
                upstream = asyncio.create_task(from_provider(socket, provider, row.id))
                try:
                    done, _ = await asyncio.wait((browser, upstream), return_when=asyncio.FIRST_COMPLETED)
                    for task in done:
                        task.result()
                finally:
                    browser.cancel()
                    upstream.cancel()
                    await asyncio.gather(browser, upstream, return_exceptions=True)
    except (WebSocketDisconnect, TimeoutError):
        pass
    except (HTTPException, WebSocketException, ValueError, KeyError, OSError):
        close_code = 1011
    finally:
        with SessionLocal.begin() as db:
            stored = db.get(PreviewSession, row.id)
            if stored.status == "started":
                if attempted_provider:
                    stored.status = "uncertain"
                else:
                    stored.status, stored.seconds, stored.cost_cents = "failed", 0, stored.fixed_cents
        try:
            await socket.close(close_code)
        except (RuntimeError, WebSocketDisconnect):
            pass


async def reconcile_previews(db):
    now = int(time.time())
    db.execute(delete(StudioEvent).where(StudioEvent.created < now - 7 * 86400))
    expire_unclaimed(db, now)
    db.commit()
    rows = list(db.scalars(select(PreviewSession).where(
        PreviewSession.status.in_(("uncertain", "started")), PreviewSession.conversation_id.is_not(None),
        PreviewSession.started + PreviewSession.max_seconds + 15 <= now,
    ).order_by(PreviewSession.started).limit(20)))
    for row in rows:
        try:
            result = await eleven("convai/conversations/" + row.conversation_id)
            if settle_preview(row, row.conversation_id, result):
                db.commit()
        except (HTTPException, SQLAlchemyError, ValueError):
            db.rollback()
            print("Preview reconciliation requires review", flush=True)


def settle_preview(row, conversation_id, result):
    seconds = (result.get("metadata") or {}).get("call_duration_secs")
    if (result.get("agent_id") != row.agent_id or result.get("conversation_id") != conversation_id
            or result.get("status") not in ("done", "failed") or type(seconds) is not int or seconds < 0):
        return False
    # Record a provider overrun as observed, rather than masking it at the reservation limit.
    row.cost_cents = quote_units(seconds, row.per_minute, row.fixed_cents)
    row.status, row.seconds, row.conversation_id = "settled", seconds, conversation_id
    return True


async def resolve_unknown_preview(db, workspace_id, session_id, conversation_id):
    if not re.fullmatch(r"conv_[A-Za-z0-9_-]{1,115}", conversation_id):
        raise ValueError("Identificador de conversación no válido.")
    result = await eleven("convai/conversations/" + conversation_id)
    row = db.scalar(select(PreviewSession).where(
        PreviewSession.id == session_id, PreviewSession.workspace_id == workspace_id,
    ).with_for_update().execution_options(populate_existing=True))
    started_at = (result.get("metadata") or {}).get("start_time_unix_secs")
    if (not row or row.status != "uncertain" or row.conversation_id or not row.started
            or type(started_at) is not int or not row.started <= started_at < row.started + row.max_seconds
            or not settle_preview(row, conversation_id, result)):
        raise ValueError("La conversación no acredita la ejecución de esa sesión incierta.")
    db.commit()
