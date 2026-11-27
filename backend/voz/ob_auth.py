import logging
import time
from urllib.parse import urlsplit

import httpx
from fastapi import HTTPException, Request
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as DB

from .config import settings
from .db import ObAuthIdentity, User

logger = logging.getLogger(__name__)


class ObUser(BaseModel, strict=True):
    sub: str = Field(min_length=1, max_length=255)
    email: str = Field(max_length=320)
    emailVerified: bool
    provider: str
    mfa: bool


class ObSession(BaseModel, strict=True):
    user: ObUser
    expiresAt: int


class NitroSession(BaseModel, strict=True):
    issuer: str
    clientId: str
    session: ObSession | None


def validate_config():
    s = settings()
    if s.acceptance_environment:
        hosts = {urlsplit(s.app_url).hostname, urlsplit(s.api_url).hostname}
        if (hosts.intersection({"voz.oscarbahamonde.com", "api.voz.oscarbahamonde.com"})
                or not s.ob_auth_enabled or s.ob_auth_client_id == "ob-voz"
                or not s.acceptance_subjects.strip()):
            raise RuntimeError("Acceptance requires a separate hostname, client and subject allowlist.")
    if not s.ob_auth_enabled:
        return
    for value in (s.ob_auth_domain, s.ob_auth_nitro_origin):
        url = urlsplit(value)
        if (url.scheme not in ("http", "https") or not url.hostname or url.username or url.password
                or value != f"{url.scheme}://{url.netloc}"):
            raise RuntimeError("OB Auth requires canonical portal and Nitro origins.")
    if not s.ob_auth_client_id or (s.secure and not s.ob_auth_domain.startswith("https://")):
        raise RuntimeError("OB Auth requires its registered client ID and HTTPS portal in production.")


def require_ob_user(request: Request) -> ObUser:
    s = settings()
    if not s.ob_auth_enabled:
        raise HTTPException(404, "Acceso con OB Auth desactivado.")
    cookies = request.headers.get("cookie")
    if not cookies:
        raise HTTPException(401, "Inicia sesión para continuar.")
    # Only Nitro can open the SDK cookie and introspect its grant. Never trust browser identity headers.
    try:
        result = httpx.get(
            s.ob_auth_nitro_origin + "/auth/session",
            headers={"Cookie": cookies, "Accept": "application/json"},
            timeout=8, follow_redirects=False, trust_env=False,
        )
        result.raise_for_status()
        grant = NitroSession.model_validate(result.json())
        if (grant.issuer, grant.clientId) != (s.ob_auth_domain, s.ob_auth_client_id):
            raise ValueError("Unexpected OB Auth application")
    except (httpx.HTTPError, ValidationError, ValueError) as exc:
        # Never log cookies, identity responses, credentials or exception URLs.
        status = exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else None
        logger.warning("OB Auth validation failed: category=%s status=%s", type(exc).__name__, status)
        raise HTTPException(503, "No se pudo validar la sesión con OB Auth.") from exc
    if grant.session is None or grant.session.expiresAt <= time.time():
        raise HTTPException(401, "Inicia sesión para continuar.")
    profile = grant.session.user
    if s.acceptance_environment and profile.sub not in {
        item.strip() for item in s.acceptance_subjects.split(",") if item.strip()
    }:
        raise HTTPException(403, "Cuenta ajena al laboratorio de VOZ.")
    return profile


def identity_for(db: DB, subject: str) -> ObAuthIdentity | None:
    return db.get(ObAuthIdentity, (settings().ob_auth_domain, subject))


def bind_identity(db: DB, subject: str, user: User):
    user_id = user.id
    db.add(ObAuthIdentity(issuer=settings().ob_auth_domain, subject=subject, user_id=user_id))
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        existing = identity_for(db, subject)
        if existing and existing.user_id == user_id:
            return
        raise HTTPException(409, "La identidad o la cuenta VOZ ya está vinculada.") from exc
