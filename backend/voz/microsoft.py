"""Microsoft Graph delegated connections for the commercial tools."""

import asyncio
import json
import secrets
import time
from functools import lru_cache
from urllib.parse import parse_qs, quote, urlsplit
from uuid import UUID

import httpx
import jwt
from fastapi import HTTPException
from sqlalchemy import select

from .config import settings
from .db import MicrosoftAccount
from .security import seal, unseal

LOGIN = "https://login.microsoftonline.com"
GRAPH = "https://graph.microsoft.com/v1.0"
PERSONAL = "9188040d-6c67-4c5b-b112-36a304b66dad"
IDENTITY = {"openid", "profile", "offline_access"}
CAPABILITIES = {
    "files": {"Files.ReadWrite"},
    "calendar_read": {"Calendars.ReadBasic"},
    "calendar_write": {"Calendars.ReadWrite"},
    "contacts_read": {"Contacts.Read"},
    "contacts_write": {"Contacts.ReadWrite"},
    "mail": {"Mail.Send", "Mail.Read"},
}


def enabled():
    s = settings()
    return s.microsoft_commerce_enabled and bool(
        s.microsoft_client_id and s.microsoft_client_secret and s.encryption_key
    )


def workspace_enabled(policy):
    """A global rollout must not silently opt existing customers into the pilot."""
    return enabled() and (policy.enabled if policy else not settings().microsoft_commerce_pilot_only)


def normalize(scopes):
    return {scope.lower().removeprefix("https://graph.microsoft.com/") for scope in scopes}


def can(account, *scopes):
    granted = normalize(account.scopes.split())
    inherited = {scope.removesuffix("write") for scope in granted if scope.endswith(".readwrite")}
    if "calendars.read" in granted | inherited:
        inherited.add("calendars.readbasic")
    return normalize(scopes) <= granted | inherited


def authority(tenant):
    return "consumers" if tenant == PERSONAL else tenant


@lru_cache
def signing_keys(tenant):
    return jwt.PyJWKClient(f"{LOGIN}/{authority(tenant)}/discovery/v2.0/keys", timeout=5)


async def identity(token, nonce):
    try:
        hint = jwt.decode(token, options={"verify_signature": False})
        tenant = str(UUID(hint["tid"]))
        key = await asyncio.to_thread(signing_keys(tenant).get_signing_key_from_jwt, token)
        if (
            key._jwk_data.get("issuer", f"{LOGIN}/{tenant}/v2.0").replace("{tenantid}", tenant)
            != f"{LOGIN}/{tenant}/v2.0"
        ):
            raise ValueError("key issuer")
        claims = jwt.decode(
            token,
            key.key,
            algorithms=["RS256"],
            audience=settings().microsoft_client_id,
            issuer=f"{LOGIN}/{tenant}/v2.0",
            options={
                "require": ["exp", "iat", "nbf", "aud", "iss", "sub", "tid", "oid", "nonce"],
                "strict_aud": True,
            },
        )
        if claims["tid"] != tenant or not secrets.compare_digest(claims["nonce"], nonce):
            raise ValueError("nonce")
        return (
            tenant,
            str(UUID(claims["oid"])),
            str(claims.get("preferred_username") or claims.get("name") or "Cuenta Microsoft")[:320],
        )
    except (jwt.PyJWTError, ValueError, KeyError, TypeError) as exc:
        raise HTTPException(400, "Microsoft no confirmó la identidad de la cuenta.") from exc


class GraphError(Exception):
    def __init__(self, code, *, retry=0, uncertain=False, status=None, definitive_write_rejection=False):
        super().__init__(code)
        self.code, self.retry, self.uncertain, self.status = code, retry, uncertain, status
        self.definitive_write_rejection = definitive_write_rejection


async def exchange(authority, data):
    s = settings()
    try:
        async with httpx.AsyncClient(timeout=8) as client:
            response = await client.post(
                f"{LOGIN}/{authority}/oauth2/v2.0/token",
                data={**data, "client_id": s.microsoft_client_id, "client_secret": s.microsoft_client_secret},
            )
        if response.status_code == 429 or response.status_code >= 500:
            raise GraphError("entra_temporal", retry=15)
        payload = response.json()
        if response.status_code != 200 or not payload.get("access_token"):
            raise GraphError("reconectar")
        return payload
    except (httpx.HTTPError, ValueError) as exc:
        raise GraphError("entra_temporal", retry=15) from exc


def get_account(db, workspace_id, account_id, *, lock=False):
    q = select(MicrosoftAccount).where(
        MicrosoftAccount.id == account_id, MicrosoftAccount.workspace_id == workspace_id
    )
    if lock:
        q = q.with_for_update().execution_options(populate_existing=True)
    row = db.scalar(q)
    if not row:
        raise HTTPException(404, "Cuenta Microsoft no encontrada.")
    return row


def current_tokens(account, scopes):
    if not enabled() or account.status != "connected" or not account.tokens:
        raise GraphError("reconectar")
    if not can(account, *scopes):
        raise GraphError("permiso_faltante")
    return unseal(account.tokens)


async def access_token(db, workspace_id, account_id, *scopes):
    account = get_account(db, workspace_id, account_id)
    try:
        tokens = current_tokens(account, scopes)
        if account.expires > time.time() + 90:
            return tokens["access_token"]
        previous = account.tokens
        authority_name = authority(account.tenant_id)
    finally:
        # A network request never holds a database lock or transaction.
        db.commit()
    refresh = tokens.get("refresh_token")
    problem = None
    try:
        if not refresh:
            raise GraphError("reconectar")
        updated = await exchange(authority_name, {"grant_type": "refresh_token", "refresh_token": refresh})
    except GraphError as exc:
        problem, updated = exc, None
    account = get_account(db, workspace_id, account_id, lock=True)
    try:
        # A newer consent, revoke or refresh wins over this response.
        if account.tokens != previous:
            newer = current_tokens(account, scopes)
            if account.expires <= time.time() + 90:
                raise GraphError("entra_temporal", retry=3)
            return newer["access_token"]
        if problem:
            if problem.code == "reconectar":
                account.status, account.tokens = "reauthorize", None
            raise problem
        if "scope" in updated:
            allowed = normalize(account.scopes.split()) & normalize(updated["scope"].split())
            account.scopes = " ".join(sorted(allowed))
        account.expires = int(time.time()) + int(updated.get("expires_in", 3600))
        tokens = {key: updated.get(key, tokens.get(key)) for key in ("access_token", "refresh_token")}
        account.tokens = seal(tokens)
        if not can(account, *scopes):
            raise GraphError("permiso_faltante")
        return tokens["access_token"]
    finally:
        db.commit()


def segment(value):
    if value in (".", ".."):
        raise GraphError("identificador_de_recurso_invalido")
    return quote(value, safe="")


def item_path(drive, item):
    return f"/drives/{segment(drive)}/items/{segment(item)}"


def graph_path(url):
    parts = urlsplit(url)
    if (
        parts.scheme != "https"
        or parts.netloc != "graph.microsoft.com"
        or not parts.path.startswith("/v1.0/")
    ):
        raise GraphError("paginacion_invalida")
    return parts.path.removeprefix("/v1.0") + ("?" + parts.query if parts.query else "")


async def bounded(response, limit):
    data = bytearray()
    async for chunk in response.aiter_bytes():
        data.extend(chunk)
        if len(data) > limit:
            raise GraphError("archivo_o_tabla_excede_limite")
    return bytes(data)


class Graph:
    def __init__(self, token):
        self.headers = {"Authorization": "Bearer " + token}

    async def request(
        self,
        method,
        path,
        *,
        params=None,
        payload=None,
        content=None,
        headers=None,
        write=False,
        download=False,
        limit=3_000_000,
    ):
        if not path.startswith("/") or path.startswith("//"):
            raise ValueError("Graph path required")
        try:
            async with (
                httpx.AsyncClient(timeout=8, follow_redirects=False) as client,
                client.stream(
                    method,
                    GRAPH + path,
                    params=params,
                    json=payload,
                    content=content,
                    headers={**self.headers, **(headers or {})},
                ) as response,
            ):
                status = response.status_code
                if status in (303, 302) and download:
                    return await self.download(client, response.headers.get("location", ""), limit)
                if status == 429:
                    delay = response.headers.get("Retry-After", "")
                    raise GraphError(
                        "graph_429",
                        retry=max(2, min(300, int(delay))) if delay.isdecimal() else 10,
                        definitive_write_rejection=write,
                    )
                if status >= 500 or status == 408:
                    raise GraphError(
                        "graph_temporal", retry=0 if write else 15, uncertain=write, status=status
                    )
                if status == 401:
                    raise GraphError("reconectar", status=status, definitive_write_rejection=write)
                if status >= 300:
                    raise GraphError(
                        "graph_permiso" if status == 403 else "graph_rechazo",
                        status=status,
                        definitive_write_rejection=write,
                    )
                if status in (202, 204):
                    return {}
                if download:
                    return await bounded(response, limit)
                return json.loads(await bounded(response, limit))
        except (httpx.HTTPError, ValueError) as exc:
            raise GraphError("graph_temporal", retry=0 if write else 15, uncertain=write) from exc

    async def download(self, client, url, limit):
        parsed = urlsplit(url)
        host = parsed.hostname or ""
        if (
            parsed.scheme != "https"
            or parsed.username
            or parsed.password
            or parsed.port not in (None, 443)
            or not host.endswith((".sharepoint.com", ".1drv.com", ".onedrive.com", ".sharepoint-df.com"))
        ):
            raise GraphError("descarga_no_autorizada")
        async with client.stream("GET", url) as response:
            if response.status_code == 429 or response.status_code >= 500:
                raise GraphError("descarga_temporal", retry=15)
            if response.status_code != 200:
                raise GraphError("descarga_rechazada")
            return await bounded(response, limit)

    async def collection(self, path, params=None, *, max_items=1000, pin_resource=False):
        resource_path = path.partition("?")[0]
        selected_fields = (params or {}).get("$select") if pin_resource else None
        result = []
        for _ in range(20):
            page = await self.request("GET", path, params=params)
            result.extend(page["value"])
            if len(result) > max_items:
                break
            if not page.get("@odata.nextLink"):
                return result
            path, params = graph_path(page["@odata.nextLink"]), None
            if pin_resource:
                next_path, _, query = path.partition("?")
                next_fields = parse_qs(query, keep_blank_values=True).get("$select")
                if next_path != resource_path or (next_fields is not None and next_fields != [selected_fields]):
                    raise GraphError("paginacion_invalida")
        raise GraphError("coleccion_excede_limite")
