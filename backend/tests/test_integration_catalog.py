import json
from unittest.mock import AsyncMock

from test_b2b_lab import enable
from test_platform import account, env, headers  # noqa: F401

from voz import integration_catalog
from voz.db import Operation
from voz.security import unseal

BASE = "/api/v1/studio/integrations"


def test_verified_scope_and_local_agent_assignment(env, monkeypatch):  # noqa: F811
    owner, outsider = account(), account("other-integration-catalog@example.com")
    enable(owner)
    transport = AsyncMock(return_value={"status": "Completada", "outcome": "Encontrado"})
    monkeypatch.setattr(integration_catalog.b2b_lab, "read_one", transport)
    catalog = owner.get(BASE).json()
    assert len(catalog["apps"]) == 23
    upcoming = {item[0] for item in catalog["upcoming"]}
    assert len(catalog["upcoming"]) == len(upcoming) == 6
    assert upcoming == {"stripe", "telegram", "salesforce", "quickbooks-online", "docusign", "whatsapp"}
    assert upcoming.isdisjoint(app["id"] for app in catalog["apps"])
    assert "microsoft" not in {app["id"] for app in catalog["apps"]}
    assert len({app["id"] for app in catalog["apps"]}) == 23
    hubspot = next(app for app in catalog["apps"] if app["id"] == "hubspot")
    selection = {"workspace": catalog["workspace"], "resource": hubspot["resources"][0]["id"]}
    assert not hubspot["connected"]
    path = BASE + "/hubspot"
    assert outsider.post(path + "/verify", headers=headers(outsider), json=selection).status_code == 409
    assert (
        owner.post(
            path + "/verify", headers=headers(owner), json={**selection, "resource": "otro"}
        ).status_code
        == 409
    )
    assert owner.post(BASE + "/stripe/verify", headers=headers(owner), json=selection).status_code == 404
    invalid = owner.post(path + "/verify", headers=headers(owner), json={**selection, "token": "x" * 4097})
    assert invalid.status_code == 422 and "xxxxx" not in invalid.text
    transport.assert_not_called()

    token = "test-local-replacement"
    result = owner.post(path + "/verify", headers=headers(owner), json={**selection, "token": token})
    assert result.status_code == 200 and token not in result.text
    assert transport.call_args.args[1].hubspot_contacts.token.get_secret_value() == token
    assignment = {
        **selection,
        "verification": result.json()["id"],
        "agent": catalog["agent"]["id"],
        "operations": ["read"],
    }
    assert outsider.put(path + "/assignment", headers=headers(outsider), json=assignment).status_code == 409
    assert (
        owner.put(
            path + "/assignment", headers=headers(owner), json={**assignment, "operations": ["unknown"]}
        ).status_code
        == 422
    )
    saved = owner.put(path + "/assignment", headers=headers(owner), json=assignment)
    assert saved.json() == {"saved": True, "sent": False, "executed": False}
    assert transport.call_count == 1
    saved_app = next(app for app in owner.get(BASE).json()["apps"] if app["id"] == "hubspot")
    assert saved_app["connected"] and saved_app["selected"] == ["read"]
    with env() as db:
        row = db.get(
            Operation,
            integration_catalog.local_key(catalog["workspace"], "hubspot", integration_catalog.CREDENTIAL),
        )
        assert token not in row.data and unseal(row.data)["token"] == token
        draft = db.get(
            Operation,
            integration_catalog.local_key(catalog["workspace"], "hubspot", integration_catalog.ASSIGNMENT),
        )
        assert json.loads(draft.data)["executed"] is False


def test_slack_settings_checks_exact_channel_membership_and_local_draft(env, monkeypatch):  # noqa: F811
    import httpx
    import respx
    from pydantic import SecretStr
    from test_b2b_lab import SLACK, slack_read

    from voz.config import settings

    owner, outsider = account(), account("foreign-slack-settings@example.com")
    enable(owner)
    catalog = owner.get(BASE).json()
    slack = next(entry for entry in catalog["apps"] if entry["id"] == "slack")
    resource, = slack["resources"]
    selection = {"workspace": catalog["workspace"], "resource": resource["id"]}
    endpoint = BASE + "/slack/verify"
    with respx.mock(assert_all_called=False) as transport:
        lookup = transport.get(SLACK).mock(side_effect=slack_read)
        assert outsider.post(endpoint, headers=headers(outsider), json=selection).status_code == 409
        assert owner.post(endpoint, headers=headers(owner), json={**selection, "resource": "C012345679"}).status_code == 409
        assert not transport.calls
        for bad in ({"is_member": False}, {"is_private": True}, {"is_shared": True}, {"id": "C012345679"}):
            request = httpx.Request("GET", SLACK, params={"channel": "C012345678"},
                                    headers={"Authorization": "Bearer slack-fake-credential"})
            channel = {**slack_read(request).json()["channel"], **bad}
            lookup.respond(json={"ok": True, "channel": channel})
            assert owner.post(endpoint, headers=headers(owner), json=selection).status_code == 502
        lookup.mock(side_effect=slack_read)
        proof = owner.post(endpoint, headers=headers(owner), json=selection)
        assert proof.is_success and "secret channel name" not in proof.text
        draft = {**selection, "agent": catalog["agent"]["id"], "verification": proof.json()["id"],
                 "operations": ["read"]}
        assert owner.put(BASE + "/slack/assignment", headers=headers(owner), json=draft).json() == {
            "saved": True, "sent": False, "executed": False,
        }
        assert owner.put(BASE + "/slack/assignment", headers=headers(owner),
                         json={**draft, "operations": ["post"]}).status_code == 422
        cfg = json.loads(settings().acceptance_b2b_json.get_secret_value())
        cfg["slack"]["scopes"] = []
        monkeypatch.setattr(settings(), "acceptance_b2b_json", SecretStr(json.dumps(cfg)))
        assert owner.put(BASE + "/slack/assignment", headers=headers(owner), json=draft).status_code == 409
        assert lookup.call_count == 5 and all(call.request.method == "GET" for call in transport.calls)
