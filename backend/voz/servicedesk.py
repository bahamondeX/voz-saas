"""Zoho consent and ServiceDesk Plus Cloud v3 transport for workspace-owned grants."""

import json
import re
import time
from html import escape
from typing import Annotated
from uuid import uuid4

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .auth import consume_state, start_oauth
from .config import settings
from .db import Connection, Operation, get_db
from .security import current_user, digest, seal, unseal, workspace_for

ID = "servicedesk"
CALLBACK = "/api/v1/servicedesk/oauth/callback"
READ = "SDPOnDemand.requests.READ"
CREATE = "SDPOnDemand.requests.CREATE"
TOOL_SCOPES = {"get_ticket_status": READ, "create_ticket": CREATE}
SCOPES = set(TOOL_SCOPES.values())
# OAuth response metadata only. Requests always use Binding.requests.
US_ZOHO_API_DOMAINS = {"https://api.zoho.com", "https://www.zohoapis.com"}
REGIONS = {
    "US": ("accounts.zoho.com", "sdpondemand.manageengine.com"),
    "EU": ("accounts.zoho.eu", "sdpondemand.manageengine.eu"),
    "IN": ("accounts.zoho.in", "sdpondemand.manageengine.in"),
    "CN": ("accounts.zoho.com.cn", "servicedeskplus.cn"),
    "AU": ("accounts.zoho.com.au", "servicedeskplus.net.au"),
    "JP": ("accounts.zoho.jp", "servicedeskplus.jp"),
    "CA": ("accounts.zohocloud.ca", "servicedeskplus.ca"),
    "UK": ("accounts.zoho.uk", "servicedeskplus.uk"),
    "SA": ("accounts.zoho.sa", "servicedeskplus.sa"),
}
Numeric = Annotated[str, Field(pattern=r"^[0-9]{1,32}$")]
router = APIRouter(prefix="/api/v1/servicedesk")
RECONNECT = "Vuelve a conectar ServiceDesk Plus Cloud."
DENIED = "Permisos insuficientes en ServiceDesk Plus Cloud."
UNAVAILABLE = "ServiceDesk Plus Cloud no está disponible."
LIMIT = "ServiceDesk Plus Cloud alcanzó el límite de peticiones."
HIDDEN = "No se puede consultar este ticket."


class Binding(BaseModel):
    model_config = ConfigDict(extra="forbid")
    region: str
    portal: str = Field(pattern=r"^[A-Za-z0-9_-]{1,100}$")
    client_id: str = Field(min_length=1)
    client_secret: SecretStr = Field(min_length=1)
    requesters: dict[str, Numeric]
    priorities: dict[str, Numeric] = Field(default_factory=dict)
    correlation_field: str | None = Field(default=None, pattern=r"^udf_sline_[a-zA-Z0-9_]{1,64}$")

    @property
    def target(self):
        return digest(json.dumps([self.region, self.portal, self.client_id]))

    @property
    def accounts(self):
        return "https://" + REGIONS[self.region][0]

    @property
    def requests(self):
        return f"https://{REGIONS[self.region][1]}/app/{self.portal}/api/v3/requests"


def binding(wid):
    try:
        bindings = json.loads(settings().servicedesk_workspaces.get_secret_value())
        config = Binding.model_validate(bindings[wid])
        for other_wid, raw in bindings.items():
            if other_wid == wid:
                continue
            same_portal = (raw["region"], raw["portal"].casefold()) == (
                config.region,
                config.portal.casefold(),
            )
            if same_portal and set(raw["requesters"].values()).intersection(config.requesters.values()):
                raise HTTPException(409, "El solicitante ya está vinculado a otro espacio en este portal.")
        if config.region in REGIONS:
            return config
    except (ValueError, TypeError, KeyError, AttributeError):
        pass
    raise HTTPException(409, "Falta configurar el portal de este espacio.")


def connection(db, wid):
    return db.scalar(select(Connection).where(Connection.workspace_id == wid, Connection.provider == ID))


def granted_scopes(tokens, fallback):
    scopes = set(tokens["scope"].replace(",", " ").split()) if "scope" in tokens else set(fallback)
    if not scopes <= SCOPES:
        raise HTTPException(403, DENIED)
    return scopes


def require_scopes(available, required):
    missing = set(required) - set(available)
    if missing:
        raise HTTPException(403, "Falta el scope OAuth: " + ", ".join(sorted(missing)))


def grant(row, config, required=()):
    if not row:
        raise HTTPException(409, RECONNECT)
    tokens = unseal(row.tokens)
    if tokens["target"] != config.target:
        raise HTTPException(409, RECONNECT)
    if not set(row.scopes.split()) <= SCOPES:
        raise HTTPException(403, DENIED)
    require_scopes(row.scopes.split(), required)
    return tokens


def resource(db, wid):
    config = binding(wid)
    tokens = grant(connection(db, wid), config)
    return tokens["generation"], config.portal


@router.get("/oauth/start")
def start(request: Request, user=Depends(current_user), db: Session = Depends(get_db)):
    wid = workspace_for(db, user).id
    config = binding(wid)
    return start_oauth(
        ID,
        request,
        db,
        {
            "client_id": config.client_id,
            "authorize": config.accounts + "/oauth/v2/auth",
            "scope": ",".join(sorted(SCOPES)),
            "callback": CALLBACK,
            "cookie_path": "/api/v1/servicedesk/oauth/",
        },
        user_id=user.id,
        binding={"workspace": wid, "target": config.target},
    )


async def exchange(config, form):
    async with httpx.AsyncClient(timeout=6, trust_env=False) as client:
        try:
            response = await client.post(
                config.accounts + "/oauth/v2/token",
                data={
                    **form,
                    "client_id": config.client_id,
                    "client_secret": config.client_secret.get_secret_value(),
                },
            )
            if response.status_code == 429:
                raise HTTPException(429, LIMIT)
            if response.status_code >= 500:
                raise HTTPException(503, UNAVAILABLE)
            tokens = response.json()
            if not isinstance(tokens, dict):
                raise TypeError
            if tokens.get("error") in {"invalid_scope", "insufficient_scope"}:
                raise HTTPException(403, DENIED)
            if not response.is_success or not tokens.get("access_token"):
                raise HTTPException(409, RECONNECT)
            expected_api = "https://" + REGIONS[config.region][1]
            reported_api = tokens.get("api_domain", expected_api).rstrip("/")
            if reported_api != expected_api and not (
                config.region == "US" and reported_api in US_ZOHO_API_DOMAINS
            ):
                raise HTTPException(409, RECONNECT)
            granted_scopes(tokens, SCOPES)
            expiration = int(tokens.get("expires_in", 3600))
            if expiration <= 0:
                raise ValueError
            return tokens, int(time.time()) + expiration
        except (httpx.RequestError, ValueError, TypeError, AttributeError):
            raise HTTPException(503, UNAVAILABLE) from None


@router.get("/oauth/callback")
async def callback(request: Request, user=Depends(current_user), db: Session = Depends(get_db)):
    query = request.scope["voz.oauth_query"]
    record = consume_state(db, ID, query.get("state", ""), request)
    wid = workspace_for(db, user).id
    flow = unseal(record.verifier)
    if user.id != record.user_id or wid != flow["workspace"]:
        raise HTTPException(403, "La sesión cambió durante la autorización.")
    config = binding(wid)
    if config.target != flow["target"]:
        raise HTTPException(403, "La sesión o el portal cambió durante la autorización.")
    if (
        query.get("location", config.region).upper() != config.region
        or query.get("accounts-server", config.accounts) != config.accounts
    ):
        raise HTTPException(409, "El centro de datos no corresponde a este portal.")
    status = "cancelled"
    if not query.get("error") and query.get("code"):
        try:
            tokens, expires = await exchange(
                config,
                {
                    "grant_type": "authorization_code",
                    "code": query["code"],
                    "code_verifier": flow["value"],
                    "redirect_uri": settings().app_url.rstrip("/") + CALLBACK,
                },
            )
            if not tokens.get("refresh_token"):
                raise HTTPException(409, RECONNECT)
        except HTTPException as exc:
            return callback_result(health_code(exc.status_code))
        row = connection(db, wid) or Connection(workspace_id=wid, provider=ID)
        row.tokens = seal(
            {
                "access_token": tokens["access_token"],
                "refresh_token": tokens["refresh_token"],
                "target": config.target,
                "generation": uuid4().hex,
            }
        )
        row.expires, row.scopes = expires, " ".join(sorted(granted_scopes(tokens, SCOPES)))
        db.add(row)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            raise HTTPException(409, "Otra conexión cambió durante la autorización.") from None
        status = "success"
    return callback_result(status)


def callback_result(status):
    response = RedirectResponse("/panel?oauth=" + status, 302)
    response.delete_cookie("voz_oauth", path="/api/v1/servicedesk/oauth/")
    return response


def health_code(http_status):
    return {403: "permissions", 409: "reconnect", 429: "limited"}.get(http_status, "unavailable")


def record_health(db, wid, generation, status):
    db.merge(
        Operation(id="sdp-health:" + generation, kind="servicedesk-health", workspace_id=wid, status=status)
    )
    db.commit()


def health(db, wid, options):
    if not options:
        return "reconnect" if connection(db, wid) else None
    row = db.get(Operation, "sdp-health:" + next(iter(options)))
    return row.status if row and row.workspace_id == wid else None


async def access(db, wid, config, generation, scope, *, rejected=None):
    query = select(Connection).where(Connection.workspace_id == wid, Connection.provider == ID)
    row = db.scalar(query.execution_options(populate_existing=True))
    saved = grant(row, config, [scope])
    if generation != saved["generation"]:
        raise HTTPException(409, RECONNECT)
    previous, expires = row.tokens, row.expires
    scopes = set(row.scopes.split())
    db.commit()
    if expires > time.time() + 30 and saved["access_token"] != rejected:
        return saved["access_token"]

    fresh, expires = await exchange(
        config, {"grant_type": "refresh_token", "refresh_token": saved["refresh_token"]}
    )
    scopes &= granted_scopes(fresh, scopes)
    saved["access_token"] = fresh["access_token"]
    if fresh.get("refresh_token"):
        saved["refresh_token"] = fresh["refresh_token"]
    # Compare-and-swap after I/O: a concurrent refresh, disconnect or new consent wins over stale data.
    changed = db.execute(
        update(Connection)
        .where(Connection.workspace_id == wid, Connection.provider == ID, Connection.tokens == previous)
        .values(tokens=seal(saved), expires=expires, scopes=" ".join(sorted(scopes)))
    ).rowcount
    db.commit()
    if not changed:
        row = db.scalar(query.execution_options(populate_existing=True))
        saved = grant(row, config, [scope])
        if (
            saved["generation"] != generation
            or row.expires <= time.time()
            or saved["access_token"] == rejected
        ):
            raise HTTPException(409, RECONNECT)
    else:
        require_scopes(scopes, [scope])
    return saved["access_token"]


class Desk:
    def __init__(self, db, wid, generation):
        self.db, self.wid, self.generation = db, wid, generation
        self.config = binding(wid)

    async def request(self, method, payload=None, *, ticket=None):
        url = self.config.requests
        if ticket is not None:
            if not re.fullmatch(r"[0-9]{1,32}", ticket):
                raise HTTPException(404, HIDDEN)
            url += "/" + ticket
        form = {"input_data": json.dumps(payload)} if payload else {}
        scope = {"GET": READ, "POST": CREATE}[method]
        token = await access(self.db, self.wid, self.config, self.generation, scope)
        async with httpx.AsyncClient(timeout=6, trust_env=False) as client:
            for attempt in range(2):
                headers = {
                    "Authorization": "Zoho-oauthtoken " + token,
                    "Accept": "application/vnd.manageengine.sdp.v3+json",
                }
                try:
                    async with client.stream(
                        method,
                        url,
                        headers=headers,
                        **({"data": form} if method == "POST" else {"params": form}),
                    ) as response:
                        if response.status_code == 401 and method == "GET" and not attempt:
                            token = await access(
                                self.db, self.wid, self.config, self.generation, scope, rejected=token
                            )
                            continue
                        if response.status_code == 401:
                            raise HTTPException(409, RECONNECT)
                        if response.status_code == 403:
                            raise HTTPException(403, DENIED)
                        if response.status_code == 429:
                            raise HTTPException(429, LIMIT)
                        if response.status_code == 404:
                            raise HTTPException(404, HIDDEN)
                        if not response.is_success:
                            raise HTTPException(503, UNAVAILABLE)
                        body = bytearray()
                        async for chunk in response.aiter_bytes():
                            body.extend(chunk)
                            if len(body) > 256 * 1024:
                                raise ValueError
                        result = json.loads(body)
                        statuses = result["response_status"]
                        if not isinstance(statuses, list):
                            statuses = [statuses]
                        if not statuses or any(s["status_code"] != 2000 for s in statuses):
                            raise ValueError
                        return result
                except (httpx.HTTPError, ValueError, KeyError, TypeError):
                    raise HTTPException(503, UNAVAILABLE) from None

    async def search(self, requester, field=None, value=None):
        criteria = {"field": "requester.id", "condition": "is", "value": requester}
        if field:
            criteria["children"] = [
                {"field": field, "condition": "is", "value": value, "logical_operator": "AND"}
            ]
        result = await self.request(
            "GET",
            {
                "list_info": {
                    "row_count": 2,
                    "search_criteria": criteria,
                    "fields_required": ["id", "display_id", "requester"],
                }
            },
        )
        items = result.get("requests")
        if not isinstance(items, list):
            raise HTTPException(503, UNAVAILABLE)
        return items

    async def match(self, requester, field, value):
        rows = await self.search(requester, field, value)
        if len(rows) != 1 or not isinstance(rows[0], dict):
            raise HTTPException(404, HIDDEN)
        internal = str(rows[0].get("id", ""))
        detail = (await self.request("GET", ticket=internal)).get("request")
        if (
            not isinstance(detail, dict)
            or str(detail.get("id")) != internal
            or not isinstance(detail.get("requester"), dict)
            or str(detail["requester"].get("id")) != requester
        ):
            raise HTTPException(404, HIDDEN)
        actual = detail.get(field)
        if field.startswith("udf_fields."):
            udf = detail.get("udf_fields")
            actual = udf.get(self.config.correlation_field) if isinstance(udf, dict) else None
        if str(actual) != value:
            raise HTTPException(404, HIDDEN)
        return detail

    async def create(self, draft, requester, correlation):
        ticket = {
            "subject": draft.subject,
            "description": escape(draft.summary),
            "requester": {"id": requester},
        }
        if draft.priority:
            ticket["priority"] = {"id": self.config.priorities[draft.priority]}
        if self.config.correlation_field:
            ticket["udf_fields"] = {self.config.correlation_field: correlation}
        return (await self.request("POST", {"request": ticket})).get("request")
