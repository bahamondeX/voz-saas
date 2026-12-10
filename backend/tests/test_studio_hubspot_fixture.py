# ruff: noqa: F811
import json
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from uuid import uuid4

import pytest
import respx
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_platform import account, env, headers  # noqa: F401

from voz import studio_crm_note_fixture as fixture
from voz.config import settings
from voz.db import Operation
from voz.security import unseal

PATH = fixture.PREFIX + "/hubspot"


def post(client, path, **body):
    return client.post(PATH + path, headers=headers(client), json=body)


def read(client, operation):
    return client.get(PATH + f"/reviews/{operation}", headers=headers(client))


def search(client):
    return post(client, "/search", query="Recepción taller").json()["results"]


def choose(client, target=301):
    row = next(item for item in search(client) if item["id"] == target)
    return post(client, "/choose", ticket=row["ticket"]).json()


def review(client, selected, **extra):
    return post(client, "/review", ticket=selected["ticket"], revision=selected["revision"],
                text="Seguimiento sintético", **extra)


def confirm(client, plan):
    return post(client, f"/reviews/{plan['operationId']}/confirm", confirm=True, digest=plan["digest"])


def copies(factory):
    with factory() as db:
        return {row.workspace_id: unseal(row.data)["notes"]
                for row in db.scalars(select(Operation).where(Operation.kind == "hubspot-fixture-copy"))}


@pytest.fixture
def pilot(env, monkeypatch):
    with env() as db:
        if db.get_bind().dialect.name != "postgresql":
            pytest.skip("Run HubSpot fixture acceptance through check-studio-postgres.sh.")
    first, second = account(), account("another@example.com")
    a, b = (client.get("/api/v1/state").json()["workspaceId"] for client in (first, second))
    expiry = int(time.time()) + 3600
    grants = {
        a: {"account": "taller", "role": "agent", "revision": "g1", "expiresAt": expiry,
            "read": [301, 302], "note": [301, 399]},
        b: {"account": "recepcion", "role": "agent", "revision": "g1", "expiresAt": expiry,
            "read": [301], "note": [301]},
    }
    assert post(first, "/search", query="taller").status_code == 404
    monkeypatch.setattr(settings(), "studio_hubspot_fixture", True)
    monkeypatch.setattr(settings(), "studio_hubspot_fixture_grants", json.dumps(grants))
    assert choose(first)["canNote"] is False
    monkeypatch.setattr(settings(), "studio_hubspot_fixture_note", True)
    return first, second, a, b, grants


def test_hubspot_same_contact_id_in_two_portals_and_single_association(pilot, env):
    first, second, a, b, _ = pilot
    with respx.mock(assert_all_called=False) as routes:
        external = routes.route().respond(500)
        options = search(first)
        assert [row["reference"] for row in options] == ["CRM-TALLER-1", "CRM-TALLER-2"]
        assert {key for row in options for key in row} == {"id", "reference", "subject", "context", "ticket"}
        assert post(first, "/search", query="piloto").json() == {"results": []}
        assert post(second, "/choose", ticket=options[0]["ticket"]).status_code == 409
        assert review(first, choose(first, 302)).status_code == 403
        chosen = choose(first)
        assert chosen["target"]["portal"] == "taller" and chosen["noteCount"] == 0
        assert choose(second)["target"]["portal"] == "recepcion"
        assert review(first, chosen, association={"contactId": 302}).status_code == 422
        assert review(first, chosen, email="someone@example.test").status_code == 422
        pending = review(first, chosen).json()
        competing = review(first, chosen).json()
        assert pending["note"]["association"] == {"contactId": 301, "typeId": 202}
        assert pending["note"]["timestamp"] > 0 and pending["target"]["id"] == 301
        assert copies(env) == {}
        assert confirm(second, pending).status_code == 404
        assert read(second, pending["operationId"]).json() == read(second, uuid4()).json()
        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(lambda _: confirm(first, pending), range(2)))
        assert sorted(response.status_code for response in responses) == [200, 409]
        assert confirm(first, competing).status_code == 409
        assert read(first, competing["operationId"]).json()["status"] == "stale"
        assert read(first, pending["operationId"]).json()["status"] == "confirmed"
        assert set(read(first, pending["operationId"]).json()) == {"fixture", "status", "operationId", "digest", "recordedAt"}
        assert copies(env) == {a: [{"id": pending["operationId"], **pending["note"]}]}
        assert choose(first)["noteCount"] == 1
        assert choose(second)["noteCount"] == 0 and b not in copies(env)
        assert not external.called


def test_hubspot_expired_grant_cancel_and_changed_portal(pilot, env, monkeypatch):
    first, _, a, _, grants = pilot
    selected = choose(first)
    cancelled = review(first, selected).json()
    assert post(first, f"/reviews/{cancelled['operationId']}/cancel").json()["status"] == "cancelled"
    assert confirm(first, cancelled).status_code == 409
    with monkeypatch.context() as later:
        later.setattr(fixture, "time", SimpleNamespace(time=lambda: grants[a]["expiresAt"] + 1))
        assert search(first) == []
        assert review(first, selected).status_code == 409
    # The grant expires inside this review's lifetime.
    soon = int(time.time()) + 30
    grants[a]["expiresAt"] = soon
    monkeypatch.setattr(settings(), "studio_hubspot_fixture_grants", json.dumps(grants))
    expiring = review(first, choose(first)).json()
    with monkeypatch.context() as later:
        later.setattr(fixture, "time", SimpleNamespace(time=lambda: soon + 1))
        assert confirm(first, expiring).status_code == 409
        assert read(first, expiring["operationId"]).json()["status"] == "revoked"
    linked = review(first, choose(first)).json()
    grants[a].update(account="recepcion", revision="g2")
    monkeypatch.setattr(settings(), "studio_hubspot_fixture_grants", json.dumps(grants))
    assert confirm(first, linked).status_code == 409
    assert read(first, linked["operationId"]).json()["status"] == "revoked"
    assert copies(env) == {}


@pytest.mark.parametrize("after_commit", [False, True])
def test_hubspot_timeout_and_atomic_rollback(pilot, env, monkeypatch, after_commit):
    first, _, a, _, _ = pilot
    pending = review(first, choose(first)).json()
    original = Session.commit

    def lose_response(session):
        if any(getattr(row, "kind", "") == "hubspot-fixture-review" and row.status == "confirmed"
               for row in session.dirty):
            original(session) if after_commit else session.flush()
            raise TimeoutError("Synthetic acknowledgement lost")
        return original(session)

    with monkeypatch.context() as fault:
        fault.setattr(Session, "commit", lose_response)
        with pytest.raises(TimeoutError, match="Synthetic"):
            confirm(first, pending)
    assert read(first, pending["operationId"]).json()["status"] == ("confirmed" if after_commit else "pending")
    if after_commit:
        assert copies(env)[a] == [{"id": pending["operationId"], **pending["note"]}]
        assert choose(first)["noteCount"] == 1
    else:
        assert copies(env) == {} and choose(first)["noteCount"] == 0


def test_hubspot_fixture_role_is_rechecked_at_local_confirmation(pilot, env, monkeypatch):
    client, _, workspace, _, grants = pilot
    with respx.mock(assert_all_mocked=True, assert_all_called=False) as upstream:
        selected = choose(client)
        assert selected["canNote"] is True
        assert review(client, selected, owner="other-owner").status_code == 422
        assert review(client, selected, send=True).status_code == 422
        plan = review(client, selected).json()
        assert not copies(env)

        grants[workspace]["role"] = "viewer"
        monkeypatch.setattr(settings(), "studio_hubspot_fixture_grants", json.dumps(grants))
        viewer = choose(client)
        assert viewer["canNote"] is False
        assert review(client, viewer).status_code == 403
        assert confirm(client, plan).status_code in {403, 409}
        assert not copies(env)

        grants[workspace]["role"] = "agent"
        grants[workspace]["revision"] = "g2"
        monkeypatch.setattr(settings(), "studio_hubspot_fixture_grants", json.dumps(grants))
        assert confirm(client, plan).status_code == 409
        new = review(client, choose(client)).json()
        receipt = confirm(client, new).json()
        assert receipt["status"] == "confirmed"
        assert read(client, new["operationId"]).json() == receipt
        assert len(copies(env)[workspace]) == 1
        assert confirm(client, new).status_code == 409
        assert not upstream.calls
