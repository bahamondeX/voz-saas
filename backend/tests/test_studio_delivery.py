# ruff: noqa: F811
"""Production Composer route and transport contract, intercepted before network I/O."""

import base64
import json
import time
from concurrent.futures import ThreadPoolExecutor
from email import policy
from email.parser import BytesParser
from uuid import uuid4

import httpx
import pytest
import respx
from sqlalchemy import select
from test_platform import account, env, headers  # noqa: F401
from voz import studio_delivery as delivery
from voz.config import settings
from voz.db import Connection, Operation, User
from voz.security import seal, unseal

BASE = "/api/v1/studio/delivery"


@pytest.fixture
def pilot(env, monkeypatch):
    if env.kw["bind"].dialect.name != "postgresql":
        pytest.skip("Requires disposable PostgreSQL.")
    a, b = account(), account("other@example.com")
    wid = a.get("/api/v1/state").json()["workspaceId"]
    grants = {wid: {}}
    tokens = {"gmail": "fixture-google-token", "slack": "fixture-slack-token"}
    targets = {"gmail": "receiver@example.com", "slack": "TTEST/CCHANNEL"}
    with env.begin() as db:
        user_id = db.scalar(select(User.id).where(User.email == "one@example.com"))
        for provider, scope in delivery.SCOPE.items():
            key = str(uuid4())
            meta = {"access_token": tokens[provider], "scope": scope}
            if provider == "slack":
                meta["team_id"] = "TTEST"
            else:
                meta["verified_sender"] = "sender@example.com"
            db.add(Connection(id=key, workspace_id=wid, provider=provider, expires=int(time.time()) + 3600,
                              scopes=scope, tokens=seal(meta)))
            grants[wid][provider] = {"actor": user_id, "connection": key, "target": targets[provider],
                                     "expiresAt": int(time.time()) + 3600, "revision": "a1"}
    monkeypatch.setattr(settings(), "studio_composer_delivery_grants", json.dumps(grants))
    assert a.get(BASE + "/capabilities").json() == {}
    monkeypatch.setattr(settings(), "studio_composer_delivery", True)
    assert a.get(BASE + "/capabilities").json() == targets
    assert b.get(BASE + "/capabilities").json() == {}
    return a, b, wid, grants, tokens, targets


def post(client, path, body):
    return client.post(BASE + path, headers=headers(client), json=body)


def prepare(client, provider, target, **extra):
    draft = {"revision": 0, "target": target, "text": "Mensaje de prueba", **extra}
    if provider == "gmail":
        draft["subject"] = "Asunto sintético"
    return post(client, f"/{provider}/reviews", draft)


def finish(client, path, review, **extra):
    return post(client, path + "/confirm", {"confirm": True, "digest": review["digest"], **extra})


@pytest.mark.parametrize(("provider", "scenario", "expected"), [
    ("gmail", "accepted", "accepted"), ("slack", "accepted", "accepted"),
    ("gmail", 403, "rejected"), ("slack", 429, "rejected"),
    ("gmail", "timeout", "uncertain"), ("slack", "timeout", "uncertain"),
    ("gmail", 500, "uncertain"), ("slack", "wrong_channel", "uncertain"),
    ("slack", "denied", "rejected"), ("slack", "internal_error", "uncertain"),
])
def test_live_route_one_authenticated_post_and_receipt(pilot, env, provider, scenario, expected):
    a, b, wid, _, tokens, target = pilot
    url = delivery.GMAIL_URL if provider == "gmail" else delivery.SLACK_URL

    def intercepted(request):
        with env() as db:
            claim = db.scalar(select(Operation).where(Operation.workspace_id == wid,
                                                       Operation.kind == delivery.CLAIM))
            assert claim.status == "uncertain"
        assert request.headers["Authorization"] == "Bearer " + tokens[provider]
        data = json.loads(request.content)
        if provider == "gmail":
            email = BytesParser(policy=policy.default).parsebytes(base64.urlsafe_b64decode(data["raw"]))
            assert str(email["From"]) == "sender@example.com"
            assert str(email["To"]) == target[provider]
            assert email["Subject"] == "Asunto sintético"
            assert email.get_content().strip() == "Mensaje de prueba"
            assert not email["Cc"] and not email["Bcc"] and not list(email.iter_attachments())
        else:
            assert data == {"channel": "CCHANNEL", "text": "Mensaje de prueba", "mrkdwn": False,
                            "parse": "none", "unfurl_links": False, "unfurl_media": False}
        if scenario == "timeout":
            raise httpx.ReadTimeout("synthetic", request=request)
        if isinstance(scenario, int):
            return httpx.Response(scenario, json={"error": "synthetic"})
        if provider == "gmail":
            return httpx.Response(200, json={"id": "gmail-accepted-1"})
        if scenario in {"denied", "internal_error"}:
            return httpx.Response(200, json={"ok": False, "error": "not_in_channel" if scenario == "denied" else scenario})
        return httpx.Response(200, json={"ok": True, "channel": "COTHER" if scenario == "wrong_channel" else "CCHANNEL",
                                         "ts": "100.000100"})

    with respx.mock(assert_all_called=False) as net:
        upstream = net.post(url).mock(side_effect=intercepted)
        review = prepare(a, provider, target[provider]).json()
        path = f"/{provider}/reviews/{review['operationId']}"
        assert review["status"] == "pending"
        assert not upstream.called
        assert finish(b, path, review).status_code == 404
        assert b.get(BASE + path).status_code == 404
        assert finish(a, path, review, confirm=False).status_code == 409
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(lambda _: finish(a, path, review), range(2)))
        assert {result.status_code for result in results} == {200}
        assert expected in {result.json()["status"] for result in results}
        assert a.get(BASE + path).json() == {"status": expected, "operationId": review["operationId"]}
        assert finish(a, path, review).json()["status"] == expected
        repeated = prepare(a, provider, target[provider]).json()
        assert finish(a, f"/{provider}/reviews/{repeated['operationId']}", repeated).status_code == 409
        if expected == "uncertain":
            changed = prepare(a, provider, target[provider], text="Contenido distinto").json()
            assert finish(a, f"/{provider}/reviews/{changed['operationId']}", changed).status_code == 409
        assert a.get(BASE + f"/{provider}/receipts/latest").json()["operationId"] == review["operationId"]
        assert b.get(BASE + f"/{provider}/receipts/latest").json() is None
        assert upstream.call_count == 1
    with env() as db:
        claim = db.scalar(select(Operation).where(Operation.workspace_id == wid, Operation.kind == delivery.CLAIM))
        reference = unseal(claim.data)["acknowledgment"]
        assert (reference is not None) == (expected == "accepted")
        assert tokens[provider] not in claim.data


def test_delivery_revalidates_content_revision_scope_and_team(pilot, env, monkeypatch):
    a, _b, wid, grants, _, targets = pilot
    with respx.mock(assert_all_called=False) as net:
        unexpected = net.route().respond(500)
        assert prepare(a, "gmail", "other@example.com").status_code == 409
        assert prepare(a, "slack", targets["slack"], text="<!here>").status_code == 422
        old = prepare(a, "gmail", targets["gmail"]).json()
        new = prepare(a, "gmail", targets["gmail"], text="Texto reemplazado").json()
        old_path = f"/gmail/reviews/{old['operationId']}"
        new_path = f"/gmail/reviews/{new['operationId']}"
        assert finish(a, old_path, old).status_code == 409
        assert finish(a, new_path, old).status_code == 409
        assert post(a, new_path + "/cancel", {}).json()["status"] == "cancelled"
        assert finish(a, new_path, new).status_code == 409
        notice = prepare(a, "gmail", targets["gmail"]).json()
        profile = a.get("/api/v1/state").json()["profile"]
        assert a.put("/api/v1/profile", headers=headers(a), json={**profile, "baseVersion": 0,
                                                                  "business": "Revisión distinta"}).is_success
        assert finish(a, f"/gmail/reviews/{notice['operationId']}", notice).status_code == 409
        with env.begin() as db:
            conn = db.get(Connection, grants[wid]["slack"]["connection"])
            valid = conn.tokens
            conn.tokens = seal({"access_token": "fixture", "scope": "chat:write", "team_id": "TOTHER"})
        assert prepare(a, "slack", targets["slack"], revision=1).status_code == 403
        with env.begin() as db:
            conn = db.get(Connection, grants[wid]["slack"]["connection"])
            conn.tokens = valid
        reviewed = prepare(a, "slack", targets["slack"], revision=1).json()
        with env.begin() as db:
            db.get(Connection, grants[wid]["slack"]["connection"]).scopes = "chat:write chat:write.public"
        assert finish(a, f"/slack/reviews/{reviewed['operationId']}", reviewed).status_code == 403
        monkeypatch.setattr(settings(), "legacy_action_dispatch_paused", True)
        assert prepare(a, "gmail", targets["gmail"], revision=1).status_code == 404
        assert a.get(BASE + "/capabilities").json() == {}
        assert not unexpected.called


@pytest.mark.parametrize("valid_nonce", [True, False])
def test_gmail_composer_records_only_verified_sender(pilot, env, monkeypatch, valid_nonce):
    from types import SimpleNamespace
    from urllib.parse import parse_qs, urlparse

    import jwt
    from cryptography.hazmat.primitives.asymmetric import rsa
    from voz import auth

    a, _, wid, _, _, _ = pilot
    start = a.get("/api/v1/oauth/gmail/start", follow_redirects=False)
    assert start.is_redirect
    query = parse_qs(urlparse(start.headers["location"]).query)
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    now = int(time.time())
    claims = {
        "exp": now + 300, "iat": now, "sub": "synthetic-account",
        "aud": settings().google_client_id, "iss": "https://accounts.google.com",
        "nonce": query["nonce"][0] if valid_nonce else "another_nonce",
        "email": "authorized@example.com", "email_verified": True,
    }
    jwt_token = jwt.encode(claims, key, algorithm="RS256")
    monkeypatch.setattr(auth.jwt, "PyJWKClient", lambda _: SimpleNamespace(
        get_signing_key_from_jwt=lambda _: SimpleNamespace(key=key.public_key()),
    ))
    with respx.mock(assert_all_called=True) as routes:
        routes.post("https://oauth2.googleapis.com/token").respond(200, json={
            "id_token": jwt_token, "access_token": "new-synthetic-access", "expires_in": 3600,
            "scope": f"openid email {delivery.SCOPE['gmail']}",
        })
        result = a.get("/api/v1/oauth/gmail/callback", params={"state": query["state"][0], "code": "synthetic"},
                       follow_redirects=False)
    assert result.status_code == (302 if valid_nonce else 401)
    with env() as db:
        connection = db.scalar(select(Connection).where(Connection.workspace_id == wid, Connection.provider == "gmail"))
        assert unseal(connection.tokens)["verified_sender"] == (
            "authorized@example.com" if valid_nonce else "sender@example.com"
        )
