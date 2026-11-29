"""Bounded, server-owned transports for the Voz Studio B2B sandbox."""

from __future__ import annotations

import json
from typing import Literal, Protocol

import httpx
from pydantic import BaseModel, ConfigDict, Field, SecretStr


class Grant(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: SecretStr
    scopes: frozenset[str]


class HubSpotGrant(Grant):
    portal: str = Field(default="", pattern=r"^([0-9]{1,24})?$")


class SandboxOwner(BaseModel):
    workspace: str = Field(min_length=1, max_length=64)


class Sandbox(SandboxOwner):
    model_config = ConfigDict(extra="forbid")
    hubspot_contacts: HubSpotGrant | None = None
    hubspot_portal: str = Field(default="", pattern=r"^([0-9]{1,24})?$")
    hubspot_contact: str = Field(default="", pattern=r"^([0-9]{1,24})?$")
    zendesk: Grant | None = None
    zendesk_subdomain: str = Field(default="", pattern=r"^([a-z0-9][a-z0-9-]{0,60}[a-z0-9]|[a-z0-9])?$")
    zendesk_ticket: str = Field(default="", pattern=r"^([0-9]{1,24})?$")
    slack: Grant | None = None
    slack_channel: str = Field(default="", pattern=r"^(C[A-Z0-9]{8,31})?$")


class ReadResult(BaseModel):
    outcome: Literal["Encontrado", "Sin coincidencia", "Canal habilitado"]
    reference: str = ""


class Connector(Protocol):
    provider: str
    transport: Literal["mcp", "api"]

    async def read(self, client: httpx.AsyncClient, lab: Sandbox) -> ReadResult: ...


class ConnectorFailure(Exception):
    def __init__(self, code: Literal["blocked", "denied", "limit", "unavailable", "protocol"]):
        self.code = code


def authorization(grant: Grant | None, scopes: frozenset[str]):
    if grant is None:
        raise ConnectorFailure("blocked")
    if grant.scopes != scopes or not grant.token.get_secret_value():
        raise ConnectorFailure("denied")
    return {"Authorization": "Bearer " + grant.token.get_secret_value()}


async def provider_request(client, method, url, *, headers, **kwargs):
    # No redirects, untrusted proxies, unbounded bodies, or logging of response/error bodies.
    async with client.stream(method, url, headers=headers, **kwargs) as response:
        if response.status_code in {401, 403}:
            raise ConnectorFailure("denied")
        if response.status_code == 429:
            raise ConnectorFailure("limit")
        if response.status_code == 404:
            return None, {}
        if response.is_error or response.is_redirect:
            raise ConnectorFailure("unavailable")
        data = bytearray()
        async for chunk in response.aiter_bytes():
            if len(data) + len(chunk) > 256 * 1024:
                raise ConnectorFailure("protocol")
            data.extend(chunk)
        mime = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
        if mime != "application/json":
            raise ConnectorFailure("protocol")
        document = json.loads(data)
        if not isinstance(document, dict):
            raise ConnectorFailure("protocol")
        return document, response.headers


class HubSpot:
    provider = "HubSpot"
    transport = "api"

    async def read(self, client, lab):
        grant = lab.hubspot_contacts
        if not grant or not lab.hubspot_contact:
            raise ConnectorFailure("blocked")
        if lab.hubspot_portal != "52384355" or grant.portal != lab.hubspot_portal:
            raise ConnectorFailure("denied")
        data, _ = await provider_request(
            client,
            "GET",
            f"https://api.hubapi.com/crm/v3/objects/contacts/{lab.hubspot_contact}",
            headers=authorization(grant, frozenset({"crm.objects.contacts.read"})),
            params={"properties": "hs_object_id", "archived": "false"},
        )
        if data is None:
            return ReadResult(outcome="Sin coincidencia")
        if data.get("id") != lab.hubspot_contact or data.get("archived") is not False:
            raise ConnectorFailure("protocol")
        return ReadResult(outcome="Encontrado", reference=lab.hubspot_contact)


class Zendesk:
    provider = "Zendesk"
    transport = "api"

    async def read(self, client, lab):
        if not lab.zendesk_subdomain or not lab.zendesk_ticket:
            raise ConnectorFailure("blocked")
        url = f"https://{lab.zendesk_subdomain}.zendesk.com/api/v2/tickets/{lab.zendesk_ticket}.json"
        data, _ = await provider_request(
            client, "GET", url, headers=authorization(lab.zendesk, frozenset({"tickets:read"}))
        )
        if data is None:
            return ReadResult(outcome="Sin coincidencia")
        item = data.get("ticket")
        if not isinstance(item, dict) or str(item.get("id")) != lab.zendesk_ticket:
            raise ConnectorFailure("protocol")
        return ReadResult(outcome="Encontrado", reference=lab.zendesk_ticket)


class Slack:
    provider = "Slack"
    transport = "api"

    async def read(self, client, lab):
        # conversations.info is narrow channel metadata; official MCP channel search/history isn't needed.
        if not lab.slack_channel:
            raise ConnectorFailure("blocked")
        data, _ = await provider_request(
            client,
            "GET",
            "https://slack.com/api/conversations.info",
            headers=authorization(lab.slack, frozenset({"channels:read"})),
            params={"channel": lab.slack_channel},
        )
        if not data or data.get("ok") is not True:
            if data and data.get("error") in {"invalid_auth", "missing_scope", "token_revoked", "not_authed"}:
                raise ConnectorFailure("denied")
            raise ConnectorFailure("unavailable")
        channel = data.get("channel")
        if (
            not isinstance(channel, dict)
            or channel.get("id") != lab.slack_channel
            or channel.get("is_channel") is not True
            or channel.get("is_member") is not True
            or any(
                channel.get(flag) is not False
                for flag in ("is_archived", "is_private", "is_ext_shared", "is_org_shared", "is_shared")
            )
        ):
            raise ConnectorFailure("denied")
        return ReadResult(outcome="Canal habilitado", reference=lab.slack_channel)


CONNECTORS: tuple[Connector, ...] = (HubSpot(), Zendesk(), Slack())
