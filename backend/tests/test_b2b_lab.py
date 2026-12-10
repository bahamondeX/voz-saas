# ruff: noqa: F811
import json
from datetime import datetime
from unittest.mock import patch
from urllib.parse import parse_qs
from uuid import uuid4

import httpx
import pytest
import respx
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select
from test_platform import account, env, headers  # noqa: F401

from voz.b2b_connectors import Sandbox
from voz.config import settings
from voz.db import Operation
from voz.main import app

BASE = "/api/v1/studio/b2b-lab"
HUBSPOT = "https://api.hubapi.com/crm/v3/objects/contacts/101"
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
                "hubspot_portal": "52384355",
                "hubspot_contacts": {
                    "portal": "52384355",
                    "token": "hubspot-fake-credential",
                    "scopes": [hubspot_scope],
                },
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


def prepare(c, read_id, provider=None):
    params = {"provider": provider} if provider else {}
    return c.post(BASE + "/" + read_id + "/prepare", headers=headers(c), params=params)


def approve(c, draft_id, confirm=True):
    return c.post(BASE + "/" + draft_id + "/approve", headers=headers(c), json={"confirm": confirm})


def hubspot_read(request):
    assert request.headers["Authorization"] == "Bearer hubspot-fake-credential"
    assert dict(request.url.params) == {"properties": "hs_object_id", "archived": "false"}
    return httpx.Response(200, json={"id": "101", "archived": False})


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
        hubspot = mock.get(HUBSPOT).mock(side_effect=hubspot_read)
        zendesk = mock.get(ZENDESK).respond(
            200, json={"ticket": {"id": 101, "subject": "private ticket body"}}
        )
        slack = mock.get(SLACK).mock(side_effect=slack_read)
        assert read(b, "sandbox").status_code == 409
        assert not hubspot.called and not zendesk.called and not slack.called
        raw = read(a, "sandbox")
        assert raw.status_code == 201
        receipt = raw.json()
        assert receipt["status"] == "done"
        assert [r["transport"] for r in receipt["receipts"]] == ["api", "api", "api"]
        assert {r["provenance"] for r in receipt["receipts"]} == {"Proveedor real"}
        for forbidden in ("credential", "private ticket", "private hubspot", "secret channel", "C012345678"):
            assert forbidden not in raw.text
        draft = prepare(a, receipt["id"]).json()
        assert draft["provenance"] == "Borrador local" and draft["executed"] is False
        assert approve(a, draft["id"]).json()["status"] == "approved_local"
        assert hubspot.call_count == 1 and zendesk.call_count == slack.call_count == 1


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


def test_unexpected_contact_id_prevents_escalation(env):
    a = account()
    enable(a)
    with respx.mock(assert_all_called=True) as mock:
        hubspot = mock.get(HUBSPOT).respond(200, json={"id": "102", "archived": False})
        mock.get(ZENDESK).respond(404, json={})
        mock.get(SLACK).mock(side_effect=slack_read)
        res = read(a, "sandbox").json()
        assert res["status"] == "incomplete"
        assert res["receipts"][0]["status"] == "No completada"
        assert res["receipts"][1]["outcome"] == "Sin coincidencia"
        assert hubspot.call_count == 1
        assert prepare(a, res["id"]).status_code == 409


def test_hubspot_grant_is_bound_to_verified_portal(env):
    client = account()
    enable(client)
    settings_obj = settings()
    config = json.loads(settings_obj.acceptance_b2b_json.get_secret_value())
    for target, extra_scope, allowed in (
        ("", None, False),
        ("52384354", None, False),
        ("52384355", "crm.objects.contacts.write", False),
        ("52384355", "oauth", False),
        ("52384355", None, True),
    ):
        config["hubspot_portal"] = target
        config["hubspot_contacts"]["scopes"] = ["crm.objects.contacts.read"]
        if extra_scope:
            config["hubspot_contacts"]["scopes"].append(extra_scope)
        settings_obj.acceptance_b2b_json = SecretStr(json.dumps(config))
        with respx.mock(assert_all_called=False) as mock:
            hub = mock.get(HUBSPOT).mock(side_effect=hubspot_read)
            mock.get(ZENDESK).respond(200, json={"ticket": {"id": 101}})
            mock.get(SLACK).mock(side_effect=slack_read)
            receipt = read(client, "sandbox").json()["receipts"][0]
            assert hub.call_count == (1 if allowed else 0)
            assert (receipt["outcome"] == "Encontrado") == allowed


def test_bound_workspaces_get_no_receipt_or_credentials_oracle(env):
    owner, foreign = account(), account("unbound@example.com")
    enable(owner)
    other_id = foreign.get("/api/v1/state").json()["workspaceId"]
    receipt_id = read(owner).json()["id"]
    unknown_id = uuid4().hex

    with (
        patch.object(Sandbox, "model_validate_json", side_effect=AssertionError("Grant loaded")) as load,
        patch.object(
            httpx.AsyncHTTPTransport, "handle_async_request", side_effect=AssertionError("Provider contacted")
        ) as transport,
    ):
        assert foreign.get(BASE).json() == {"sandbox": False, "history": []}
        errors = [read(foreign, mode) for mode in ("sandbox", "simulation")]
        errors.extend(prepare(foreign, key, "HubSpot") for key in (receipt_id, unknown_id))
        assert {r.status_code for r in errors} == {409}
        assert len({r.content for r in errors}) == 1
        assert prepare(owner, unknown_id).status_code == 404
        assert TestClient(app).post(BASE + "/" + receipt_id + "/prepare").status_code == 401
        load.assert_not_called()
        transport.assert_not_called()

    # Rebinding grants access to the new owner's inventory, never the old owner's receipts.
    cfg = json.loads(settings().acceptance_b2b_json.get_secret_value())
    settings().acceptance_b2b_json = SecretStr(json.dumps({**cfg, "workspace": other_id}))
    existing, absent = prepare(foreign, receipt_id), prepare(foreign, unknown_id)
    assert existing.status_code == absent.status_code == 404 and existing.content == absent.content
    assert prepare(owner, receipt_id).status_code == 409


def test_provider_drafts_bind_verified_read_and_preserve_legacy_slack(env):
    owner = account()
    enable(owner)
    with respx.mock:
        respx.get(HUBSPOT).mock(side_effect=hubspot_read)
        respx.get(ZENDESK).respond(404)
        respx.get(SLACK).mock(side_effect=slack_read)
        receipt = read(owner, "sandbox").json()
    assert receipt["status"] == "incomplete"
    assert prepare(owner, receipt["id"], "Slack").status_code == 409
    assert prepare(owner, receipt["id"], "Zendesk").status_code == 409
    assert prepare(owner, receipt["id"], "Other").status_code == 422
    contact = prepare(owner, receipt["id"], "HubSpot").json()
    assert contact["provider"] == "HubSpot" and contact["status"] == "pending_approval"
    assert contact["sent"] is contact["executed"] is False
    assert approve(owner, contact["id"]).status_code == 409

    verified = read(owner).json()
    draft = prepare(owner, verified["id"]).json()
    with env() as db:
        row = db.get(Operation, draft["id"])
        data = json.loads(row.data)
        del data["executed"]
        row.data = json.dumps(data)
        db.commit()
    assert draft == prepare(owner, verified["id"], "Slack").json()
    assert draft in owner.get(BASE).json()["history"]
    assert approve(owner, draft["id"]).json()["executed"] is False


@pytest.mark.parametrize("provider", ["HubSpot", "Zendesk"])
@pytest.mark.parametrize("scenario", ["changed-target", "revoked", "role-denied"])
def test_settings_support_read_and_draft_keeps_exact_grant(env, provider, scenario):
    with env() as db:
        if db.get_bind().dialect.name != "postgresql":
            pytest.skip("Requires disposable PostgreSQL.")
    owner, other = account(), account("unbound-resource@example.com")
    enable(owner)
    with respx.mock(assert_all_mocked=True, assert_all_called=False) as mock:
        hubspot = mock.get(HUBSPOT).mock(side_effect=hubspot_read)
        zendesk = mock.get(ZENDESK).respond(json={"ticket": {"id": 101, "description": "synthetic private field"}})
        slack = mock.get(SLACK).mock(side_effect=slack_read)
        selected = hubspot if provider == "HubSpot" else zendesk
        if scenario == "role-denied":
            selected.respond(403, json={"error": "synthetic private field"})

        assert read(other, "sandbox").status_code == 409 and not mock.calls
        response = read(owner, "sandbox")
        assert response.status_code == 201
        receipt = response.json()
        assert all(secret not in response.text for secret in ("read_bindings", "credential", "synthetic private field"))
        status = next(row for row in receipt["receipts"] if row["provider"] == provider)
        assert len(mock.calls) == 3 and all(call.request.method == "GET" for call in mock.calls)
        assert hubspot.call_count == zendesk.call_count == slack.call_count == 1

        if scenario == "role-denied":
            assert status["provenance"] == "Sin ejecución verificada"
            assert status["outcome"] == "El proveedor no autorizó esta consulta."
            assert prepare(owner, receipt["id"], provider).status_code == 409
        else:
            assert status["outcome"] == "Encontrado"
            draft = prepare(owner, receipt["id"], provider).json()
            assert draft["provider"] == provider and draft["provenance"] == "Borrador local"
            assert draft["status"] == "pending_approval" and draft["sent"] is draft["executed"] is False
            assert prepare(owner, receipt["id"], provider).json() == draft
            assert approve(owner, draft["id"]).status_code == 409
            config = json.loads(settings().acceptance_b2b_json.get_secret_value())
            key = "hubspot_contact" if provider == "HubSpot" else "zendesk_ticket"
            if scenario == "changed-target":
                config[key] = "102"
            else:
                del config["hubspot_contacts" if provider == "HubSpot" else "zendesk"]
            settings().acceptance_b2b_json = SecretStr(json.dumps(config))
            denied = prepare(owner, receipt["id"], provider)
            assert denied.status_code == 409 and "permiso" in denied.json()["detail"]
        assert len(mock.calls) == 3


@pytest.mark.parametrize("changed", ["channel", "role", "related-resource"])
def test_slack_sandbox_review_uses_same_verified_case_and_permits_only_local_approval(env, changed):
    owner, foreign = account(), account("outside-slack-review@example.com")
    enable(owner)
    with respx.mock(assert_all_mocked=True, assert_all_called=False) as upstream:
        upstream.get(HUBSPOT).mock(side_effect=hubspot_read)
        upstream.get(ZENDESK).respond(json={"ticket": {"id": 101, "subject": "synthetic private ticket"}})
        upstream.get(SLACK).mock(side_effect=slack_read)
        assert read(foreign, "sandbox").status_code == 409 and not upstream.calls
        source = read(owner, "sandbox").json()
        assert source["status"] == "done"
        result = next(item for item in source["receipts"] if item["provider"] == "Slack")
        assert result["outcome"] == "Canal habilitado" and result["status"] == "Completada"
        assert "secret channel" not in json.dumps(source) and "read_bindings" not in source
        draft = prepare(owner, source["id"], "Slack").json()
        assert draft["status"] == "pending_approval" and not draft["sent"]
        assert approve(foreign, draft["id"]).status_code == 404
        assert approve(owner, draft["id"], False).status_code == 422

        original = settings().acceptance_b2b_json
        config = json.loads(original.get_secret_value())
        if changed == "channel":
            config["slack_channel"] = "C112345678"
        elif changed == "role":
            config["slack"]["scopes"] = ["channels:write"]
        else:
            config["zendesk_ticket"] = "102"
        settings().acceptance_b2b_json = SecretStr(json.dumps(config))
        assert prepare(owner, source["id"], "Slack").status_code == 409
        assert approve(owner, draft["id"]).status_code == 409
        assert len(upstream.calls) == 3
        settings().acceptance_b2b_json = original
        completed = approve(owner, draft["id"]).json()
        assert completed["status"] == "approved_local" and completed["sent"] is completed["executed"] is False
        assert approve(owner, draft["id"]).json() == completed
        assert len(upstream.calls) == 3 and all(call.request.method == "GET" for call in upstream.calls)
