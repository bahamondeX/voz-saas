"""Stage a child-page review from the synthetic voice relay, never execute it."""

import time

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from . import studio_notion_mutations as mutations
from .db import PreviewSession, SessionLocal, User, get_db
from .preview import PreviewPlan, check_review_session
from .security import current_user

router = APIRouter(prefix="/api/v1/agent/preview")
TOOL = "proponer_subpagina_notion"


class Child(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: str = Field(min_length=1, max_length=80)
    content: str = Field(min_length=1, max_length=400)


def validate_selection(db, user, selected):
    grants, binding = mutations.scope(db, user)
    _, _, grant, (_, copy) = mutations.selection(db, grants, binding, selected.ticket)
    if not grant.createChild:
        raise HTTPException(403, "La página no permite crear subpáginas.")
    if copy["revision"] != selected.revision:
        raise HTTPException(409, mutations.STALE)


def attach(config, plan):
    if not plan.notion_selection:
        return
    prompt = config["conversation_config"]["agent"]["prompt"]
    prompt["prompt"] += (" Puedes proponer una subpágina de laboratorio bajo la página elegida. "
                         "Pide título y contenido. Solo la interfaz puede confirmar la creación.")
    prompt.setdefault("tools", []).append({
        "type": "client", "name": TOOL, "description": "Prepara la revisión de una subpágina ficticia.",
        "expects_response": True, "response_timeout_secs": 10,
        "parameters": {"type": "object", "required": ["title", "content"], "properties": {
            "title": {"type": "string", "description": "Título de una sola línea"},
            "content": {"type": "string", "description": "Contenido inicial solicitado"},
        }},
    })


def dispatch(session_id, parameters):
    child = Child.model_validate(parameters)
    with SessionLocal() as db:
        row = db.get(PreviewSession, session_id)
        if row is None:
            raise HTTPException(404, mutations.MISSING)
        actor = PreviewPlan.model_validate_json(row.plan).notion_actor
        user = db.get(User, actor) if actor else None
        if user is None:
            raise HTTPException(404, mutations.MISSING)
        _, binding = mutations.scope(db, user, lock=True)
        _, plan = check_review_session(db, session_id, user, binding["workspace"], "notion", active=True)
        body = mutations.Review(**plan.notion_selection.model_dump(), action="create-child",
                                value=child.title, content=child.content)
        mutations.prepare_review(db, user, body, voice_session=session_id)
    return {"detail": "Subpágina preparada para revisar en la interfaz. Todavía no se ha creado."}


@router.get("/{session_id}/notion-review")
def review(session_id: str, user=Depends(current_user), db=Depends(get_db)):
    grants, binding = mutations.scope(db, user)
    operation = mutations.voice_operation(session_id)
    row, plan = mutations.review_row(db, binding, operation)
    if row.status != "pending" or row.expires <= time.time():
        return mutations.status(operation, user, db)
    check_review_session(db, session_id, user, binding["workspace"], "notion")
    key, page, grant, (_, copy) = mutations.selection(db, grants, binding, plan["ticket"])
    if key != plan["page"] or copy["revision"] != plan["revision"]:
        raise HTTPException(409, mutations.STALE)
    before, after = mutations.checked_diff(plan["payload"], page, grant, copy)
    if before != plan["before"] or after != plan["after"]:
        raise HTTPException(409, mutations.STALE)
    return {"fixture": True, "operationId": operation, "digest": plan["digest"], "expiresAt": row.expires,
            "parent": {"id": key, "title": copy["title"], "context": page.context},
            "revision": copy["revision"], "action": "create-child", "blockId": None,
            "before": before, "after": after}
