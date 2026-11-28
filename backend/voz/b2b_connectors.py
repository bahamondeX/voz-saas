"""Bounded, server-owned transports for the Voz Studio B2B sandbox."""

from __future__ import annotations

import json
import re
from typing import Literal, Protocol
from uuid import uuid4

import httpx
from pydantic import BaseModel, ConfigDict, Field, SecretStr


class Grant(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: SecretStr
    scopes: frozenset[str]


class HubSpotGrant(Grant):
    portal: str = Field(default="", pattern=r"^([0-9]{1,24})?$")


class Sandbox(BaseModel):
    model_config = ConfigDict(extra="forbid")
    workspace: str = Field(min_length=1, max_length=64)
    hubspot: HubSpotGrant | None = None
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


async def provider_request(client, method, url, *, headers, notification=False, **kwargs):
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
        if notification:
            if response.status_code != 202:
                raise ConnectorFailure("protocol")
            return None, {}
        data = bytearray()
        async for chunk in response.aiter_bytes():
            if len(data) + len(chunk) > 256 * 1024:
                raise ConnectorFailure("protocol")
            data.extend(chunk)
        mime = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
        if mime == "text/event-stream":
            # Request-scoped Streamable HTTP response: select a JSON-RPC result, not notifications.
            messages = [
                json.loads(
                    "\n".join(line[5:].lstrip() for line in event.splitlines() if line.startswith("data:"))
                )
                for event in re.split(r"\r?\n\r?\n", data.decode())
                if any(line.startswith("data:") for line in event.splitlines())
            ]
            matches = [m for m in messages if isinstance(m, dict) and m.get("id") == kwargs["json"]["id"]]
            if len(matches) != 1:
                raise ConnectorFailure("protocol")
            document = matches[0]
        elif mime == "application/json":
            document = json.loads(data)
        else:
            raise ConnectorFailure("protocol")
        if not isinstance(document, dict):
            raise ConnectorFailure("protocol")
        return document, response.headers


async def mcp_read(client, url, auth, tool, arguments):
    """Only call an explicitly reviewed read tool with the app-built arguments."""
    headers = {**auth, "Accept": "application/json, text/event-stream"}

    async def request(method, params):
        key = uuid4().hex
        body, response_headers = await provider_request(
            client,
            "POST",
            url,
            headers=headers,
            json={"jsonrpc": "2.0", "id": key, "method": method, "params": params},
        )
        if not body or body.get("id") != key or body.get("error") or not isinstance(body.get("result"), dict):
            raise ConnectorFailure("protocol")
        return body["result"], response_headers

    protocol = "2025-06-18"
    initialized, response_headers = await request(
        "initialize",
        {
            "protocolVersion": protocol,
            "capabilities": {},
            "clientInfo": {"name": "Voz Studio B2B lab", "version": "1"},
        },
    )
    compatible = initialized.get("protocolVersion")
    if compatible not in {protocol, "2025-03-26", "2025-11-25"}:
        raise ConnectorFailure("protocol")
    headers["MCP-Protocol-Version"] = compatible
    if session := response_headers.get("Mcp-Session-Id"):
        headers["Mcp-Session-Id"] = session
    try:
        await provider_request(
            client,
            "POST",
            url,
            headers=headers,
            notification=True,
            json={"jsonrpc": "2.0", "method": "notifications/initialized"},
        )
        listing, _ = await request("tools/list", {})
        matching = [
            item for item in listing.get("tools", []) if isinstance(item, dict) and item.get("name") == tool
        ]
        if len(matching) != 1:
            raise ConnectorFailure("protocol")
        definition = matching[0]
        schema = definition.get("inputSchema", {})
        properties = schema.get("properties", {})
        if (
            schema.get("type") != "object"
            or not arguments.keys() <= properties.keys()
            or set(schema.get("required", [])) - arguments.keys()
            or definition.get("annotations", {}).get("destructiveHint") is True
        ):
            raise ConnectorFailure("protocol")
        if tool == "get_crm_objects":
            ids = properties["objectIds"]
            if ids.get("type") != "array":
                raise ConnectorFailure("protocol")
            item_type = ids.get("items", {}).get("type")
            if item_type == "integer":
                arguments = {**arguments, "objectIds": [int(value) for value in arguments["objectIds"]]}
            elif item_type != "string":
                raise ConnectorFailure("protocol")
            object_type = properties["objectType"]
            if choices := object_type.get("enum"):
                allowed = next((item for item in ("contacts", "CONTACT", "0-1") if item in choices), None)
                if allowed is None:
                    raise ConnectorFailure("protocol")
                arguments = {**arguments, "objectType": allowed}
        response, _ = await request("tools/call", {"name": tool, "arguments": arguments})
        if response.get("isError") is True:
            raise ConnectorFailure("protocol")
        if isinstance(response.get("structuredContent"), dict):
            return response["structuredContent"]
        texts = [
            item.get("text")
            for item in response.get("content", [])
            if isinstance(item, dict) and item.get("type") == "text"
        ]
        if len(texts) == 1 and isinstance(texts[0], str):
            decoded = json.loads(texts[0])
            if isinstance(decoded, dict):
                return decoded
        raise ConnectorFailure("protocol")
    finally:
        # Streamable HTTP servers may return 405 to the optional close request.
        if "Mcp-Session-Id" in headers:
            try:
                async with client.stream("DELETE", url, headers=headers):
                    pass
            except (httpx.RequestError, ValueError):
                pass


class HubSpot:
    provider = "HubSpot"
    transport = "mcp"

    async def read(self, client, lab):
        if not lab.hubspot_contact:
            raise ConnectorFailure("blocked")
        scopes = frozenset({"crm.objects.contacts.read"})
        if lab.hubspot and (lab.hubspot.portal or lab.hubspot_portal or "oauth" in lab.hubspot.scopes):
            if not lab.hubspot_portal or lab.hubspot.portal != lab.hubspot_portal:
                raise ConnectorFailure("denied")
            if "oauth" in lab.hubspot.scopes:
                scopes = scopes | {"oauth"}
        arguments = {
            "objectType": "contacts",
            "objectIds": [lab.hubspot_contact],
            "properties": ["hs_object_id"],
        }
        data = await mcp_read(
            client,
            "https://mcp.hubspot.com/",
            authorization(lab.hubspot, scopes),
            "get_crm_objects",
            arguments,
        )
        rows = data.get("objects", data.get("results"))
        if not isinstance(rows, list) or len(rows) > 1:
            raise ConnectorFailure("protocol")
        if not rows:
            return ReadResult(outcome="Sin coincidencia")
        if not isinstance(rows[0], dict) or str(rows[0].get("id")) != lab.hubspot_contact:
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
