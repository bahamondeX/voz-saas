# ruff: noqa: F811
import json
import time
from unittest.mock import patch
from uuid import UUID

import httpx
import pytest
import respx
from pydantic import SecretStr
from test_platform import account, env, headers  # noqa: F401

from voz.config import settings
from voz.crm_lab import CHANGES
from voz.db import Operation

BASE = "/api/v1/studio/crm-lab"
REF = "VOZ-LAB-CRM-0001"
ACCOUNT = "001000000000001"
OPP = "006000000000001"
ORG = "00D000000000001"
LEAD = str(UUID(int=1))
CONTACT = "a" * 24
SF = "https://voz-lab.develop.my.salesforce.com/services/data/v61.0/sobjects/"


def setup_lab(owner, provider=None):
    config = {"workspace": owner.get("/api/v1/state").json()["workspaceId"], "reference": REF}
    grants = {
        "Salesforce": {
            "instance": "voz-lab.develop.my.salesforce.com",
            "org": ORG,
            "account": ACCOUNT,
            "opportunity": OPP,
            "scopes": ["api"],
        },
        "Pipedrive": {"tenant": "voz-lab", "lead": LEAD, "scopes": ["leads:read"]},
        "Intercom": {
            "app_id": "vozlab123",
            "contact": CONTACT,
            "conversation": "45",
            "scopes": ["read_contacts", "read_conversations"],
        },
        "Freshdesk": {"tenant": "voz-lab", "ticket": 47, "scopes": ["tickets:read"]},
    }
    if provider:
        config[provider.lower()] = {**grants[provider], "token": "lab-fixture"}
    settings().acceptance_environment = settings().studio_crm_lab = True
    settings().acceptance_crm_json = SecretStr(json.dumps(config))
    return config


def read(c, p, mode):
    return c.post(BASE + "/read", headers=headers(c), json={"provider": p, "mode": mode})


def prepare(c, row):
    return c.post(BASE + "/" + row + "/prepare", headers=headers(c))


@pytest.mark.parametrize("provider", ("Salesforce", "Pipedrive", "Intercom", "Freshdesk"))
def test_authenticated_drafts_and_second_workspace(env, provider):
    owner, other = account(), account("separate-crm@example.com")
    setup_lab(owner, provider)
    with patch.object(httpx.AsyncClient, "send", side_effect=AssertionError("External traffic")) as send:
        assert read(other, provider, "sandbox").status_code == 409
        result = read(owner, provider, "fixture").json()
        assert result["status"] == "done" and result["origin"] == "Simulación"
        assert prepare(other, result["id"]).status_code == 409
        draft = prepare(owner, result["id"]).json()
        assert draft["status"] == "pending_approval" and draft["origin"] == "Borrador local"
        assert draft["sent"] is draft["executed"] is False
        assert len(draft["changes"]) == len(CHANGES[provider])
        assert prepare(owner, result["id"]).json() == draft
        assert owner.post(BASE + "/" + draft["id"] + "/execute", headers=headers(owner)).status_code in {
            404,
            405,
        }
        setup_lab(owner)
        blocked = read(owner, provider, "sandbox").json()
        assert blocked["outcome"] == "Bloqueada por credencial externa"
        assert prepare(owner, blocked["id"]).status_code == 409
        assert send.call_count == 0


@pytest.mark.parametrize("provider", ("Salesforce", "Pipedrive", "Intercom", "Freshdesk"))
@pytest.mark.parametrize("valid", [True, False])
def test_scoped_provider_contract(env, provider, valid):
    owner = account()
    setup_lab(owner, provider)
    with respx.mock(assert_all_called=True) as mock:
        if provider == "Salesforce":
            mock.get(SF + "Organization/" + ORG).respond(
                json={"Id": ORG, "OrganizationType": "Developer Edition"}
            )
            mock.get(SF + "Account/" + ACCOUNT).respond(json={"Id": ACCOUNT, "Name": REF})
            mock.get(SF + "Opportunity/" + OPP).respond(
                json={"Id": OPP, "AccountId": ACCOUNT if valid else "foreign", "Name": REF, "IsClosed": False}
            )
        elif provider == "Pipedrive":
            item = {"item": {"id": LEAD, "type": "lead", "title": REF}}
            mock.get(
                "https://voz-lab.pipedrive.com/api/v2/leads/search",
                params={"term": REF, "fields": "title", "exact_match": "true", "limit": 2},
            ).respond(json={"success": True, "data": {"items": [item] if valid else [item, item]}})
        elif provider == "Intercom":
            mock.get("https://api.intercom.io/contacts/" + CONTACT).respond(
                json={"type": "contact", "id": CONTACT, "external_id": REF, "workspace_id": "vozlab123"}
            )
            mock.get("https://api.intercom.io/conversations/45").respond(
                json={
                    "type": "conversation",
                    "id": "45",
                    "contacts": {"contacts": [{"id": CONTACT if valid else "foreign"}]},
                    "state": "open",
                }
            )
        else:
            mock.get("https://voz-lab.freshdesk.com/api/v2/tickets/47").respond(
                json={"id": 47, "subject": REF, "status": 2 if valid else 5, "description": "private content"}
            )
        r = read(owner, provider, "sandbox")
        assert (r.json()["status"] == "done") == valid
        assert "private content" not in r.text and "lab-fixture" not in r.text
        assert all(call.request.method == "GET" for call in mock.calls)


def test_rejects_destination_changes_input_and_expiry(env):
    owner = account()
    config = setup_lab(owner)
    assert (
        owner.post(
            BASE + "/read",
            headers=headers(owner),
            json={"provider": "Freshdesk", "mode": "sandbox", "tenant": "other"},
        ).status_code
        == 422
    )
    result = read(owner, "Freshdesk", "fixture").json()
    config["reference"] = "VOZ-LAB-CRM-0002"
    settings().acceptance_crm_json = SecretStr(json.dumps(config))
    assert prepare(owner, result["id"]).status_code == 409
    setup_lab(owner)
    with env() as db:
        row = db.get(Operation, result["id"])
        row.expires = int(time.time()) - 1
        db.commit()
    assert prepare(owner, result["id"]).status_code == 409


@pytest.mark.parametrize("provider", ("Salesforce", "Pipedrive", "Intercom", "Freshdesk"))
def test_rejects_wider_permissions_without_egress(env, provider):
    owner = account()
    cfg = setup_lab(owner, provider)
    cfg[provider.lower()]["scopes"].append("write")
    settings().acceptance_crm_json = SecretStr(json.dumps(cfg))
    with patch.object(httpx.AsyncClient, "send", side_effect=AssertionError) as outbound:
        assert read(owner, provider, "sandbox").json()["status"] == "blocked"
        assert outbound.call_count == 0


def test_telegram_callback_stays_scoped_and_draft_is_local(env):
    owner, other = account(), account("other-telegram@example.com")
    config = setup_lab(owner)
    config["telegram"] = {
        "token": "123456:" + "a" * 32,
        "scopes": ["callback_query"],
        "chat_id": 10,
        "message_id": 20,
        "actor_id": 30,
    }
    settings().acceptance_crm_json = SecretStr(json.dumps(config))
    callback = {
        "id": "fixture",
        "from": {"id": 31},
        "message": {"chat": {"id": 10}, "message_id": 20},
        "data": "ack:" + REF,
    }
    with patch("voz.catalog_agenda.telegram_updates") as fetch:
        fetch.return_value = {"ok": True, "result": [{"callback_query": callback}]}
        assert read(other, "Telegram", "sandbox").status_code == 409
        fetch.assert_not_called()
        assert read(owner, "Telegram", "sandbox").json()["status"] == "blocked"
        callback["from"]["id"] = 30
        result = read(owner, "Telegram", "sandbox").json()
        assert result["status"] == "done" and result["origin"] == "Proveedor real"
        assert config["telegram"]["token"] not in json.dumps(result)
        assert prepare(other, result["id"]).status_code == 409
        draft = prepare(owner, result["id"]).json()
        assert draft["status"] == "pending_approval"
        assert draft["sent"] is draft["executed"] is False
        assert fetch.call_count == 2
