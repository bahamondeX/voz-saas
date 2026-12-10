# ruff: noqa: F811
"""Validate the Composer Gmail contract on PostgreSQL, without egress or API routes."""

import base64
import json
import time
from concurrent.futures import ThreadPoolExecutor
from email import policy
from email.parser import BytesParser
from threading import Event
from uuid import UUID

import pytest
from fastapi import HTTPException
from gmail_send_contract import SCOPE, SENDER, TOKEN, FixtureGrant, GmailContract, InterceptedGmail
from test_platform import account, env  # noqa: F401
from test_studio_delivery_rehearsal import post, save

from voz import studio_gmail_draft_fixture as gmail
from voz.config import settings
from voz.db import Connection, Operation, User, Workspace
from voz.main import app
from voz.security import seal

AGENT = "synthetic-agent"
TARGET = "resumen-taller@example.test"


@pytest.fixture
def gmail_contract(env, monkeypatch):
    owner, outsider = account(), account("outside-gmail-contract@example.com")
    actor = owner.get("/api/v1/auth/me").json()["user"]["id"]
    other = outsider.get("/api/v1/auth/me").json()["user"]["id"]
    wid = owner.get("/api/v1/state").json()["workspaceId"]
    expiry = int(time.time()) + 300
    with env() as db:
        assert db.get_bind().dialect.name == "postgresql"
        db.get(Workspace, wid).agent_id = AGENT
        connection = Connection(workspace_id=wid, provider="gmail", scopes=SCOPE, expires=expiry,
                                tokens=seal({"access_token": TOKEN, "scope": SCOPE}))
        db.add(connection)
        db.commit()
        connection_id = connection.id
    for name in ("studio_gmail_draft_fixture", "studio_gmail_draft_fixture_save", "studio_gmail_draft_fixture_attach"):
        monkeypatch.setattr(settings(), name, True)
    monkeypatch.setattr(settings(), "studio_gmail_draft_fixture_grants", json.dumps({
        wid: {"revision": "draft-fixture", "expiresAt": expiry, "preview": [TARGET], "save": [TARGET],
              "attach": {actor: {TARGET: ["resumen-fixture"]}}},
    }))
    monkeypatch.setattr(settings(), "studio_delivery_rehearsal_fixture", True)
    monkeypatch.setattr(settings(), "studio_delivery_rehearsal_fixture_grants", json.dumps({
        wid: {"gmail": {"actor": actor, "target": TARGET, "revision": "rehearsal-fixture", "expiresAt": expiry}},
    }))
    return owner, actor, other, wid, connection_id


@pytest.mark.parametrize("change", ["scope", "payload", "attachment", "agent", "cancelled", "expired"])
def test_contract_rejects_changed_or_unapproved_send(env, gmail_contract, monkeypatch, change):
    owner, actor, other, wid, connection_id = gmail_contract
    draft = UUID(save(owner, "gmail", "Texto sintético revisado."))
    interceptor = InterceptedGmail()
    grant = FixtureGrant(wid, actor, AGENT, TARGET)
    with env() as db:
        signer = db.get(User, actor)
        with pytest.raises(HTTPException, match="Fixture unavailable"):
            GmailContract(interceptor, grant).prepare(db, signer, AGENT, draft)
    contract = GmailContract(interceptor, grant, enabled=True)
    with monkeypatch.context() as profile, env() as db:
        profile.setattr(settings(), "environment", "production")
        with pytest.raises(HTTPException, match="Fixture unavailable"):
            contract.prepare(db, db.get(User, actor), AGENT, draft)
    with env() as db:
        with pytest.raises(HTTPException, match="Fixture unavailable"):
            contract.prepare(db, db.get(User, other), AGENT, draft)
    with env() as db:
        signer = db.get(User, actor)
        proof = contract.prepare(db, signer, AGENT, draft)
        if change == "cancelled":
            contract.cancel(db, signer, AGENT, draft)
        elif change == "scope":
            db.get(Connection, connection_id).scopes = "https://www.googleapis.com/auth/gmail.compose"
        elif change == "agent":
            db.get(Workspace, wid).agent_id = "different-synthetic-agent"
        elif change == "expired":
            _, _, row = contract.operation(db, signer, AGENT, draft)
            row.expires = 1
        db.commit()

    if change == "payload":
        save(owner, "gmail", "Contenido distinto guardado tras la revisión.")
    if change == "attachment":
        name, mime, _ = gmail.FILES["resumen-fixture"]
        monkeypatch.setitem(gmail.FILES, "resumen-fixture", (name, mime, b"Different fixture bytes"))
    with env() as db, pytest.raises(HTTPException) as rejected:
        contract.confirm(db, db.get(User, actor), AGENT, draft, gmail.Confirm(confirm=True, digest=proof))
    assert rejected.value.status_code in {403, 404, 409}
    assert not interceptor.requests


@pytest.mark.parametrize("lose_reply", [False, True])
def test_exact_gmail_wire_contract_reserves_once_and_reconciles(env, gmail_contract, lose_reply):
    owner, actor, _, wid, _ = gmail_contract
    body = "Texto sintético <b>literal</b>."
    draft = UUID(save(owner, "gmail", body))
    reached, release = Event(), Event()

    class PausedGmail(InterceptedGmail):
        def handle(self, request):
            reached.set()
            assert release.wait(8), "The second session did not verify the reservation"
            return super().handle(request)

    interceptor = PausedGmail(lose_reply=lose_reply)
    contract = GmailContract(interceptor, FixtureGrant(wid, actor, AGENT, TARGET), enabled=True)
    assert not any(path.endswith("/send") and "/studio/fixtures/" in path for path in app.openapi()["paths"])
    simulation = post(owner, "delivery-rehearsal/gmail/reviews", draftId=str(draft)).json()
    simulated = post(owner, f"delivery-rehearsal/gmail/reviews/{simulation['operationId']}/confirm",
                     confirm=True, digest=simulation["digest"]).json()
    assert simulated["simulation"] is True and simulated["sent"] is False and not interceptor.requests

    with env() as db:
        signer = db.get(User, actor)
        proof = contract.prepare(db, signer, AGENT, draft)
        assert not interceptor.requests
    with env() as db, pytest.raises(HTTPException, match="Consult existing review"):
        contract.confirm(db, db.get(User, actor), AGENT, draft, gmail.Confirm(confirm=False, digest=proof))

    def confirm():
        with env() as db:
            return contract.confirm(db, db.get(User, actor), AGENT, draft, gmail.Confirm(confirm=True, digest=proof))

    with ThreadPoolExecutor(max_workers=1) as worker:
        attempt = worker.submit(confirm)
        try:
            assert reached.wait(8)
            interceptor.observed["unrelated-fingerprint"] = "unrelated-fixture-receipt"
            with env() as db:
                assert contract.reconcile(db, db.get(User, actor), AGENT, draft) == "uncertain"
                reserved = db.query(Operation).filter_by(workspace_id=wid, kind="gmail-intercepted-contract").one()
                assert set(json.loads(reserved.data)) == {"fingerprint"}
            with pytest.raises(HTTPException, match="Consult existing review"):
                confirm()
        finally:
            release.set()
        assert attempt.result() == ("uncertain" if lose_reply else "accepted")

    with env() as db:
        signer = db.get(User, actor)
        assert contract.reconcile(db, signer, AGENT, draft) == "accepted"
        assert contract.reconcile(db, signer, AGENT, draft) == "accepted"
        row = db.query(Operation).filter_by(workspace_id=wid, kind="gmail-intercepted-contract").one()
        assert set(json.loads(row.data)) == {"receipt"}
    with pytest.raises(HTTPException, match="Consult existing review"):
        confirm()
    assert len(interceptor.requests) == 1
    raw = base64.urlsafe_b64decode(json.loads(interceptor.requests[0].content)["raw"])
    message = BytesParser(policy=policy.default).parsebytes(raw)
    assert str(message["To"]) == TARGET and str(message["Subject"]) == "Revisión local"
    assert str(message["From"]) == SENDER
    assert not message["Cc"] and not message["Bcc"]
    assert message.get_body().get_content().rstrip("\r\n") == body
    attachment, = message.iter_attachments()
    name, mime, contents = gmail.FILES["resumen-fixture"]
    assert (attachment.get_filename(), attachment.get_content_type(), attachment.get_payload(decode=True)) == (
        name, mime, contents,
    )
