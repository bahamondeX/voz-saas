"""Notion page consent, selected resources, and explicitly confirmed writes."""

import hashlib
import json
import time
from uuid import UUID

import httpx
from cryptography.fernet import InvalidToken
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field, StrictBool
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as DB

from .auth import consume_state, start_oauth
from .config import settings
from .db import AppResource, Connection, Operation, get_db
from .security import current_user, seal, throttle, unseal, workspace_for

router = APIRouter(prefix="/api/v1/apps/notion")
VERSION = "2026-03-11"
ORIGIN = "https://api.notion.com/v1/"


def configured():
    s = settings()
    return bool(s.notion_client_id and s.notion_client_secret and s.encryption_key)


def connection(db, wid, lock=False):
    q = select(Connection).where(Connection.workspace_id == wid, Connection.provider == "notion")
    return db.scalar(q.with_for_update().execution_options(populate_existing=True) if lock else q)


async def request_notion(method, endpoint, *, tokens=None, payload=None, params=None):
    s = settings()
    headers = {"Notion-Version": VERSION, "Accept": "application/json"}
    if tokens is not None:
        headers["Authorization"] = "Bearer " + tokens["access_token"]
    auth = None if tokens is not None else (s.notion_client_id, s.notion_client_secret)
    try:
        async with httpx.AsyncClient(timeout=10, follow_redirects=False) as client:
            response = await client.request(
                method, ORIGIN + endpoint, auth=auth, headers=headers, json=payload, params=params,
            )
    except httpx.HTTPError as exc:
        raise HTTPException(502, "Notion no confirmó la operación.") from exc
    if response.status_code == 429:
        retry = response.headers.get("retry-after", "5")
        raise HTTPException(429, "Notion alcanzó su límite temporal.",
                            headers={"Retry-After": retry if retry.isdigit() else "5"})
    if response.status_code == 401:
        raise HTTPException(403, "El acceso a Notion venció o se revocó. Vuelve a conectar Notion.")
    if response.status_code in (403, 404):
        raise HTTPException(403, "Notion no concedió acceso al recurso o a esta acción.")
    if response.status_code == 400:
        raise HTTPException(400, "Notion rechazó la operación. Revisa los permisos y los datos.")
    if not response.is_success:
        raise HTTPException(502, "Notion no confirmó la operación.")
    if not response.content:
        return {}
    try:
        return response.json()
    except ValueError as exc:
        raise HTTPException(502, "Notion devolvió una respuesta no válida.") from exc


def destination(status):
    return "/panel?vista=conexiones&notion=" + status


def notion_redirect(status):
    response = RedirectResponse(settings().app_url.rstrip("/") + destination(status), 303)
    response.delete_cookie("voz_oauth", path="/api/v1/apps/notion/")
    return response


@router.get("/start")
def start(request: Request, user=Depends(current_user), db: DB = Depends(get_db)):
    if not configured():
        raise HTTPException(503, "VOZ debe configurar su aplicación de Notion.")
    return start_oauth(
        "notion", request, db, {
            "authorize": "https://api.notion.com/v1/oauth/authorize",
            "client_id": settings().notion_client_id,
            "scope": "", "callback": "/api/v1/apps/notion/callback", "cookie_path": "/api/v1/apps/notion/",
        }, user_id=user.id,
    )


@router.get("/callback")
async def callback(request: Request, state: str = Query("", max_length=200), code: str = Query("", max_length=2000),
                   error: str = Query("", max_length=200), user=Depends(current_user), db: DB = Depends(get_db)):
    if not configured():
        raise HTTPException(503, "VOZ debe configurar su aplicación de Notion.")
    record = consume_state(db, "notion", state, request)
    if record.user_id != user.id:
        raise HTTPException(403, "La sesión cambió durante la autorización de Notion.")
    if error or not code:
        return notion_redirect("cancelled")
    w = workspace_for(db, user)
    tokens = await request_notion("POST", "oauth/token", payload={
        "grant_type": "authorization_code", "code": code,
        "redirect_uri": settings().app_url.rstrip("/") + "/api/v1/apps/notion/callback",
    })
    subject = tokens.get("bot_id")
    platform_space = tokens.get("workspace_id")
    if not subject or not platform_space or not tokens.get("access_token"):
        raise HTTPException(502, "Notion no entregó una identidad de instalación.")
    row = connection(db, w.id, lock=True)
    if row:
        stored = unseal(row.tokens)
        if (stored.get("bot_id"), stored.get("workspace_id")) != (subject, platform_space):
            raise HTTPException(409, "Selecciona el mismo espacio de Notion o desconecta la cuenta anterior.")
    else:
        row = Connection(workspace_id=w.id, provider="notion")
        db.add(row)
    write_tokens(row, tokens)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "La conexión cambió durante el consentimiento.") from exc
    return notion_redirect("connected")


def write_tokens(row, tokens, previous=None):
    previous = previous or {}
    row.tokens = seal({
        key: tokens.get(key) or previous.get(key)
        for key in ("bot_id", "workspace_id", "access_token", "refresh_token")
    })
    row.expires = int(time.time()) + int(tokens["expires_in"]) if tokens.get("expires_in") else 0
    row.scopes = "installation-pages"


async def active_tokens(db, wid):
    row = connection(db, wid, lock=True)
    if not row or not configured():
        raise HTTPException(403, "Conecta Notion antes de usar sus páginas.")
    tokens = unseal(row.tokens)
    if row.expires and row.expires <= time.time() + 30:
        if not tokens.get("refresh_token"):
            raise HTTPException(403, "Vuelve a autorizar Notion.")
        fresh = await request_notion("POST", "oauth/token",
                                     payload={"grant_type": "refresh_token", "refresh_token": tokens["refresh_token"]})
        if not fresh.get("access_token") or (
            fresh.get("workspace_id", tokens["workspace_id"]) != tokens["workspace_id"]
            or fresh.get("bot_id", tokens["bot_id"]) != tokens["bot_id"]
        ):
            raise HTTPException(502, "Notion no confirmó la renovación de esta instalación.")
        write_tokens(row, fresh, tokens)
        tokens = unseal(row.tokens)
    db.commit()
    return {**tokens, "connection_id": row.id}


def title(item):
    for value in (item.get("properties") or {}).values():
        if value.get("type") == "title":
            label = "".join(t.get("plain_text", "") for t in value.get("title", []))
            return label[:240] or "Página sin título"
    return "Página sin título"


def cursor_scope(workspace, actor, tokens, *, browse, resource):
    return {"workspace": workspace, "actor": actor, "version": VERSION, "browse": browse,
            "grant": hashlib.sha256(tokens["access_token"].encode()).hexdigest(),
            "installation": [tokens["connection_id"], tokens.get("workspace_id"), tokens.get("bot_id")], "resource": resource}


def provider_cursor(cursor, scope):
    if not cursor:
        return "", None
    try:
        data = unseal(cursor)
        if data["scope"] != scope or data["expires"] <= time.time():
            raise ValueError()
        return data["cursor"], data.get("revision")
    except (InvalidToken, KeyError, ValueError, TypeError):
        raise HTTPException(409, "La consulta o el acceso de Notion cambió. Empieza de nuevo.") from None


def next_cursor(data, scope, previous, revision=None):
    if data.get("has_more") is not True:
        return None
    cursor = data.get("next_cursor")
    if not isinstance(cursor, str) or not cursor or cursor == previous or len(cursor) > 1600:
        raise HTTPException(502, "Notion no devolvió el cursor de la siguiente página.")
    return seal({"scope": scope, "cursor": cursor, "revision": revision, "expires": int(time.time()) + 600})


def own_page(db, wid, page_id):
    selection = db.get(AppResource, (wid, "notion", str(page_id)))
    if not selection:
        raise HTTPException(404, "Selecciona la página en VOZ antes de usarla.")
    return selection


@router.get("/pages")
async def pages(q: str = Query("", max_length=120), cursor: str = Query("", max_length=8192),
                user=Depends(current_user), db: DB = Depends(get_db)):
    w = workspace_for(db, user)
    throttle(db, "notion-search:" + w.id, 30, 300)
    picked = list(db.scalars(select(AppResource).where(AppResource.workspace_id == w.id, AppResource.app == "notion")))
    tokens = await active_tokens(db, w.id)
    scope = cursor_scope(w.id, user.id, tokens, browse="search", resource=[
        q, sorted(resource.resource_id for resource in picked),
    ])
    upstream_cursor, _ = provider_cursor(cursor, scope)
    payload = {"filter": {"property": "object", "value": "page"}, "page_size": 20}
    if q:
        payload["query"] = q
    if upstream_cursor:
        payload["start_cursor"] = upstream_cursor
    data = await request_notion("POST", "search", tokens=tokens, payload=payload)
    results = {p["id"]: {"id": p["id"], "title": title(p)} for p in data.get("results", [])
               if p.get("object") == "page" and not p.get("in_trash")}
    return {
        "pages": list(results.values()),
        "selected": [{"id": p.resource_id, "title": p.label} for p in picked],
        "nextCursor": next_cursor(data, scope, upstream_cursor),
    }


@router.put("/pages/{page_id}")
async def select_page(page_id: UUID, user=Depends(current_user), db: DB = Depends(get_db)):
    w = workspace_for(db, user)
    throttle(db, "notion-select:" + w.id, 20, 300)
    tokens = await active_tokens(db, w.id)
    page = await request_notion("GET", f"pages/{page_id}", tokens=tokens)
    if page.get("object") != "page" or str(page_id) != page.get("id") or page.get("in_trash"):
        raise HTTPException(403, "La página de Notion ya no está disponible.")
    row = db.merge(AppResource(workspace_id=w.id, app="notion", resource_id=str(page_id), label=title(page)))
    db.commit()
    return {"id": row.resource_id, "title": row.label}


@router.delete("/pages/{page_id}")
def deselect_page(page_id: UUID, user=Depends(current_user), db: DB = Depends(get_db)):
    w = workspace_for(db, user)
    db.delete(own_page(db, w.id, page_id))
    db.commit()
    return {"ok": True}


@router.get("/pages/{page_id}/content")
async def read_page(page_id: UUID, cursor: str = Query("", max_length=8192),
                    user=Depends(current_user), db: DB = Depends(get_db)):
    w = workspace_for(db, user)
    own_page(db, w.id, page_id)
    throttle(db, "notion-read:" + w.id, 40, 300)
    tokens = await active_tokens(db, w.id)
    scope = cursor_scope(w.id, user.id, tokens, browse="blocks", resource=str(page_id))
    upstream_cursor, previous_revision = provider_cursor(cursor, scope)
    page = await request_notion("GET", f"pages/{page_id}", tokens=tokens)
    if page.get("object") != "page" or page.get("id") != str(page_id) or page.get("in_trash"):
        raise HTTPException(403, "La página de Notion ya no está disponible.")
    revision = page.get("last_edited_time")
    if upstream_cursor and (not revision or revision != previous_revision):
        raise HTTPException(409, "La consulta o el acceso de Notion cambió. Empieza de nuevo.")
    params = {"page_size": 25}
    if upstream_cursor:
        params["start_cursor"] = upstream_cursor
    data = await request_notion("GET", f"blocks/{page_id}/children", params=params, tokens=tokens)
    if data.get("has_more") is True and not revision:
        raise HTTPException(502, "Notion no devolvió la revisión de la página.")
    items = {}
    for block in data.get("results", []):
        if block.get("in_trash"):
            continue
        kind = block.get("type", "")
        text = "".join(item.get("plain_text", "") for item in block.get(kind, {}).get("rich_text", []))
        if text:
            items[block["id"]] = {"id": block["id"], "text": text[:2000]}
    return {"blocks": list(items.values()), "nextCursor": next_cursor(data, scope, upstream_cursor, revision)}


class AppendNote(BaseModel):
    requestId: UUID
    text: str = Field(min_length=1, max_length=1800)
    confirm: StrictBool


@router.post("/pages/{page_id}/notes")
async def append_note(page_id: UUID, body: AppendNote, user=Depends(current_user), db: DB = Depends(get_db)):
    w = workspace_for(db, user)
    own_page(db, w.id, page_id)
    if not body.confirm or not body.text.strip():
        raise HTTPException(400, "Confirma la nota antes de guardarla en Notion.")
    key = f"{w.id}:notion:{body.requestId}"
    data = json.dumps({"page": str(page_id), "digest": hashlib.sha256(body.text.encode()).hexdigest()})
    old = db.get(Operation, key)
    if old:
        if old.status == "done" and old.data == data:
            return {"ok": True}
        raise HTTPException(409, "La nota ya se procesó o requiere conciliación en Notion.")
    throttle(db, "notion-write:" + w.id, 10, 300)
    tokens = await active_tokens(db, w.id)
    installed = connection(db, w.id, lock=True)
    if (not installed or installed.id != tokens["connection_id"]
            or unseal(installed.tokens)["access_token"] != tokens["access_token"]):
        raise HTTPException(409, "La conexión de Notion cambió antes de confirmar.")
    picked = db.scalar(select(AppResource).where(
        AppResource.workspace_id == w.id, AppResource.app == "notion", AppResource.resource_id == str(page_id),
    ).with_for_update())
    if picked is None:
        raise HTTPException(409, "La selección de Notion cambió antes de confirmar.")
    op = Operation(id=key, workspace_id=w.id, kind="notion-note", data=data)
    db.add(op)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "La nota ya se está procesando.") from None
    await request_notion("PATCH", f"blocks/{page_id}/children", tokens=tokens, payload={"children": [{
        "type": "paragraph", "paragraph": {"rich_text": [{"type": "text", "text": {"content": body.text}}]},
    }]})
    op.status = "done"
    db.commit()
    return {"ok": True}


@router.delete("/connection")
async def disconnect(user=Depends(current_user), db: DB = Depends(get_db)):
    w = workspace_for(db, user)
    row = connection(db, w.id, lock=True)
    if row:
        await request_notion("POST", "oauth/revoke", payload={"token": unseal(row.tokens)["access_token"]})
        db.delete(row)
    db.execute(delete(AppResource).where(AppResource.workspace_id == w.id, AppResource.app == "notion"))
    db.commit()
    return {"ok": True}
