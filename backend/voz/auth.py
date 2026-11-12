import secrets
import time
from urllib.parse import urlencode

import httpx
import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as DB

from .config import settings
from .db import Connection, OAuthState, Session, User, Workspace, get_db
from .security import (
    check_password,
    client_identity,
    cookie_name,
    current_user,
    digest,
    passwords,
    pkce,
    same_origin,
    seal,
    session_start,
    throttle,
    unseal,
    workspace_for,
)

router = APIRouter(prefix="/api/v1")


class Credentials(BaseModel):
    email: EmailStr
    password: str = Field(min_length=12, max_length=128)
    name: str = Field(default="Mi negocio", min_length=1, max_length=120)


def public_user(user):
    return {"id": user.id, "name": user.name, "email": user.email}


@router.get("/auth/me")
def me(user=Depends(current_user)):
    return {"user": public_user(user)}


@router.post("/auth/register", status_code=201)
def register(body: Credentials, request: Request, response: Response, db: DB = Depends(get_db)):
    same_origin(request)
    if not settings().registration_enabled:
        raise HTTPException(403, "El registro está cerrado durante el piloto. Solicita una invitación a VOZ.")
    throttle(db, "register:" + client_identity(request), 5, 3600)
    user = User(
        email=str(body.email).lower(), name=body.name.strip(), password_hash=passwords.hash(body.password)
    )
    try:
        db.add(user)
        db.flush()
        db.add(Workspace(owner_id=user.id))
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "No se puede registrar esta cuenta. Inicia sesión o contacta a VOZ.")
    session_start(db, response, user)
    return {"user": public_user(user)}


@router.post("/auth/login")
def login(body: Credentials, request: Request, response: Response, db: DB = Depends(get_db)):
    same_origin(request)
    throttle(db, "login-ip:" + client_identity(request), 50)
    throttle(db, "login-email:" + str(body.email).lower(), 10)
    user = db.scalar(select(User).where(User.email == str(body.email).lower()))
    valid = check_password(body.password, user.password_hash if user else None)
    if not user or not valid:
        raise HTTPException(401, "Correo o contraseña incorrectos.")
    session_start(db, response, user)
    return {"user": public_user(user)}


@router.post("/auth/logout")
def logout(request: Request, response: Response, user=Depends(current_user), db: DB = Depends(get_db)):
    db.execute(delete(Session).where(Session.token_hash == digest(request.cookies.get(cookie_name(), ""))))
    db.commit()
    response.delete_cookie(cookie_name(), path="/")
    response.delete_cookie("voz_csrf", path="/")
    return {"ok": True}


def oauth_config(provider):
    s = settings()
    google = {
        "authorize": "https://accounts.google.com/o/oauth2/v2/auth",
        "token": "https://oauth2.googleapis.com/token",
        "client_id": s.google_client_id,
        "client_secret": s.google_client_secret,
        "scope": "openid email profile",
    }
    configs = {
        "google": google,
        "google-link": google,
        "calendar": {
            **google,
            "scope": "openid email https://www.googleapis.com/auth/calendar.events https://www.googleapis.com/auth/calendar.freebusy",
        },
        "gmail": {**google, "scope": "openid email https://www.googleapis.com/auth/gmail.send"},
        "microsoft": {
            "authorize": "https://login.microsoftonline.com/common/oauth2/v2.0/authorize",
            "token": "https://login.microsoftonline.com/common/oauth2/v2.0/token",
            "client_id": s.microsoft_client_id,
            "client_secret": s.microsoft_client_secret,
            "scope": "openid offline_access User.Read Mail.Send Calendars.ReadWrite",
        },
        "hubspot": {
            "authorize": "https://app.hubspot.com/oauth/authorize",
            "token": "https://api.hubapi.com/oauth/v1/token",
            "client_id": s.hubspot_client_id,
            "client_secret": s.hubspot_client_secret,
            "scope": "crm.objects.contacts.read crm.objects.contacts.write",
        },
    }
    if provider not in configs:
        raise HTTPException(404, "Conector no disponible.")
    config = configs[provider]
    if not config["client_id"] or not config["client_secret"] or not s.encryption_key:
        raise HTTPException(503, "VOZ aún debe activar este conector. No necesitas introducir claves.")
    return config


@router.get("/oauth/{provider}/start")
def oauth_start(provider: str, request: Request, db: DB = Depends(get_db)):
    config = oauth_config(provider)
    user = None if provider == "google" else current_user(request, db)
    throttle(db, "oauth:" + client_identity(request), 30)
    state, browser, verifier, nonce = (secrets.token_urlsafe(32) for _ in range(4))
    db.add(
        OAuthState(
            state_hash=digest(state),
            browser_hash=digest(browser),
            provider=provider,
            user_id=user.id if user else None,
            verifier=seal({"value": verifier}),
            nonce=nonce,
            expires=int(time.time()) + 600,
        )
    )
    db.commit()
    callback = settings().app_url.rstrip("/") + f"/api/v1/oauth/{provider}/callback"
    params = {
        "client_id": config["client_id"],
        "redirect_uri": callback,
        "response_type": "code",
        "scope": config["scope"],
        "state": state,
        "nonce": nonce,
    }
    if provider != "hubspot":
        params.update(code_challenge=pkce(verifier), code_challenge_method="S256")
    if provider in ("google", "google-link", "calendar", "gmail"):
        params.update(access_type="offline", prompt="consent")
    response = RedirectResponse(config["authorize"] + "?" + urlencode(params), 302)
    response.set_cookie(
        "voz_oauth",
        browser,
        max_age=600,
        httponly=True,
        secure=settings().secure,
        samesite="lax",
        path="/api/v1/oauth/",
    )
    return response


@router.get("/oauth/{provider}/callback")
async def oauth_callback(
    provider: str,
    request: Request,
    state: str = "",
    code: str = "",
    error: str = "",
    db: DB = Depends(get_db),
):
    config = oauth_config(provider)
    record = db.get(OAuthState, digest(state))
    if (
        not record
        or record.provider != provider
        or record.expires <= time.time()
        or not secrets.compare_digest(record.browser_hash, digest(request.cookies.get("voz_oauth", "")))
    ):
        raise HTTPException(400, "La autorización venció o no corresponde a este navegador.")
    # Consume state before any network exchange: callback replay cannot reuse an authorization.
    db.delete(record)
    db.commit()
    if error or not code:
        return RedirectResponse(settings().app_url + "/panel?oauth=cancelled", 302)
    if record.user_id:
        user = current_user(request, db)
        if user.id != record.user_id:
            raise HTTPException(403, "La sesión cambió durante la autorización.")
    async with httpx.AsyncClient(timeout=20) as client:
        payload = {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": settings().app_url.rstrip("/") + f"/api/v1/oauth/{provider}/callback",
            "client_id": config["client_id"],
            "client_secret": config["client_secret"],
        }
        if provider != "hubspot":
            payload["code_verifier"] = unseal(record.verifier)["value"]
        result = await client.post(config["token"], data=payload)
    if result.status_code != 200:
        raise HTTPException(400, "El proveedor no completó la autorización. Inténtalo de nuevo.")
    tokens = result.json()
    if provider in ("google", "google-link"):
        try:
            jwks = jwt.PyJWKClient("https://www.googleapis.com/oauth2/v3/certs")
            key = jwks.get_signing_key_from_jwt(tokens["id_token"]).key
            claims = jwt.decode(
                tokens["id_token"],
                key,
                algorithms=["RS256"],
                audience=config["client_id"],
                issuer="https://accounts.google.com",
                options={"require": ["exp", "iat", "sub", "aud", "iss", "nonce"]},
            )
            if claims["nonce"] != record.nonce or claims.get("email_verified") is not True:
                raise ValueError("invalid claims")
        except (jwt.PyJWTError, ValueError, KeyError):
            raise HTTPException(401, "Google no confirmó tu identidad.")
        if provider == "google-link":
            other = db.scalar(select(User).where(User.google_sub == claims["sub"]))
            if other and other.id != user.id:
                raise HTTPException(409, "Esta cuenta de Google ya está vinculada a otro espacio.")
            user.google_sub = claims["sub"]
            try:
                db.commit()
            except IntegrityError:
                db.rollback()
                raise HTTPException(409, "Esta cuenta de Google ya está vinculada a otro espacio.")
            response = RedirectResponse(settings().app_url + "/panel?oauth=success", 302)
            response.delete_cookie("voz_oauth", path="/api/v1/oauth/")
            return response
        user = db.scalar(select(User).where(User.google_sub == claims["sub"]))
        if not user:
            existing = db.scalar(select(User).where(User.email == claims["email"].lower()))
            if existing:
                # Explicit, authenticated account linking is required; avoid pre-hijacking.
                raise HTTPException(
                    409,
                    "Ya hay una cuenta con este correo. Entra con tu contraseña y vincula Google desde Conexiones.",
                )
            if not settings().registration_enabled:
                raise HTTPException(403, "El piloto requiere invitación de VOZ.")
            user = User(
                email=claims["email"].lower(),
                name=claims.get("name", "Mi negocio")[:120],
                google_sub=claims["sub"],
                email_verified=True,
            )
            db.add(user)
            db.flush()
            db.add(Workspace(owner_id=user.id))
            db.commit()
    else:
        workspace = workspace_for(db, user)
        connection = db.scalar(
            select(Connection).where(Connection.workspace_id == workspace.id, Connection.provider == provider)
        )
        if not connection:
            connection = Connection(workspace_id=workspace.id, provider=provider)
            db.add(connection)
        previous = unseal(connection.tokens) if connection.tokens else {}
        if not tokens.get("refresh_token") and previous.get("refresh_token"):
            tokens["refresh_token"] = previous["refresh_token"]
        connection.tokens = seal(tokens)
        connection.scopes = tokens.get("scope", config["scope"])
        connection.expires = int(time.time()) + int(tokens.get("expires_in", 3600))
        db.commit()
    response = RedirectResponse(settings().app_url + "/panel?oauth=success", 302)
    response.delete_cookie("voz_oauth", path="/api/v1/oauth/")
    if provider == "google":
        session_start(db, response, user)
    return response


async def connection_token(db: DB, workspace_id: str, provider: str):
    row = db.scalar(
        select(Connection)
        .where(Connection.workspace_id == workspace_id, Connection.provider == provider)
        .with_for_update()
    )
    if not row:
        raise HTTPException(409, "Conecta primero la herramienta desde el panel.")
    tokens = unseal(row.tokens)
    if row.expires > time.time() + 90:
        return tokens["access_token"]
    if not tokens.get("refresh_token"):
        raise HTTPException(409, "Vuelve a autorizar la herramienta desde el panel.")
    config = oauth_config(provider)
    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.post(
            config["token"],
            data={
                "grant_type": "refresh_token",
                "refresh_token": tokens["refresh_token"],
                "client_id": config["client_id"],
                "client_secret": config["client_secret"],
            },
        )
    if response.status_code != 200:
        raise HTTPException(409, "La autorización venció. Vuelve a conectar la herramienta.")
    refreshed = response.json()
    tokens.update(refreshed)
    row.tokens = seal(tokens)
    row.expires = int(time.time()) + int(refreshed.get("expires_in", 3600))
    db.commit()
    return tokens["access_token"]
