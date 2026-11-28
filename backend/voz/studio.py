"""Reviewable draft changes. A proposal never publishes an agent or executes a tool."""

import json
import time
from typing import Literal
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import settings
from .db import Operation, get_db
from .security import current_user, throttle, workspace_for
from .workspaces import Profile, draft_version, get_profile, lock_draft, write_profile

router = APIRouter(prefix="/api/v1/studio")


class Changes(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    assistant: str | None = Field(default=None, min_length=1, max_length=80)
    greeting: str | None = Field(default=None, min_length=1, max_length=600)
    instructions: str | None = Field(default=None, min_length=1, max_length=8000)
    language: Literal["es", "en", "pt"] | None = None

    @field_validator("assistant", "greeting", "instructions")
    @classmethod
    def plain_text(cls, value):
        if value and any(
            mark in value.lower() for mark in ("<", ">", "://", "javascript:", "data:", "vbscript:", "```")
        ):
            raise ValueError("Escribe texto sencillo.")
        return value


class Idea(BaseModel):
    model_config = ConfigDict(extra="forbid")
    requestId: UUID
    baseVersion: int = Field(ge=0)
    source: Literal["idea", "reception", "blank"]
    idea: str = Field(default="", max_length=1600)


async def compose(body, current):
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
                        "content": "Propón solo los campos solicitados en español, como texto sencillo.",
                    },
                    {
                        "role": "user",
                        "content": json.dumps(
                            {
                                "borrador": {k: current[k] for k in Changes.model_fields},
                                "petición": body.idea,
                            },
                            ensure_ascii=False,
                        ),
                    },
                ],
            },
        )
        response.raise_for_status()
        return Changes.model_validate_json(response.json()["message"]["content"])


def event(kind, data):
    return "data: " + json.dumps({"type": kind, **data}, ensure_ascii=False) + "\n\n"


def proposal_view(op):
    return {"id": op.id, **json.loads(op.data), "status": op.status}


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
                changes = (await compose(body, get_profile(w))).model_dump(exclude_none=True)
                if not changes:
                    raise ValueError()
                w_locked = lock_draft(db, user)
                existing = db.get(Operation, key)
                if not existing:
                    if draft_version(w_locked) != body.baseVersion:
                        raise ValueError("revision")
                    existing = Operation(
                        id=key,
                        workspace_id=w_locked.id,
                        kind="studio-proposal",
                        expires=int(time.time()) + 86400,
                        data=json.dumps({"baseVersion": body.baseVersion, "changes": changes}),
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
            values = body.changes.model_dump(exclude_none=True) if body.changes else data["changes"]
            if not values or not values.keys() <= data["changes"].keys():
                raise HTTPException(422, "Selecciona campos de la propuesta.")
            profile = Profile.model_validate({**get_profile(w), **values})
            await write_profile(db, w, profile, data["baseVersion"])
        op.status = target
        db.commit()
    return {"status": target, "profile": get_profile(w), "version": draft_version(w)}


@router.get("/history")
def history(user=Depends(current_user), db: Session = Depends(get_db)):
    from .db import PreviewSession, StudioEvent

    w = workspace_for(db, user)
    sessions = db.scalars(
        select(PreviewSession)
        .where(PreviewSession.workspace_id == w.id, PreviewSession.expires > time.time() - 7 * 86400)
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
