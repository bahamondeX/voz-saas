# ruff: noqa: F811
import json
from concurrent.futures import ThreadPoolExecutor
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

PATH = fixture.PREFIX + "/zendesk"


def post(client, suffix, **body):
    return client.post(PATH + suffix, headers=headers(client), json=body)


def status(client, operation):
    return client.get(PATH + f"/reviews/{operation}", headers=headers(client))


def pick(client):
    result = post(client, "/search", query="mantenimiento").json()["results"][0]
    return post(client, "/choose", ticket=result["ticket"]).json()


def review(client, selected, text="Texto sintético", **extra):
    return post(client, "/review", ticket=selected["ticket"], revision=selected["revision"], text=text, **extra)


def confirm(client, review):
    return post(client, f"/reviews/{review['operationId']}/confirm", confirm=True, digest=review["digest"])


def saved_notes(factory):
    with factory() as db:
        return [
            note
            for row in db.scalars(select(Operation).where(Operation.kind == "zendesk-fixture-copy"))
            for note in unseal(row.data)["notes"]
        ]


@pytest.fixture
def pilot(env, monkeypatch):
    with env() as db:
        if db.get_bind().dialect.name != "postgresql":
            pytest.skip("Run Zendesk fixture acceptance through check-studio-postgres.sh.")
    a, b = account(), account("other@example.com")
    a_id = a.get("/api/v1/state").json()["workspaceId"]
    b_id = b.get("/api/v1/state").json()["workspaceId"]
    policies = {
        a_id: {"account": "taller", "revision": "g1", "role": "agent",
               "read": [1101, 1102, 1103, 1104], "note": [1101, 1199]},
        b_id: {"account": "recepcion", "revision": "g1", "role": "viewer", "read": [2101], "note": [2101]},
    }
    assert post(a, "/search", query="mantenimiento").status_code == 404
    monkeypatch.setattr(settings(), "studio_zendesk_fixture", True)
    monkeypatch.setattr(settings(), "studio_zendesk_fixture_grants", json.dumps(policies))
    assert pick(a)["canNote"] is False
    monkeypatch.setattr(settings(), "studio_zendesk_fixture_note", True)
    return a, b, a_id, policies


def test_zendesk_authorization_visibility_and_minimal_receipt(pilot, env):
    a, b, _, _ = pilot
    with respx.mock(assert_all_called=False) as routes:
        upstream = routes.route().respond(500)
        results = post(a, "/search", query="mantenimiento").json()
        assert list(results) == ["results"]
        assert [row["id"] for row in results["results"]] == [1101, 1102, 1103]
        assert post(a, "/search", query="privado").json() == {"results": []}
        first = results["results"][0]
        assert post(b, "/choose", ticket=first["ticket"]).status_code == 409
        assert post(a, "/review", ticket=first["ticket"], revision="t1", text="Sin elegir").status_code == 409
        assert pick(b)["canNote"] is False
        assert review(b, pick(b)).status_code == 403
        read_only = post(a, "/choose", ticket=results["results"][1]["ticket"]).json()
        assert read_only["canNote"] is False and review(a, read_only).status_code == 403
        chosen = pick(a)
        assert review(a, chosen, public=True).status_code == 422
        assert review(a, chosen, text="{{ticket.requester.email}}").status_code == 422
        assert review(a, chosen, text="x" * 401).status_code == 422
        pending = review(a, chosen).json()
        assert pending["action"] == "append-internal-note" and pending["note"]["public"] is False
        assert saved_notes(env) == []
        assert post(a, f"/reviews/{pending['operationId']}/confirm", confirm=False, digest=pending["digest"]).status_code == 409
        assert post(a, f"/reviews/{pending['operationId']}/confirm", confirm=True,
                    digest=pending["digest"], public=True).status_code == 422
        assert post(a, f"/reviews/{pending['operationId']}/confirm", confirm=True, digest="0" * 64).status_code == 409
        receipt = confirm(a, pending).json()
        assert set(receipt) == {"fixture", "status", "operationId", "digest", "recordedAt"}
        assert receipt["status"] == "confirmed"
        assert confirm(a, pending).status_code == 409
        assert status(b, pending["operationId"]).json() == status(b, uuid4()).json()
        assert status(a, pending["operationId"]).json() == receipt
        assert saved_notes(env) == [{"id": pending["operationId"], "body": "Texto sintético", "public": False}]
        assert not upstream.called


def test_zendesk_cancel_concurrent_stale_revoked(pilot, env, monkeypatch):
    a, _, workspace, policies = pilot
    chosen = pick(a)
    cancelled = review(a, chosen).json()
    assert post(a, f"/reviews/{cancelled['operationId']}/cancel").json()["status"] == "cancelled"
    assert confirm(a, cancelled).status_code == 409
    assert saved_notes(env) == []
    proposals = [review(a, chosen, text=value).json() for value in ("Primera nota", "Segunda nota")]
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda item: confirm(a, item), proposals))
    assert sorted(response.status_code for response in responses) == [200, 409]
    assert {status(a, item["operationId"]).json()["status"] for item in proposals} == {"confirmed", "stale"}
    assert len(saved_notes(env)) == 1
    pending = review(a, pick(a)).json()
    policies[workspace]["note"] = []
    monkeypatch.setattr(settings(), "studio_zendesk_fixture_grants", json.dumps(policies))
    assert confirm(a, pending).status_code == 409
    assert status(a, pending["operationId"]).json()["status"] == "revoked"
    assert len(saved_notes(env)) == 1


@pytest.mark.parametrize("after_commit", [False, True])
def test_zendesk_timeout_and_rollback(pilot, env, monkeypatch, after_commit):
    a, _, _, _ = pilot
    pending = review(a, pick(a)).json()
    original = Session.commit

    def interrupted(session):
        if any(getattr(row, "kind", None) == "zendesk-fixture-review" and row.status == "confirmed" for row in session.dirty):
            if after_commit:
                original(session)
            else:
                session.flush()
            raise TimeoutError("Synthetic acknowledgement lost")
        return original(session)

    with monkeypatch.context() as fault:
        fault.setattr(Session, "commit", interrupted)
        with pytest.raises(TimeoutError, match="Synthetic"):
            confirm(a, pending)
    expected = "confirmed" if after_commit else "pending"
    assert status(a, pending["operationId"]).json()["status"] == expected
    assert len(saved_notes(env)) == int(after_commit)
