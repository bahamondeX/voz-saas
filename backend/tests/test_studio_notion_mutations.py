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


@pytest.mark.parametrize("decision", ["confirm", "cancel", "revoke"])
def test_voice_notion_reviews_exact_parent_then_checks_receipt(pilot, env, monkeypatch, decision):
    import asyncio
    import json

    from voz import preview, workspaces
    from voz import voice_notion_fixture as voice

    actor, outsider, _, ticket = pilot
    wid = actor.get("/api/v1/state").json()["workspaceId"]
    copy = request(actor, "/copy/view", {"ticket": ticket}).json()
    monkeypatch.setattr(voice, "SessionLocal", env)
    monkeypatch.setattr(preview, "SessionLocal", env)

    async def accept_voice(_):
        return None

    async def agent(route, method, config):
        assert (route, method) == ("convai/agents/create", "POST")
        assert voice.TOOL in [tool["name"] for tool in config["conversation_config"]["agent"]["prompt"]["tools"]]
        return {"agent_id": "notion-fixture-agent"}

    monkeypatch.setattr(workspaces, "validate_voice", accept_voice)
    monkeypatch.setattr(workspaces, "eleven", agent)
    monkeypatch.setitem(app.dependency_overrides, workspaces.simulated_providers, lambda: True)
    path = "/api/v1/agent/preview"
    admission = actor.post(path, headers=headers(actor), json={
        "voiceId": "voice-approved", "previewNotion": {"ticket": ticket, "revision": copy["revision"]},
    })
    assert admission.status_code == 200, admission.text
    admitted = admission.json()
    sid = admitted["sessionId"]
    with env() as db:
        assert preview.claim(db, sid, wid, admitted["ticket"])

    replies = []
    payload = {"title": "Subpágina sintética", "content": "<script>contenido literal</script>"}

    class Provider:
        async def __aiter__(self):
            for params in ({**payload, "parent": "other"}, payload, {**payload, "title": "Duplicada"}):
                yield json.dumps({"type": "client_tool_call", "client_tool_call": {
                    "tool_name": voice.TOOL, "tool_call_id": str(uuid4()), "parameters": params,
                }})

        async def send(self, raw):
            replies.append(json.loads(raw))

    with respx.mock(assert_all_called=False) as network:
        unexpected = network.route().respond(500)
        asyncio.run(preview.from_provider(None, Provider(), sid))
        assert [result["is_error"] for result in replies] == [True, False, True]
        assert all(ticket not in result["result"] for result in replies)
        endpoint = f"{path}/{sid}/notion-review"
        assert outsider.get(endpoint).status_code == 404
        review = actor.get(endpoint).json()
        assert review["parent"]["id"] == copy["page"] == "sur"
        assert review["after"] == payload
        assert request(actor, "/copy/view", {"ticket": ticket}).json()["createdChildIds"] == []
        operation = review["operationId"]
        assert request(actor, f"/{operation}/confirm", {"confirm": False, "digest": review["digest"]}).status_code == 409
        assert finish(outsider, review).status_code == 404
        if decision == "revoke":
            policy(monkeypatch, grant(actor, {"sur": permissions()}))
            assert finish(actor, review).status_code == 409
            assert actor.get(endpoint).json()["status"] == "revoked"
        elif decision == "cancel":
            assert request(actor, f"/{operation}/cancel", {}).json()["status"] == "cancelled"
            assert finish(actor, review).status_code == 409
            assert actor.get(endpoint).json()["status"] == "cancelled"
            assert request(actor, "/copy/view", {"ticket": ticket}).json()["createdChildIds"] == []
        else:
            receipt = finish(actor, review).json()
            assert receipt["status"] == "confirmed"
            assert finish(actor, review).status_code == 409
            assert actor.get(endpoint).json() == receipt
            assert request(actor, "/copy/view", {"ticket": ticket}).json()["createdChildIds"] == [operation]
        assert not unexpected.called
