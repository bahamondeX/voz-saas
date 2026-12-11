import secrets
import time
from urllib.parse import urlencode

import httpx
import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel, EmailStr, Field, TypeAdapter, ValidationError
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as DB
from starlette.concurrency import run_in_threadpool

from . import microsoft
from .config import settings
from .db import CommercePolicy, Connection, MicrosoftAccount, OAuthState, Session, User, Workspace, get_db
from .google_lab_gmail import fixture as gmail_lab_fixture
from .google_lab_gmail_mcp import DRAFT_SCOPE, READ_SCOPE
from .ob_auth import bind_identity, identity_for, require_ob_user
from .security import (
    check_password,
    client_identity,
    cookie_name,
    current_user,
    digest,
    ob_browser_write,
    passwords,
    pkce,
    same_origin,
    seal,
    session_start,
    throttle,
    unseal,
    workspace_for,
)
from .welcome import grant_welcome

router = APIRouter(prefix="/api/v1")
CALENDAR_CALLBACK = "/api/v1/oauth/calendar/callback"


class Credentials(BaseModel):
    email: EmailStr
    password: str = Field(min_length=12, max_length=128)
    name: str = Field(default="Mi negocio", min_length=1, max_length=120)


class NewAccount(BaseModel):
    name: str = Field(default="Mi negocio", min_length=1, max_length=120)


def public_user(user):
    return {"id": user.id, "name": user.name, "email": user.email}


def require_legacy_auth():
    if settings().ob_auth_enabled:
        raise HTTPException(404, "Usa OB Auth para acceder a VOZ.")


@router.get("/auth/me")
def me(user=Depends(current_user)):
    return {"user": public_user(user)}


@router.post("/auth/register", status_code=201)
def register(body: Credentials, request: Request, response: Response, db: DB = Depends(get_db)):
    require_legacy_auth()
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
    require_legacy_auth()
    same_origin(request)
    throttle(db, "login-ip:" + client_identity(request), 50)
    throttle(db, "login-email:" + str(body.email).lower(), 10)
    user = db.scalar(select(User).where(User.email == str(body.email).lower()))
    valid = check_password(body.password, user.password_hash if user else None)
    if not user or not valid:
        raise HTTPException(401, "Correo o contraseña incorrectos.")
    session_start(db, response, user)
    return {"user": public_user(user)}


@router.post("/auth/logout", dependencies=[Depends(require_legacy_auth)])
def logout(request: Request, response: Response, user=Depends(current_user), db: DB = Depends(get_db)):
    db.execute(delete(Session).where(Session.token_hash == digest(request.cookies.get(cookie_name(), ""))))
    db.commit()
    response.delete_cookie(cookie_name(), path="/")
    response.delete_cookie("voz_csrf", path="/")
    return {"ok": True}


@router.get("/auth/ob/account")
def ob_account(request: Request, db: DB = Depends(get_db)):
    profile = require_ob_user(request)
    identity = identity_for(db, profile.sub)
    s = settings()
    return {
        "linked": identity is not None,
        "emailVerified": profile.emailVerified,
        "registrationEnabled": s.registration_enabled,
        "legacyAccountExists": bool(profile.emailVerified and db.scalar(
            select(User.id).where(User.email == profile.email.strip().lower())
        )) if not identity else False,
        "googleMigration": bool(s.google_client_id and s.google_client_secret and s.encryption_key),
        "canRegister": s.registration_enabled and profile.emailVerified,
    }


@router.post("/auth/ob/link")
def ob_link(body: Credentials, request: Request, db: DB = Depends(get_db)):
    ob_browser_write(request)
    profile = require_ob_user(request)
    email = str(body.email).lower()
    throttle(db, "ob-link-ip:" + client_identity(request), 30)
    throttle(db, "ob-link-email:" + email, 10)
    user = db.scalar(select(User).where(User.email == email))
    valid = check_password(body.password, user.password_hash if user else None)
    if not user or not valid:
        raise HTTPException(401, "Correo o contraseña de VOZ incorrectos.")
    bind_identity(db, profile.sub, user)
    return {"user": public_user(user)}


@router.post("/auth/ob/register", status_code=201)
def ob_register(body: NewAccount, request: Request, db: DB = Depends(get_db)):
    ob_browser_write(request)
    profile = require_ob_user(request)
    if not settings().registration_enabled:
        raise HTTPException(403, "El registro de VOZ está cerrado.")
    if not profile.emailVerified:
        raise HTTPException(403, "Verifica tu correo en OB Auth y vuelve a iniciar sesión.")
    existing = identity_for(db, profile.sub)
    if existing:
        return {"user": public_user(db.get(User, existing.user_id))}
    try:
        email = str(TypeAdapter(EmailStr).validate_python(profile.email)).lower()
    except ValidationError as exc:
        raise HTTPException(422, "OB Auth no devolvió un correo válido.") from exc
    throttle(db, "ob-register:" + client_identity(request), 5, 3600)
    user = User(email=email, name=body.name.strip() or "Mi negocio", email_verified=True)
    try:
        db.add(user)
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        existing = identity_for(db, profile.sub)
        if existing:
            return {"user": public_user(db.get(User, existing.user_id))}
        raise HTTPException(409, "Ya existe una cuenta VOZ con ese correo. Vincúlala para continuar.") from exc
    workspace = Workspace(owner_id=user.id)
    db.add(workspace)
    db.flush()
    grant_welcome(db, workspace, settings().ob_auth_domain, profile.sub)
    bind_identity(db, profile.sub, user)
    return {"user": public_user(user)}


GOOGLE_LAB_BASE_SCOPE = "https://www.googleapis.com/auth/calendar.freebusy"
GOOGLE_LAB_WORKSPACE_SCOPES = {
    GOOGLE_LAB_BASE_SCOPE,
    "https://www.googleapis.com/auth/calendar.events",
    "https://www.googleapis.com/auth/gmail.compose",
    "https://www.googleapis.com/auth/drive.file",
}
GOOGLE_IDENTITY_SCOPES = {"openid", "email", "https://www.googleapis.com/auth/userinfo.email"}


def workspace_lab_consent(s):
    return (
        s.acceptance_environment
        and s.acceptance_workspace_consent
        and not s.acceptance_availability_only
        and not s.secure
    )


def workspace_lab_scopes(s):
    if s.acceptance_gmail_mcp_draft and (not s.acceptance_gmail_thread_consent or s.acceptance_gmail_readonly):
        raise HTTPException(409, "Configura la aceptación exclusiva de borradores Gmail MCP.")
    scopes = set(GOOGLE_LAB_WORKSPACE_SCOPES)
    if s.acceptance_google_tasks_list:
        scopes.add("https://www.googleapis.com/auth/tasks.readonly")
    if s.acceptance_google_meet:
        scopes.add("https://www.googleapis.com/auth/meetings.space.created")
    if s.acceptance_gmail_thread_consent:
        gmail_lab_fixture(s)  # Do not request the Gmail grant without a valid private fixture.
        scopes.add(READ_SCOPE)
        if s.acceptance_gmail_readonly or s.acceptance_gmail_mcp_draft:
            scopes.discard("https://www.googleapis.com/auth/gmail.compose")
        if s.acceptance_gmail_mcp_draft:
            scopes.add(DRAFT_SCOPE)
    return scopes


def oauth_config(provider):
    s = settings()
    if provider in ("google", "google-link"):
        require_legacy_auth()
    if provider == "google-migration" and not s.ob_auth_enabled:
        raise HTTPException(404, "Conector no disponible.")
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
        "google-migration": {**google, "scope": "openid email"},
        "calendar": {
            **google,
            "scope": "openid email " + " ".join(sorted(
                workspace_lab_scopes(s) if workspace_lab_consent(s) else
                {GOOGLE_LAB_BASE_SCOPE} if s.acceptance_environment and s.acceptance_availability_only else
                {GOOGLE_LAB_BASE_SCOPE, "https://www.googleapis.com/auth/calendar.events"}
            )),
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


def start_oauth(provider, request, db, config, user_id=None, ob_subject=None, binding=None, json_url=False):
    throttle(db, "oauth:" + client_identity(request), 30)
    state, browser, verifier, nonce = (secrets.token_urlsafe(32) for _ in range(4))
    flow = {"value": verifier, **(binding or {})}
    if ob_subject is not None:
        flow.update(obSubject=ob_subject, obIssuer=settings().ob_auth_domain)
    db.add(
        OAuthState(
            state_hash=digest(state),
            browser_hash=digest(browser),
            provider=provider,
            user_id=user_id,
            verifier=seal(flow),
            nonce=nonce,
            expires=int(time.time()) + 600,
        )
    )
    db.commit()
    callback = settings().app_url.rstrip("/") + config.get("callback", f"/api/v1/oauth/{provider}/callback")
    params = {
        "client_id": config["client_id"],
        "redirect_uri": callback,
        "response_type": "code",
        "scope": config["scope"],
        "state": state,
        "nonce": nonce,
    }
    if provider == "notion":
        params.pop("scope")
        params.pop("nonce")
        params["owner"] = "user"
    elif provider != "hubspot":
        params.update(code_challenge=pkce(verifier), code_challenge_method="S256")
    if provider in ("google", "google-link", "calendar", "gmail", "servicedesk"):
        params.update(access_type="offline", prompt="consent")
    if provider == "google-migration":
        params.update(prompt="select_account")
    if config.get("incremental"):
        params["include_granted_scopes"] = "true"
    url = config["authorize"] + "?" + urlencode(params)
    response = JSONResponse({"url": url}) if ob_subject is not None or json_url else RedirectResponse(url, 302)
    response.set_cookie(
        "voz_oauth",
        browser,
        max_age=600,
        httponly=True,
        secure=settings().secure,
        samesite="lax",
        path=config.get("cookie_path", "/api/v1/oauth/"),
    )
    return response


@router.post("/oauth/google-migration/start")
def google_migration_start(request: Request, db: DB = Depends(get_db)):
    ob_browser_write(request)
    profile = require_ob_user(request)
    config = oauth_config("google-migration")
    return start_oauth("google-migration", request, db, config, ob_subject=profile.sub)


@router.get("/oauth/{provider}/start")
def oauth_start(provider: str, request: Request, db: DB = Depends(get_db)):
    if provider == "google-migration":
        raise HTTPException(405, "Usa el flujo de vinculación de VOZ.")
    config = oauth_config(provider)
    user = None if provider == "google" else current_user(request, db)
    if (
        provider == "calendar"
        and workspace_lab_consent(settings())
        and workspace_for(db, user).id != settings().acceptance_google_workspace
    ):
        raise HTTPException(403, "La autorización del laboratorio no corresponde a este espacio.")
    return start_oauth(provider, request, db, config, user_id=user.id if user else None)


def studio_calendar_config():
    return {
        **oauth_config("calendar"),
        "scope": GOOGLE_LAB_BASE_SCOPE,
        "incremental": True,
    }


@router.post("/oauth/calendar/availability/start")
def studio_calendar_start(request: Request, user=Depends(current_user), db: DB = Depends(get_db)):
    workspace = workspace_for(db, user)
    if settings().restricted_calendar:
        raise HTTPException(409, "Usa el flujo de autorización del laboratorio.")
    if db.scalar(select(Connection.id).where(
        Connection.workspace_id == workspace.id, Connection.provider == "calendar",
    )):
        raise HTTPException(409, "Revisa la conexión de Calendar existente en Conexiones.")
    return start_oauth(
        "calendar", request, db, studio_calendar_config(), user_id=user.id,
        binding={"studioWorkspace": workspace.id}, json_url=True,
    )


def studio_calendar_return(outcome):
    path = "/panel?vista=asistente&studioOauth=" + outcome
    response = RedirectResponse(settings().app_url.rstrip("/") + path, 302)
    response.delete_cookie("voz_oauth", path="/api/v1/oauth/")
    return response


def consume_state(db, provider, state, request):
    row = db.execute(
        delete(OAuthState).where(
            OAuthState.state_hash == digest(state),
            OAuthState.provider == provider,
            OAuthState.expires > int(time.time()),
            OAuthState.browser_hash == digest(request.cookies.get("voz_oauth", "")),
        ).returning(
            OAuthState.user_id, OAuthState.verifier, OAuthState.nonce
        )
    ).one_or_none()
    db.commit()
    if row is None:
        raise HTTPException(400, "La autorización venció o no corresponde a este navegador.")
    return row


class MicrosoftConsent(BaseModel):
    capabilities: set[str] = Field(default_factory=set, max_length=6)
    account_id: str | None = Field(default=None, max_length=36)


@router.post("/oauth/microsoft-tools/start")
def microsoft_start(
    body: MicrosoftConsent, request: Request, user=Depends(current_user), db: DB = Depends(get_db)
):
    if not microsoft.enabled():
        raise HTTPException(503, "VOZ debe habilitar Microsoft para las herramientas comerciales.")
    if body.capabilities - microsoft.CAPABILITIES.keys():
        raise HTTPException(422, "Capacidad de Microsoft no válida.")
    workspace = workspace_for(db, user)
    policy = db.get(CommercePolicy, workspace.id)
    if not microsoft.workspace_enabled(policy):
        raise HTTPException(403, "Las herramientas comerciales están desactivadas.")
    existing = (
        microsoft.get_account(db, workspace.id, body.account_id) if body.account_id else None
    )
    if body.capabilities and not existing:
        raise HTTPException(409, "Vincula la identidad Microsoft antes de solicitar permisos.")
    throttle(db, "microsoft-oauth:" + user.id, 20)
    state, browser, verifier, nonce = (secrets.token_urlsafe(32) for _ in range(4))
    scopes = set(microsoft.IDENTITY)
    if existing:
        granted = microsoft.normalize(existing.scopes.split())
        scopes.update(
            scope for capability in microsoft.CAPABILITIES.values() for scope in capability
            if scope.lower() in granted
        )
    for capability in body.capabilities:
        scopes.update(microsoft.CAPABILITIES[capability])
    authority = microsoft.authority(existing.tenant_id) if existing else "common"
    db.add(OAuthState(
        state_hash=digest(state), browser_hash=digest(browser), provider="microsoft-tools",
        user_id=user.id, nonce=nonce, expires=int(time.time()) + 600,
        verifier=seal({
            "value": verifier, "account": existing.id if existing else None,
            "authority": authority, "scopes": sorted(scopes),
        }),
    ))
    db.commit()
    callback = settings().app_url.rstrip("/") + "/api/v1/oauth/microsoft-tools/callback"
    url = f"{microsoft.LOGIN}/{authority}/oauth2/v2.0/authorize?" + urlencode({
        "client_id": settings().microsoft_client_id,
        "response_type": "code", "redirect_uri": callback, "state": state, "nonce": nonce,
        "code_challenge": pkce(verifier), "code_challenge_method": "S256",
        "scope": " ".join(sorted(scopes)), "prompt": "select_account",
    })
    response = JSONResponse({"url": url})
    response.set_cookie(
        "voz_oauth", browser, max_age=600, httponly=True, secure=settings().secure,
        samesite="lax", path="/api/v1/oauth/",
    )
    return response


@router.get("/oauth/microsoft-tools/callback")
async def microsoft_callback(
    request: Request, state: str = "", code: str = "", error: str = "", db: DB = Depends(get_db),
):
    record = consume_state(db, "microsoft-tools", state, request)
    user = await run_in_threadpool(current_user, request, db)
    if user.id != record.user_id or not microsoft.enabled():
        raise HTTPException(403, "La sesión o la autorización cambió.")
    workspace = workspace_for(db, user)
    policy = db.get(CommercePolicy, workspace.id)
    if not microsoft.workspace_enabled(policy):
        raise HTTPException(403, "Las herramientas comerciales están desactivadas.")
    redirect = "/panel?microsoft="
    if error or not code:
        status = "denegado" if error == "access_denied" else "consentimiento"
    else:
        flow = unseal(record.verifier)
        try:
            tokens = await microsoft.exchange(flow["authority"], {
                "grant_type": "authorization_code", "code": code,
                "code_verifier": flow["value"],
                "redirect_uri": settings().app_url.rstrip("/") + "/api/v1/oauth/microsoft-tools/callback",
            })
        except microsoft.GraphError as exc:
            raise HTTPException(400, "Microsoft no completó el consentimiento.") from exc
        tenant, oid, label = await microsoft.identity(tokens.get("id_token", ""), record.nonce)
        target = db.scalar(select(MicrosoftAccount).where(
            MicrosoftAccount.workspace_id == workspace.id,
            MicrosoftAccount.tenant_id == tenant,
            MicrosoftAccount.object_id == oid,
        ).with_for_update())
        if flow["account"] and (not target or target.id != flow["account"]):
            raise HTTPException(409, "Elige la cuenta y organización que deseas volver a autorizar.")
        if not target:
            target = MicrosoftAccount(workspace_id=workspace.id, owner_id=user.id, tenant_id=tenant, object_id=oid)
            db.add(target)
        if not tokens.get("refresh_token") and not target.tokens:
            raise HTTPException(400, "Microsoft no concedió renovación. Revisa el consentimiento.")
        if not flow["account"] and target.tokens:
            # Connecting a second account must not erase existing grants on reselecting the first.
            status = "existente"
        else:
            previous = unseal(target.tokens) if target.tokens else {}
            target.tokens = seal({
                "access_token": tokens["access_token"],
                "refresh_token": tokens.get("refresh_token") or previous.get("refresh_token"),
            })
            target.expires = int(time.time()) + int(tokens.get("expires_in", 3600))
            granted = microsoft.normalize(tokens.get("scope", "").split())
            target.scopes = " ".join(sorted(granted & microsoft.normalize(flow["scopes"])))
            target.label, target.status = label, "connected"
            try:
                db.commit()
            except IntegrityError as exc:
                db.rollback()
                raise HTTPException(409, "Esta cuenta ya se vinculó. Actualiza el panel.") from exc
            status = "conectado"
    response = RedirectResponse(settings().app_url.rstrip("/") + redirect + status, 302)
    response.delete_cookie("voz_oauth", path="/api/v1/oauth/")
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
    if provider == "calendar" and (query := request.scope.get("voz.oauth_query")):
        state, code, error = (query.get(key, "") for key in ("state", "code", "error"))
    record = consume_state(db, provider, state, request)
    migration = provider == "google-migration"
    profile = await run_in_threadpool(require_ob_user, request) if migration else None
    flow = unseal(record.verifier)
    if profile and (profile.sub, settings().ob_auth_domain) != (flow.get("obSubject"), flow.get("obIssuer")):
        raise HTTPException(403, "La identidad de OB Auth cambió durante la vinculación.")
    studio_workspace = flow.get("studioWorkspace") if provider == "calendar" else None
    if studio_workspace:
        user = await run_in_threadpool(current_user, request, db)
        if user.id != record.user_id or workspace_for(db, user).id != studio_workspace:
            raise HTTPException(403, "La sesión cambió durante la autorización.")
        if error or not code:
            return studio_calendar_return("denied" if error == "access_denied" else "cancelled")
        config = studio_calendar_config()
    if error or not code:
        path = "/acceder?link=cancelled" if migration else "/panel?oauth=cancelled"
        response = RedirectResponse(settings().app_url.rstrip("/") + path, 302)
        response.delete_cookie("voz_oauth", path="/api/v1/oauth/")
        return response
    if record.user_id:
        user = await run_in_threadpool(current_user, request, db)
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
            payload["code_verifier"] = flow["value"]
        try:
            result = await client.post(config["token"], data=payload)
        except httpx.HTTPError:
            if studio_workspace:
                return studio_calendar_return("retry")
            raise
    if studio_workspace:
        if result.status_code != 200:
            return studio_calendar_return("retry")
        try:
            tokens = result.json()
            if set(tokens.get("scope", "").split()) != {GOOGLE_LAB_BASE_SCOPE}:
                return studio_calendar_return("denied")
            if not isinstance(tokens["access_token"], str) or not tokens["access_token"]:
                return studio_calendar_return("retry")
            ttl = int(tokens["expires_in"])
            if not 0 < ttl <= 86400:
                return studio_calendar_return("retry")
        except (ValueError, KeyError, AttributeError, TypeError):
            return studio_calendar_return("retry")
        # Insert only. This incremental flow must never replace another Calendar grant.
        credentials = {"access_token": tokens["access_token"]}
        if isinstance(tokens.get("refresh_token"), str) and tokens["refresh_token"]:
            credentials["refresh_token"] = tokens["refresh_token"]
        db.add(Connection(
            workspace_id=studio_workspace, provider="calendar", scopes=GOOGLE_LAB_BASE_SCOPE,
            tokens=seal(credentials), expires=int(time.time()) + ttl,
        ))
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            return studio_calendar_return("retry")
        return studio_calendar_return("connected")
    if result.status_code != 200:
        raise HTTPException(400, "El proveedor no completó la autorización. Inténtalo de nuevo.")
    tokens = result.json()
    google_login = provider in ("google", "google-link", "google-migration")
    lab_workspace = provider == "calendar" and workspace_lab_consent(settings())
    lab_calendar = provider == "calendar" and settings().acceptance_environment and (
        settings().acceptance_availability_only or lab_workspace
    )
    composer_gmail = provider == "gmail" and settings().studio_composer_delivery
    if google_login or lab_calendar or composer_gmail:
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
            if claims["nonce"] != record.nonce or claims.get("email_verified") is not True or not claims["sub"]:
                raise ValueError("invalid claims")
        except (jwt.PyJWTError, ValueError, KeyError):
            raise HTTPException(401, "Google no confirmó tu identidad.")
    if composer_gmail:
        try:
            sender = str(TypeAdapter(EmailStr).validate_python(claims.get("email")))
        except ValidationError:
            raise HTTPException(401, "Google no confirmó el remitente.") from None
        if not sender.isascii():
            raise HTTPException(401, "Usa una cuenta de Gmail con dirección ASCII para Composer.")
        tokens["verified_sender"] = sender
    if lab_calendar:
        if not record.user_id or str(claims.get("email", "")).lower() != user.email.lower():
            raise HTTPException(403, "El calendario debe vincularse con la cuenta propietaria.")
        if lab_workspace and workspace_for(db, user).id != settings().acceptance_google_workspace:
            raise HTTPException(403, "La autorización del laboratorio no corresponde a este espacio.")
        granted = set(tokens.get("scope", "").split())
        expected = workspace_lab_scopes(settings()) if lab_workspace else {GOOGLE_LAB_BASE_SCOPE}
        if granted - GOOGLE_IDENTITY_SCOPES != expected:
            raise HTTPException(403, "Google no concedió exactamente los permisos de este laboratorio.")
    if google_login:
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
        if profile:
            if not user:
                response = RedirectResponse(settings().app_url.rstrip("/") + "/acceder?link=unmatched", 302)
            else:
                bind_identity(db, profile.sub, user)
                response = RedirectResponse(settings().app_url.rstrip("/") + "/panel", 302)
            response.delete_cookie("voz_oauth", path="/api/v1/oauth/")
            return response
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
        same_grant = set((connection.scopes or "").split()) == set(tokens.get("scope", "").split())
        if not tokens.get("refresh_token") and previous.get("refresh_token") and (not lab_calendar or same_grant):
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


def verify_effective_scope(token_data, expected):
    if expected is None or "scope" not in token_data:
        return
    scope = token_data["scope"]
    if not isinstance(scope, str) or set(scope.split()) - GOOGLE_IDENTITY_SCOPES != expected:
        raise HTTPException(403, "Google cambió los permisos del laboratorio.")


def require_any_scope(scope, allowed):
    if allowed and (not isinstance(scope, str) or not allowed.intersection(scope.split())):
        raise HTTPException(403, "La conexión ya no tiene el permiso requerido.")


async def connection_token(db: DB, workspace_id: str, provider: str, *, exact_scopes=None, any_scope=None):
    row = db.scalar(
        select(Connection)
        .where(Connection.workspace_id == workspace_id, Connection.provider == provider)
        .with_for_update()
    )
    if not row:
        raise HTTPException(409, "Conecta primero la herramienta desde el panel.")
    if exact_scopes is not None and set(row.scopes.split()) - GOOGLE_IDENTITY_SCOPES != exact_scopes:
        raise HTTPException(403, "La autorización no tiene los permisos exactos del laboratorio.")
    require_any_scope(row.scopes, any_scope)
    tokens = unseal(row.tokens)
    require_any_scope(tokens.get("scope", row.scopes), any_scope)
    verify_effective_scope(tokens, exact_scopes)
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
    verify_effective_scope(refreshed, exact_scopes)
    if any_scope and "scope" in refreshed:
        actual = refreshed["scope"]
        if not isinstance(actual, str):
            raise HTTPException(403, "La conexión ya no tiene el permiso requerido.")
        row.scopes = " ".join(sorted(set(row.scopes.split()).intersection(actual.split())))
    tokens.update(refreshed)
    row.tokens = seal(tokens)
    row.expires = int(time.time()) + int(refreshed.get("expires_in", 3600))
    db.commit()
    require_any_scope(row.scopes, any_scope)
    return tokens["access_token"]
