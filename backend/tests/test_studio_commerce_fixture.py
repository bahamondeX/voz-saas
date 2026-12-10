# ruff: noqa: F811
import json
import time
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from sqlalchemy import select
from test_platform import account, env, headers  # noqa: F401

from voz import studio_crm_note_fixture as fixture
from voz.config import settings
from voz.db import Operation
from voz.main import app


@pytest.mark.parametrize("provider", ["woocommerce", "shopify"])
def test_order_notes_isolated_by_store_action_and_tenant(provider, env, monkeypatch):
    with env() as db:
        assert db.get_bind().dialect.name == "postgresql"
    alice, bob = account(), account("another@example.com")
    a, b = (c.get("/api/v1/state").json()["workspaceId"] for c in (alice, bob))
    root = fixture.PREFIX + "/" + provider

    def post(c, path, **body):
        return c.post(root + path, headers=headers(c), json=body)

    assert post(alice, "/search", query="SKU-FILTRO").status_code == 404
    expiry = int(time.time()) + 300
    grants = {w: {"account": shop, "role": "agent", "revision": "g1", "expiresAt": expiry,
                  "read": [723, 724] if w == a else [723], "note": [723, 729]}
              for w, shop in [(a, "taller"), (b, "recepcion")]}
    monkeypatch.setattr(settings(), f"studio_{provider}_fixture", True)
    monkeypatch.setattr(settings(), f"studio_{provider}_fixture_grants", json.dumps(grants))
    candidate, = post(alice, "/search", query="SKU-FILTRO").json()["results"]
    assert candidate["store"] == "taller" and candidate["id"] == 723
    assert post(alice, "/search", query="SKU-OCULTO").json() == {"results": []}
    assert post(bob, "/choose", ticket=candidate["ticket"]).status_code == 409
    choice = post(alice, "/choose", ticket=candidate["ticket"]).json()
    draft = {"ticket": choice["ticket"], "revision": choice["revision"], "text": "Revisar accesorio de prueba"}
    assert post(alice, "/review", **draft).status_code == 403
    monkeypatch.setattr(settings(), f"studio_{provider}_fixture_note", True)
    readonly, = post(alice, "/search", query="SKU-CORREA").json()["results"]
    readonly = post(alice, "/choose", ticket=readonly["ticket"]).json()
    assert not readonly["canNote"]
    assert post(alice, "/review", **(draft | {"ticket": readonly["ticket"]})).status_code == 403
    assert post(alice, "/review", **draft, customer_note=True).status_code == 422

    def review():
        return post(alice, "/review", **draft).json()

    def send(plan, action="confirm", c=alice):
        body = {"confirm": True, "digest": plan["digest"]} if action == "confirm" else {}
        return post(c, f"/reviews/{plan['operationId']}/{action}", **body)

    requests = []

    def response(request):
        requests.append(request)
        body = json.loads(request.content)
        assert body == {"note": draft["text"], "customer_note": False}
        return httpx.Response(201, json={"id": 594, **body})

    monkeypatch.setitem(app.dependency_overrides, fixture.woo_transport, lambda: httpx.MockTransport(response))
    cancelled = review()
    assert send(cancelled, "cancel").json()["status"] == "cancelled"
    assert send(cancelled).status_code == 409
    revoked = review()
    monkeypatch.setattr(settings(), f"studio_{provider}_fixture_grants", "{}")
    assert send(revoked).status_code == 409
    monkeypatch.setattr(settings(), f"studio_{provider}_fixture_grants", json.dumps(grants))
    plan = review()
    stale = review()
    assert send(plan, c=bob).status_code == 404
    with ThreadPoolExecutor(2) as pool:
        assert sorted(r.status_code for r in pool.map(send, [plan, plan])) == [200, 409]
    assert send(stale).status_code == 409
    url = root + f"/reviews/{plan['operationId']}"
    receipt = alice.get(url).json()
    assert set(receipt) == {"fixture", "operationId", "digest", "recordedAt", "status"}
    assert bob.get(url).status_code == 404
    with env() as db:
        assert len(db.scalars(select(Operation).where(Operation.kind == f"{provider}-fixture-copy")).all()) == 1
    if provider == "shopify":
        assert plan["action"] == "save-internal-draft" and requests == []
        return
    request, = requests
    assert request.method == "POST" and request.url.path == "/wp-json/wc/v3/orders/723/notes"
    assert not request.url.query and "authorization" not in request.headers

    fresh = post(alice, "/choose", ticket=candidate["ticket"]).json()
    draft["revision"] = fresh["revision"]
    uncertain = review()

    def fail(request):
        requests.append(request)
        raise httpx.ReadTimeout("fixture")

    monkeypatch.setitem(app.dependency_overrides, fixture.woo_transport, lambda: httpx.MockTransport(fail))
    assert send(uncertain).status_code == 502
    assert send(uncertain).status_code == 409
    assert alice.get(root + f"/reviews/{uncertain['operationId']}").json()["status"] == "uncertain"
    assert post(alice, "/choose", ticket=candidate["ticket"]).json()["revision"] == fresh["revision"]
    assert len(requests) == 2
