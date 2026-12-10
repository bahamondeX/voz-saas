# ruff: noqa: F811
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import pytest
import respx
from fastapi.testclient import TestClient
from sqlalchemy import text
from test_platform import ORIGIN, PASSWORD, account, env, headers  # noqa: F401
from test_studio_notion_fixture import QUERY, grant, permissions, policy, post

from voz import studio_notion_mutations as mutations
from voz.config import settings
from voz.db import Operation
from voz.main import app
from voz.studio_notion_mutations import router

PATH = router.prefix


def request(client, suffix, body=None):
    if body is None:
        return client.get(PATH + suffix, headers=headers(client))
    return client.post(PATH + suffix, headers=headers(client), json=body)


def select(client):
    match = next(row for row in post(client, "/search", query=QUERY).json()["results"] if row["id"] == "sur")
    return post(client, "/choose", ticket=match["ticket"]).json()["ticket"]


def finish(client, review):
    return request(client, f"/{review['operationId']}/confirm", {"confirm": True, "digest": review["digest"]})


@pytest.fixture
def pilot(env, monkeypatch):
    with env() as db:
        if db.get_bind().dialect.name != "postgresql":
            pytest.skip("Run Notion mutation acceptance through scripts/check-studio-postgres.sh.")
    monkeypatch.setattr(settings(), "studio_notion_fixture", True)
    a, b = account(), account("other@example.com")
    owner = grant(a, {"sur": permissions(createChild=True, editTitle=True, editBlocks=["sur-1"])})
    policy(monkeypatch, owner, grant(b, {"sur": permissions()}))
    ticket = select(a)
    assert request(a, "/review", {"ticket": ticket, "action": "update-title", "value": "Fixture"}).status_code == 404
    monkeypatch.setattr(settings(), "studio_notion_fixture_write", True)
    return a, b, owner, ticket


def test_create_update_cancel_retry_and_isolate(pilot):
    a, b, _, ticket = pilot
    with respx.mock(assert_all_called=False) as upstream:
        provider = upstream.route().respond(500)
        child = request(a, "/review", {"ticket": ticket, "action": "create-child",
                                       "value": "Solo fixture", "content": "<script>texto</script>"}).json()
        assert child["parent"]["id"] == "sur" and child["before"] is None
        operation = child["operationId"]
        assert request(a, f"/{operation}/confirm", {"confirm": True, "digest": "0" * 64}).status_code == 409
        assert request(a, f"/{operation}/confirm", {"confirm": 1, "digest": child["digest"]}).status_code == 422
        assert request(b, f"/{operation}").json() == request(b, f"/{uuid4()}").json()
        assert finish(b, child).status_code == 404
        original_flag = settings().studio_notion_fixture_write
        try:
            settings().studio_notion_fixture_write = False
            assert finish(a, child).status_code == 404
        finally:
            settings().studio_notion_fixture_write = original_flag
        receipt = finish(a, child).json()
        assert receipt["status"] == "confirmed"
        assert finish(a, child).status_code == 409

        new_session = TestClient(app)
        login = new_session.post("/api/v1/auth/login", headers={"Origin": ORIGIN},
                                 json={"email": "one@example.com", "password": PASSWORD})
        assert login.is_success and new_session.cookies["voz_csrf"] != a.cookies["voz_csrf"]
        assert request(new_session, f"/{operation}").json() == receipt
        assert set(receipt) == {"fixture", "status", "operationId", "digest", "recordedAt"}
        copy = request(a, "/copy/view", {"ticket": ticket}).json()
        assert copy["createdChildIds"] == [operation]
        assert request(b, "/copy/view", {"ticket": select(b)}).json()["revision"] == "s2"

        title = {"ticket": ticket, "revision": copy["revision"], "action": "update-title", "value": "Nuevo título"}
        cancelled = request(a, "/review", title).json()
        assert request(a, f"/{cancelled['operationId']}/cancel", {}).json()["status"] == "cancelled"
        assert finish(a, cancelled).status_code == 409
        assert request(a, "/copy/view", {"ticket": ticket}).json() == copy
        assert finish(a, request(a, "/review", title).json()).is_success
        assert request(a, "/copy/view", {"ticket": ticket}).json()["title"] == "Nuevo título"
        assert not provider.called


def test_block_scope_stale_and_revoked(pilot, monkeypatch):
    a, b, owner, ticket = pilot
    edit = {"ticket": ticket, "action": "update-block", "blockId": "sur-nested", "value": "texto"}
    assert request(a, "/review", edit).status_code == 403
    assert request(b, "/review", {**edit, "ticket": select(b), "blockId": "sur-1"}).status_code == 403
    edit.update(blockId="sur-1", value="<b>literal</b>")
    left = request(a, "/review", edit).json()
    right = request(a, "/review", {**edit, "value": "otro"}).json()
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda proposal: finish(a, proposal), (left, right)))
    assert sorted(result.status_code for result in results) == [200, 409]
    copy = request(a, "/copy/view", {"ticket": ticket}).json()
    assert copy["blocks"][0]["text"] in ("<b>literal</b>", "otro")
    pending = request(a, "/review", {**edit, "revision": copy["revision"]}).json()
    policy(monkeypatch, (owner[0], {"sur": permissions()}))
    assert finish(a, pending).status_code == 409
    assert request(a, "/copy/view", {"ticket": ticket}).status_code == 409
    confirmed = next(result.json() for result in results if result.is_success)
    assert request(a, f"/{confirmed['operationId']}").json() == confirmed


@pytest.mark.parametrize("after_commit", [False, True])
def test_timeout_reconciles_get_without_replaying(pilot, monkeypatch, after_commit):
    from sqlalchemy.orm import Session

    a, _, _, ticket = pilot
    pending = request(a, "/review", {
        "ticket": ticket, "action": "create-child", "value": "Ficha", "content": "Ejemplo sintético",
    }).json()
    commit = Session.commit

    def timeout(session):
        if any(getattr(row, "kind", None) == "notion-fixture-review" and row.status == "confirmed"
               for row in session.dirty):
            if after_commit:
                commit(session)
            raise TimeoutError("Synthetic commit acknowledgement timeout")
        return commit(session)

    with monkeypatch.context() as fault:
        fault.setattr(Session, "commit", timeout)
        with pytest.raises(TimeoutError, match="Synthetic"):
            finish(a, pending)
    recovered = request(a, "/" + pending["operationId"]).json()
    assert recovered["status"] == ("confirmed" if after_commit else "pending")
    copy = request(a, "/copy/view", {"ticket": ticket}).json()
    assert copy["createdChildIds"] == ([pending["operationId"]] if after_commit else [])


def test_expired_review_and_unselected_destination(pilot, env):
    a, _, _, ticket = pilot
    data = {"ticket": ticket, "action": "create-child", "value": "Ficha", "content": "Ejemplo"}
    assert request(a, "/review", {**data, "parent": "oculta"}).status_code == 422
    result = request(a, "/review", data).json()
    with env() as db:
        row = db.get(Operation, f"notion-review:{result['operationId']}")
        row.expires = 1
        db.commit()
    assert request(a, f"/{result['operationId']}").json()["status"] == "expired"
    assert finish(a, result).status_code == 409
    assert request(a, "/copy/view", {"ticket": ticket}).json()["createdChildIds"] == []



def test_same_confirmation_on_distinct_postgres_connections_has_one_receipt(pilot, monkeypatch):
    first, _, _, ticket = pilot
    second = TestClient(app)
    assert second.post("/api/v1/auth/login", headers={"Origin": ORIGIN},
                       json={"email": "one@example.com", "password": PASSWORD}).is_success
    plan = request(first, "/review", {"ticket": ticket, "action": "create-child",
                                     "value": "Un solo hijo", "content": "Texto ficticio"}).json()
    barrier = Barrier(2)
    pids = []
    original = mutations.scope

    def synchronized_scope(db, user, *, lock=False):
        if lock:
            pids.append(db.scalar(text("SELECT pg_backend_pid()")))
            barrier.wait(timeout=8)
        return original(db, user, lock=lock)

    with monkeypatch.context() as concurrent, ThreadPoolExecutor(max_workers=2) as pool:
        concurrent.setattr(mutations, "scope", synchronized_scope)
        results = list(pool.map(lambda client: finish(client, plan), (first, second)))
    assert len(set(pids)) == 2
    assert sorted(result.status_code for result in results) == [200, 409]
    receipt = next(result.json() for result in results if result.is_success)
    for client in (first, second):
        assert request(client, f"/{plan['operationId']}").json() == receipt
    assert request(first, "/copy/view", {"ticket": ticket}).json()["createdChildIds"] == [plan["operationId"]]


def test_support_block_preview_cancelled_from_new_owner_session(pilot):
    owner, foreign, _, ticket = pilot
    with respx.mock(assert_all_mocked=True, assert_all_called=False) as upstream:
        prior = request(owner, "/copy/view", {"ticket": ticket}).json()
        plan = request(owner, "/review", {
            "ticket": ticket, "revision": prior["revision"], "action": "update-block",
            "blockId": "sur-1", "value": "Nota privada de seguimiento",
        }).json()
        operation = plan["operationId"]
        assert plan["parent"]["id"] == "sur" and plan["blockId"] == "sur-1"
        assert plan["before"] == prior["blocks"][0]["text"]
        assert plan["after"] == "Nota privada de seguimiento"
        assert request(foreign, f"/{operation}/cancel", {}).status_code == 404
        reopened = TestClient(app)
        assert reopened.post("/api/v1/auth/login", headers={"Origin": ORIGIN},
                             json={"email": "one@example.com", "password": PASSWORD}).is_success
        assert request(reopened, f"/{operation}").json()["status"] == "pending"
        cancelled = request(reopened, f"/{operation}/cancel", {}).json()
        assert cancelled["status"] == "cancelled"
        assert request(owner, f"/{operation}").json()["status"] == "cancelled"
        assert finish(owner, plan).status_code == 409
        assert request(owner, "/copy/view", {"ticket": ticket}).json() == prior
        assert not upstream.calls
