# ruff: noqa: F811
import json
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from uuid import uuid4

import pytest
import respx
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_platform import ORIGIN, PASSWORD, account, env, headers  # noqa: F401

from voz import studio_gmail_draft_fixture as fixture
from voz.config import settings
from voz.db import Operation
from voz.main import app
from voz.security import unseal

TO = "resumen-taller@example.test"
OTHER = "resumen-recepcion@example.test"
MESSAGE = {"to": TO, "subject": " Resumen ficticio ", "body": "Informe\n<i>Texto literal</i>\n"}


def post(client, path, **body):
    return client.post(fixture.PREFIX + path, headers=headers(client), json=body)


def get(client, path):
    return client.get(fixture.PREFIX + path, headers=headers(client))


def confirm(client, plan, **override):
    data = {"confirm": True, "digest": plan["digest"], **override}
    return post(client, f"/reviews/{plan['operationId']}/confirm", **data)


def previews(client, **change):
    return post(client, "/reviews", **{**MESSAGE, **change})


def saved(factory):
    with factory() as db:
        return [unseal(row.data) for row in db.scalars(select(Operation).where(Operation.kind == fixture.COPY))]


@pytest.fixture
def pilot(env, monkeypatch):
    with env() as db:
        if db.get_bind().dialect.name != "postgresql":
            pytest.skip("Run Gmail fixture acceptance through check-studio-postgres.sh.")
    a, b = account(), account("other@example.com")
    aw, bw = (client.get("/api/v1/state").json()["workspaceId"] for client in (a, b))
    expiry = int(time.time()) + 3600
    perm = {
        aw: {"revision": "g1", "expiresAt": expiry, "preview": [TO, OTHER], "save": [TO]},
        bw: {"revision": "g1", "expiresAt": expiry, "preview": [OTHER], "save": [OTHER]},
    }
    assert get(a, "/recipients").status_code == 404
    monkeypatch.setattr(settings(), "studio_gmail_draft_fixture", True)
    monkeypatch.setattr(settings(), "studio_gmail_draft_fixture_grants", json.dumps(perm))
    assert previews(a).json()["canSave"] is False
    monkeypatch.setattr(settings(), "studio_gmail_draft_fixture_save", True)
    return a, b, aw, perm


def test_exact_plain_text_is_local_and_no_send_route(pilot, env):
    a, b, _, _ = pilot
    assert get(b, "/recipients").json() == {"recipients": [{"address": OTHER, "canSave": True}]}
    assert previews(b).status_code == 403
    denied = previews(a, to="real@example.com")
    assert denied.status_code == 403
    assert denied.json() == previews(b).json()
    assert previews(a, subject="Resumen\nCc: otra@example.test").status_code == 422
    assert previews(a, subject="Resumen\u2028").status_code == 422
    assert previews(a, body="x" * 1201).status_code == 422
    for forbidden in ("cc", "bcc", "attachments", "send", "html", "scope", "from"):
        assert previews(a, **{forbidden: ["injected"]}).status_code == 422
    plan = previews(a).json()
    assert plan["draft"] == {**MESSAGE, "contentType": "text/plain"}
    assert saved(env) == []
    with respx.mock(assert_all_called=False) as routes:
        remote = routes.route().respond(500)
        for path in ("/send", "/drafts/send", f"/reviews/{plan['operationId']}/send"):
            assert post(a, path, **MESSAGE).status_code == 404
        assert {(route.path.removeprefix(fixture.PREFIX), frozenset(route.methods))
                for route in fixture.router.routes} == {
            ("/recipients", frozenset({"GET"})),
            ("/reviews", frozenset({"POST"})),
            ("/reviews/{operation}", frozenset({"GET"})),
            ("/reviews/{operation}/cancel", frozenset({"POST"})),
            ("/reviews/{operation}/confirm", frozenset({"POST"})),
        }
        assert confirm(a, plan, cc="hidden@example.test").status_code == 422
        assert confirm(a, plan, digest="0" * 64).status_code == 409
        assert confirm(b, plan).status_code == 404
        assert get(b, f"/reviews/{plan['operationId']}").json() == get(b, f"/reviews/{uuid4()}").json()
        response = confirm(a, plan)
        assert response.is_success
        receipt = get(a, f"/reviews/{plan['operationId']}").json()
        assert receipt == response.json()
        assert set(receipt) == {"fixture", "status", "operationId", "digest", "recordedAt"}
        drafts = saved(env)
        assert len(drafts) == 1
        legacy = a.post(f"/api/v1/actions/gmail-draft:{plan['operationId']}/execute",
                        headers=headers(a), json={"confirm": True})
        assert legacy.status_code == 404
        assert {key: value for key, value in drafts[0].items() if key != "actor"} == plan["draft"]
        assert not remote.called


def test_edit_cancel_revocation_and_concurrent_confirmation(pilot, env, monkeypatch):
    a, _, workspace, policy = pilot
    initial = previews(a).json()
    edited = previews(a, body="Resumen editado").json()
    assert edited["digest"] != initial["digest"]
    assert confirm(a, initial).status_code == 409
    assert get(a, f"/reviews/{initial['operationId']}").json()["status"] == "superseded"
    assert post(a, f"/reviews/{edited['operationId']}/cancel").json()["status"] == "cancelled"
    assert confirm(a, edited).status_code == 409
    readonly = previews(a, to=OTHER).json()
    assert readonly["canSave"] is False and confirm(a, readonly).status_code == 409
    assert saved(env) == []
    with ThreadPoolExecutor(max_workers=2) as pool:
        pair = list(pool.map(lambda _: previews(a).json(), range(2)))
    latest = next(plan for plan in pair if get(a, f"/reviews/{plan['operationId']}").json()["status"] == "pending")
    assert {get(a, f"/reviews/{plan['operationId']}").json()["status"] for plan in pair} == {"pending", "superseded"}
    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(pool.map(lambda _: confirm(a, latest).status_code, range(2)))
    assert sorted(statuses) == [200, 409]
    expiring = previews(a).json()
    with monkeypatch.context() as expired:
        expired.setattr(fixture, "time", SimpleNamespace(time=lambda: expiring["expiresAt"] + 1))
        assert confirm(a, expiring).status_code == 409
        assert get(a, f"/reviews/{expiring['operationId']}").json()["status"] == "expired"
    fresh = previews(a).json()
    policy[workspace]["save"] = []
    monkeypatch.setattr(settings(), "studio_gmail_draft_fixture_grants", json.dumps(policy))
    assert confirm(a, fresh).status_code == 409
    assert get(a, f"/reviews/{fresh['operationId']}").json()["status"] == "revoked"
    assert len(saved(env)) == 1


@pytest.mark.parametrize("after_commit", [False, True])
def test_timeout_reconcile_and_rollback(pilot, env, monkeypatch, after_commit):
    a, _, _, _ = pilot
    plan = previews(a).json()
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
    receipt = get(a, f"/reviews/{plan['operationId']}").json()
    assert receipt["status"] == ("confirmed" if after_commit else "pending")
    assert len(saved(env)) == int(after_commit)


def test_attachment_file_actor_destination_and_revision(pilot, env, monkeypatch):
    a, b, workspace, grants = pilot
    actor = a.get("/api/v1/auth/me").json()["user"]["id"]
    wrong_actor = b.get("/api/v1/auth/me").json()["user"]["id"]
    file_id = "resumen-fixture"
    grants[workspace]["attach"] = {actor: {TO: [file_id]}, wrong_actor: {OTHER: ["turnos-fixture"]}}
    monkeypatch.setattr(settings(), "studio_gmail_draft_fixture_grants", json.dumps(grants))
    assert previews(a, attachmentId=file_id).status_code == 403
    monkeypatch.setattr(settings(), "studio_gmail_draft_fixture_attach", True)
    permitted, preview_only = get(a, "/recipients").json()["recipients"]
    metadata, = permitted["attachments"]
    assert metadata == fixture.attachment(file_id)
    assert metadata["name"] == "resumen-taller.txt" and metadata["mime"] == "text/plain"
    assert metadata["size"] > 0 and len(metadata["sha256"]) == 64
    assert "attachments" not in preview_only
    assert "attachments" not in get(b, "/recipients").json()["recipients"][0]
    assert previews(b, to=OTHER, attachmentId="turnos-fixture").status_code == 403
    assert previews(a, to=OTHER, attachmentId=file_id).status_code == 403
    assert previews(a, attachmentId="turnos-fixture").status_code == 403
    for arbitrary in ("https://example.invalid/file", "/tmp/resumen-fixture", "../resumen-fixture"):
        assert previews(a, attachmentId=arbitrary).status_code == 422

    with respx.mock(assert_all_called=False) as transport:
        remote = transport.route().respond(500)
        stale = previews(a, attachmentId=file_id).json()
        assert stale["draft"]["attachment"] == metadata
        assert confirm(b, stale).status_code == 404
        monkeypatch.setitem(fixture.FILES, file_id, ("resumen-taller.txt", "text/plain", b"updated fixture"))
        assert confirm(a, stale).status_code == 409
        assert saved(env) == []

        revoked = previews(a, attachmentId=file_id).json()
        monkeypatch.setattr(settings(), "studio_gmail_draft_fixture_attach", False)
        assert confirm(a, revoked).status_code == 409
        assert get(a, f"/reviews/{revoked['operationId']}").json()["status"] == "revoked"
        monkeypatch.setattr(settings(), "studio_gmail_draft_fixture_attach", True)

        monkeypatch.setattr(settings(), "studio_gmail_draft_fixture_save", False)
        readonly = previews(a, attachmentId=file_id).json()
        assert not readonly["canSave"] and confirm(a, readonly).status_code == 409
        monkeypatch.setattr(settings(), "studio_gmail_draft_fixture_save", True)
        plan = previews(a, attachmentId=file_id).json()
        receipt = confirm(a, plan).json()
        assert receipt["status"] == "confirmed"
        assert confirm(a, plan).status_code == 409
        stored, = saved(env)
        assert stored["attachment"] == plan["draft"]["attachment"]
        assert set(receipt) == {"fixture", "status", "operationId", "digest", "recordedAt"}
        assert post(a, "/send", attachmentId=file_id).status_code == 404
        assert not remote.called


def test_support_attachment_preview_cancelled_without_sending(pilot, env, monkeypatch):
    owner, other, workspace, grants = pilot
    actor = owner.get("/api/v1/auth/me").json()["user"]["id"]
    file_id = "resumen-fixture"
    grants[workspace]["attach"] = {actor: {TO: [file_id]}}
    monkeypatch.setattr(settings(), "studio_gmail_draft_fixture_grants", json.dumps(grants))
    monkeypatch.setattr(settings(), "studio_gmail_draft_fixture_attach", True)
    with respx.mock(assert_all_mocked=True, assert_all_called=False) as upstream:
        plan = previews(owner, attachmentId=file_id).json()
        assert plan["draft"]["attachment"] == fixture.attachment(file_id)
        assert not saved(env)
        endpoint = f"/reviews/{plan['operationId']}"
        assert post(other, endpoint + "/cancel").status_code == 404
        reopened = TestClient(app)
        assert reopened.post("/api/v1/auth/login", headers={"Origin": ORIGIN},
                             json={"email": "one@example.com", "password": PASSWORD}).is_success
        assert post(reopened, endpoint + "/cancel").json()["status"] == "cancelled"
        receipt = get(owner, endpoint).json()
        assert receipt["status"] == "cancelled" and "attachment" not in receipt
        assert confirm(owner, plan).status_code == 409
        assert not saved(env) and not upstream.calls
