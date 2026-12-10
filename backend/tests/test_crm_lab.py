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


@pytest.mark.parametrize(("provider", "scenario"), [
    (provider, scenario)
    for provider in ("Salesforce", "Pipedrive", "Intercom", "Freshdesk")
    for scenario in ("ready", "wrong-resource", "revoked", "changed-destination", "rotated")
] + [("Pipedrive", "partial-page"), ("Pipedrive", "ambiguous"),
     ("Freshdesk", "role-denied"), ("Intercom", "role-denied"),
     *[(connector, mode) for connector in ("Salesforce", "Pipedrive")
       for mode in ("expired-read", "changed-scope", "account-fields")]])
def test_scoped_provider_contract(env, provider, scenario):
    with env() as db:
        if db.get_bind().dialect.name != "postgresql":
            pytest.skip("Requires disposable PostgreSQL.")
    owner, foreign = account(), account("outside-config@example.com")
    config = setup_lab(owner, provider)
    valid = scenario != "wrong-resource"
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
            item = {"item": {"id": LEAD if valid else str(UUID(int=2)), "type": "lead", "title": REF}}
            mock.get(
                "https://voz-lab.pipedrive.com/api/v2/leads/search",
                params={"term": REF, "fields": "title", "exact_match": "true", "limit": 2},
            ).respond(json={"success": True, "data": {"items": [item, item] if scenario == "ambiguous" else [item]},
                            "additional_data": {"next_cursor": "do-not-follow"} if scenario == "partial-page" else {}})
        elif provider == "Intercom":
            mock.get("https://api.intercom.io/contacts/" + CONTACT).respond(
                json={"type": "contact", "id": CONTACT, "external_id": REF, "workspace_id": "vozlab123"}
            )
            mock.get("https://api.intercom.io/conversations/45").respond(
                403 if scenario == "role-denied" else 200,
                json={
                    "type": "conversation",
                    "id": "45",
                    "contacts": {"contacts": [{"id": CONTACT if valid else "foreign"}]},
                    "state": "open",
                }
            )
        else:
            mock.get("https://voz-lab.freshdesk.com/api/v2/tickets/47").respond(
                403 if scenario == "role-denied" else 200,
                json={"id": 47, "subject": REF, "status": 2 if valid else 5, "description": "private content"}
            )
        assert read(foreign, provider, "sandbox").status_code == 409
        assert not mock.calls
        r = read(owner, provider, "sandbox")
        result = r.json()
        assert (result["status"] == "done") == (valid and scenario not in {"partial-page", "ambiguous", "role-denied"})
        assert set(result) == {"id", "status", "provider", "mode", "case", "origin", "outcome"}
        assert all(secret not in r.text for secret in ("private content", "lab-fixture", "do-not-follow", CONTACT, LEAD))
        assert all(call.request.method == "GET" for call in mock.calls)
        count = len(mock.calls)
        assert prepare(foreign, result["id"]).status_code == 409
        if scenario in {"wrong-resource", "partial-page", "ambiguous", "role-denied"}:
            assert prepare(owner, result["id"]).status_code == 409
        else:
            draft = (
                owner.post(
                    BASE + "/" + result["id"] + "/prepare",
                    headers=headers(owner),
                    json={"owner": "foreign-owner", "sendEmail": True, "record": "foreign-record"},
                )
                if scenario == "account-fields" else prepare(owner, result["id"])
            )
            assert draft.status_code == 201
            body = draft.json()
            assert body["origin"] == "Borrador local" and body["sent"] is body["executed"] is False
            assert body["read_outcome"] == result["outcome"] and len(body["changes"]) == len(CHANGES[provider])
            assert prepare(owner, result["id"]).json() == body
            assert owner.post(BASE + "/" + body["id"] + "/execute", headers=headers(owner)).status_code in {404, 405}
            if scenario == "revoked":
                del config[provider.lower()]
            elif scenario == "changed-destination":
                field, value = {
                    "Salesforce": ("account", "001000000000002"), "Pipedrive": ("lead", str(UUID(int=2))),
                    "Intercom": ("conversation", "46"), "Freshdesk": ("ticket", 48),
                }[provider]
                config[provider.lower()][field] = value
            elif scenario == "rotated":
                config[provider.lower()]["token"] = "replacement-synthetic-grant"
            elif scenario == "expired-read":
                with env() as db:
                    db.get(Operation, result["id"]).expires = int(time.time()) - 1
                    db.commit()
            elif scenario == "changed-scope":
                config[provider.lower()]["scopes"].append("fixture-extra-scope")
            elif scenario == "account-fields":
                expected = {
                    "Salesforce": ("Oportunidad", "Proponer la etapa de cualificación"),
                    "Pipedrive": ("Negocio relacionado", "Proponer el movimiento a cualificación tras verificar su vinculación"),
                }
                target, proposal = expected[provider]
                assert {"target": target, "proposal": proposal} in body["changes"]
                for action in ("approve", "cancel", "execute"):
                    assert owner.post(BASE + "/" + body["id"] + "/" + action,
                                      headers=headers(owner)).status_code in {404, 405}
                assert "foreign-owner" not in draft.text and "foreign-record" not in draft.text
            if scenario not in {"ready", "account-fields"}:
                settings().acceptance_crm_json = SecretStr(json.dumps(config))
                assert prepare(owner, result["id"]).status_code == 409
        assert len(mock.calls) == count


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


@pytest.mark.parametrize("scenario", ["success", "empty-cursor", "repeated", "changed", "revoked", "page-limit"])
def test_notion_paged_context_is_cited_only_after_review_of_same_grant(env, scenario):
    owner, foreign = account(), account("another-notion-workspace@example.com")
    workspace = setup_lab(owner)["workspace"]
    root, parent, fragment, nested = (str(UUID(int=i)) for i in range(10, 14))
    settings().acceptance_crm_json = SecretStr(json.dumps({
        "workspace": workspace, "reference": REF,
        "notion": {"page": root, "parent": parent, "scopes": ["read_content"], "token": "lab-fixture"},
    }))
    page = {
        "object": "page", "id": root, "parent": {"page_id": parent}, "in_trash": False,
        "last_edited_time": "2026-12-10T00:00:00Z",
        "properties": {"Name": {"type": "title", "title": [{"plain_text": REF}]}},
    }
    fact = {
        "type": "paragraph", "id": fragment,
        "paragraph": {"rich_text": [{
            "plain_text": REF + " · Revisar el inventario antes de confirmar la solicitud.",
            "href": "https://outside.invalid/pasted-link",
            "text": {"link": {"url": "https://outside.invalid/pasted-link"}},
        }]},
    }
    provider = "https://api.notion.com/v1"
    cursors = []

    def block_response(request):
        assert request.headers["Notion-Version"] == "2026-03-11"
        assert request.url.params["page_size"] == "20"
        cursors.append(request.url.params.get("start_cursor"))
        if len(cursors) == 1:
            return httpx.Response(200, json={
                "results": [{"type": "child_page", "id": nested, "has_children": True,
                             "child_page": {"title": "Never follow"}}, fact] if scenario != "success" else [],
                "has_more": True, "next_cursor": "" if scenario == "empty-cursor" else "page-2",
            })
        if scenario == "success":
            return httpx.Response(200, json={"results": [fact], "has_more": False, "next_cursor": None})
        cursor = "page-2" if scenario == "repeated" else f"page-{len(cursors) + 1}"
        return httpx.Response(200, json={"results": [], "has_more": True, "next_cursor": cursor})

    with respx.mock(assert_all_mocked=True, assert_all_called=False) as mock:
        page_route = mock.get(f"{provider}/pages/{root}").respond(json=page)
        if scenario == "changed":
            page_route.side_effect = [httpx.Response(200, json=page),
                                      httpx.Response(200, json={**page, "last_edited_time": "2026-12-10T00:01:00Z"})]
        if scenario == "revoked":
            page_route.side_effect = [httpx.Response(200, json=page), httpx.Response(403, json={})]
        mock.get(f"{provider}/blocks/{root}/children").mock(side_effect=block_response)
        assert read(foreign, "Notion", "sandbox").status_code == 409
        assert not mock.calls
        response = read(owner, "Notion", "sandbox").json()
        for call in mock.calls:
            assert call.request.method == "GET" and str(call.request.url).split("?")[0].endswith(
                (f"/pages/{root}", f"/blocks/{root}/children"))
            assert call.request.headers["Notion-Version"] == "2026-03-11"
        assert len(cursors) <= 4
        if scenario == "success":
            assert cursors == [None, "page-2"]
            assert response["status"] == "done"
            assert response["outcome"].endswith(" · bloque " + fragment)
            assert nested not in response["outcome"] and "notion_grant" not in response
            assert "outside.invalid" not in response["outcome"]
            draft = prepare(owner, response["id"]).json()
            assert draft["read_outcome"] == response["outcome"] and not draft["executed"]
            assert draft["changes"] == [
                {"target": "Página seleccionada", "proposal": "Añadir una nota de llamada sobre la revisión de inventario."},
                {"target": "Registro del caso", "proposal": "Proponer la actualización del estado a seguimiento pendiente."},
            ]
            assert draft["status"] == "pending_approval" and not draft["sent"]
            calls = len(mock.calls)
            assert prepare(owner, response["id"]).json() == draft
            revised = json.loads(settings().acceptance_crm_json.get_secret_value())
            revised["notion"]["page"] = str(UUID(int=19))
            settings().acceptance_crm_json = SecretStr(json.dumps(revised))
            assert prepare(owner, response["id"]).status_code == 409
            assert len(mock.calls) == calls
            assert prepare(foreign, response["id"]).status_code == 409
            settings().acceptance_crm_json = SecretStr(json.dumps({"workspace": workspace, "reference": REF}))
            assert prepare(owner, response["id"]).status_code == 409
        else:
            assert response["status"] == "blocked"
            assert fragment not in response["outcome"]
            assert prepare(owner, response["id"]).status_code == 409


@pytest.mark.parametrize("provider", ["Asana", "Linear"])
@pytest.mark.parametrize("drift", ["target", "scope"])
def test_project_support_reads_and_prepares_against_exact_resource(env, provider, drift):
    owner, other = account(), account("outside-project@example.com")
    config = setup_lab(owner)
    team, organization = str(UUID(int=12)), str(UUID(int=15))
    config[provider.lower()] = (
        {"project": "600", "task": "601", "scopes": ["projects:read", "tasks:read"], "token": "fixture-project"}
        if provider == "Asana" else
        {"team": team, "organization": organization, "scopes": ["read"], "token": "fixture-linear"}
    )
    settings().acceptance_crm_json = SecretStr(json.dumps(config))

    def linear_response(req):
        request = json.loads(req.content)
        assert request["variables"] == {"team": team, "title": REF}
        assert request["query"].strip().startswith("query") and "mutation" not in request["query"]
        return httpx.Response(200, json={"data": {
            "organization": {"id": organization},
            "issues": {"nodes": [{"title": REF, "team": {"id": team}, "state": {"type": "started"},
                                 "description": "private project metadata"}], "pageInfo": {"hasNextPage": False}},
        }})

    with respx.mock(assert_all_mocked=True, assert_all_called=False) as upstream:
        if provider == "Asana":
            upstream.get("https://app.asana.com/api/1.0/projects/600",
                         params={"opt_fields": "name,current_status_update.status_type"}).respond(json={
                             "data": {"gid": "600", "name": REF, "current_status_update": {"status_type": "on_track"}},
                         })
            upstream.get("https://app.asana.com/api/1.0/tasks/601",
                         params={"opt_fields": "name,completed,projects.gid"}).respond(json={
                             "data": {"gid": "601", "name": REF, "completed": False,
                                      "projects": [{"gid": "600"}], "notes": "private project metadata"},
                         })
            expected = "Proyecto en plazo · tarea pendiente"
        else:
            upstream.post("https://api.linear.app/graphql").mock(side_effect=linear_response)
            expected = "Una coincidencia exacta · incidencia en curso"
        assert read(other, provider, "sandbox").status_code == 409 and not upstream.calls
        response = read(owner, provider, "sandbox")
        receipt = response.json()
        assert receipt["status"] == "done" and receipt["outcome"] == expected
        assert "private project metadata" not in response.text and "resource_grant" not in response.text
        assert prepare(other, receipt["id"]).status_code == 409
        prepared = prepare(owner, receipt["id"]).json()
        assert prepared["changes"] and prepared["sent"] is prepared["executed"] is False
        assert prepared["read_outcome"] == expected and prepared["status"] == "pending_approval"
        assert owner.post(BASE + "/" + prepared["id"] + "/execute", headers=headers(owner)).status_code in {404, 405}
        count = len(upstream.calls)
        current = config[provider.lower()]
        if drift == "scope":
            current["scopes"] = ["write"]
        elif provider == "Asana":
            current["project"] = "602"
        else:
            current["team"] = str(UUID(int=16))
        settings().acceptance_crm_json = SecretStr(json.dumps(config))
        assert prepare(owner, receipt["id"]).status_code == 409
        assert len(upstream.calls) == count
        if drift == "scope":
            assert read(owner, provider, "sandbox").json()["status"] == "blocked"
            assert len(upstream.calls) == count


@pytest.mark.parametrize("change", ["resource", "scope"])
def test_airtable_settings_keeps_exact_inventory_and_request_for_local_drafts(env, change):
    owner, outsider = account(), account("outside-airtable@example.com")
    config = setup_lab(owner)
    base, inventory_table, requests_table = "app" + "a" * 14, "tbl" + "b" * 14, "tbl" + "c" * 14
    inventory, request = "rec" + "d" * 14, "rec" + "e" * 14
    config["airtable"] = {"base": base, "inventory_table": inventory_table, "requests_table": requests_table,
                          "inventory": inventory, "request": request, "token": "airtable-fixture",
                          "scopes": ["data.records:read"]}
    settings().acceptance_crm_json = SecretStr(json.dumps(config))
    root = f"https://api.airtable.com/v0/{base}"
    with respx.mock(assert_all_mocked=True, assert_all_called=False) as upstream:
        stock = upstream.get(f"{root}/{inventory_table}/{inventory}").respond(json={
            "id": inventory, "fields": {"Reference": REF, "Units": 12, "Private": "Fixture hidden column"},
        })
        order = upstream.get(f"{root}/{requests_table}/{request}").respond(json={
            "id": request, "fields": {"Reference": REF, "Inventory": [inventory], "Status": "Open"},
        })
        assert read(outsider, "Airtable", "sandbox").status_code == 409 and not upstream.calls
        verified = read(owner, "Airtable", "sandbox").json()
        assert verified["status"] == "done" and verified["outcome"] == "Inventario: 12 unidades · solicitud abierta"
        assert "Fixture hidden column" not in json.dumps(verified)
        assert stock.call_count == order.call_count == 1
        assert prepare(outsider, verified["id"]).status_code == 409
        proposal = prepare(owner, verified["id"]).json()
        assert proposal["status"] == "pending_approval" and proposal["sent"] is proposal["executed"] is False
        assert [item["target"] for item in proposal["changes"]] == ["Tabla de solicitudes del caso", "Solicitud consultada"]
        if change == "resource":
            config["airtable"]["request"] = "rec" + "f" * 14
        else:
            config["airtable"]["scopes"] = ["data.records:write"]
        settings().acceptance_crm_json = SecretStr(json.dumps(config))
        assert prepare(owner, verified["id"]).status_code == 409
        if change == "scope":
            assert read(owner, "Airtable", "sandbox").json()["status"] == "blocked"
        assert stock.call_count == order.call_count == 1


@pytest.mark.parametrize("drift", ["order", "scope"])
def test_woocommerce_support_draft_is_bound_to_the_verified_order_and_sku(env, drift):
    owner, outsider = account(), account("outside-woo-support@example.com")
    config = setup_lab(owner)
    host = "voz-lab-support.wordpress.com"
    root = f"https://{host}/wp-json/wc/v3"
    config["woocommerce"] = {"store": host, "order": 41, "product": 42, "key": "ck_" + "a" * 40,
                             "token": "cs_fixture", "scopes": ["read"]}
    settings().acceptance_crm_json = SecretStr(json.dumps(config))
    with respx.mock(assert_all_mocked=True, assert_all_called=False) as upstream:
        order = upstream.get(root + "/orders/41").respond(json={
            "id": 41, "status": "processing", "line_items": [{"product_id": 42}],
            "meta_data": [{"key": "voz_lab_case", "value": REF}],
            "billing": {"email": "private-field@example.com"},
        })
        product = upstream.get(root + "/products/42").respond(json={"id": 42, "sku": REF, "stock_quantity": 8})
        assert read(outsider, "WooCommerce", "sandbox").status_code == 409 and not upstream.calls
        verified = read(owner, "WooCommerce", "sandbox").json()
        assert verified["status"] == "done"
        assert verified["outcome"] == "Pedido en proceso · stock de la referencia: 8 unidades"
        assert "private-field" not in json.dumps(verified)
        assert order.call_count == product.call_count == 1
        assert prepare(outsider, verified["id"]).status_code == 409
        draft = prepare(owner, verified["id"]).json()
        assert draft["changes"] == [{"target": "Pedido y SKU del caso",
                                    "proposal": "Proponer una incidencia y revisión para cambio o devolución."}]
        assert draft["status"] == "pending_approval" and draft["executed"] is draft["sent"] is False
        assert prepare(owner, verified["id"]).json() == draft
        if drift == "order":
            config["woocommerce"]["order"] = 43
        else:
            config["woocommerce"]["scopes"] = ["write"]
        settings().acceptance_crm_json = SecretStr(json.dumps(config))
        assert prepare(owner, verified["id"]).status_code == 409
        if drift == "scope":
            assert read(owner, "WooCommerce", "sandbox").json()["status"] == "blocked"
        assert order.call_count == product.call_count == 1


def test_calendly_settings_reviews_only_pinned_event_and_grant_window(env):
    owner, outsider = account(), account("outside-calendly-review@example.com")
    config = setup_lab(owner)
    event, kind = str(UUID(int=31)), str(UUID(int=32))
    root = "https://api.calendly.com"
    event_uri, kind_uri = f"{root}/scheduled_events/{event}", f"{root}/event_types/{kind}"
    config["calendly"] = {"event": event, "event_type": kind, "token": "calendly-fixture",
                          "scopes": ["scheduled_events:read", "event_types:read"], "start": "2026-12-11T09:00:00-05:00"}
    settings().acceptance_crm_json = SecretStr(json.dumps(config))
    with respx.mock(assert_all_mocked=True, assert_all_called=False) as upstream:
        upstream.get(kind_uri).respond(json={"resource": {"uri": kind_uri, "name": REF, "secret": True}})
        upstream.get(event_uri).respond(json={"resource": {
            "uri": event_uri, "name": REF, "status": "active", "event_type": kind_uri,
            "start_time": "2026-12-11T14:00:00Z", "invitees": ["private-fixture"],
        }})
        slots = upstream.get(root + "/event_type_available_times").respond(json={
            "collection": [{"status": "available", "start_time": "2026-12-11T15:00:00Z"}],
        })
        assert read(outsider, "Calendly", "sandbox").status_code == 409 and not upstream.calls
        verified = read(owner, "Calendly", "sandbox").json()
        assert verified["status"] == "done"
        assert verified["outcome"] == (
            "Cita activa · próximo horario disponible: 2026-12-11 15:00 UTC · inicio de la cita: 2026-12-11 14:00 UTC"
        )
        assert "private-fixture" not in json.dumps(verified)
        assert dict(slots.calls.last.request.url.params) == {
            "event_type": kind_uri, "start_time": "2026-12-11T14:00:00+00:00", "end_time": "2026-12-12T14:00:00+00:00",
        }
        draft = prepare(owner, verified["id"]).json()
        assert draft["status"] == "pending_approval" and draft["sent"] is draft["executed"] is False
        assert [item["target"] for item in draft["changes"]] == ["Horario del tipo de evento consultado", "Cita del caso"]
        count = len(upstream.calls)
        config["calendly"]["scopes"] = ["scheduled_events:read"]
        settings().acceptance_crm_json = SecretStr(json.dumps(config))
        assert prepare(owner, verified["id"]).status_code == 409
        assert read(owner, "Calendly", "sandbox").json()["status"] == "blocked"
        assert len(upstream.calls) == count
        config["calendly"]["scopes"] = ["scheduled_events:read", "event_types:read"]
        config["calendly"]["start"] = "2026-12-12T14:00:00Z"
        settings().acceptance_crm_json = SecretStr(json.dumps(config))
        assert prepare(owner, verified["id"]).status_code == 409
        assert read(owner, "Calendly", "sandbox").json()["status"] == "blocked"
        assert slots.call_count == 2


@pytest.mark.parametrize("provider", ["DocuSign", "Zoom"])
def test_settings_document_and_meeting_drafts_require_exact_current_grant(env, provider):
    owner, outsider = account(), account("outside-review-target@example.com")
    config = setup_lab(owner)
    scopes, field, replacement = ["signature"], "template", str(UUID(int=44))
    account_id, envelope, template = (str(UUID(int=n)) for n in (41, 42, 43))
    root = f"https://demo.docusign.net/restapi/v2.1/accounts/{account_id}"
    if provider == "DocuSign":
        settings_fields = {"account": account_id, "envelope": envelope, "template": template}
        routes = [(root + f"/envelopes/{envelope}", {
            "envelopeId": envelope, "emailSubject": REF, "status": "created", "recipients": ["private-fixture"],
        }), (root + f"/templates/{template}", {"templateId": template, "name": REF})]
        expected, selected = "Sobre en borrador · plantilla de laboratorio verificada", "Plantilla del caso"
    else:
        scopes, field, replacement = ["meeting:read:meeting"], "host", "another-host"
        settings_fields = {"meeting": "123456789", "host": "fixture-host"}
        routes = [("https://api.zoom.us/v2/meetings/123456789", {
            "id": 123456789, "host_id": "fixture-host", "topic": REF, "type": 2, "status": "waiting", "duration": 15,
            "join_url": "https://example.invalid/private-fixture",
        })]
        expected, selected = "Reunión programada · en espera · 15 min", "Reunión del caso"
    grant = {"token": "resource-fixture", "scopes": scopes, **settings_fields}
    config[provider.lower()] = grant
    settings().acceptance_crm_json = SecretStr(json.dumps(config))

    with respx.mock(assert_all_mocked=True, assert_all_called=False) as upstream:
        for endpoint, data in routes:
            upstream.get(endpoint).respond(json=data)
        assert read(outsider, provider, "sandbox").status_code == 409 and not upstream.calls
        observed = read(owner, provider, "sandbox").json()
        assert observed["status"] == "done" and observed["outcome"] == expected
        assert "private-fixture" not in json.dumps(observed)
        assert len(upstream.calls) == len(routes)
        draft = prepare(owner, observed["id"]).json()
        assert draft["status"] == "pending_approval" and draft["sent"] is draft["executed"] is False
        assert [item["target"] for item in draft["changes"]] == [selected]
        assert prepare(outsider, observed["id"]).status_code == 409
        original = grant[field]
        grant[field] = replacement
        settings().acceptance_crm_json = SecretStr(json.dumps(config))
        assert prepare(owner, observed["id"]).status_code == 409
        grant[field], grant["scopes"] = original, []
        settings().acceptance_crm_json = SecretStr(json.dumps(config))
        assert prepare(owner, observed["id"]).status_code == 409
        assert read(owner, provider, "sandbox").json()["status"] == "blocked"
        assert len(upstream.calls) == len(routes)


def test_quickbooks_settings_binds_followup_to_exact_synthetic_invoice(env):
    owner, outsider = account(), account("outside-invoice-review@example.com")
    config = setup_lab(owner)
    grant = {"realm": "41", "invoice": "42", "token": "accounting-fixture",
             "scopes": ["com.intuit.quickbooks.accounting"]}
    config["quickbooks_online"] = grant
    settings().acceptance_crm_json = SecretStr(json.dumps(config))
    endpoint = "https://sandbox-quickbooks.api.intuit.com/v3/company/41/invoice/42"
    with respx.mock(assert_all_mocked=True, assert_all_called=False) as upstream:
        invoice = upstream.get(endpoint).respond(json={"Invoice": {
            "Id": "42", "DocNumber": REF, "CurrencyRef": {"value": "USD"}, "TotalAmt": 80, "Balance": 25,
            "BillEmail": {"Address": "private-fixture@example.com"},
        }})
        assert read(outsider, "QuickBooks Online", "sandbox").status_code == 409 and not invoice.called
        source = read(owner, "QuickBooks Online", "sandbox").json()
        assert source["status"] == "done" and source["outcome"] == "Factura USD 80.00 · saldo USD 25.00"
        assert "private-fixture" not in json.dumps(source)
        proposal = prepare(owner, source["id"]).json()
        assert proposal["status"] == "pending_approval" and proposal["sent"] is proposal["executed"] is False
        assert proposal["changes"] == [{
            "target": "Factura del caso", "proposal": "Preparar el seguimiento del saldo consultado para revisión por cobranza.",
        }]
        assert prepare(outsider, source["id"]).status_code == 409
        grant["invoice"] = "43"
        settings().acceptance_crm_json = SecretStr(json.dumps(config))
        assert prepare(owner, source["id"]).status_code == 409
        grant.update(invoice="42", scopes=[])
        settings().acceptance_crm_json = SecretStr(json.dumps(config))
        assert prepare(owner, source["id"]).status_code == 409
        assert read(owner, "QuickBooks Online", "sandbox").json()["status"] == "blocked"
        assert invoice.call_count == 1


def test_telegram_settings_binds_local_notification_to_the_current_callback(env):
    owner, outsider = account(), account("outside-telegram-review@example.com")
    config = setup_lab(owner)
    grant = {"token": "123456:" + "a" * 32, "scopes": ["callback_query"], "chat_id": 10, "message_id": 20, "actor_id": 30}
    config["telegram"] = grant
    settings().acceptance_crm_json = SecretStr(json.dumps(config))
    callback = {"id": "fixture", "from": {"id": 30}, "message": {"chat": {"id": 10}, "message_id": 20}, "data": "ack:" + REF}
    with patch("voz.catalog_agenda.telegram_updates", return_value={
        "ok": True, "result": [{"callback_query": callback}],
    }) as fetch, patch.object(httpx.AsyncClient, "send", side_effect=AssertionError("Unexpected Telegram HTTP")):
        source = read(owner, "Telegram", "sandbox").json()
        assert source["status"] == "done" and source["outcome"] == "Solicitud reconocida mediante el botón de Telegram"
        assert prepare(outsider, source["id"]).status_code == 409
        proposal = prepare(owner, source["id"]).json()
        assert proposal["status"] == "pending_approval" and proposal["executed"] is proposal["sent"] is False
        assert prepare(owner, source["id"]).json() == proposal
        grant["chat_id"] = 11
        settings().acceptance_crm_json = SecretStr(json.dumps(config))
        assert prepare(owner, source["id"]).status_code == 409
        grant.update(chat_id=10, scopes=[])
        settings().acceptance_crm_json = SecretStr(json.dumps(config))
        assert prepare(owner, source["id"]).status_code == 409
        assert read(owner, "Telegram", "sandbox").json()["status"] == "blocked"
        fetch.assert_called_once()
