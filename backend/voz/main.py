import asyncio
import hashlib
import hmac
import json
import time
from contextlib import asynccontextmanager, suppress

import jwt
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as DB

from . import (
    actions,
    app_catalog,
    auth,
    b2b_lab,
    billing,
    commerce,
    commerce_voice,
    crm_lab,
    document_lab,
    documents,
    google_lab,
    integration_catalog,
    notion,
    ob_auth,
    preview,
    retail_lab,
    servicedesk,
    studio,
    studio_calendar_fixture,
    studio_crm_note_fixture,
    studio_delivery,
    studio_delivery_rehearsal,
    studio_drive_fixture,
    studio_file_write_fixture,
    studio_gmail_draft_fixture,
    studio_notion_fixture,
    studio_notion_mutations,
    studio_slack_draft_fixture,
    voice_calendar_fixture,
    voice_notion_fixture,
    welcome_phone,
    workspaces,
)
from .config import settings
from .db import Call, Lead, User, Workspace, get_db


@asynccontextmanager
async def lifespan(app):
    s = settings()
    ob_auth.validate_config()
    await billing.validate_test_account()
    if s.secure:
        from cryptography.fernet import Fernet

        if (
            not s.encryption_key
            or not s.database_url.startswith("postgresql")
            or not s.app_url.startswith("https://")
            or len(s.proxy_secret) < 32
        ):
            raise RuntimeError("Production requires PostgreSQL, encryption and HTTPS APP_URL.")
        Fernet(s.encryption_key.encode())
    deadlines = asyncio.create_task(welcome_phone.watch_call_deadlines()) if s.secure else None
    try:
        yield
    finally:
        if deadlines:
            deadlines.cancel()
            with suppress(asyncio.CancelledError):
                await deadlines


app = FastAPI(
    title="VOZ API",
    version="0.2.0",
    lifespan=lifespan,
    docs_url=None if settings().secure else "/docs",
    redoc_url=None,
    openapi_url=None if settings().secure else "/openapi.json",
)
app.include_router(auth.router)
app.include_router(workspaces.router)
app.include_router(studio.router)
app.include_router(studio_calendar_fixture.router)
app.include_router(voice_calendar_fixture.router)
app.include_router(voice_notion_fixture.router)
app.include_router(studio_drive_fixture.router)
app.include_router(studio_file_write_fixture.router)
app.include_router(studio_notion_fixture.router)
app.include_router(studio_notion_mutations.router)
app.include_router(studio_gmail_draft_fixture.router)
app.include_router(studio_delivery_rehearsal.router)
app.include_router(studio_delivery.router)
app.include_router(studio_slack_draft_fixture.router)
app.include_router(studio_crm_note_fixture.router)
app.include_router(google_lab.router)
app.include_router(b2b_lab.router)
app.include_router(crm_lab.router)
app.include_router(retail_lab.router)
app.include_router(actions.router)
app.include_router(billing.router)
app.include_router(commerce.router)
app.include_router(commerce_voice.router)
app.include_router(document_lab.router)
app.include_router(documents.router)
app.include_router(notion.router)
app.include_router(servicedesk.router)
app.include_router(integration_catalog.router)
app.include_router(app_catalog.router)
app.include_router(welcome_phone.router)
app.include_router(preview.router)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    if request.scope["path"] in (servicedesk.CALLBACK, auth.CALENDAR_CALLBACK):
        # Keep the short-lived OAuth code out of ASGI access logs, including rejected requests.
        request.scope["voz.oauth_query"] = request.query_params
        request.scope["query_string"] = b""
    if (
        settings().secure
        and request.url.path.startswith("/api/")
        and request.url.path not in ("/api/v1/hooks/elevenlabs", "/api/v1/hooks/mercadopago")
        and not request.url.path.startswith(welcome_phone.PREFIX)
        and not hmac.compare_digest(request.headers.get("x-voz-proxy-secret", ""), settings().proxy_secret)
    ):
        return JSONResponse({"detail": "Acceso no autorizado."}, 403)
    # Bound memory for JSON and webhook requests even with chunked transfer encoding.
    if request.method in ("POST", "PUT", "PATCH"):
        path = request.url.path
        limit = 5_500_000 if path == "/api/v1/documents" or (path.startswith("/api/v1/documents/") and request.method == "PUT") else 256_000
        chunks, size = [], 0
        async for chunk in request.stream():
            size += len(chunk)
            if size > limit:
                return JSONResponse({"detail": "El contenido supera el límite permitido."}, 413)
            chunks.append(chunk)
        request._body = b"".join(chunks)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


@app.get("/health")
def health(db: DB = Depends(get_db)):
    db.execute(text("SELECT 1"))
    return {"ok": True, "service": "voz-api"}


@app.get("/api/v1/public/config")
def public_config():
    s = settings()
    return {
        "obAuth": s.ob_auth_enabled,
        "googleLogin": not s.ob_auth_enabled and bool(s.google_client_id and s.google_client_secret and s.encryption_key),
        "registration": s.registration_enabled,
    }


@app.post("/api/v1/hooks/elevenlabs")
async def webhook(request: Request, db: DB = Depends(get_db)):
    secret = settings().elevenlabs_webhook_secret
    if not secret:
        raise HTTPException(503, "Webhook pendiente de configuración.")
    raw = await request.body()
    try:
        items = [
            item.strip().split("=", 1) for item in request.headers.get("elevenlabs-signature", "").split(",")
        ]
        timestamp = next(value for key, value in items if key == "t")
        signatures = [value for key, value in items if key == "v0"]
        expected = hmac.new(secret.encode(), timestamp.encode() + b"." + raw, hashlib.sha256).hexdigest()
        if abs(time.time() - int(timestamp)) > 300 or not any(
            hmac.compare_digest(expected, s) for s in signatures
        ):
            raise ValueError("signature")
        body = json.loads(raw)
    except (ValueError, StopIteration):
        raise HTTPException(401, "Firma no válida.")
    if body.get("type") != "post_call_transcription":
        return {"ok": True}
    data = body.get("data", {})
    w = db.scalar(select(Workspace).where(Workspace.agent_id == data.get("agent_id")))
    if not w:
        # Valid webhook for an agent outside this SaaS: acknowledge without retaining data.
        return {"ok": True}
    conversation_id = data.get("conversation_id")
    if not isinstance(conversation_id, str) or not conversation_id or len(conversation_id) > 120:
        raise HTTPException(400, "Conversación no válida.")
    summary = data.get("analysis", {}).get("transcript_summary") or "Conversación finalizada"
    db.add(
        Call(
            id=conversation_id,
            workspace_id=w.id,
            summary=str(summary)[:12000],
            duration=int(data.get("metadata", {}).get("call_duration_secs", 0)),
        )
    )
    # Extract only the minimal lead fields intentionally configured in ElevenLabs analysis.
    collected = data.get("analysis", {}).get("data_collection_results", {})
    name = collected.get("name", {}).get("value")
    contact = collected.get("contact", {}).get("value")
    reason = collected.get("reason", {}).get("value")
    if name and contact:
        db.add(
            Lead(
                workspace_id=w.id,
                name=str(name)[:120],
                contact=str(contact)[:320],
                reason=str(reason or summary)[:8000],
            )
        )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()  # At-least-once delivery: no duplicate conversation or lead.
    from .metering import charge_call

    await charge_call(db, w.id, data)
    db.commit()
    return {"ok": True}


@app.get("/.well-known/oauth-protected-resource")
def mcp_resource():
    s = settings()
    if not s.mcp_issuer:
        raise HTTPException(503, "La conexión de ChatGPT aún no está activada.")
    return {
        "resource": s.mcp_audience or s.api_url + "/mcp",
        "authorization_servers": [s.mcp_issuer],
        "scopes_supported": ["voz:read"],
        "bearer_methods_supported": ["header"],
    }


def mcp_user(request: Request, db: DB):
    s = settings()
    if not (s.mcp_issuer and s.mcp_jwks_url and s.mcp_audience):
        raise HTTPException(503, "ChatGPT requiere configurar el proveedor OAuth 2.1 de VOZ.")
    header = {
        "WWW-Authenticate": f'Bearer resource_metadata="{s.api_url}/.well-known/oauth-protected-resource"'
    }
    if not request.headers.get("authorization", "").startswith("Bearer "):
        raise HTTPException(401, "Autoriza tu cuenta de VOZ.", headers=header)
    token = request.headers["authorization"][7:]
    try:
        key = jwt.PyJWKClient(s.mcp_jwks_url).get_signing_key_from_jwt(token).key
        claims = jwt.decode(
            token,
            key,
            algorithms=["RS256"],
            audience=s.mcp_audience,
            issuer=s.mcp_issuer,
            options={"require": ["exp", "iss", "aud", "sub"]},
        )
        if "voz:read" not in claims.get("scope", "").split():
            raise ValueError("scope")
    except (jwt.PyJWTError, ValueError):
        raise HTTPException(401, "Autorización no válida.", headers=header)
    # Only an explicit server-side subject mapping is accepted, never an unverified email claim.
    user = db.scalar(select(User).where(User.mcp_subject == claims["sub"]))
    if not user:
        raise HTTPException(403, "La identidad de ChatGPT aún no está vinculada a VOZ.")
    return user


@app.post("/mcp")
async def mcp(request: Request, db: DB = Depends(get_db)):
    user = mcp_user(request, db)
    body = await request.json()
    if body.get("jsonrpc") != "2.0":
        return JSONResponse(
            {"jsonrpc": "2.0", "id": body.get("id"), "error": {"code": -32600, "message": "Invalid request"}},
            400,
        )
    method, result = body.get("method"), None
    if method == "initialize":
        result = {
            "protocolVersion": "2025-06-18",
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "voz", "version": "0.2.0"},
        }
    elif method == "notifications/initialized":
        return JSONResponse({}, 202)
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {
            "tools": [
                {
                    "name": "voz_resumen",
                    "description": "Consulta tu asistente y números de VOZ.",
                    "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
                    "securitySchemes": [{"type": "oauth2", "scopes": ["voz:read"]}],
                    "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
                }
            ]
        }
    elif method == "tools/call" and body.get("params", {}).get("name") == "voz_resumen":
        state = workspaces.state(user, db)
        data = {
            "business": state["profile"]["business"],
            "agentReady": state["agentReady"],
            "numbers": state["numbers"],
        }
        result = {
            "content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False)}],
            "structuredContent": data,
        }
    else:
        return {
            "jsonrpc": "2.0",
            "id": body.get("id"),
            "error": {"code": -32601, "message": "Method not found"},
        }
    return {"jsonrpc": "2.0", "id": body.get("id"), "result": result}
