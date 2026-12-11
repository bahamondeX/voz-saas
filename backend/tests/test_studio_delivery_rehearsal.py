# ruff: noqa: F811
import base64
import json
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from email import policy
from email.parser import BytesParser

import httpx
import pytest
import respx
from fastapi.testclient import TestClient
from sqlalchemy import select
from test_platform import ORIGIN, PASSWORD, account, env, headers  # noqa: F401
from voz import studio_delivery_rehearsal as rehearsal
from voz import studio_gmail_draft_fixture as gmail
from voz import studio_slack_draft_fixture as slack
from voz.config import settings
from voz.db import Operation
from voz.main import app

ROOT = "/api/v1/studio/fixtures/"


def post(client, path, **body):
    return client.post(ROOT + path, json=body, headers=headers(client))


@pytest.fixture(params=["gmail", "slack"])
def pilot(env, monkeypatch, request):
    with env() as db:
        if db.get_bind().dialect.name != "postgresql":
            pytest.skip("Requires disposable PostgreSQL.")
    provider = request.param
    owner, other = account(), account("unbound-simulation@example.com")
    workspace = owner.get("/api/v1/state").json()["workspaceId"]
    actor = owner.get("/api/v1/auth/me").json()["user"]["id"]
    settings_obj = settings()
    expiry = int(time.time()) + 300
    target = "resumen-taller@example.test" if provider == "gmail" else "taller/C-FIX-1"
    if provider == "gmail":
        grant = {"revision": "g1", "expiresAt": expiry, "preview": [target], "save": [target],
                 "attach": {actor: {target: ["resumen-fixture"]}}}
        monkeypatch.setattr(settings_obj, "studio_gmail_draft_fixture_attach", True)
    else:
        grant = {"revision": "g1", "expiresAt": expiry, "team": "taller",
                 "read": ["C-FIX-1"], "member": ["C-FIX-1"], "save": ["C-FIX-1"]}
    for key in (f"studio_{provider}_draft_fixture", f"studio_{provider}_draft_fixture_save"):
        monkeypatch.setattr(settings_obj, key, True)
    monkeypatch.setattr(settings_obj, f"studio_{provider}_draft_fixture_grants", json.dumps({workspace: grant}))
    permission = {workspace: {provider: {"actor": actor, "target": target, "revision": "delivery-1", "expiresAt": expiry}}}
    return owner, other, workspace, provider, permission


def save(client, provider, text):
    if provider == "gmail":
        body = {"to": "resumen-taller@example.test", "subject": "Revisión local",
                "body": text, "attachmentId": "resumen-fixture"}
    else:
        channel = post(client, "slack/channels/choose", channelId="C-FIX-1").json()
        body = {"ticket": channel["ticket"], "text": text}
    plan = post(client, provider + "/reviews", **body).json()
    response = post(client, f"{provider}/reviews/{plan['operationId']}/confirm", confirm=True, digest=plan["digest"])
    assert response.status_code == 200, response.text
    return plan["operationId"]


def test_saved_draft_needs_separate_confirmation_and_one_simulation(pilot, env, monkeypatch):
    client, outsider, workspace, provider, grants = pilot
    reviews = f"delivery-rehearsal/{provider}/reviews"
    with respx.mock(assert_all_mocked=True, assert_all_called=False) as upstream:
        source = save(client, provider, "Payload inicial")
        assert post(client, reviews, draftId=source).status_code == 404
        monkeypatch.setattr(settings(), "studio_delivery_rehearsal_fixture", True)
        assert post(client, reviews, draftId=source).status_code == 403
        assert client.get("/api/v1/state").json()["deliveryRehearsalFixtures"] == []
        monkeypatch.setattr(settings(), "studio_delivery_rehearsal_fixture_grants", json.dumps(grants))
        assert client.get("/api/v1/state").json()["deliveryRehearsalFixtures"] == [provider]
        assert post(outsider, reviews, draftId=source).status_code == 404
        assert post(client, reviews, draftId=source, text="Otro texto").status_code == 422

        stale = post(client, reviews, draftId=source).json()
        assert stale["label"] == "Simulación: no enviado" and stale["sent"] is False
        assert stale["preview"].get("body", stale["preview"].get("text")) == "Payload inicial"
        if provider == "gmail":
            assert stale["preview"]["to"] == "resumen-taller@example.test"
            assert len(stale["preview"]["attachment"]["sha256"]) == 64
        else:
            assert stale["preview"]["channel"]["id"] == "C-FIX-1"
            assert stale["preview"]["channel"]["revision"] == "t1"

        source = save(client, provider, "Payload corregido")
        stale_endpoint = f"{reviews}/{stale['operationId']}/confirm"
        assert post(client, stale_endpoint, confirm=True, digest=stale["digest"]).status_code == 409
        cancel_plan = post(client, reviews, draftId=source).json()
        cancel_path = f"{reviews}/{cancel_plan['operationId']}"
        assert post(outsider, cancel_path + "/cancel").status_code == 404
        assert post(client, cancel_path + "/cancel").json()["status"] == "cancelled"
        assert post(client, cancel_path + "/confirm", confirm=True, digest=cancel_plan["digest"]).status_code == 409

        plan = post(client, reviews, draftId=source).json()
        endpoint = f"{reviews}/{plan['operationId']}"
        sibling = post(client, reviews, draftId=source).json()
        assert sibling["digest"] != plan["digest"]
        assert post(client, endpoint + "/confirm", confirm=True, digest=sibling["digest"]).status_code == 409
        assert post(client, endpoint + "/confirm", confirm=True, digest="0" * 64).status_code == 409
        assert post(client, endpoint + "/confirm", confirm=True, digest=plan["digest"], to="changed").status_code == 422
        with monkeypatch.context() as revoked:
            revoked.setattr(settings(), "studio_delivery_rehearsal_fixture_grants", "{}")
            assert post(client, endpoint + "/confirm", confirm=True, digest=plan["digest"]).status_code == 403
        with monkeypatch.context() as repinned:
            if provider == "gmail":
                original = gmail.FILES["resumen-fixture"]
                repinned.setitem(gmail.FILES, "resumen-fixture", (*original[:2], b"new synthetic content"))
            else:
                channel = slack.CHANNELS["taller"]["C-FIX-1"]
                repinned.setitem(slack.CHANNELS["taller"], channel.id, replace(channel, revision="new-fixture-revision"))
            assert post(client, endpoint + "/confirm", confirm=True, digest=plan["digest"]).status_code == 403
        with env() as db:
            assert db.get(Operation, rehearsal.receipt_key(workspace, provider)) is None
            db.get(Operation, "delivery-review:" + plan["operationId"]).expires = 1
            db.commit()
        assert client.get(ROOT + endpoint).json()["status"] == "expired"
        assert post(client, endpoint + "/confirm", confirm=True, digest=plan["digest"]).status_code == 409
        plan = post(client, reviews, draftId=source).json()
        endpoint = f"{reviews}/{plan['operationId']}"

        reopened = TestClient(app)
        assert reopened.post("/api/v1/auth/login", headers={"Origin": ORIGIN},
                             json={"email": "one@example.com", "password": PASSWORD}).is_success
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(
                lambda session: post(session, endpoint + "/confirm", confirm=True, digest=plan["digest"]),
                (client, reopened),
            ))
        assert sorted(response.status_code for response in outcomes) == [200, 409]
        receipt = reopened.get(ROOT + endpoint).json()
        assert receipt == {"simulation": True, "sent": False, "label": "Simulación: no enviado",
                           "status": "simulated", "operationId": plan["operationId"]}
        assert post(reopened, reviews, draftId=source).status_code == 409
        assert post(client, endpoint + "/confirm", confirm=True, digest=plan["digest"]).status_code == 409
        with env() as db:
            assert len(db.scalars(select(Operation).where(Operation.kind == rehearsal.RECEIPT)).all()) == 1
            assert not db.scalars(select(Operation).where(Operation.kind == "action")).all()
        assert not upstream.calls


@pytest.mark.parametrize(("environment", "acceptance"), [("development", True), ("staging", False), ("production", False)])
def test_rehearsal_stays_absent_when_flags_forced_outside_dev(pilot, monkeypatch, environment, acceptance):
    client, _, _, provider, grants = pilot
    source = save(client, provider, "Payload local")
    if environment == "production":
        client.cookies.set("__Host-voz_session", client.cookies["voz_session"])
    monkeypatch.setattr(settings(), "environment", environment)
    monkeypatch.setattr(settings(), "acceptance_environment", acceptance)
    monkeypatch.setattr(settings(), "studio_delivery_rehearsal_fixture", True)
    monkeypatch.setattr(settings(), "studio_delivery_rehearsal_fixture_grants", json.dumps(grants))
    assert client.get("/api/v1/state").json()["deliveryRehearsalFixtures"] == []
    assert post(client, f"delivery-rehearsal/{provider}/reviews", draftId=source).status_code == 404


@pytest.mark.parametrize("observed", [False, True])
def test_wire_receipt_recovers_without_replaying(pilot, env, monkeypatch, observed):
    owner, outsider, wid, provider, grants = pilot
    reviews = f"delivery-rehearsal/{provider}/reviews"
    monkeypatch.setattr(settings(), "studio_delivery_rehearsal_fixture", True)
    monkeypatch.setattr(settings(), "studio_delivery_rehearsal_fixture_grants", json.dumps(grants))
    text = "Revisión <literal>"
    draft = save(owner, provider, text)
    plan = post(owner, reviews, draftId=draft).json()
    endpoint = f"{reviews}/{plan['operationId']}"
    calls = []
    dispatch = rehearsal.transport.dispatch

    def lose_reply(which, request_data, identifier, observe):
        url, body = request_data
        calls.append((which, url, body))
        if observed:
            dispatch(which, request_data, identifier, observe)
        raise httpx.ReadTimeout("synthetic ambiguous response")

    monkeypatch.setattr(rehearsal.transport, "dispatch", lose_reply)
    with respx.mock(assert_all_mocked=True, assert_all_called=False) as upstream:
        receipt = post(owner, endpoint + "/confirm", confirm=True, digest=plan["digest"]).json()
        assert receipt["status"] == "uncertain" and receipt["sent"] is False
        assert outsider.get(ROOT + endpoint).status_code == 404
        for _ in range(2):
            assert post(owner, endpoint + "/confirm", confirm=True, digest=plan["digest"]).status_code == 409
            reply = owner.get(ROOT + endpoint).json()
            assert reply["status"] == ("simulated" if observed else "uncertain")
            assert reply["sent"] is False and "preview" not in reply
        assert not upstream.calls
    with env() as db:
        stored = db.get(Operation, rehearsal.receipt_key(wid, provider))
        assert stored.status == ("simulated" if observed else "uncertain")
        assert not db.scalars(select(Operation).where(Operation.kind == "action")).all()
    [(which, url, body)] = calls
    assert which == provider
    if provider == "gmail":
        assert url == "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"
        message = BytesParser(policy=policy.default).parsebytes(base64.urlsafe_b64decode(body["raw"]))
        assert message["To"] == "resumen-taller@example.test"
        assert message["Subject"] == "Revisión local" and not message["Cc"] and not message["Bcc"]
        assert message.get_body().get_content().strip() == text
        [attachment] = message.iter_attachments()
        assert attachment.get_payload(decode=True) == gmail.FILES["resumen-fixture"][2]
    else:
        assert url == "https://slack.com/api/chat.postMessage"
        assert body == {"channel": "C-FIX-1", "text": text, "mrkdwn": False, "parse": "none",
                        "unfurl_links": False, "unfurl_media": False}
