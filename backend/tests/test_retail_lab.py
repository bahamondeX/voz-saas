# ruff: noqa: F811
import json
import time
from unittest.mock import patch

import httpx
import pytest
import respx
from pydantic import SecretStr
from test_platform import account, env, headers  # noqa: F401

from voz.config import settings
from voz.db import Operation

ROOT = "/api/v1/studio/retail-lab"
proof = "private-synthetic-proof-for-one-client"
shop = "voz-lab-fixture.myshopify.com"
order = "gid://shopify/Order/123"
case = "VOZ-LAB-123456"


def setup_lab(c):
    s = settings()
    s.studio_retail_lab = s.acceptance_environment = True
    config = {
        "workspace": c.get("/api/v1/state").json()["workspaceId"],
        "shopify": {
            "shop": shop,
            "token": "synthetic-shop",
            "identity_proof": proof,
            "proof_expires": int(time.time()) + 300,
            "order": order,
            "subject_tag": case,
        },
        "stripe": {"token": "rk_test_fixture", "invoice": "in_lab123", "payment": "pi_lab123", "case": case},
    }
    s.acceptance_retail_json = SecretStr(json.dumps(config))
    return config


def read(c, p, mode, code=None):
    return c.post(ROOT + "/read", headers=headers(c), json={"provider": p, "mode": mode, "proof": code})


def post(c, path):
    return c.post(ROOT + "/" + path, headers=headers(c))


def test_fixture_walk_and_isolation(env):
    owner, other = account(), account("other-retail@example.com")
    setup_lab(owner)
    with patch.object(httpx.AsyncClient, "send", side_effect=AssertionError) as outbound:
        for provider in ("Shopify", "Stripe", "WhatsApp"):
            assert read(other, provider, "sandbox", proof).status_code == 409
            assert read(other, provider, "fixture").status_code == 409
            result = read(owner, provider, "fixture", "CLIENTE-DEMO").json()
            assert result["status"] == "done" and result["origin"] == "Simulación"
            path = result["id"] + "/prepare"
            assert post(other, path).status_code == 409
            draft = post(owner, path).json()
            assert draft == post(owner, path).json()
            assert draft["status"] == "pending_approval" and draft["sent"] is draft["executed"] is False
            assert post(owner, draft["id"] + "/execute").status_code in {404, 405}
        for mode in ("fixture", "sandbox"):
            bad = read(owner, "Shopify", mode, "bad").json()
            assert bad["status"] == "blocked" and post(owner, bad["id"] + "/prepare").status_code == 409
        unavailable = read(owner, "WhatsApp", "sandbox").json()
        assert unavailable["status"] == "blocked"
        path = unavailable["id"] + "/prepare"
        assert post(other, path).status_code == 409
        draft = post(owner, path).json()
        assert draft["origin"] == "Borrador local"
        assert draft["sent"] is False and draft["status"] == "pending_approval"
        assert post(owner, path).json() == draft
        assert outbound.call_count == 0


@pytest.mark.parametrize(
    "development,test_order,tag,allowed",
    [
        (False, True, case, False),
        (True, False, case, False),
        (True, True, "foreign", False),
        (True, True, case, True),
    ],
)
def test_shopify_dev_store_and_subject(env, development, test_order, tag, allowed):
    c = account()
    setup_lab(c)

    def respond(req):
        assert req.headers["X-Shopify-Access-Token"] == "synthetic-shop"
        payload = json.loads(req.content)
        assert "mutation" not in payload["query"]
        if "currentAppInstallation" in payload["query"]:
            return httpx.Response(
                200,
                json={
                    "data": {
                        "shop": {"myshopifyDomain": shop, "plan": {"partnerDevelopment": development}},
                        "currentAppInstallation": {"accessScopes": [{"handle": "read_orders"}]},
                    }
                },
            )
        assert payload["variables"] == {"id": order}
        return httpx.Response(
            200,
            json={
                "data": {
                    "order": {
                        "id": order,
                        "test": test_order,
                        "tags": [tag],
                        "displayFulfillmentStatus": "FULFILLED",
                    }
                }
            },
        )

    with respx.mock as mock:
        route = mock.post(f"https://{shop}/admin/api/2026-10/graphql.json").mock(side_effect=respond)
        res = read(c, "Shopify", "sandbox", proof).json()
        assert route.call_count == (2 if development else 1)
        assert (res["status"] == "done") == allowed
        assert ("enviado" in res["outcome"]) == allowed


def test_retired_provider_receipt_cannot_prepare(env):
    client = account()
    setup_lab(client)
    source = read(client, "WhatsApp", "fixture").json()
    with env() as db:
        row = db.get(Operation, source["id"])
        payload = json.loads(row.data)
        row.data = json.dumps({**payload, "provider": "Retired"})
        db.commit()
    assert post(client, source["id"] + "/prepare").status_code == 409


@pytest.mark.parametrize(
    "token,live,case_matches,allowed",
    [
        ("rk_live_fixture", False, True, False),
        ("rk_test_fixture", True, True, False),
        ("rk_test_fixture", False, False, False),
        ("rk_test_fixture", False, True, True),
    ],
)
def test_stripe_test_only(env, token, live, case_matches, allowed):
    c = account()
    cfg = setup_lab(c)
    cfg["stripe"]["token"] = token
    settings().acceptance_retail_json = SecretStr(json.dumps(cfg))
    with respx.mock(assert_all_called=False) as mock:
        for path, kind, ref, status in [
            ("invoices", "invoice", "in_lab123", "open"),
            ("payment_intents", "payment_intent", "pi_lab123", "requires_confirmation"),
        ]:
            mock.get(f"https://api.stripe.com/v1/{path}/{ref}").respond(
                200,
                json={
                    "id": ref,
                    "object": kind,
                    "livemode": live,
                    "metadata": {"voz_lab_case": case if case_matches else "LAB-OTHER"},
                    "status": status,
                },
            )
        result = read(c, "Stripe", "sandbox").json()
        assert (result["status"] == "done") == allowed
        preview = post(c, result["id"] + "/prepare")
        if allowed:
            assert preview.json()["outcome"] == "Revisar internamente el estado de la factura de prueba del caso."
            assert preview.json()["sent"] is preview.json()["executed"] is False
        else:
            assert preview.status_code == 409
        assert len(mock.calls) == (0 if token.startswith("rk_live") else 2 if allowed else 1)
        assert all(call.request.method == "GET" for call in mock.calls)


@pytest.mark.parametrize("changed", ["order", "proof-expired", "credential"])
def test_shopify_sandbox_order_read_binds_local_proposal_to_current_grant(env, changed):
    client, foreign = account(), account("outside-shop-review@example.com")
    config = setup_lab(client)

    def respond(request):
        data = json.loads(request.content)
        assert data["query"].startswith("query") and "mutation" not in data["query"]
        if "currentAppInstallation" in data["query"]:
            return httpx.Response(200, json={"data": {
                "shop": {"myshopifyDomain": shop, "plan": {"partnerDevelopment": True}},
                "currentAppInstallation": {"accessScopes": [{"handle": "read_orders"}]},
            }})
        assert data["variables"] == {"id": order}
        return httpx.Response(200, json={"data": {"order": {
            "id": order, "test": True, "tags": [case], "displayFulfillmentStatus": "FULFILLED",
            "email": "not-disclosed@example.test",
        }}})

    with respx.mock(assert_all_mocked=True, assert_all_called=False) as upstream:
        remote = upstream.post(f"https://{shop}/admin/api/2026-10/graphql.json").mock(side_effect=respond)
        assert read(foreign, "Shopify", "sandbox", proof).status_code == 409
        assert read(client, "Shopify", "sandbox", "incorrect-proof").json()["status"] == "blocked"
        assert not upstream.calls
        response = read(client, "Shopify", "sandbox", proof)
        receipt = response.json()
        assert receipt["status"] == "done" and receipt["outcome"] == "Pedido de prueba · enviado"
        assert all(secret not in response.text for secret in ("shopify_binding", proof, order, "not-disclosed"))
        path = receipt["id"] + "/prepare"
        local = post(client, path).json()
        assert local["status"] == "pending_approval" and local["sent"] is local["executed"] is False
        assert post(client, local["id"] + "/execute").status_code in {404, 405}
        assert len(upstream.calls) == 2

        target = config["shopify"]
        if changed == "order":
            target["order"] = "gid://shopify/Order/124"
        elif changed == "proof-expired":
            target["proof_expires"] = int(time.time()) - 1
        else:
            target["token"] = "rotated-synthetic"
        settings().acceptance_retail_json = SecretStr(json.dumps(config))
        assert post(client, path).status_code == 409
        assert remote.call_count == 2
