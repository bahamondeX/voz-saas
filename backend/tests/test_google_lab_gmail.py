# ruff: noqa: F811
import base64
import json
from email import policy
from email.parser import BytesParser

import pytest
import respx
from fastapi import HTTPException
from sqlalchemy import select
from test_google_lab import lab, review, run, save  # noqa: F401
from test_platform import account, env  # noqa: F401

from voz.auth import oauth_config
from voz.config import settings
from voz.db import Connection
from voz.google_lab import PREFIX
from voz.google_lab_gmail import GMAIL

THREAD = "thread123"
ANCHOR = "message123"
CASE = "LAB-Voz-Gmail-01"
SUBJECT = "Prueba de recepción · " + CASE
MESSAGE_ID = "<lab-gmail-123@example.com>"


@pytest.fixture
def mail_lab(lab, env):
    c, _ = lab
    s = settings()
    s.acceptance_workspace_consent = True
    s.acceptance_gmail_thread_consent = True
    s.acceptance_gmail_thread = THREAD
    s.acceptance_gmail_anchor = ANCHOR
    s.acceptance_gmail_case = CASE
    s.acceptance_gmail_subject = SUBJECT
    with env() as db:
        connection = db.scalar(select(Connection).where(Connection.provider == "calendar"))
        connection.scopes += " " + PREFIX + "gmail.readonly" + " " + PREFIX + "gmail.compose"
        db.commit()
    # Start a new pinned case in the authenticated workspace.
    from test_google_lab import BASE
    from test_platform import headers

    state = c.get(BASE).json()
    state = c.put(
        BASE, headers=headers(c), json={**state["draft"], "case": CASE, "revision": state["revision"]}
    ).json()
    return c, state


def thread_payload(subject=SUBJECT, message_id=MESSAGE_ID, sender="receipt@example.com"):
    return {
        "id": THREAD,
        "messages": [
            {
                "id": ANCHOR,
                "threadId": THREAD,
                "sizeEstimate": 200,
                "snippet": "This must never reach the Studio receipt",
                "payload": {
                    "headers": [
                        {"name": "From", "value": sender},
                        {"name": "Message-ID", "value": message_id},
                        {"name": "Subject", "value": subject},
                    ]
                },
            }
        ],
    }


def body_payload(text="Prueba sintética privada: " + CASE, *, attached=False):
    decoded = text.encode()
    return {
        "id": ANCHOR,
        "threadId": THREAD,
        "payload": {
            "mimeType": "text/plain",
            "body": {
                "data": base64.urlsafe_b64encode(decoded).decode().rstrip("="),
                "size": len(decoded),
                **({"attachmentId": "no-descargar"} if attached else {}),
            },
        },
    }


def test_gmail_read_and_reply_from_authenticated_studio(mail_lab):
    c, state = mail_lab
    with respx.mock(assert_all_called=False) as mock:
        thread = mock.get(GMAIL + "/threads/" + THREAD).respond(200, json=thread_payload())
        search = mock.get(GMAIL + "/threads").respond(200, json={"threads": [{"id": THREAD}]})
        drafts = mock.post(GMAIL + "/drafts").respond(
            200, json={"id": "draft123", "message": {"threadId": THREAD}}
        )
        anchor = mock.get(GMAIL + "/messages/" + ANCHOR).respond(200, json=body_payload())
        reading = run(c, review(c, state, "mail_thread").json())
        assert reading.status_code == 200, reading.text
        assert reading.json()["status"] == "done"
        assert reading.json()["mode"] == "real"
        assert "providerFixture" not in reading.json()
        assert "referencia verificada en el mensaje" in reading.json()["result"]
        assert anchor.call_count == 1
        assert "Prueba sintética privada" not in reading.text
        assert thread.calls.last.request.url.params["format"] == "metadata"
        assert search.calls.last.request.url.params["q"] == "rfc822msgid:" + MESSAGE_ID[1:-1]
        assert MESSAGE_ID not in reading.text and "must never reach" not in reading.text
        assert THREAD not in reading.text and ANCHOR not in reading.text
        pending = review(c, state, "mail_reply").json()
        assert pending["status"] == "pending" and pending["sent"] is False
        assert pending["deliveryStatus"] == "pending_approval"
        assert SUBJECT in pending["change"] and not drafts.called
        response = run(c, pending)
        assert response.status_code == 200, response.text
        assert response.json()["status"] == "done" and response.json()["sent"] is False
        assert response.json()["deliveryStatus"] == "pending_approval"
        assert "draft123" not in response.text
        assert run(c, pending).json() == response.json()
        assert drafts.call_count == 1
        payload = json.loads(drafts.calls.last.request.content)["message"]
        assert payload["threadId"] == THREAD
        msg = BytesParser(policy=policy.default).parsebytes(base64.urlsafe_b64decode(payload["raw"]))
        assert str(msg["Subject"]) == SUBJECT
        assert str(msg["In-Reply-To"]) == str(msg["References"]) == MESSAGE_ID
        assert str(msg["To"]) == "receipt@example.com"
        assert msg["Cc"] is None and msg["Bcc"] is None
        assert [call.request.method for call in mock.calls] == ["GET", "GET", "GET", "GET", "POST"]
        assert not any("/send" in call.request.url.path for call in mock.calls)


def test_missing_scope_wrong_target_and_other_workspace_never_call_provider(mail_lab, env):
    c, state = mail_lab
    second = account("other-mail@example.com")
    with respx.mock(assert_all_called=False) as mock:
        assert review(c, state, "mail_thread", target="wrong@example.com").status_code == 403
        pending = review(c, state, "mail_reply").json()
        assert run(second, pending).status_code == 404
        with env() as db:
            grant = db.scalar(select(Connection).where(Connection.provider == "calendar"))
            grant.scopes = grant.scopes.replace(PREFIX + "gmail.readonly", "")
            db.commit()
        assert run(c, pending).status_code == 403
        assert not mock.calls


@pytest.mark.parametrize(
    "override",
    [
        {"subject": SUBJECT + "X"},
        {"sender": "stranger@example.com"},
        {"message_id": "<bad}query@example.com>"},
    ],
)
def test_wrong_provider_fixture_never_writes(mail_lab, override):
    c, state = mail_lab
    with respx.mock(assert_all_called=False) as mock:
        mock.get(GMAIL + "/threads/" + THREAD).respond(200, json=thread_payload(**override))
        drafts = mock.post(GMAIL + "/drafts").respond(200, json={})
        assert run(c, review(c, state, "mail_reply").json()).status_code in {403, 409}
        assert not drafts.called


@pytest.mark.parametrize("payload", [body_payload("Otra referencia"), body_payload(attached=True)])
def test_reject_unapproved_content_and_never_read_attachment(mail_lab, payload):
    c, state = mail_lab
    with respx.mock(assert_all_called=False) as mock:
        mock.get(GMAIL + "/threads/" + THREAD).respond(200, json=thread_payload())
        mock.get(GMAIL + "/threads").respond(200, json={"threads": [{"id": THREAD}]})
        mock.get(GMAIL + "/messages/" + ANCHOR).respond(200, json=payload)
        result = run(c, review(c, state, "mail_thread").json())
        assert result.status_code == 409
        assert "Otra referencia" not in result.text and "no-descargar" not in result.text
        assert len(mock.calls) == 3
        assert not any("attachments" in call.request.url.path for call in mock.calls)


def test_gmail_scope_only_enabled_in_explicit_acceptance(mail_lab):
    scope = PREFIX + "gmail.readonly"
    assert scope in oauth_config("calendar")["scope"].split()
    settings().acceptance_gmail_thread = ""
    with pytest.raises(HTTPException) as missing:
        oauth_config("calendar")
    assert missing.value.status_code == 409
    settings().acceptance_gmail_thread_consent = False
    assert scope not in oauth_config("calendar")["scope"].split()


def test_uncertain_reply_never_repeats_provider_write(mail_lab):
    c, state = mail_lab
    with respx.mock(assert_all_called=False) as mock:
        mock.get(GMAIL + "/threads/" + THREAD).respond(200, json=thread_payload())
        drafts = mock.post(GMAIL + "/drafts").respond(503, json={"message": "provider private details"})
        proposal = review(c, state, "mail_reply").json()
        response = run(c, proposal)
        assert response.status_code == 409
        assert "provider private details" not in response.text
        assert run(c, proposal).status_code == 409
        assert review(c, state, "mail_reply").json()["status"] == "review"
        assert drafts.call_count == 1


def test_readonly_profile_blocks_draft_even_with_existing_full_grant(mail_lab):
    client, state = mail_lab
    settings().acceptance_gmail_readonly = True
    scopes = oauth_config("calendar")["scope"].split()
    assert PREFIX + "gmail.readonly" in scopes
    assert PREFIX + "gmail.compose" not in scopes
    with respx.mock(assert_all_called=False) as http:
        preview = review(client, state, "mail_reply").json()
        assert preview["localPreviewOnly"] and preview["deliveryStatus"] == "pending_approval"
        assert preview["sent"] is False and run(client, preview).status_code == 403
        assert review(client, state, "mail_thread").status_code == 200
        assert not http.calls


@pytest.mark.parametrize("field", ["change", "attachmentId", "target", "draft"])
def test_runtime_rejects_changed_draft_payload_without_provider_effect(mail_lab, env, field):
    client, state = mail_lab
    approved = review(client, state, "mail_reply").json()
    from voz.db import Operation

    with env() as db:
        row = db.get(Operation, approved["id"])
        data = json.loads(row.data)
        replacements = {
            "change": "Asunto cambiado\n\nTexto cambiado",
            "attachmentId": "foreign-fixture",
            "target": "another@example.com",
            "draft": {**data["draft"], "service": "Cambio no revisado"},
        }
        row.data = json.dumps({**data, field: replacements[field]})
        db.commit()
    with respx.mock(assert_all_called=False) as transport:
        transport.route().respond(500)
        assert run(client, approved).status_code == 409
        assert not transport.calls
    with env() as db:
        assert db.get(Operation, approved["id"]).status == "pending"


def test_gmail_settings_pins_exact_message_and_expiry_even_with_same_recipient(mail_lab, env, monkeypatch):
    from test_platform import headers

    from voz.security import seal

    owner, _ = mail_lab
    outsider = account("outside-gmail-settings@example.com")
    base = "/api/v1/studio/integrations"
    options = owner.get(base).json()
    row = next(entry for entry in options["apps"] if entry["id"] == "gmail")
    target, = row["resources"]
    payload = {"workspace": options["workspace"], "resource": target["id"]}
    endpoint = base + "/gmail/verify"
    with respx.mock(assert_all_called=False) as remote:
        thread = remote.get(GMAIL + "/threads/" + THREAD).respond(json=thread_payload())
        search = remote.get(GMAIL + "/threads").respond(json={"threads": [{"id": THREAD}]})
        message = remote.get(GMAIL + "/messages/" + ANCHOR).respond(json=body_payload())
        assert outsider.post(endpoint, headers=headers(outsider), json=payload).status_code == 409
        assert not remote.calls
        verification = owner.post(endpoint, headers=headers(owner), json=payload)
        assert verification.status_code == 200, verification.text
        assert [call.request.method for call in remote.calls] == ["GET", "GET", "GET"]
        assert all(secret not in verification.text for secret in (THREAD, ANCHOR, MESSAGE_ID))
        assert search.calls.last.request.url.params["q"] == "rfc822msgid:" + MESSAGE_ID[1:-1]
        assignment = {**payload, "agent": options["agent"]["id"], "operations": ["read"],
                      "verification": verification.json()["id"]}
        assert owner.put(base + "/gmail/assignment", headers=headers(owner), json=assignment).json() == {
            "saved": True, "sent": False, "executed": False,
        }
        with monkeypatch.context() as changed:
            changed.setattr(settings(), "acceptance_gmail_anchor", "different-message")
            assert owner.put(base + "/gmail/assignment", headers=headers(owner), json=assignment).status_code == 409
        with env() as db:
            connection = db.scalar(select(Connection).where(Connection.provider == "calendar"))
            connection.tokens = seal({"access_token": "drifted-fixture", "scope": PREFIX + "gmail.compose"})
            db.commit()
        current = owner.get(base).json()
        gmail = next(entry for entry in current["apps"] if entry["id"] == "gmail")
        assert not gmail["connected"]
        assert gmail["resources"] == []
        assert owner.post(endpoint, headers=headers(owner), json=payload).status_code == 409
        assert thread.call_count == search.call_count == message.call_count == 1


def test_settings_mail_thread_receipt_needs_current_pin_and_read_only_grant(mail_lab, env, monkeypatch):
    from voz.db import Operation
    from voz.security import seal

    owner, state = mail_lab
    outsider = account("outside-thread-receipt@example.com")
    with respx.mock(assert_all_mocked=True, assert_all_called=False) as upstream:
        thread = upstream.get(GMAIL + "/threads/" + THREAD).respond(json=thread_payload())
        search = upstream.get(GMAIL + "/threads").respond(json={"threads": [{"id": THREAD}]})
        message = upstream.get(GMAIL + "/messages/" + ANCHOR).respond(json=body_payload())
        proposal = review(owner, state, "mail_thread").json()
        assert run(outsider, proposal).status_code == 404
        with monkeypatch.context() as changed:
            changed.setattr(settings(), "acceptance_gmail_anchor", "different-message")
            assert run(owner, proposal).status_code == 409
        assert not upstream.calls
        proposal = review(owner, state, "mail_thread").json()
        with env() as db:
            grant = db.scalar(select(Connection).where(Connection.provider == "calendar"))
            valid_token = grant.tokens
            grant.tokens = seal({"access_token": "fixture", "scope": PREFIX + "gmail.compose"})
            db.commit()
        assert run(owner, proposal).status_code == 403 and not upstream.calls
        with env() as db:
            db.scalar(select(Connection).where(Connection.provider == "calendar")).tokens = valid_token
            db.get(Operation, proposal["id"]).expires = 1
            db.commit()
        assert run(owner, proposal).status_code == 409 and not upstream.calls
        proposal = review(owner, state, "mail_thread").json()
        receipt = run(owner, proposal).json()
        assert receipt["status"] == "done" and "referencia verificada en el mensaje" in receipt["result"]
        assert all(value not in json.dumps(receipt) for value in (THREAD, ANCHOR, MESSAGE_ID, "Prueba sintética privada"))
        assert run(owner, proposal).json() == receipt
        assert thread.call_count == search.call_count == message.call_count == 1
