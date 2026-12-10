# ruff: noqa: F811
import json
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from uuid import uuid4

import pytest
import respx
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_platform import account, env, headers  # noqa: F401

from voz import studio_slack_draft_fixture as fixture
from voz.config import settings
from voz.db import Operation
from voz.security import unseal


def post(client, path, **body):
    return client.post(fixture.PREFIX + path, headers=headers(client), json=body)


def get(client, path):
    return client.get(fixture.PREFIX + path, headers=headers(client))


def choose(client, channel_id="C-FIX-1"):
    return post(client, "/channels/choose", channelId=channel_id).json()


def review(client, channel, text="Informe de prueba\n<i>texto literal</i>", **extra):
    return post(client, "/reviews", ticket=channel["ticket"], text=text, **extra)


def confirm(client, plan, **override):
    data = {"confirm": True, "digest": plan["digest"], **override}
    return post(client, f"/reviews/{plan['operationId']}/confirm", **data)


def copies(factory):
    with factory() as db:
        return {row.workspace_id: unseal(row.data)
                for row in db.scalars(select(Operation).where(Operation.kind == fixture.COPY))}


@pytest.fixture
def pilot(env, monkeypatch):
    with env() as db:
        if db.get_bind().dialect.name != "postgresql":
            pytest.skip("Run Slack acceptance through check-studio-postgres.sh.")
    a, b = account(), account("other@example.com")
    aw, bw = (client.get("/api/v1/state").json()["workspaceId"] for client in (a, b))
    expiry = int(time.time()) + 3600
    grants = {
        aw: {"team": "taller", "revision": "g1", "expiresAt": expiry, "read": ["C-FIX-1", "C-FIX-2", "C-FIX-9"],
             "member": ["C-FIX-1", "C-FIX-2"], "save": ["C-FIX-1", "C-FIX-9"]},
        bw: {"team": "recepcion", "revision": "g1", "expiresAt": expiry, "read": ["C-FIX-1"],
             "member": ["C-FIX-1"], "save": ["C-FIX-1"]},
    }
    assert get(a, "/channels").status_code == 404
    monkeypatch.setattr(settings(), "studio_slack_draft_fixture", True)
    monkeypatch.setattr(settings(), "studio_slack_draft_fixture_grants", json.dumps(grants))
    assert choose(a)["canSave"] is False
    monkeypatch.setattr(settings(), "studio_slack_draft_fixture_save", True)
    return a, b, aw, grants


def test_membership_exact_channel_and_absent_publish_transport(pilot, env, monkeypatch):
    a, b, aw, _ = pilot
    offered = get(a, "/channels").json()["channels"]
    assert [channel["id"] for channel in offered] == ["C-FIX-1", "C-FIX-2"]
    with respx.mock(assert_all_called=False) as transport:
        remote = transport.route().respond(500)
        assert get(a, "/channels?q=%23mantenimiento").json()["channels"] == [offered[0]]
        assert get(a, "/channels?q=C-FIX-1").json()["channels"] == [offered[0]]
        assert offered[0]["visibility"] == "private"
        for query in ("C-FIX-9", "C-FIX", "fuera-del-piloto", "recepcion", "%40foreign", "U123", "D123"):
            assert get(a, f"/channels?q={query}").json() == {"channels": []}
        assert get(b, "/channels?q=mantenimiento").json() == {"channels": []}
        match, = get(b, "/channels?q=C-FIX-1").json()["channels"]
        assert match["team"] == "recepcion" and match["name"] == "recepcion"
        assert not remote.called
    assert post(a, "/channels/choose", channelId="C-FIX-9").status_code == 404
    assert post(a, "/channels/choose", channelId="mantenimiento").status_code == 422
    assert post(a, "/channels/choose", channelId="D123").status_code == 422
    target = choose(a)
    assert target["channel"]["team"] == "taller" and choose(b)["channel"]["team"] == "recepcion"
    assert review(b, target).status_code == 409
    for text in ("@here", "@CHANNEL", "＠everyone", "<!here>", "<@U123>", "<#C123>"):
        assert review(a, target, text=text).status_code == 422
    for field in ("attachments", "thread", "post", "join", "channelId"):
        assert review(a, target, **{field: "injected"}).status_code == 422
    with respx.mock(assert_all_called=False) as routes:
        remote = routes.route().respond(500)
        plan = review(a, target).json()
        assert plan["channel"] == target["channel"]
        assert plan["text"].endswith("<i>texto literal</i>")
        assert copies(env) == {}
        for path in ("/publish", "/channels/create", "/channels/join", f"/reviews/{plan['operationId']}/publish"):
            assert post(a, path).status_code == 404
        assert {route.path.removeprefix(fixture.PREFIX) for route in fixture.router.routes} == {
            "/channels", "/channels/choose", "/reviews", "/reviews/{operation}", "/reviews/{operation}/cancel",
            "/reviews/{operation}/confirm",
        }
        assert confirm(b, plan).status_code == 404
        assert get(b, f"/reviews/{plan['operationId']}").json() == get(b, f"/reviews/{uuid4()}").json()
        assert confirm(a, plan, digest="0" * 64).status_code == 409
        result = confirm(a, plan)
        assert result.is_success
        receipt = get(a, f"/reviews/{plan['operationId']}").json()
        assert receipt == result.json()
        assert set(receipt) == {"fixture", "status", "operationId", "digest", "recordedAt"}
        assert copies(env)[aw]["channel"] == target["channel"]
        legacy = a.post(f"/api/v1/actions/slack-draft:{plan['operationId']}/execute",
                        headers=headers(a), json={"confirm": True})
        assert legacy.status_code == 404 and not remote.called
    for environment, acceptance in (("production", False), ("development", True)):
        with monkeypatch.context() as outside:
            outside.setattr(settings(), "environment", environment)
            outside.setattr(settings(), "acceptance_environment", acceptance)
            assert get(a, "/channels").status_code == 404


def test_cancel_stale_membership_revoked_and_one_concurrent_commit(pilot, env, monkeypatch):
    a, _, owner, grants = pilot
    view_only = review(a, choose(a, "C-FIX-2")).json()
    assert view_only["canSave"] is False and confirm(a, view_only).status_code == 409
    cancelled = review(a, choose(a)).json()
    assert post(a, f"/reviews/{cancelled['operationId']}/cancel").json()["status"] == "cancelled"
    assert confirm(a, cancelled).status_code == 409
    stale = review(a, choose(a)).json()
    current = fixture.CHANNELS["taller"]["C-FIX-1"]
    monkeypatch.setitem(fixture.CHANNELS["taller"], current.id, replace(current, revision="t3"))
    assert confirm(a, stale).status_code == 409
    assert get(a, f"/reviews/{stale['operationId']}").json()["status"] == "stale"
    denied = review(a, choose(a)).json()
    with monkeypatch.context() as revoked:
        original = grants[owner]
        modified = {**grants, owner: {**original, "member": []}}
        revoked.setattr(settings(), "studio_slack_draft_fixture_grants", json.dumps(modified))
        assert confirm(a, denied).status_code == 409
        assert get(a, f"/reviews/{denied['operationId']}").json()["status"] == "revoked"
    assert copies(env) == {}
    pending = review(a, choose(a)).json()
    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(pool.map(lambda _: confirm(a, pending).status_code, range(2)))
    assert sorted(statuses) == [200, 409]
    with env() as db:
        assert len(list(db.scalars(select(Operation).where(Operation.kind == fixture.COPY)))) == 1


@pytest.mark.parametrize("after_commit", [False, True])
def test_timeout_rolls_back_or_recovers_exact_receipt(pilot, env, monkeypatch, after_commit):
    a, _, _, _ = pilot
    plan = review(a, choose(a)).json()
    original = Session.commit

    def interrupted(session):
        if any(getattr(row, "kind", "") == fixture.REVIEW and row.status == "confirmed" for row in session.dirty):
            if after_commit:
                original(session)
            else:
                session.flush()
            raise TimeoutError("Synthetic response lost")
        return original(session)

    with monkeypatch.context() as fault:
        fault.setattr(Session, "commit", interrupted)
        with pytest.raises(TimeoutError, match="Synthetic"):
            confirm(a, plan)
    assert get(a, f"/reviews/{plan['operationId']}").json()["status"] == ("confirmed" if after_commit else "pending")
    assert len(copies(env)) == int(after_commit)


def test_edited_destination_and_text_supersede_previous_review(pilot, env):
    owner, _, _, _ = pilot
    previous = review(owner, choose(owner), text="Texto original").json()
    newer = review(owner, choose(owner, "C-FIX-2"), text="Texto corregido").json()
    assert newer["channel"]["id"] != previous["channel"]["id"]
    assert confirm(owner, previous).status_code == 409
    assert get(owner, "/reviews/" + previous["operationId"]).json()["status"] == "superseded"
    assert not copies(env)
    assert post(owner, "/publish", operationId=newer["operationId"]).status_code == 404
