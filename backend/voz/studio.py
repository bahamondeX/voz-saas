"""Reviewable draft changes. A proposal never publishes an agent or executes a tool."""

import json
import time
from typing import Literal, Self
from uuid import UUID, uuid4

import httpx
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import preview
from .app_catalog import APPLICATIONS
from .auth import GOOGLE_LAB_BASE_SCOPE, studio_calendar_config
from .config import settings
from .db import Connection, Number, Operation, get_db
from .security import current_user, throttle, workspace_for
from .studio_rehearsal import Rehearsal, build_rehearsal
from .workspaces import Profile, approved_models, draft_version, get_profile, lock_draft, write_profile

router = APIRouter(prefix="/api/v1/studio")


class Changes(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    business: str | None = Field(default=None, min_length=1, max_length=120)
    assistant: str | None = Field(default=None, min_length=1, max_length=80)
    greeting: str | None = Field(default=None, min_length=1, max_length=600)
    instructions: str | None = Field(default=None, min_length=1, max_length=8000)
    language: Literal["es", "en", "pt"] | None = None

    voiceId: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{0,120}$")
    model: Literal["default", "gpt-4o-mini", "gpt-4.1-mini"] | None = None
    turnPace: Literal["default", "patient", "normal", "eager"] | None = None
    ignoreAcknowledgements: bool | None = Field(default=None, strict=True)
    calendarRead: bool | None = Field(default=None, strict=True)
    allowMeeting: bool | None = Field(default=None, strict=True)
    allowMail: bool | None = Field(default=None, strict=True)
    reviewNumber: str | None = Field(default=None, max_length=32)

    @field_validator("business", "assistant", "greeting", "instructions")
    @classmethod
    def plain_text(cls, value):
        if value and any(
            mark in value.lower() for mark in ("<", ">", "://", "javascript:", "data:", "vbscript:", "```")
        ):
            raise ValueError("Escribe texto sencillo.")
        return value


class Intake(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    goal: str = Field(min_length=1, max_length=400)
    tasks: str = Field(min_length=1, max_length=400)
    rules: str = Field(min_length=1, max_length=400)
    escalation: str = Field(min_length=1, max_length=400)
    language: Literal["es", "en", "pt"]
    reviewCalendar: bool = Field(default=False, strict=True)


class IntakeProgress(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    goal: str = Field(default="", max_length=400)
    tasks: str = Field(default="", max_length=400)
    rules: str = Field(default="", max_length=400)
    escalation: str = Field(default="", max_length=400)
    step: int = Field(ge=0, le=4)

    @model_validator(mode="after")
    def completed_answers(self) -> Self:
        if not all((self.goal, self.tasks, self.rules, self.escalation)[:self.step]):
            raise ValueError("Completa las respuestas anteriores.")
        return self


class IntakeSave(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: UUID | None
    progress: IntakeProgress | None


def intake_row(db, workspace_id):
    return db.get(Operation, workspace_id + ":studio-intake")


def intake_view(row):
    if row and row.expires > time.time():
        return {**json.loads(row.data), "expires": row.expires}
    return None


@router.get("/onboarding/intake")
def recover_intake(user=Depends(current_user), db: Session = Depends(get_db)):
    w = workspace_for(db, user)
    row = intake_row(db, w.id)
    saved = intake_view(row)
    if row and not saved:
        db.execute(delete(Operation).where(Operation.id == row.id, Operation.expires <= time.time()))
        db.commit()
    return {"intake": saved}


@router.put("/onboarding/intake")
def save_intake(body: IntakeSave, user=Depends(current_user), db: Session = Depends(get_db)):
    w = lock_draft(db, user)
    row = intake_row(db, w.id)
    current = intake_view(row)
    expected = str(body.revision) if body.revision else None
    if expected != (current["revision"] if current else None):
        raise HTTPException(409, "Otra sesión cambió el recorrido. Carga el avance guardado.")
    payload = {"revision": str(uuid4()), "progress": body.progress.model_dump()} if body.progress else None
    expiry = int(time.time()) + 86400
    if row:
        match = (Operation.id == row.id, Operation.data == row.data, Operation.expires == row.expires)
        statement = update(Operation).where(*match).values(data=json.dumps(payload), expires=expiry) if payload else delete(Operation).where(*match)
        if db.execute(statement).rowcount != 1:
            raise HTTPException(409, "Otra sesión cambió el recorrido. Carga el avance guardado.")
    elif payload:
        db.add(Operation(id=w.id + ":studio-intake", workspace_id=w.id, kind="studio-intake",
                         expires=expiry, data=json.dumps(payload)))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Otra sesión cambió el recorrido. Carga el avance guardado.") from None
    return {"intake": {**payload, "expires": expiry} if payload else None}


class Idea(BaseModel):
    model_config = ConfigDict(extra="forbid")
    requestId: UUID
    baseVersion: int = Field(ge=0)
    source: Literal["idea", "reception", "blank", "guided"]
    idea: str = Field(default="", max_length=1600)
    intake: Intake | None = None
    intakeRevision: UUID | None = None

    @model_validator(mode="after")
    def match_source(self) -> Self:
        guided = self.source == "guided"
        if guided != (self.intake is not None) or guided != (self.intakeRevision is not None):
            raise ValueError("El recorrido guiado requiere las cuatro respuestas y su revisión guardada.")
        return self


class AvailabilityCard(BaseModel):
    id: Literal["google-calendar"]
    name: str
    action: Literal["read"]
    resource: Literal["primary"]
    scope: str
    state: Literal["connected", "review", "unavailable", "available"]
    startUrl: str | None


@router.get("/onboarding/availability", response_model=AvailabilityCard)
def availability_card(user=Depends(current_user), db: Session = Depends(get_db)):
    w = workspace_for(db, user)
    app = next(item for item in APPLICATIONS if item.id == "google-calendar")
    connection = db.scalar(select(Connection).where(
        Connection.workspace_id == w.id, Connection.provider == app.connection,
    ))
    status = "available"
    if settings().restricted_calendar:
        status = "unavailable"
    elif connection:
        active = connection.expires > time.time() and preview.calendar_permitted(connection)
        status = "connected" if active else "review"
    else:
        try:
            studio_calendar_config()
        except HTTPException:
            status = "unavailable"
    return AvailabilityCard(
        id=app.id, name=app.title, action="read", resource="primary", scope=GOOGLE_LAB_BASE_SCOPE,
        state=status,
        startUrl="oauth/calendar/availability/start" if status == "available" else None,
    )


GUIDED = {
    "es": (
        "Recepción", "Hola, soy el asistente virtual del negocio. ¿En qué puedo ayudarte?",
        ("Objetivo", "Tareas", "Reglas", "Escalamiento"),
        "Distingue una solicitud de una cita confirmada. Si no puedes resolverla, sigue el escalamiento indicado.",
    ),
    "en": (
        "Front desk", "Hi, I'm the business's virtual assistant. How can I help?",
        ("Goal", "Tasks", "Rules", "Escalation"),
        "Distinguish a request from a confirmed appointment. If you cannot resolve it, follow the escalation instructions.",
    ),
    "pt": (
        "Recepção", "Olá, sou o assistente virtual da empresa. Como posso ajudar?",
        ("Objetivo", "Tarefas", "Regras", "Escalonamento"),
        "Diferencie uma solicitação de um agendamento confirmado. Em caso de dúvida, siga a orientação de escalonamento.",
    ),
}


class Simulation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    baseVersion: int = Field(ge=0)


@router.post("/onboarding/simulate", response_model=Rehearsal)
def simulate(body: Simulation, user=Depends(current_user), db: Session = Depends(get_db)):
    w = workspace_for(db, user)
    if draft_version(w) != body.baseVersion:
        raise HTTPException(409, "Otra pestaña cambió el borrador. Revisa la versión guardada.")
    profile = get_profile(w)
    permissions = tool_permissions(db, w.id)
    goal_label, tasks_label, _, escalation_label = GUIDED[profile["language"]][2]
    guided = dict(line.split(": ", 1) for line in profile["instructions"].splitlines() if ": " in line)
    task_text = " ".join((guided.get(goal_label, ""), guided.get(tasks_label, ""))).strip()
    fallback = profile["fallback"]
    if fallback == Profile.model_fields["fallback"].default:
        fallback = guided.get(escalation_label, fallback)
    return build_rehearsal(
        version=body.baseVersion, language=profile["language"], greeting=profile["greeting"],
        task_text=task_text or profile["instructions"], fallback=fallback,
        can_read_calendar=profile["calendarRead"] and permissions["calendarRead"],
        can_prepare_appointment=profile["allowMeeting"] and permissions["allowMeeting"],
    )


def tool_permissions(db, workspace_id):
    grants = {c.provider: c for c in db.scalars(select(Connection).where(
        Connection.workspace_id == workspace_id, Connection.expires > time.time()))}
    return {
        "calendarRead": preview.permits_google_action(grants.get("calendar"), "availability"),
        "allowMeeting": preview.permits_google_action(grants.get("calendar"), "meeting"),
        "allowMail": preview.permits_google_action(grants.get("gmail"), "email"),
    }


async def compose(body, current, db, workspace_id):
    if body.intake:
        brief = body.intake
        name, greeting, labels, guard = GUIDED[brief.language]
        details = zip(labels, (brief.goal, brief.tasks, brief.rules, brief.escalation), strict=True)
        return Changes(
            assistant=name, greeting=greeting, language=brief.language,
            instructions="\n".join([*(f"{label}: {answer}" for label, answer in details), guard]),
        )
    if body.source == "blank":
        default = Profile()
        return Changes(
            assistant=default.assistant, greeting=default.greeting, instructions=default.instructions
        )
    if body.source == "reception":
        return Changes(
            assistant="Recepción",
            greeting="Hola, te atiende recepción. ¿En qué puedo ayudarte?",
            instructions="Pregunta qué servicio necesita y cuándo prefiere venir. Consulta disponibilidad si tienes permiso. Confirma una cita solo cuando el calendario lo acredite.",
        )
    if not body.idea.strip():
        raise ValueError("Describe lo que quieres que haga tu asistente.")
    if not settings().studio_local_model:
        return Changes(instructions=body.idea)
    options = {
        "model": ["default", *approved_models()],
        "voiceId": [current["voiceId"]],
        "reviewNumber": ["", *db.scalars(select(Number.number).where(
            Number.workspace_id == workspace_id, Number.status == "active"))],
    }
    permissions = tool_permissions(db, workspace_id)
    async with httpx.AsyncClient(timeout=25, trust_env=False) as client:
        response = await client.post(
            "http://127.0.0.1:11434/api/chat",
            json={
                "model": settings().studio_local_model,
                "stream": False,
                "format": Changes.model_json_schema(),
                "messages": [
                    {
                        "role": "system",
                        "content": "Propón solo los campos solicitados en español, como JSON. Elige opciones y permisos de la lista disponible.",
                    },
                    {
                        "role": "user",
                        "content": json.dumps(
                            {
                                "borrador": {k: current[k] for k in Changes.model_fields},
                                "petición": body.idea, "opciones": options, "permisos": permissions,
                            },
                            ensure_ascii=False,
                        ),
                    },
                ],
            },
        )
        response.raise_for_status()
        proposed = Changes.model_validate_json(response.json()["message"]["content"])
        values = proposed.model_dump(exclude_none=True)
        if any(k in values and values[k] not in allowed for k, allowed in options.items()):
            raise ValueError("Selección fuera del catálogo")
        if any(values.get(k) and not allowed for k, allowed in permissions.items()):
            raise ValueError("Permiso no disponible")
        return proposed


def event(kind, data):
    return "data: " + json.dumps({"type": kind, **data}, ensure_ascii=False) + "\n\n"


def proposal_view(op):
    data = json.loads(op.data)
    return {"id": op.id, "baseVersion": data["baseVersion"], "changes": data["changes"], "status": op.status}


@router.get("/proposals")
def pending(user=Depends(current_user), db: Session = Depends(get_db)):
    w = workspace_for(db, user)
    op = db.scalar(
        select(Operation)
        .where(
            Operation.workspace_id == w.id,
            Operation.kind == "studio-proposal",
            Operation.status == "pending",
            Operation.expires > time.time(),
        )
        .order_by(Operation.expires.desc())
    )
    return {"proposal": proposal_view(op) if op else None}


@router.post("/proposals")
async def propose(body: Idea, user=Depends(current_user), db: Session = Depends(get_db)):
    w = workspace_for(db, user)
    key = w.id + ":" + str(body.requestId)
    if not db.get(Operation, key):
        throttle(db, "studio-ideas:" + w.id, limit=30, seconds=600)
        if draft_version(w) != body.baseVersion:
            raise HTTPException(409, "Otra pestaña cambió el borrador. Revisa la versión guardada.")

    async def frames():
        yield event("tool.status", {"text": "Preparando los campos del borrador…"})
        try:
            existing = db.get(Operation, key)
            if not existing:
                current = get_profile(w)
                changes = (await compose(body, current, db, w.id)).model_dump(exclude_none=True)
                if not changes:
                    raise ValueError()
                # Offer the whole snapshot for review, even when the model changed one field.
                if body.intake:
                    # Connection grants are independent. Review can only modify these listed draft fields.
                    changes = {"business": current["business"], **changes}
                    if body.intake.reviewCalendar and tool_permissions(db, w.id)["calendarRead"]:
                        changes["calendarRead"] = current["calendarRead"]
                else:
                    changes = {**{k: current[k] for k in Changes.model_fields}, **changes}
                w_locked = lock_draft(db, user)
                existing = db.get(Operation, key)
                if not existing:
                    if draft_version(w_locked) != body.baseVersion:
                        raise ValueError("revision")
                    intake_revision = str(body.intakeRevision) if body.intakeRevision else None
                    if body.intake and intake_revision:
                        saved = intake_view(intake_row(db, w_locked.id))
                        if not saved or saved["revision"] != intake_revision or saved["progress"]["step"] != 4:
                            raise ValueError("intake")
                        if any(getattr(body.intake, key) != saved["progress"][key]
                               for key in ("goal", "tasks", "rules", "escalation")):
                            raise ValueError("intake")
                    existing = Operation(
                        id=key,
                        workspace_id=w_locked.id,
                        kind="studio-proposal",
                        expires=int(time.time()) + 86400,
                        data=json.dumps({"baseVersion": body.baseVersion, "changes": changes, "intakeRevision": intake_revision}),
                    )
                    db.add(existing)
                    db.commit()
            hint = (
                "Tu descripción se propone como instrucción. Puedes editarla."
                if body.source == "idea" and not settings().studio_local_model
                else "Revisa los campos que quieres aplicar."
            )
            yield event("text.delta", {"text": hint})
            yield event("draft.proposed", {"proposal": proposal_view(existing)})
        except (httpx.HTTPError, KeyError, ValidationError, ValueError) as exc:
            message = (
                "El borrador cambió mientras se preparaba la propuesta."
                if str(exc) == "revision"
                else "No se pudo preparar la propuesta. Ajusta la descripción o edita los campos."
            )
            yield event("error", {"message": message})
        yield event("done", {})

    return StreamingResponse(frames(), media_type="text/event-stream", headers={"Cache-Control": "no-store"})


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["apply", "cancel"]
    changes: Changes | None = None


@router.post("/proposals/{proposal_id}")
async def decide(proposal_id: str, body: Decision, user=Depends(current_user), db: Session = Depends(get_db)):
    w = lock_draft(db, user)
    op = db.get(Operation, proposal_id)
    if not op or op.workspace_id != w.id or op.kind != "studio-proposal":
        raise HTTPException(404, "Propuesta no encontrada.")
    data = json.loads(op.data)
    target = "applied" if body.action == "apply" else "cancelled"
    if op.status != target:
        if op.status != "pending" or op.expires <= time.time():
            raise HTTPException(409, "Esta propuesta ya terminó o venció.")
        if target == "applied":
            revision = data.get("intakeRevision")
            row = intake_row(db, w.id) if revision else None
            saved = intake_view(row)
            if revision and (not saved or saved["revision"] != revision):
                raise HTTPException(409, "El recorrido guardado cambió. Descarta esta propuesta y prepara otra.")
            values = body.changes.model_dump(exclude_none=True) if body.changes else data["changes"]
            if not values or not values.keys() <= data["changes"].keys():
                raise HTTPException(422, "Selecciona campos de la propuesta.")
            current = get_profile(w)
            permissions = tool_permissions(db, w.id)
            if any(values.get(k) and not current[k] and not allowed for k, allowed in permissions.items()):
                raise HTTPException(422, "Revisa el permiso de la herramienta antes de habilitarla.")
            profile = Profile.model_validate({**current, **values})
            await write_profile(db, w, profile, data["baseVersion"])
            if row and db.execute(
                delete(Operation).where(Operation.id == row.id, Operation.data == row.data)
            ).rowcount != 1:
                raise HTTPException(409, "El recorrido guardado cambió. Descarta esta propuesta y prepara otra.")
        op.status = target
        db.commit()
    return {"status": target, "profile": get_profile(w), "version": draft_version(w)}


@router.get("/history")
def history(user=Depends(current_user), db: Session = Depends(get_db)):
    from .db import PreviewSession, StudioEvent

    w = workspace_for(db, user)
    sessions = db.scalars(
        select(PreviewSession)
        .where(PreviewSession.workspace_id == w.id, PreviewSession.status != "cancelled", PreviewSession.expires > time.time() - 7 * 86400)
        .order_by(PreviewSession.expires.desc())
        .limit(20)
    ).all()
    events = {row.id: [] for row in sessions}
    for item in db.scalars(
        select(StudioEvent)
        .where(StudioEvent.session_id.in_(events), StudioEvent.created >= time.time() - 7 * 86400)
        .order_by(StudioEvent.id)
    ):
        events[item.session_id].append({"kind": item.kind, "summary": item.summary, "ms": item.elapsed_ms})
    return {
        "sessions": [
            {
                "id": row.id,
                "version": json.loads(row.plan).get("revision"),
                "status": row.status,
                "seconds": row.seconds,
                "started": row.started,
                "events": events[row.id],
            }
            for row in sessions
        ]
    }
