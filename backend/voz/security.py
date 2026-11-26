import base64
import hashlib
import json
import secrets
import time

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from cryptography.fernet import Fernet
from fastapi import Depends, HTTPException, Request, Response
from sqlalchemy import select, update
from sqlalchemy.orm import Session as DB

from .config import settings
from .db import Session, Throttle, User, Workspace, get_db
from .ob_auth import identity_for, require_ob_user

passwords = PasswordHasher()
DUMMY_HASH = passwords.hash(secrets.token_urlsafe(32))


def digest(value: str):
    return hashlib.sha256(value.encode()).hexdigest()


def seal(value: dict):
    if not settings().encryption_key:
        raise HTTPException(503, "El administrador debe configurar el cifrado del servidor.")
    return Fernet(settings().encryption_key.encode()).encrypt(json.dumps(value).encode()).decode()


def unseal(value: str):
    return json.loads(Fernet(settings().encryption_key.encode()).decrypt(value.encode()))


def pkce(verifier: str):
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()


def check_password(value: str, hashed: str | None):
    try:
        return passwords.verify(hashed or DUMMY_HASH, value) and bool(hashed)
    except VerificationError:
        return False


def cookie_name():
    return "__Host-voz_session" if settings().secure else "voz_session"


def session_start(db: DB, response: Response, user: User):
    token, csrf = secrets.token_urlsafe(48), secrets.token_urlsafe(32)
    seconds = settings().session_hours * 3600
    db.add(
        Session(
            token_hash=digest(token),
            user_id=user.id,
            csrf_hash=digest(csrf),
            expires=int(time.time()) + seconds,
        )
    )
    db.commit()
    response.set_cookie(
        cookie_name(),
        token,
        max_age=seconds,
        httponly=True,
        secure=settings().secure,
        samesite="lax",
        path="/",
    )
    response.set_cookie(
        "voz_csrf", csrf, max_age=seconds, httponly=False, secure=settings().secure, samesite="lax", path="/"
    )


def same_origin(request: Request):
    # Requests from the first-party Sites proxy preserve this browser Origin.
    if request.headers.get("origin") != settings().app_url.rstrip("/"):
        raise HTTPException(403, "Origen no autorizado.")


def ob_browser_write(request: Request):
    same_origin(request)
    if request.headers.get("x-voz-request") != "1":
        raise HTTPException(403, "Actualiza la página e inténtalo nuevamente.")


def client_identity(request: Request):
    if settings().secure and secrets.compare_digest(
        request.headers.get("x-voz-proxy-secret", ""), settings().proxy_secret
    ):
        return request.headers.get("x-voz-client-ip", request.client.host)
    return request.client.host


def current_user(request: Request, db: DB = Depends(get_db)):
    if settings().ob_auth_enabled:
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            ob_browser_write(request)
        profile = require_ob_user(request)
        request.state.ob_email_verified = profile.emailVerified
        identity = identity_for(db, profile.sub)
        user = db.get(User, identity.user_id) if identity else None
        if not user:
            raise HTTPException(401, "Vincula tu cuenta VOZ para continuar.")
        return user
    token = request.cookies.get(cookie_name(), "")
    session = db.get(Session, digest(token)) if token else None
    if not session or session.expires <= time.time():
        raise HTTPException(401, "Inicia sesión para continuar.")
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        same_origin(request)
        csrf = request.headers.get("x-csrf-token", "")
        if not secrets.compare_digest(digest(csrf), session.csrf_hash):
            raise HTTPException(403, "Actualiza la página e inténtalo nuevamente.")
    user = db.get(User, session.user_id)
    if not user:
        raise HTTPException(401, "Sesión no válida.")
    return user


def workspace_for(db: DB, user: User):
    workspace = db.scalar(select(Workspace).where(Workspace.owner_id == user.id))
    if not workspace:
        raise HTTPException(404, "Espacio no encontrado.")
    return workspace


def throttle(db: DB, key: str, limit=10, seconds=900, detail="Demasiados intentos. Espera unos minutos."):
    # DB-backed, shared between workers; avoids per-process rate-limit bypass.
    if limit <= 0:
        raise HTTPException(429, detail)
    key = digest(key)
    now = int(time.time())
    row = db.get(Throttle, key)
    if not row:
        from sqlalchemy.exc import IntegrityError

        try:
            db.add(Throttle(key=key, count=1, expires=now + seconds))
            db.commit()
            return
        except IntegrityError:
            db.rollback()
    db.execute(
        update(Throttle)
        .where(Throttle.key == key, Throttle.expires <= now)
        .values(count=0, expires=now + seconds)
    )
    count = db.execute(
        update(Throttle).where(Throttle.key == key).values(count=Throttle.count + 1).returning(Throttle.count)
    ).scalar_one()
    db.commit()
    if count > limit:
        raise HTTPException(429, detail)
