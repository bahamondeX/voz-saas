# ruff: noqa: F811
import time
from concurrent.futures import ThreadPoolExecutor

import respx
from sqlalchemy import select
from test_platform import account, env, headers  # noqa: F401

from voz import studio_calendar_fixture as fixture
from voz.config import settings
from voz.db import Operation, WalletEntry
from voz.studio_calendar_fixture import EVENT, PREFIX


def test_fixture_only_review_confirmation_and_retry(env, monkeypatch):
    a, b = account(), account("other@example.com")
    path = PREFIX + "/availability"
    assert a.get(path).status_code == 404
    monkeypatch.setattr(settings(), "studio_calendar_fixture", True)
    monkeypatch.setattr(settings(), "environment", "production")
    assert a.get(path).status_code == 404
    monkeypatch.setattr(settings(), "environment", "development")
    available = a.get(path).json()
    assert available["fixture"] and len(available["slots"]) == 3
    payload = {
        "resource": available["resource"], "start": available["slots"][0],
        "timezone": "America/Lima", "summary": "Mantenimiento ficticio", "baseVersion": 0,
    }

    def proposal(body):
        return a.post(PREFIX + "/proposals", headers=headers(a), json=body)

    def confirm(review, client=a, fingerprint=None):
        route = PREFIX + f"/proposals/{review['id']}/confirm"
        return client.post(route, headers=headers(client), json={"digest": fingerprint or review["digest"]})

    with respx.mock(assert_all_called=False) as network:
        unexpected = network.route().respond(500)
        assert proposal({**payload, "timezone": "invalid-zone"}).status_code == 422
        a1 = proposal(payload).json()
        a2 = proposal(payload).json()
        assert a1["payload"]["start"].endswith("-05:00")
        assert a1["payload"]["end"].endswith("-05:00")
        assert a1["payload"]["summary"] == payload["summary"]
        assert confirm(a1, b).status_code == 404
        assert confirm(a1, fingerprint="0" * 64).status_code == 409
        assert confirm(a2, fingerprint=a1["digest"]).status_code == 409
        if env.kw["bind"].dialect.name == "postgresql":
            with ThreadPoolExecutor(2) as pool:
                first, second = list(pool.map(lambda _: confirm(a1), range(2)))
        else:
            first, second = confirm(a1), confirm(a1)
        assert first.is_success and second.is_success
        receipt = first.json()
        assert second.json() == receipt
        assert receipt["fixture"] and receipt["chargeCents"] == 0
        assert confirm(a1).json() == receipt
        assert confirm(a2).status_code == 409
        assert available["slots"][0] not in a.get(path).json()["slots"]
        assert available["slots"][0] in b.get(path).json()["slots"]

        expired = proposal({**payload, "start": available["slots"][1]}).json()
        with env() as db:
            db.get(Operation, expired["id"]).expires = int(time.time()) - 1
            db.commit()
        assert confirm(expired).status_code == 409

        stale = proposal({**payload, "start": available["slots"][2]}).json()
        profile = a.get("/api/v1/state").json()["profile"]
        assert a.put("/api/v1/profile", headers=headers(a), json={
            **profile, "assistant": "Cambió la revisión", "baseVersion": 0,
        }).json()["version"] == 1
        assert confirm(stale).status_code == 409

        revoked = proposal({**payload, "start": available["slots"][2], "baseVersion": 1}).json()
        monkeypatch.setattr(settings(), "studio_calendar_fixture", False)
        assert confirm(revoked).status_code == 404
        monkeypatch.setattr(fixture, "GENERATION", "restarted-local-fixture")
        monkeypatch.setattr(settings(), "studio_calendar_fixture", True)
        assert confirm(revoked).status_code == 409
        assert a.get(PREFIX + f"/proposals/{revoked['id']}").json()["status"] == "revoked"
        assert not unexpected.called

    with env() as db:
        assert len(db.scalars(select(Operation).where(Operation.kind == EVENT)).all()) == 1
        assert db.scalars(select(WalletEntry)).all() == []


def test_cancelled_and_ambiguous_results_never_resend(env, monkeypatch):
    client = account()
    monkeypatch.setattr(settings(), "studio_calendar_fixture", True)
    auth = headers(client)
    availability = client.get(PREFIX + "/availability").json()
    calls = []
    original = fixture.fake_calendar_write

    def fake_timeout(db, workspace_id, start, payload, proposal_id):
        calls.append(proposal_id)
        if payload["summary"] == "Con recibo":
            original(db, workspace_id, start, payload, proposal_id)
        raise TimeoutError()

    monkeypatch.setattr(fixture, "fake_calendar_write", fake_timeout)

    def proposal(slot, summary):
        result = client.post(PREFIX + "/proposals", headers=auth, json={
            "resource": availability["resource"], "start": availability["slots"][slot],
            "timezone": "America/Lima", "summary": summary, "baseVersion": 0,
        })
        assert result.status_code == 201
        review = result.json()
        return PREFIX + "/proposals/" + review["id"], {"digest": review["digest"]}

    cancelled, body = proposal(0, "Descartar")
    assert client.post(cancelled + "/cancel", headers=auth, json={}).json()["status"] == "cancelled"
    assert client.get(cancelled).json()["status"] == "cancelled"
    assert client.post(cancelled + "/confirm", headers=auth, json=body).status_code == 409
    assert availability["slots"][0] in client.get(PREFIX + "/availability").json()["slots"]

    for slot, summary, outcome in [(1, "Sin recibo", "uncertain"), (2, "Con recibo", "done")]:
        path, body = proposal(slot, summary)
        assert client.post(path + "/confirm", headers=auth, json=body).status_code == 503
        result = client.get(path).json()
        assert result["status"] == outcome
        if outcome == "done":
            assert result["receipt"]["chargeCents"] == 0
        else:
            assert result["receipt"] is None
        assert client.post(path + "/confirm", headers=auth, json=body).status_code == 409
        assert client.post(path + "/cancel", headers=auth, json={}).status_code == 409
        assert client.get(path).json() == result
    assert len(calls) == 2
    assert client.get(PREFIX + "/availability").json()["slots"] == availability["slots"][:1]
    with env() as db:
        assert len(db.scalars(select(Operation).where(Operation.kind == EVENT, Operation.status == "done")).all()) == 1
        assert db.scalars(select(WalletEntry)).all() == []
