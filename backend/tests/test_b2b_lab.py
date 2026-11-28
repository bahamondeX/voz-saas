# ruff: noqa: F811
import json
from datetime import datetime
from urllib.parse import parse_qs

import httpx
import respx
from pydantic import SecretStr
from sqlalchemy import select
from test_platform import account, env, headers  # noqa: F401

from voz.config import settings
from voz.db import Operation

BASE = "/api/v1/studio/b2b-lab"
HUBSPOT = "https://mcp.hubspot.com/"
ZENDESK = "https://voz-test.zendesk.com/api/v2/tickets/101.json"
SLACK = "https://slack.com/api/conversations.info"


def enable(c, *, hubspot_scope="crm.objects.contacts.read"):
    s = settings()
    s.studio_b2b_lab = True
    s.acceptance_environment = True
    s.acceptance_b2b_json = SecretStr(
        json.dumps(
            {
                "workspace": c.get("/api/v1/state").json()["workspaceId"],
                "hubspot": {"token": "hubspot-fake-credential", "scopes": [hubspot_scope]},
                "hubspot_contact": "101",
                "zendesk": {"token": "zendesk-fake-credential", "scopes": ["tickets:read"]},
                "zendesk_subdomain": "voz-test",
                "zendesk_ticket": "101",
                "slack": {"token": "slack-fake-credential", "scopes": ["channels:read"]},
                "slack_channel": "C012345678",
            }
        )
    )


def read(c, mode="simulation"):
    return c.post(BASE + "/read", headers=headers(c), json={"mode": mode})


def prepare(c, read_id):
    return c.post(BASE + "/" + read_id + "/prepare", headers=headers(c))


def approve(c, draft_id, confirm=True):
    return c.post(BASE + "/" + draft_id + "/approve", headers=headers(c), json={"confirm": confirm})


def hubspot_rpc(request, *, mismatch=False):
    assert request.headers["Authorization"] == "Bearer hubspot-fake-credential"
    body = json.loads(request.content)
    accept = request.headers["Accept"]
    assert accept == "application/json, text/event-stream"
    match body["method"]:
        case "initialize":
            result = {"protocolVersion": "2025-06-18"}
            return httpx.Response(
                200,
                headers={"Mcp-Session-Id": "lab-session"},
                json={"jsonrpc": "2.0", "id": body["id"], "result": result},
            )
        case "notifications/initialized":
            assert request.headers["Mcp-Session-Id"] == "lab-session"
            return httpx.Response(202)
        case "tools/list":
            properties = {
                "objectType": {"type": "string"},
                "objectIds": {"type": "array", "items": {"type": "integer"}},
                "properties": {"type": "array", "items": {"type": "string"}},
            }
            result = {
                "tools": [
                    {"name": "get_crm_objects", "inputSchema": {"type": "object", "properties": properties}}
                ]
            }
            if mismatch:
                result["tools"][0]["inputSchema"]["required"] = ["unapproved"]
        case "tools/call":
            assert body["params"] == {
                "name": "get_crm_objects",
                "arguments": {"objectType": "contacts", "objectIds": [101], "properties": ["hs_object_id"]},
            }
            result = {
                "structuredContent": {
                    "results": [{"id": "101", "properties": {"unneeded": "private hubspot content"}}]
                }
            }
        case _:
            raise AssertionError(body["method"])
    message = {"jsonrpc": "2.0", "id": body["id"], "result": result}
    return httpx.Response(
        200,
        headers={"content-type": "text/event-stream"},
        content=("event: message\ndata: " + json.dumps(message) + "\n\n").encode(),
    )


def slack_read(request, *, shared=False):
    assert request.headers["Authorization"] == "Bearer slack-fake-credential"
    assert parse_qs(request.url.query.decode()) == {"channel": ["C012345678"]}
    return httpx.Response(
        200,
        json={
            "ok": True,
            "channel": {
                "id": "C012345678",
                "is_member": True,
                "is_channel": True,
                "is_archived": False,
                "is_private": False,
                "is_ext_shared": shared,
                "is_org_shared": False,
                "is_shared": shared,
                "name": "secret channel name",
            },
        },
    )


def test_authenticated_simulation_review_and_replay(env):
    a, b = account(), account("separate@example.com")
    assert a.get(BASE).status_code == 404
    settings().studio_b2b_lab = True
    assert a.get("/api/v1/state").json()["b2bLab"] is True
    assert a.post(BASE + "/read", json={"mode": "simulation"}).status_code == 403
    with respx.mock:
        receipt = read(a).json()
        assert receipt["status"] == "done"
        assert {r["provider"] for r in receipt["receipts"]} == {"HubSpot", "Zendesk", "Slack"}
        assert {r["provenance"] for r in receipt["receipts"]} == {"Simulación"}
        assert prepare(b, receipt["id"]).status_code == 404
        draft = prepare(a, receipt["id"]).json()
        assert draft["kind"] == "side_effect" and draft["status"] == "pending_approval" and not draft["sent"]
        assert draft == prepare(a, receipt["id"]).json()
        assert approve(a, draft["id"], False).status_code == 422
        assert approve(b, draft["id"]).status_code == 404
        done = approve(a, draft["id"]).json()
        assert done["status"] == "approved_simulation" and not done["sent"]
        assert done == approve(a, draft["id"]).json()
    assert b.get(BASE).json()["history"] == []
    assert len(a.get(BASE).json()["history"]) == 2
    with env() as db:
        row = db.scalar(select(Operation).where(Operation.id == draft["id"]))
        row.expires = int(datetime.now().timestamp()) - 1
        db.commit()
    assert approve(a, draft["id"]).status_code == 409
    settings().environment = "production"
    assert a.get(BASE).status_code in {401, 404}


def test_sandbox_transport_contract_and_no_external_writes(env):
    a, b = account(), account("separate@example.com")
    enable(a)
    assert a.get(BASE).json()["sandbox"] is True
    assert b.get(BASE).json()["sandbox"] is False
    with respx.mock(assert_all_called=True) as mock:
        hubspot = mock.post(HUBSPOT).mock(side_effect=hubspot_rpc)
        mock.delete(HUBSPOT).respond(204)
        zendesk = mock.get(ZENDESK).respond(
            200, json={"ticket": {"id": 101, "subject": "private ticket body"}}
        )
        slack = mock.get(SLACK).mock(side_effect=slack_read)
        assert read(b, "sandbox").json()["status"] == "incomplete"
        assert not hubspot.called and not zendesk.called and not slack.called
        raw = read(a, "sandbox")
        assert raw.status_code == 201
        receipt = raw.json()
        assert receipt["status"] == "done"
        assert [r["transport"] for r in receipt["receipts"]] == ["mcp", "api", "api"]
        assert {r["provenance"] for r in receipt["receipts"]} == {"Proveedor real"}
        for forbidden in ("credential", "private ticket", "private hubspot", "secret channel", "C012345678"):
            assert forbidden not in raw.text
        draft = prepare(a, receipt["id"]).json()
        assert draft["provenance"] == "Borrador local"
        assert approve(a, draft["id"]).json()["status"] == "approved_local"
        assert hubspot.call_count == 4 and zendesk.call_count == slack.call_count == 1


def test_sandbox_fails_closed_on_provider_scope_drift_and_shared_channel(env):
    a = account()
    enable(a, hubspot_scope="crm.objects.contacts.write")
    with respx.mock(assert_all_called=True) as mock:
        mock.get(ZENDESK).respond(429, json={"error": "raw provider details"})
        mock.get(SLACK).mock(side_effect=lambda req: slack_read(req, shared=True))
        res = read(a, "sandbox").json()
        assert res["status"] == "incomplete"
        assert {r["provenance"] for r in res["receipts"]} == {"Sin ejecución verificada"}
        assert all("raw provider" not in r["outcome"] for r in res["receipts"])
        assert prepare(a, res["id"]).status_code == 409


def test_unreviewed_mcp_schema_never_calls_tool(env):
    a = account()
    enable(a)
    with respx.mock(assert_all_called=True) as mock:
        hubspot = mock.post(HUBSPOT).mock(side_effect=lambda req: hubspot_rpc(req, mismatch=True))
        mock.delete(HUBSPOT).respond(204)
        mock.get(ZENDESK).respond(404, json={})
        mock.get(SLACK).mock(side_effect=slack_read)
        res = read(a, "sandbox").json()
        assert res["status"] == "incomplete"
        assert res["receipts"][0]["status"] == "No completada"
        assert res["receipts"][1]["outcome"] == "Sin coincidencia"
        assert hubspot.call_count == 3


def test_hubspot_grant_is_bound_to_verified_portal(env):
    client = account()
    enable(client)
    settings_obj = settings()
    config = json.loads(settings_obj.acceptance_b2b_json.get_secret_value())
    config["hubspot"].update(portal="52384355", scopes=["oauth", "crm.objects.contacts.read"])
    for target, extra_scope, allowed in (
        ("", None, False),
        ("52384354", None, False),
        ("52384355", "crm.objects.contacts.write", False),
        ("52384355", None, True),
    ):
        config["hubspot_portal"] = target
        config["hubspot"]["scopes"] = ["oauth", "crm.objects.contacts.read"]
        if extra_scope:
            config["hubspot"]["scopes"].append(extra_scope)
        settings_obj.acceptance_b2b_json = SecretStr(json.dumps(config))
        with respx.mock(assert_all_called=False) as mock:
            hub = mock.post(HUBSPOT).mock(side_effect=hubspot_rpc)
            mock.delete(HUBSPOT).respond(204)
            mock.get(ZENDESK).respond(200, json={"ticket": {"id": 101}})
            mock.get(SLACK).mock(side_effect=slack_read)
            receipt = read(client, "sandbox").json()["receipts"][0]
            assert hub.call_count == (4 if allowed else 0)
            assert (receipt["outcome"] == "Encontrado") == allowed
