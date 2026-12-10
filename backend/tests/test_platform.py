import hashlib
import hmac
import json
import os
import time
from http.cookies import SimpleCookie
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
import respx
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from platform_postgres import disposable_url, verify_cluster
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from voz.config import settings
from voz.db import Base, Call, Connection, Number, ObAuthIdentity, User, Workspace, get_db
from voz.main import app

ORIGIN = "http://localhost:3000"
PASSWORD = "test-password-12345"


@pytest.fixture()
def env(request, tmp_path):
    s = settings()
    before = s.model_dump()
    s.registration_enabled = True
    s.encryption_key = Fernet.generate_key().decode()
    s.elevenlabs_api_key = "test-secret-eleven"
    s.twilio_account_sid = "ACmain"
    s.twilio_auth_token = "test-secret-twilio"
    s.elevenlabs_voice_ids = "voice-approved"
    s.preview_budget_cents = 350
    s.preview_workspace_budget_cents = 35
    s.elevenlabs_excluded_voice_ids = "someone-elses-voice"
    s.google_client_id = "google-test"
    s.google_client_secret = "google-secret"
    s.elevenlabs_webhook_secret = "hook-secret"
    database = os.environ.get("TEST_VOZ_PLATFORM_DATABASE_URL")
    expected_cluster = os.environ.get("TEST_VOZ_DISPOSABLE_PGDATA")
    if os.environ.get("VOZ_REQUIRE_TEST_POSTGRES") == "1" and not (database and expected_cluster):
        pytest.fail("PostgreSQL acceptance requires TEST_VOZ_PLATFORM_DATABASE_URL and TEST_VOZ_DISPOSABLE_PGDATA.")
    if database:
        engine = create_engine(disposable_url(database))
        if expected_cluster:
            verify_cluster(engine, expected_cluster)
        Base.metadata.drop_all(engine)
    elif getattr(request, "param", None) == "browser":
        # Concurrent HTTP and WebSocket sessions need independent connections.
        engine = create_engine(f"sqlite:///{tmp_path / 'studio.db'}")
    else:
        engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)

    def dependency():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = dependency
    yield factory
    app.dependency_overrides.clear()
    for key, value in before.items():
        setattr(s, key, value)
    engine.dispose()


def account(email="one@example.com"):
    c = TestClient(app)
    r = c.post(
        "/api/v1/auth/register",
        json={"email": email, "password": PASSWORD, "name": "Piloto"},
        headers={"Origin": ORIGIN},
    )
    assert r.status_code == 201, r.text
    return c


def headers(c):
    return {"Origin": ORIGIN, "X-CSRF-Token": c.cookies["voz_csrf"]}


def activate(factory, email="one@example.com", credit=1000):
    with factory() as db:
        u = db.scalar(select(User).where(User.email == email))
        w = db.scalar(select(Workspace).where(Workspace.owner_id == u.id))
        w.purchase_enabled = True
        w.balance_cents = credit
        w.agent_id = "agent-one" if email.startswith("one") else "agent-two"
        db.commit()
        return w.id


def test_sessions_csrf_and_tenant_isolation(env):
    a, b = account(), account("two@example.com")
    assert a.put("/api/v1/profile", json={"business": "A"}).status_code == 403
    assert a.put("/api/v1/profile", json={"business": "A"}, headers=headers(a)).status_code == 200
    assert a.get("/api/v1/state").json()["profile"]["business"] == "A"
    data = b.get("/api/v1/state").json()
    assert data["profile"]["business"] == "Mi negocio"
    assert "test-secret" not in json.dumps(data)
    assert TestClient(app).get("/api/v1/state").status_code == 401
    assert a.post("/api/v1/auth/logout", headers=headers(a)).status_code == 200
    assert a.get("/api/v1/state").status_code == 401


def test_registration_and_provider_operations_fail_closed(env):
    a = account()
    settings().registration_enabled = False
    assert (
        TestClient(app)
        .post(
            "/api/v1/auth/register",
            json={"email": "x@example.com", "password": PASSWORD},
            headers={"Origin": ORIGIN},
        )
        .status_code
        == 403
    )
    assert a.post("/api/v1/agent/publish", json={}, headers=headers(a)).status_code == 403
    assert a.get("/api/v1/numbers/search").status_code == 403
    assert (
        a.put("/api/v1/profile", json={"voiceId": "someone-elses-voice"}, headers=headers(a)).status_code
        == 400
    )


PRICE = {"price_unit": "USD", "phone_number_prices": [{"number_type": "local", "current_price": "1.15"}]}


@respx.mock
def test_purchase_is_scoped_prepaid_and_idempotent(env):
    a, b = account(), account("two@example.com")
    workspace_id = activate(env)
    activate(env, "two@example.com")
    respx.get("https://pricing.twilio.com/v1/PhoneNumbers/Countries/US").mock(
        return_value=httpx.Response(200, json=PRICE)
    )
    respx.get("https://api.twilio.com/2010-04-01/Accounts/ACmain/AvailablePhoneNumbers/US/Local.json").mock(
        return_value=httpx.Response(
            200, json={"available_phone_numbers": [{"phone_number": "+18382720000", "locality": "Test", "capabilities": {"voice": True}}]}
        )
    )
    q = a.get("/api/v1/numbers/search").json()["numbers"][0]
    assert q["monthlyCents"] == 1260
    assert (
        b.post(
            "/api/v1/numbers/buy", json={"quote": q["quote"], "confirm": True}, headers=headers(b)
        ).status_code
        == 404
    )
    sub = respx.post("https://api.twilio.com/2010-04-01/Accounts.json").mock(
        return_value=httpx.Response(200, json={"sid": "ACsub", "auth_token": "sub-secret"})
    )
    buy = respx.post("https://api.twilio.com/2010-04-01/Accounts/ACsub/IncomingPhoneNumbers.json").mock(
        return_value=httpx.Response(200, json={"sid": "PNtest", "phone_number": "+18382720000"})
    )
    imported = respx.post("https://api.elevenlabs.io/v1/convai/phone-numbers").mock(
        return_value=httpx.Response(200, json={"phone_number_id": "phnum-test"})
    )
    respx.patch("https://api.elevenlabs.io/v1/convai/phone-numbers/phnum-test").mock(
        return_value=httpx.Response(200, json={})
    )
    result = a.post("/api/v1/numbers/buy", json={"quote": q["quote"], "confirm": True}, headers=headers(a))
    assert result.status_code == 200, result.text
    assert (
        a.post(
            "/api/v1/numbers/buy", json={"quote": q["quote"], "confirm": True}, headers=headers(a)
        ).status_code
        == 200
    )
    assert buy.call_count == sub.call_count == imported.call_count == 1
    assert json.loads(imported.calls[0].request.content)["sid"] == "ACsub"
    assert a.get("/api/v1/state").json()["balanceCents"] == 685
    assert b.get("/api/v1/state").json()["numbers"] == []
    with env() as db:
        stored = db.get(Number, "PNtest")
        assert stored.workspace_id == workspace_id
        assert stored.eleven_id == "phnum-test"
        assert db.get(Workspace, workspace_id).twilio_sid == "ACsub"


@respx.mock
def test_insufficient_balance_never_buys(env):
    a = account()
    activate(env, credit=0)
    respx.get("https://pricing.twilio.com/v1/PhoneNumbers/Countries/US").mock(
        return_value=httpx.Response(200, json=PRICE)
    )
    respx.get("https://api.twilio.com/2010-04-01/Accounts/ACmain/AvailablePhoneNumbers/US/Local.json").mock(
        return_value=httpx.Response(200, json={"available_phone_numbers": [{"phone_number": "+18382720000", "capabilities": {"voice": True}}]})
    )
    q = a.get("/api/v1/numbers/search").json()["numbers"][0]["quote"]
    assert (
        a.post("/api/v1/numbers/buy", json={"quote": q, "confirm": True}, headers=headers(a)).status_code
        == 402
    )
    assert all(c.request.method == "GET" for c in respx.calls)


@respx.mock
def test_uncertain_purchase_is_not_repeated(env):
    a = account()
    activate(env)
    respx.get("https://pricing.twilio.com/v1/PhoneNumbers/Countries/US").mock(
        return_value=httpx.Response(200, json=PRICE)
    )
    respx.get("https://api.twilio.com/2010-04-01/Accounts/ACmain/AvailablePhoneNumbers/US/Local.json").mock(
        return_value=httpx.Response(200, json={"available_phone_numbers": [{"phone_number": "+18382720000", "capabilities": {"voice": True}}]})
    )
    respx.post("https://api.twilio.com/2010-04-01/Accounts.json").mock(
        return_value=httpx.Response(200, json={"sid": "ACsub", "auth_token": "secret"})
    )
    purchase = respx.post("https://api.twilio.com/2010-04-01/Accounts/ACsub/IncomingPhoneNumbers.json").mock(
        side_effect=httpx.ReadTimeout("uncertain")
    )
    q = a.get("/api/v1/numbers/search").json()["numbers"][0]["quote"]
    payload = {"quote": q, "confirm": True}
    assert a.post("/api/v1/numbers/buy", json=payload, headers=headers(a)).status_code == 502
    assert a.post("/api/v1/numbers/buy", json=payload, headers=headers(a)).status_code == 409
    assert purchase.call_count == 1


def test_oauth_state_bound_to_browser_and_single_use(env):
    a = account()
    start = a.get("/api/v1/oauth/calendar/start", follow_redirects=False)
    params = parse_qs(urlparse(start.headers["location"]).query)
    assert params["code_challenge_method"] == ["S256"]
    assert params["redirect_uri"] == [ORIGIN + "/api/v1/oauth/calendar/callback"]
    state = params["state"][0]
    path = "/api/v1/oauth/calendar/callback?state=" + state + "&error=access_denied"
    assert TestClient(app).get(path).status_code == 400
    assert a.get(path, follow_redirects=False).status_code == 302
    assert a.get(path, follow_redirects=False).status_code == 400


def test_signed_webhook_deduplicates_and_scopes(env):
    a, b = account(), account("two@example.com")
    activate(env)
    body = {
        "type": "post_call_transcription",
        "data": {
            "agent_id": "agent-one",
            "conversation_id": "conv-one",
            "metadata": {"call_duration_secs": 40},
            "analysis": {
                "transcript_summary": "Prueba",
                "data_collection_results": {
                    "name": {"value": "Cliente"},
                    "contact": {"value": "test@example.com"},
                },
            },
        },
    }
    raw = json.dumps(body).encode()
    timestamp = str(int(time.time()))
    signature = hmac.new(b"hook-secret", timestamp.encode() + b"." + raw, hashlib.sha256).hexdigest()
    assert a.post("/api/v1/hooks/elevenlabs", content=raw).status_code == 401
    for _ in range(2):
        assert (
            a.post(
                "/api/v1/hooks/elevenlabs",
                content=raw,
                headers={"elevenlabs-signature": f"t={timestamp},v0={signature}"},
            ).status_code
            == 200
        )
    assert len(a.get("/api/v1/leads").json()["leads"]) == 1
    assert b.get("/api/v1/leads").json()["leads"] == []
    with env() as db:
        assert len(list(db.scalars(select(Call)))) == 1


def test_body_limit_and_mcp_disabled(env):
    assert TestClient(app).post("/api/v1/hooks/elevenlabs", content=b"x" * 256001).status_code == 413
    assert TestClient(app).post("/mcp", json={}).status_code == 503


@respx.mock
def test_agent_provisioning_keeps_tool_credentials_server_side(env):
    a = account()
    wid = activate(env)
    with env() as db:
        db.get(Workspace, wid).agent_id = None
        db.add(Connection(workspace_id=wid, provider="calendar", tokens="fixture", scopes="", expires=0))
        db.commit()
    respx.get("https://api.elevenlabs.io/v1/voices/voice-approved").mock(
        return_value=httpx.Response(200, json={"voice_id": "voice-approved"})
    )
    secret = respx.post("https://api.elevenlabs.io/v1/convai/secrets").mock(
        return_value=httpx.Response(200, json={"secret_id": "secret-scoped"})
    )
    tool = respx.post("https://api.elevenlabs.io/v1/convai/tools").mock(
        return_value=httpx.Response(200, json={"id": "tool-scoped"})
    )
    agent = respx.post("https://api.elevenlabs.io/v1/convai/agents/create").mock(
        return_value=httpx.Response(200, json={"agent_id": "agent-created"})
    )
    respx.patch("https://api.elevenlabs.io/v1/convai/agents/agent-created").mock(
        return_value=httpx.Response(200, json={})
    )
    for _ in range(2):
        r = a.post("/api/v1/agent/publish", json={}, headers=headers(a))
        assert r.status_code == 200, r.text
    assert secret.call_count == tool.call_count == agent.call_count == 1
    payload = json.loads(agent.calls[0].request.content)
    assert payload["conversation_config"]["agent"]["prompt"]["tool_ids"] == ["tool-scoped"]
    assert "secret-scoped" not in a.get("/api/v1/state").text


def mail_approval(client, action_id):
    review = next(action for action in client.get("/api/v1/actions").json()["actions"] if action["id"] == action_id)
    response = client.post(f"/api/v1/actions/{action_id}/mail-approval", headers=headers(client),
                           json={"confirm": True, "revision": review["revision"]})
    assert response.is_success, response.text
    return {"confirm": True, "mailApprovalProof": response.json()["proof"]}


@respx.mock
def test_agent_only_drafts_owner_approves_email(env, monkeypatch):
    from voz.db import Connection, ToolCredential
    from voz.security import digest, seal

    a, b = account(), account("two@example.com")
    wid = activate(env)
    with env() as db:
        db.add(
            ToolCredential(
                workspace_id=wid,
                token_hash=digest("scoped-tool-token"),
                token=seal({"value": "scoped-tool-token"}),
            )
        )
        db.add(
            Connection(
                workspace_id=wid,
                provider="gmail",
                tokens=seal({"access_token": "google-token"}),
                expires=int(time.time()) + 3600,
                scopes="https://www.googleapis.com/auth/gmail.send",
            )
        )
        db.commit()
    message = {
        "action": "email",
        "provider": "gmail",
        "title": "Confirmación",
        "email": "cliente@example.com",
        "message": "Gracias por llamar.",
    }
    path = "/agent-tools/" + wid + "/request"
    assert a.post(path, json=message).status_code == 401
    for provider, action in (("notion", "create-child"), ("zendesk", "append-internal-note")):
        denied = a.post(path, json={"provider": provider, "action": action},
                        headers={"X-VOZ-Tool-Key": "scoped-tool-token"})
        assert denied.status_code == 422
    assert not a.get("/api/v1/actions").json()["actions"]
    for _ in range(2):
        r = a.post(path, json=message, headers={"X-VOZ-Tool-Key": "scoped-tool-token"})
        assert r.status_code == 200, r.text
        assert r.json()["status"] == "approval"
    assert len(respx.calls) == 0
    actions = a.get("/api/v1/actions").json()["actions"]
    assert len(actions) == 1
    action_id = actions[0]["id"]
    endpoint = "/api/v1/actions/" + action_id + "/execute"
    assert a.post(endpoint, json={"confirm": True}, headers=headers(a)).status_code == 409
    approved = mail_approval(a, action_id)
    with monkeypatch.context() as readonly:
        readonly.setattr(settings(), "acceptance_gmail_readonly", True)
        assert a.post(path, json=message, headers={"X-VOZ-Tool-Key": "scoped-tool-token"}).status_code == 403
        assert a.post(endpoint, json=approved, headers=headers(a)).status_code == 403
        assert not respx.calls
    with env() as db:
        connection = db.query(Connection).filter_by(workspace_id=wid, provider="gmail").one()
        connection.tokens = seal({"access_token": "read-only-fixture", "scope": "https://www.googleapis.com/auth/gmail.readonly"})
        db.commit()
    assert a.post(endpoint, json=approved, headers=headers(a)).status_code == 403
    assert not respx.calls
    with env() as db:
        connection = db.query(Connection).filter_by(workspace_id=wid, provider="gmail").one()
        connection.tokens = seal({"access_token": "google-token"})
        db.commit()
    assert b.post(endpoint, json={"confirm": True}, headers=headers(b)).status_code == 404
    send = respx.post("https://gmail.googleapis.com/gmail/v1/users/me/messages/send").mock(
        return_value=httpx.Response(200, json={"id": "sent"})
    )
    assert a.post(endpoint, json=approved, headers=headers(a)).status_code == 409
    approved = mail_approval(a, action_id)
    for _ in range(2):
        assert a.post(endpoint, json=approved, headers=headers(a)).status_code == 200
    assert send.call_count == 1
    assert a.get(endpoint.removesuffix("/execute") + "/mail-status").json()["status"] == "accepted"
    assert a.get("/api/v1/actions").json()["actions"] == []


@respx.mock
def test_outlook_no_content_response_is_success(env):
    import asyncio

    from voz.providers import remote

    respx.post("https://graph.microsoft.com/v1.0/me/sendMail").mock(return_value=httpx.Response(202))
    assert asyncio.run(remote("POST", "https://graph.microsoft.com/v1.0/me/sendMail", payload={})) == {}


@respx.mock
def test_google_link_requires_session_and_verified_claims(env, monkeypatch):
    from types import SimpleNamespace

    import jwt
    from cryptography.hazmat.primitives.asymmetric import rsa

    from voz.db import OAuthState
    from voz.security import digest

    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    monkeypatch.setattr(
        jwt.PyJWKClient,
        "get_signing_key_from_jwt",
        lambda self, token: SimpleNamespace(key=private.public_key()),
    )
    assert TestClient(app).get("/api/v1/oauth/google-link/start").status_code == 401
    a = account()
    start = a.get("/api/v1/oauth/google-link/start", follow_redirects=False)
    params = parse_qs(urlparse(start.headers["location"]).query)
    state = params["state"][0]
    with env() as db:
        nonce = db.get(OAuthState, digest(state)).nonce
    now = int(time.time())
    token = jwt.encode(
        {
            "sub": "google-sub-one",
            "email": "one@example.com",
            "email_verified": True,
            "nonce": nonce,
            "aud": "google-test",
            "iss": "https://accounts.google.com",
            "iat": now,
            "exp": now + 300,
        },
        private,
        algorithm="RS256",
    )
    respx.post("https://oauth2.googleapis.com/token").mock(
        return_value=httpx.Response(200, json={"id_token": token})
    )
    callback = "/api/v1/oauth/google-link/callback?state=" + state + "&code=one-use-code"
    assert a.get(callback, follow_redirects=False).status_code == 302
    assert a.get("/api/v1/state").json()["user"]["googleLinked"] is True
    assert a.get(callback, follow_redirects=False).status_code == 400
    assert account("two@example.com").get("/api/v1/state").json()["user"]["googleLinked"] is False


def ob_session(mocked):
    s = settings()
    s.ob_auth_enabled = True
    s.ob_auth_client_id = "voz-test"
    session = mocked.get(s.ob_auth_nitro_origin + "/auth/session")

    def respond(request):
        cookie = SimpleCookie(request.headers["cookie"]).get("ob_fixture")
        subject = cookie.value if cookie else "revoked"
        data = None if subject == "revoked" else {
            "user": {
                "sub": subject, "email": "one@example.com", "emailVerified": True,
                "provider": "Google", "mfa": False,
            },
            "expiresAt": int(time.time()) + (-60 if subject == "expired" else 60),
        }
        issuer = "https://another.example" if subject == "foreign" else s.ob_auth_domain
        return httpx.Response(200, json={"issuer": issuer, "clientId": s.ob_auth_client_id, "session": data})

    session.mock(side_effect=respond)
    return session


def test_ob_auth_requires_proof_and_preserves_original_workspace(env):
    client = account()
    account("two@example.com")
    workspace_id = activate(env, credit=1875)
    from voz.security import seal

    with env() as db:
        workspace = db.get(Workspace, workspace_id)
        owner_id = workspace.owner_id
        db.add(Number(sid="test-sid", workspace_id=workspace_id, number="+12025550123", monthly_cents=333))
        db.add(Connection(workspace_id=workspace_id, provider="gmail", tokens=seal({"refresh_token": "test"}),
                          scopes="https://www.googleapis.com/auth/gmail.send", expires=0))
        db.commit()

    write = {"Origin": ORIGIN, "X-VOZ-Request": "1"}
    link = "/api/v1/auth/ob/link"
    credentials = {"email": "one@example.com", "password": PASSWORD}
    with respx.mock as mocked:
        portal = ob_session(mocked)
        assert client.get("/api/v1/state", headers={"X-Ob-Subject": "ob-one"}).status_code == 401
        assert client.post("/api/v1/auth/login", json=credentials, headers=write).status_code == 404
        client.cookies.set("ob_fixture", "ob-one")
        assert client.get("/api/v1/auth/ob/account").json()["linked"] is False
        assert client.get("/api/v1/state").status_code == 401
        assert client.post("/api/v1/auth/ob/register", json={}, headers=write).status_code == 409
        assert client.post(link, json=credentials, headers={"Origin": ORIGIN}).status_code == 403
        assert client.post(link, json={**credentials, "password": "wrong-password"}, headers=write).status_code == 401
        assert client.post(link, json=credentials, headers=write).json()["user"]["id"] == owner_id
        assert client.post(link, json=credentials, headers=write).status_code == 200
        assert client.post(link, json={**credentials, "email": "two@example.com"}, headers=write).status_code == 409
        assert client.get("/api/v1/oauth/google/start").status_code == 404
        state = client.get("/api/v1/state").json()
        assert state["balanceCents"] == 1875 and state["agentReady"]
        assert state["balancePenCents"] == 7500
        assert state["user"]["emailVerified"] is True
        assert state["numbers"][0]["number"] == "+12025550123"
        assert next(c for c in state["connections"] if c["id"] == "gmail")["connected"]
        assert client.put("/api/v1/profile", json={"business": "VOZ"}, headers=write).status_code == 200
        assert client.put("/api/v1/profile", json={}, headers={**write, "Origin": "https://other.test"}).status_code == 403
        start = client.get("/api/v1/oauth/calendar/start", follow_redirects=False)
        assert start.status_code == 302 and "calendar.events" in start.headers["location"]
        for credential, status in (("ob-two", 401), ("revoked", 401), ("expired", 401), ("foreign", 503)):
            client.cookies.set("ob_fixture", credential)
            assert client.get("/api/v1/state").status_code == status
        client.cookies.set("ob_fixture", "ob-two")
        assert client.post(link, json=credentials, headers=write).status_code == 409
        portal.mock(side_effect=httpx.ReadTimeout("Nitro unavailable"))
        assert client.get("/api/v1/state").status_code == 503
    with env() as db:
        assert db.scalar(select(ObAuthIdentity)).user_id == owner_id
        assert db.get(Workspace, workspace_id).agent_id == "agent-one"


def test_ob_auth_google_proof_requires_original_subject_and_same_ob_identity(env, monkeypatch):
    from types import SimpleNamespace

    import jwt
    from cryptography.hazmat.primitives.asymmetric import rsa

    from voz.db import OAuthState
    from voz.security import digest

    account()
    with env() as db:
        user = db.scalar(select(User))
        user.password_hash = None
        user.google_sub = "original-google-sub"
        owner_id = user.id
        db.commit()
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    monkeypatch.setattr(jwt.PyJWKClient, "get_signing_key_from_jwt",
                        lambda *_: SimpleNamespace(key=private.public_key()))
    client = TestClient(app)
    write = {"Origin": ORIGIN, "X-VOZ-Request": "1"}
    path = "/api/v1/oauth/google-migration"
    client.cookies.set("ob_fixture", "ob-one")
    with respx.mock as mocked:
        ob_session(mocked)
        exchange = mocked.post("https://oauth2.googleapis.com/token")
        for google_sub, current_ob_sub, expected in (
            ("original-google-sub", "other-ob-sub", 403),
            ("different-google-sub", "ob-one", 302),
            ("original-google-sub", "ob-one", 302),
        ):
            start = client.post(path + "/start", headers=write)
            params = parse_qs(urlparse(start.json()["url"]).query)
            assert params["scope"] == ["openid email"] and "access_type" not in params
            state = params["state"][0]
            with env() as db:
                nonce = db.get(OAuthState, digest(state)).nonce
            now = int(time.time())
            token = jwt.encode({
                "sub": google_sub, "email": "one@example.com", "email_verified": True,
                "nonce": nonce, "aud": "google-test", "iss": "https://accounts.google.com",
                "iat": now, "exp": now + 300,
            }, private, algorithm="RS256")
            exchange.respond(json={"id_token": token})
            client.cookies.set("ob_fixture", current_ob_sub)
            callback = path + "/callback?state=" + state + "&code=test-code"
            result = client.get(callback, follow_redirects=False)
            assert result.status_code == expected
            client.cookies.set("ob_fixture", "ob-one")
            if google_sub != "original-google-sub":
                assert result.headers["location"].endswith("/acceder?link=unmatched")
                assert client.get("/api/v1/state").status_code == 401
            elif expected == 302:
                assert result.headers["location"].endswith("/panel")
                assert client.get("/api/v1/auth/me").json()["user"]["id"] == owner_id
            assert client.get(callback, follow_redirects=False).status_code == 400
        assert exchange.call_count == 2


def payment_settings():
    s = settings()
    s.payments_enabled = True
    s.mercado_pago_access_token = "test-mp-secret"
    s.mercado_pago_webhook_secret = "test-mp-webhook"
    s.mercado_pago_collector_id = "123"
    s.mercado_pago_live_mode = False
    s.api_url = "https://api.test.example"
    s.app_url = "https://app.test.example"
    # Synthetic offer for tests, not a published commercial price or exchange rate.
    s.billing_catalog_json = json.dumps(
        [{"sku": "test", "title": "Paquete de prueba", "priceCents": 4000, "creditCents": 1000}]
    )


def pay_headers(c):
    return {"Origin": settings().app_url, "X-CSRF-Token": c.cookies["voz_csrf"]}


def signed_mp(c, payment_id="9001", valid=True, milliseconds=True):
    ts = str(int(time.time() * (1000 if milliseconds else 1)))
    request_id = "request-payment-test"
    template = f"id:{payment_id};request-id:{request_id};ts:{ts};"
    signature = hmac.new(
        settings().mercado_pago_webhook_secret.encode(), template.encode(), hashlib.sha256
    ).hexdigest()
    return c.post(
        "/api/v1/hooks/mercadopago?data.id=" + payment_id,
        json={"type": "payment"},
        headers={"X-Request-Id": request_id, "X-Signature": f"ts={ts},v1={signature if valid else 'bad'}"},
    )


def mp_checkout_mock():
    return respx.post("https://api.mercadopago.com/checkout/preferences").mock(
        return_value=httpx.Response(
            201,
            json={
                "id": "preference-test",
                "sandbox_init_point": "https://sandbox.mercadopago.com.pe/checkout/v1/redirect?pref_id=test",
            },
        )
    )


def mp_payment(order_id, **overrides):
    return {
        "id": 9001,
        "collector_id": 123,
        "live_mode": False,
        "external_reference": order_id,
        "currency_id": "PEN",
        "transaction_amount": 40,
        "transaction_amount_refunded": 0,
        "status": "approved",
        **overrides,
    }


@respx.mock
def test_checkout_scopes_orders_and_trusts_server_prices(env):
    from uuid import uuid4

    a, b = account(), account("two@example.com")
    activate(env, credit=0)
    activate(env, "two@example.com", credit=0)
    assert a.get("/api/v1/billing").json()["available"] is False
    payment_settings()
    checkout = mp_checkout_mock()
    order_id = str(uuid4())
    body = {"sku": "test", "requestId": order_id}
    assert (
        a.post("/api/v1/billing/checkout", json={**body, "priceCents": 1}, headers=pay_headers(a)).status_code
        == 422
    )
    assert a.post("/api/v1/billing/checkout", json=body).status_code == 403
    result = a.post("/api/v1/billing/checkout", json=body, headers=pay_headers(a))
    assert result.status_code == 200, result.text
    assert a.post("/api/v1/billing/checkout", json=body, headers=pay_headers(a)).json() == result.json()
    assert checkout.call_count == 1
    request = json.loads(checkout.calls[0].request.content)
    assert request["items"][0]["unit_price"] == 40
    assert request["items"][0]["currency_id"] == "PEN"
    assert b.post("/api/v1/billing/checkout", json=body, headers=pay_headers(b)).status_code == 404
    assert b.get("/api/v1/billing").json()["orders"] == []
    assert a.get("/api/v1/state").json()["balanceCents"] == 0
    assert "test-mp-secret" not in a.get("/api/v1/billing").text


@respx.mock
def test_verified_payment_exactly_once_and_refund_reversal(env):
    from uuid import uuid4

    from voz.db import BillingOrder, BillingPayment

    a = account()
    workspace_id = activate(env, credit=0)
    payment_settings()
    mp_checkout_mock()
    order_id = str(uuid4())
    body = {"sku": "test", "requestId": order_id}
    assert a.post("/api/v1/billing/checkout", json=body, headers=pay_headers(a)).status_code == 200
    route = respx.get("https://api.mercadopago.com/v1/payments/9001")
    route.mock(return_value=httpx.Response(200, json=mp_payment(order_id, status="pending")))
    assert signed_mp(a, valid=False).status_code == 401
    assert not route.called
    assert signed_mp(a).status_code == 200
    assert a.get("/api/v1/state").json()["balanceCents"] == 0
    route.mock(return_value=httpx.Response(200, json=mp_payment(order_id)))
    assert signed_mp(a).status_code == 200
    assert signed_mp(a, milliseconds=False).status_code == 200
    assert a.get("/api/v1/state").json()["balanceCents"] == 1000
    # A second real payment for the same preference is flagged for refund/review, never credited twice.
    respx.get("https://api.mercadopago.com/v1/payments/9002").mock(
        return_value=httpx.Response(200, json=mp_payment(order_id, id=9002))
    )
    assert signed_mp(a, "9002").json()["review"] is True
    assert a.get("/api/v1/state").json()["balanceCents"] == 1000
    route.mock(return_value=httpx.Response(200, json=mp_payment(order_id, transaction_amount_refunded=10)))
    assert signed_mp(a).status_code == 200
    assert a.get("/api/v1/state").json()["balanceCents"] == 750
    # Stale approved events cannot restore already refunded credit.
    route.mock(return_value=httpx.Response(200, json=mp_payment(order_id)))
    assert signed_mp(a).status_code == 200
    assert a.get("/api/v1/state").json()["balanceCents"] == 750
    with env() as db:
        db.get(Workspace, workspace_id).balance_cents = 100  # Simulate earlier consumption.
        db.commit()
    route.mock(return_value=httpx.Response(200, json=mp_payment(order_id, status="charged_back")))
    assert signed_mp(a).status_code == 200
    assert signed_mp(a).status_code == 200
    assert a.get("/api/v1/state").json()["balanceCents"] == -650
    with env() as db:
        assert db.get(BillingOrder, order_id).workspace_id == workspace_id
        assert db.get(BillingOrder, order_id).status == "reversed"
        assert db.get(BillingPayment, "9001").reversed_cents == 1000


@pytest.mark.parametrize(
    "overrides",
    [
        {"collector_id": 999},
        {"live_mode": True},
        {"transaction_amount": 0.01},
        {"currency_id": "USD"},
    ],
)
@respx.mock
def test_payment_must_match_merchant_environment_and_order(env, overrides):
    from uuid import uuid4

    a = account()
    activate(env, credit=0)
    payment_settings()
    mp_checkout_mock()
    order_id = str(uuid4())
    a.post("/api/v1/billing/checkout", json={"sku": "test", "requestId": order_id}, headers=pay_headers(a))
    respx.get("https://api.mercadopago.com/v1/payments/9001").mock(
        return_value=httpx.Response(200, json=mp_payment(order_id, **overrides))
    )
    assert signed_mp(a).status_code == 400
    assert a.get("/api/v1/state").json()["balanceCents"] == 0


@respx.mock
def test_uncertain_checkout_never_repeats_provider_creation(env):
    from uuid import uuid4

    a = account()
    activate(env, credit=0)
    payment_settings()
    route = respx.post("https://api.mercadopago.com/checkout/preferences").mock(
        side_effect=httpx.ReadTimeout("timeout")
    )
    body = {"sku": "test", "requestId": str(uuid4())}
    assert a.post("/api/v1/billing/checkout", json=body, headers=pay_headers(a)).status_code == 502
    assert a.post("/api/v1/billing/checkout", json=body, headers=pay_headers(a)).status_code == 409
    assert route.call_count == 1
    assert a.get("/api/v1/state").json()["balanceCents"] == 0


@respx.mock
def test_inventory_pages_through_bounded_provider_sample(env):
    a, b = account(), account("two@example.com")
    price = respx.get("https://pricing.twilio.com/v1/PhoneNumbers/Countries/US").mock(
        return_value=httpx.Response(200, json=PRICE)
    )
    numbers = [{"phone_number": f"+14155550{i:03}", "capabilities": {"voice": True}} for i in range(23)]
    inventory = respx.get("https://api.twilio.com/2010-04-01/Accounts/ACmain/AvailablePhoneNumbers/US/Local.json").mock(
        return_value=httpx.Response(200, json={"available_phone_numbers": numbers})
    )
    first = a.get("/api/v1/numbers/search", params={"area": "415"})
    assert first.status_code == 200 and len(first.json()["numbers"]) == 20
    cursor = first.json()["nextCursor"]
    assert b.get("/api/v1/numbers/search", params={"area": "415", "cursor": cursor}).status_code == 400
    second = a.get("/api/v1/numbers/search", params={"area": "415", "cursor": cursor}).json()
    assert [item["number"] for item in second["numbers"]] == [item["phone_number"] for item in numbers[20:]]
    assert second["nextCursor"] is None and inventory.call_count == 1 and price.call_count == 2


@respx.mock
def test_preview_is_separate_and_uses_the_selected_documents(env):
    from voz.db import KnowledgeDocument

    client = account()
    wid = activate(env)
    with env() as db:
        db.add(KnowledgeDocument(workspace_id=wid, name="tarifas.md", markdown="La garantía es de 37 días."))
        db.commit()
    respx.get("https://api.elevenlabs.io/v1/voices/voice-approved").mock(
        return_value=httpx.Response(200, json={"voice_id": "voice-approved", "category": "professional"})
    )
    knowledge = respx.post("https://api.elevenlabs.io/v1/convai/knowledge-base/text").mock(
        return_value=httpx.Response(200, json={"id": "preview-doc"})
    )
    create = respx.post("https://api.elevenlabs.io/v1/convai/agents/create").mock(
        return_value=httpx.Response(200, json={"agent_id": "temp-agent"})
    )
    payload = {"voiceId": "voice-approved", "greeting": "Saludo de prueba"}
    result = client.post("/api/v1/agent/preview", json=payload, headers=headers(client))
    assert result.status_code == 200 and result.json()["ticket"] and result.json()["sessionId"]
    provider_config = json.loads(create.calls.last.request.content)
    assert provider_config["conversation_config"]["agent"]["first_message"] == payload["greeting"]
    prompt = provider_config["conversation_config"]["agent"]["prompt"]
    assert not prompt.get("tool_ids") and prompt["rag"]["enabled"]
    assert prompt["knowledge_base"][0]["id"] == "preview-doc"
    assert "37 días" in json.loads(knowledge.calls.last.request.content)["text"]
    assert client.post("/api/v1/agent/preview", json=payload, headers=headers(client)).status_code == 409
    with env() as db:
        workspace = db.get(Workspace, wid)
        assert workspace.agent_id == "agent-one" and workspace.balance_cents == 1000


def test_document_roundtrip_xlsx_replacement_and_tenant_isolation(env):
    from io import BytesIO

    from openpyxl import Workbook

    customer, other = account(), account("two@example.com")
    book = Workbook()
    book.active.title = "Tarifas"
    book.active.append(["Servicio", "Precio PEN"])
    book.active.append(["Mantenimiento", 37.5])
    data = BytesIO()
    book.save(data)
    response = customer.post("/api/v1/documents", files={"file": ("tarifas.xlsx", data.getvalue())},
                             headers=headers(customer))
    assert response.status_code == 200, response.text
    doc = response.json()
    assert "37.5" in doc["markdown"] and "Hoja Tarifas" in doc["markdown"]
    assert other.get("/api/v1/documents/" + doc["id"] + "/markdown").status_code == 404
    assert customer.put("/api/v1/documents/" + doc["id"], files={"file": ("tarifas.txt", b"Tarifa nueva 99")},
                        headers=headers(customer)).status_code == 200
    assert "Tarifa nueva 99" in customer.get("/api/v1/documents/" + doc["id"] + "/markdown").text
    assert customer.delete("/api/v1/documents/" + doc["id"], headers=headers(customer)).status_code == 200
    assert customer.get("/api/v1/documents").json() == {"documents": []}


def test_promotion_budget_and_identity_are_separate_from_paid_balance(env):
    from voz.db import WalletEntry, WelcomeCampaign, WelcomeGrant

    settings().welcome_campaign_id = "controlled-test"
    settings().welcome_budget_cost_cents = 325
    client = TestClient(app)
    client.cookies.set("ob_fixture", "ob-new")
    headers_ob = {"Origin": ORIGIN, "X-VOZ-Request": "1"}
    with respx.mock as mocked:
        ob_session(mocked)
        assert client.post("/api/v1/auth/ob/register", json={}, headers=headers_ob).status_code == 201
        assert client.post("/api/v1/auth/ob/register", json={}, headers=headers_ob).status_code == 201
        info = client.get("/api/v1/state").json()
        assert info["balancePenCents"] == 0 and info["promotion"]["grantedCents"] == 812
    with env() as db:
        assert len(list(db.scalars(select(WelcomeGrant)))) == 1
        assert db.get(WelcomeCampaign, "controlled-test").allocated_cost_cents == 325
        assert db.scalar(select(WalletEntry)).kind == "promotion"


@respx.mock
def test_variable_checkout_requires_confirmation(env):
    from uuid import uuid4

    a = account()
    activate(env, credit=0)
    payment_settings()
    preference = mp_checkout_mock()
    data = {"amountSoles": 23, "requestId": str(uuid4())}
    assert a.post("/api/v1/billing/checkout", json=data, headers=pay_headers(a)).status_code == 422
    result = a.post("/api/v1/billing/checkout", json={**data, "confirm": True}, headers=pay_headers(a))
    assert result.status_code == 200, result.text
    assert json.loads(preference.calls.last.request.content)["items"][0]["unit_price"] == 23
    assert a.get("/api/v1/state").json()["balancePenCents"] == 0


def test_app_catalog_has_40_distinct_entries_and_no_fake_actions(env):
    client = account()
    catalog = client.get("/api/v1/apps").json()["apps"]
    assert len({app["id"] for app in catalog}) == 40
    assert next(app for app in catalog if app["id"] == "notion")["configured"] is False
    assert next(app for app in catalog if app["id"] == "mercado-pago-negocio")["connectUrl"] is None


@respx.mock
def test_notion_consent_pages_and_confirmed_write_are_isolated(env):
    from uuid import uuid4

    a, b = account(), account("two@example.com")
    s = settings()
    s.notion_client_id, s.notion_client_secret = "notion-fixture", "notion-secret"
    start = a.get("/api/v1/apps/notion/start", follow_redirects=False)
    assert start.status_code == 302
    query = parse_qs(urlparse(start.headers["location"]).query)
    assert query["redirect_uri"] == [ORIGIN + "/api/v1/apps/notion/callback"]
    assert query["owner"] == ["user"]
    token = respx.post("https://api.notion.com/v1/oauth/token").mock(
        return_value=httpx.Response(200, json={"bot_id": "bot", "workspace_id": "n-w", "access_token": "access"})
    )
    callback = a.get("/api/v1/apps/notion/callback", params={"state": query["state"][0], "code": "fixture"},
                     follow_redirects=False)
    assert callback.status_code == 303 and token.call_count == 1
    pid = str(uuid4())
    path = "/api/v1/apps/notion/pages/" + pid
    respx.get("https://api.notion.com/v1/pages/" + pid).mock(
        return_value=httpx.Response(200, json={"id": pid, "object": "page", "properties": {
            "title": {"type": "title", "title": [{"plain_text": "Comercial"}]},
        }})
    )
    assert a.put(path, headers=headers(a)).status_code == 200
    assert b.get(path + "/content").status_code == 404
    append = respx.patch("https://api.notion.com/v1/blocks/" + pid + "/children").mock(
        return_value=httpx.Response(200, json={})
    )
    body = {"requestId": str(uuid4()), "text": "Nota confirmada", "confirm": True}
    assert a.post(path + "/notes", json={**body, "confirm": False}, headers=headers(a)).status_code == 400
    assert a.post(path + "/notes", json=body, headers=headers(a)).status_code == 200
    assert a.post(path + "/notes", json=body, headers=headers(a)).status_code == 200
    assert append.call_count == 1


@respx.mock
def test_welcome_phone_uses_separate_seconds_and_only_releases_its_number(env):
    import asyncio
    import base64
    from urllib.parse import parse_qs

    from voz.db import NumberContinuity, WalletEntry, WelcomeCall, WelcomeGrant
    from voz.welcome import grant_welcome
    from voz.welcome_phone import reconcile_welcome

    client = account()
    wid = activate(env, credit=0)
    s = settings()
    s.welcome_phone_enabled = True
    s.welcome_campaign_id = "welcome-pilot"
    s.welcome_budget_cost_cents = 325
    with env() as db:
        workspace = db.get(Workspace, wid)
        workspace.purchase_enabled = False
        grant_welcome(db, workspace, s.ob_auth_domain, "eligible-subject")
        db.commit()

    base = "https://api.twilio.com/2010-04-01"
    respx.get("https://pricing.twilio.com/v1/PhoneNumbers/Countries/US").mock(
        return_value=httpx.Response(200, json=PRICE)
    )
    respx.get(base + "/Accounts/ACmain/AvailablePhoneNumbers/US/Local.json").mock(
        return_value=httpx.Response(200, json={"available_phone_numbers": [
            {"phone_number": "+14155550123", "capabilities": {"voice": True}},
        ]})
    )
    respx.post(base + "/Accounts.json").mock(return_value=httpx.Response(
        200, json={"sid": "ACsub", "auth_token": "fixture-sub-token"},
    ))
    carrier = respx.post(base + "/Accounts/ACsub/IncomingPhoneNumbers.json").mock(return_value=httpx.Response(
        200, json={"sid": "PNpromo", "phone_number": "+14155550123"},
    ))
    respx.get(base + "/Accounts/ACsub/IncomingPhoneNumbers/PNpromo.json").mock(
        return_value=httpx.Response(200, json={
            "sid": "PNpromo", "account_sid": "ACsub", "phone_number": "+14155550123",
            "voice_url": s.api_url + "/api/v1/hooks/twilio/welcome/inbound/" + wid,
            "status_callback": s.api_url + "/api/v1/hooks/twilio/welcome/status/" + wid,
            "voice_method": "POST", "status_callback_method": "POST",
        })
    )
    q = client.get("/api/v1/numbers/search").json()["numbers"][0]
    assert q["includedInTrial"] is True
    result = client.post("/api/v1/numbers/buy", json={"quote": q["quote"], "confirm": True, "usePromotion": True},
                         headers=headers(client))
    assert result.status_code == 200, result.text
    config = parse_qs(carrier.calls.last.request.content.decode())
    assert config["VoiceUrl"] == [s.api_url + "/api/v1/hooks/twilio/welcome/inbound/" + wid]
    assert client.get("/api/v1/state").json()["balancePenCents"] == 0
    cid = "CA" + "1" * 32
    path = "/api/v1/hooks/twilio/welcome/inbound/" + wid
    form = {"AccountSid": "ACsub", "CallSid": cid, "To": "+14155550123", "From": "+14155550124"}

    def twilio_signature(url):
        signature_base = s.api_url + url + "".join(key + form[key] for key in sorted(form))
        return base64.b64encode(hmac.new(b"fixture-sub-token", signature_base.encode(), hashlib.sha1).digest()).decode()

    call_url = base + "/Accounts/ACsub/Calls/" + cid + ".json"
    register = respx.post("https://api.elevenlabs.io/v1/convai/twilio/register-call").mock(
        return_value=httpx.Response(200, json="<Response><Connect /></Response>")
    )
    assert client.post(path, data=form).status_code == 403
    assert "<Connect" in client.post(path, data=form, headers={"X-Twilio-Signature": twilio_signature(path)}).text
    assert "<Connect" in client.post(path, data=form, headers={"X-Twilio-Signature": twilio_signature(path)}).text
    assert register.call_count == 1
    assert json.loads(register.calls.last.request.content)["agent_id"] == "agent-one"
    assert client.get("/api/v1/state").json()["promotion"]["remainingSeconds"] == 0
    assert client.get("/api/v1/billing").json()["reason"] == "promotion_available"
    assert carrier.call_count == 1

    respx.get(call_url).mock(return_value=httpx.Response(200, json={
        "sid": cid, "account_sid": "ACsub", "status": "completed", "duration": "27", "phone_number_sid": "PNpromo",
    }))
    status = "/api/v1/hooks/twilio/welcome/status/" + wid
    for _ in range(2):
        assert client.post(status, data=form, headers={"X-Twilio-Signature": twilio_signature(status)}).status_code == 200
    assert client.get("/api/v1/state").json()["promotion"]["remainingSeconds"] == 120
    with env() as db:
        assert db.get(WelcomeCall, cid).billed_seconds == 27
        assert db.get(WalletEntry, "welcome-call:" + cid).seconds == 27
        assert db.get(Workspace, wid).balance_cents == 0
        grant = db.get(WelcomeGrant, wid)
        grant.release_at = int(time.time()) - 1
        db.get(NumberContinuity, "PNpromo").retain_until = int(time.time()) - 1
        db.add(Number(sid="PNpaid", number="+14155550125", workspace_id=wid, monthly_cents=165, status="active"))
        db.commit()
        respx.get(base + "/Accounts/ACsub/IncomingPhoneNumbers/PNpromo.json").mock(
            return_value=httpx.Response(200, json={"sid": "PNpromo", "account_sid": "ACsub", "phone_number": "+14155550123"})
        )
        release = respx.delete(base + "/Accounts/ACsub/IncomingPhoneNumbers/PNpromo.json").mock(
            return_value=httpx.Response(204)
        )
        asyncio.run(reconcile_welcome(db))
        assert release.call_count == 1
        assert db.get(Number, "PNpaid").status == "active"
        assert db.get(Number, "PNpromo").status == "trial-released"


@respx.mock
def test_metering_cross_checks_twilio_and_deduplicates_provider_sid(env):
    import asyncio

    from voz.db import CallCorrelation, NumberTariff
    from voz.metering import charge_call
    from voz.security import seal

    a = account()
    wid = activate(env)
    settings().usage_billing_enabled = True
    settings().usage_billing_start = 100
    cid = "CA" + "c" * 32
    with env() as db:
        w = db.get(Workspace, wid)
        w.twilio_sid, w.twilio_token = "ACsub", seal({"token": "fixture-token"})
        db.add(Number(sid="PNone", number="+14155550123", workspace_id=wid, monthly_cents=165, status="active"))
        db.flush()
        db.add(NumberTariff(number_sid="PNone", country="US", minute_usd="0.1248"))
        db.commit()
        verified = respx.get(f"https://api.twilio.com/2010-04-01/Accounts/ACsub/Calls/{cid}.json").mock(
            return_value=httpx.Response(200, json={
                "account_sid": "ACsub", "sid": cid, "phone_number_sid": "PNone",
                "status": "completed", "duration": "60", "direction": "inbound",
            })
        )
        call = {"conversation_id": "conv-1", "metadata": {"phone_call": {
            "type": "twilio", "call_sid": cid, "agent_number": "+14155550123",
        }, "start_time_unix_secs": 200, "call_duration_secs": 65}}
        for conversation in ("conv-1", "conv-1", "conv-duplicate"):
            asyncio.run(charge_call(db, wid, {**call, "conversation_id": conversation}))
            db.commit()
        assert verified.call_count == 1
        assert db.get(CallCorrelation, cid).billed_seconds == 60
    assert a.get("/api/v1/state").json()["balanceCents"] == 987


@pytest.mark.parametrize(("provider", "scope", "target", "result"), [
    ("gmail", "https://www.googleapis.com/auth/gmail.send", "https://gmail.googleapis.com/gmail/v1/users/me/messages/send", {"id": "fixture-message"}),
    ("microsoft", "Mail.Send", "https://graph.microsoft.com/v1.0/me/sendMail", {}),
    ("hubspot", "crm.objects.contacts.write", "https://api.hubapi.com/crm/v3/objects/contacts", {"id": "fixture-contact"}),
])
def test_legacy_dispatch_pause_transition_and_revocation(env, monkeypatch, provider, scope, target, result):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from uuid import uuid4

    from sqlalchemy import text

    from voz import actions
    from voz.config import Settings
    from voz.db import Operation
    from voz.security import seal

    owner, foreign = account(), account("foreign@example.com")
    standby = TestClient(app)
    assert standby.post("/api/v1/auth/login", headers={"Origin": ORIGIN},
                        json={"email": "one@example.com", "password": PASSWORD}).is_success
    workspace = activate(env)
    kind = "contact" if provider == "hubspot" else "email"
    operation, cancelled, uncertain = (str(uuid4()) for _ in range(3))
    data = json.dumps({"action": kind, "provider": provider, "email": "fixture@example.com",
                       "name": "Fixture", "title": "Fixture", "message": "Fixture"})
    expiry = int(time.time()) + 3600

    def attach_grant(db):
        db.add(Connection(workspace_id=workspace, provider=provider, scopes=scope,
                          expires=expiry, tokens=seal({"access_token": "fixture"})))

    with env() as db:
        attach_grant(db)
        for identifier, status in ((operation, "approval"), (cancelled, "approval"), (uncertain, "executing")):
            db.add(Operation(id=identifier, workspace_id=workspace, kind="action",
                             status=status, expires=expiry, data=data))
        db.commit()
    path = "/api/v1/actions/"
    endpoint = path + operation + "/execute"
    approved = mail_approval(owner, operation) if kind == "email" else {"confirm": True}
    reached, proceed = Event(), Event()
    original = actions.connection_token

    async def handoff(db, *args, **kwargs):
        token = await original(db, *args, **kwargs)
        db.commit()  # Reproduce the lock release after a credential refresh.
        assert db.scalar(text("select pg_backend_pid()"))
        reached.set()
        assert proceed.wait(8)
        return token

    monkeypatch.setenv("LEGACY_ACTION_DISPATCH_PAUSED", "true")
    assert Settings(_env_file=None).legacy_action_dispatch_paused
    with respx.mock(assert_all_mocked=True, assert_all_called=False) as upstream:
        dispatch = upstream.post(target).respond(200, json=result)
        with monkeypatch.context() as patch, ThreadPoolExecutor() as pool:
            patch.setattr(actions, "connection_token", handoff)
            pending = pool.submit(owner.post, endpoint, json=approved, headers=headers(owner))
            try:
                assert reached.wait(8)
                patch.setattr(settings(), "legacy_action_dispatch_paused", True)
                assert standby.get("/health").is_success
                assert standby.post(endpoint, json=approved, headers=headers(standby)).status_code == 503
                assert standby.get(path + operation + "/status").json()["status"] == "pending"
                assert standby.get(path + uncertain + "/status").json()["status"] == "uncertain"
                assert foreign.get(path + uncertain + "/status").status_code == 404
                assert standby.post(path + uncertain + "/execute", json={"confirm": True},
                                    headers=headers(standby)).status_code == 409
                assert standby.delete(path + cancelled, headers=headers(standby)).is_success
                assert standby.get(path + cancelled + "/status").json()["status"] == "cancelled"
            finally:
                proceed.set()
            assert pending.result().status_code == 503
        assert not dispatch.called

        reached.clear()
        proceed.clear()
        with monkeypatch.context() as patch, ThreadPoolExecutor() as pool:
            patch.setattr(actions, "connection_token", handoff)
            pending = pool.submit(owner.post, endpoint, json=approved, headers=headers(owner))
            try:
                assert reached.wait(8)
                assert standby.delete(f"/api/v1/connections/{provider}", headers=headers(standby)).is_success
            finally:
                proceed.set()
            assert pending.result().status_code == 403
        assert not dispatch.called
        with env() as db:
            attach_grant(db)
            db.commit()
        approved = mail_approval(owner, operation) if kind == "email" else {"confirm": True}
        assert owner.post(endpoint, json=approved, headers=headers(owner)).is_success
        assert standby.get(path + operation + "/status").json()["status"] == "accepted"
        assert standby.post(endpoint, json=approved, headers=headers(standby)).is_success
        assert dispatch.call_count == 1


def test_hubspot_voice_contact_is_only_owner_review_proposal(env):
    from voz.db import Operation, ToolCredential
    from voz.security import digest, seal

    owner, other = account(), account("other-contact@example.com")
    workspace = activate(env)
    foreign = activate(env, "other-contact@example.com")
    with env() as db:
        grant = Connection(workspace_id=workspace, provider="hubspot", tokens=seal({"access_token": "fixture"}),
                           scopes="crm.objects.contacts.read", expires=int(time.time()) + 1800)
        policy = Operation(id=workspace + ":published-tools", workspace_id=workspace, kind="published-tools",
                           status="done", data="[]")
        db.add_all([grant, policy, ToolCredential(workspace_id=workspace, token_hash=digest("synthetic-voice"),
                                                  token=seal({"value": "synthetic-voice"}))])
        db.commit()
        grant_id = grant.id
    payload = {"action": "contact", "provider": "hubspot", "name": "Contacto sintético", "email": "fixture@example.com"}
    call_path = f"/agent-tools/{workspace}/request"
    tool_key = {"X-VOZ-Tool-Key": "synthetic-voice"}
    with respx.mock(assert_all_mocked=True, assert_all_called=False) as upstream:
        assert owner.post(f"/agent-tools/{foreign}/request", json=payload, headers=tool_key).status_code == 401
        assert owner.post(call_path, json=payload, headers=tool_key).status_code == 403
        with env() as db:
            db.get(Operation, workspace + ":published-tools").data = '["legacy:hubspot"]'
            db.commit()
        assert owner.post(call_path, json=payload, headers=tool_key).status_code == 403
        with env() as db:
            db.get(Connection, grant_id).scopes = "crm.objects.contacts.write"
            db.commit()
        created = owner.post(call_path, json=payload, headers=tool_key)
        assert created.is_success and created.json()["status"] == "approval"
        action = created.json()["id"]
        assert owner.post(call_path, json=payload, headers=tool_key).json()["id"] == action
        assert "pendiente de aprobación" in created.json()["message"]
        endpoint = f"/api/v1/actions/{action}"
        assert other.post(endpoint + "/execute", json={"confirm": True}, headers=headers(other)).status_code == 404
        assert owner.get(endpoint + "/status").json()["status"] == "pending"
        assert owner.delete(endpoint, headers=headers(owner)).is_success
        assert owner.get(endpoint + "/status").json()["status"] == "cancelled"
        assert owner.post(endpoint + "/execute", json={"confirm": True}, headers=headers(owner)).status_code == 409
        assert not upstream.calls


def test_microsoft_voice_availability_requires_calendar_scope_and_uses_default_calendar(env):
    from datetime import UTC, datetime, timedelta

    from voz.db import Operation, ToolCredential
    from voz.security import digest, seal

    client, foreign = account(), account("outside-ms-calendar@example.com")
    workspace = activate(env)
    other_workspace = activate(env, "outside-ms-calendar@example.com")
    with env() as db:
        grant = Connection(workspace_id=workspace, provider="microsoft", scopes="Mail.Send",
                           tokens=seal({"access_token": "fixture"}), expires=int(time.time()) + 1800)
        db.add_all([
            grant,
            Operation(id=workspace + ":published-tools", workspace_id=workspace, kind="published-tools",
                      status="done", data='["legacy:microsoft"]'),
            ToolCredential(workspace_id=workspace, token_hash=digest("voice-cal-fixture"),
                           token=seal({"value": "voice-cal-fixture"})),
        ])
        db.commit()
        grant_id = grant.id
    start = datetime.now(UTC) + timedelta(days=1)
    payload = {"provider": "microsoft", "action": "availability", "start": start.isoformat(),
               "end": (start + timedelta(minutes=30)).isoformat()}
    key = {"X-VOZ-Tool-Key": "voice-cal-fixture"}
    path = f"/agent-tools/{workspace}/request"
    with respx.mock(assert_all_mocked=True, assert_all_called=False) as upstream:
        calendar = upstream.get("https://graph.microsoft.com/v1.0/me/calendar/calendarView").respond(
            json={"value": [{"showAs": "busy", "isCancelled": False, "subject": "synthetic private event"}]}
        )
        assert foreign.post(f"/agent-tools/{other_workspace}/request", json=payload, headers=key).status_code == 401
        assert client.post(path, json=payload, headers=key).status_code == 403
        assert not upstream.calls
        with env() as db:
            db.get(Connection, grant_id).scopes = "Calendars.ReadBasic"
            db.commit()
        assert client.post(path, json={**payload, "calendarId": "different"}, headers=key).status_code == 422
        assert not upstream.calls
        response = client.post(path, json=payload, headers=key)
        assert response.json() == {"available": False, "start": payload["start"], "end": payload["end"]}
        assert calendar.calls.last.request.url.params["$select"] == "showAs,isCancelled"
        with env() as db:
            db.get(Connection, grant_id).scopes = "Mail.Send"
            db.commit()
        assert client.post(path, json=payload, headers=key).status_code == 403
        assert calendar.call_count == 1


@pytest.mark.parametrize("acknowledgement", ["accepted", "uncertain"])
def test_outlook_voice_proposal_requires_exact_owner_review_and_does_not_replay(env, acknowledgement):
    from voz.db import Operation, ToolCredential
    from voz.security import digest, seal

    owner, foreign = account(), account("outside-outlook-voice@example.com")
    workspace = activate(env)
    outside = activate(env, "outside-outlook-voice@example.com")
    with env() as db:
        grant = Connection(workspace_id=workspace, provider="microsoft", scopes="Mail.Read",
                           tokens=seal({"access_token": "outlook-fixture"}), expires=int(time.time()) + 1800)
        db.add_all([
            grant,
            Operation(id=workspace + ":published-tools", workspace_id=workspace, kind="published-tools",
                      status="done", data='["legacy:microsoft"]'),
            ToolCredential(workspace_id=workspace, token_hash=digest("outlook-voice-fixture"),
                           token=seal({"value": "outlook-voice-fixture"})),
        ])
        db.commit()
        grant_id = grant.id
    path = f"/agent-tools/{workspace}/request"
    tool_key = {"X-VOZ-Tool-Key": "outlook-voice-fixture"}
    payload = {"action": "email", "provider": "microsoft", "email": "customer@example.com",
               "title": "Resumen de atención", "message": "Texto exacto de la atención."}

    def propose(data):
        return owner.post(path, json=data, headers=tool_key)

    def grant_scope(scope):
        with env() as db:
            db.get(Connection, grant_id).scopes = scope
            db.commit()

    def action_path(operation):
        return f"/api/v1/actions/{operation}"

    with respx.mock(assert_all_mocked=True, assert_all_called=False) as upstream:
        provider = upstream.post("https://graph.microsoft.com/v1.0/me/sendMail").respond(202)
        if acknowledgement == "uncertain":
            provider.side_effect = httpx.ReadTimeout("fixture lost acknowledgement")
        assert foreign.post(f"/agent-tools/{outside}/request", json=payload, headers=tool_key).status_code == 401
        assert propose(payload).status_code == 403
        grant_scope("Mail.Send")
        proposal = propose(payload).json()
        assert proposal["status"] == "approval" and propose(payload).json() == proposal
        url = action_path(proposal["id"])
        review = owner.get("/api/v1/actions").json()["actions"]
        assert len(review) == 1 and all(review[0][key] == value for key, value in payload.items())
        assert foreign.get(url + "/mail-status").status_code == 404
        assert owner.post(url + "/execute", json={"confirm": True}, headers=headers(owner)).status_code == 409
        proof = mail_approval(owner, proposal["id"])
        changed = propose({**payload, "email": "another-customer@example.com", "message": "Otro mensaje."}).json()
        changed_url = action_path(changed["id"])
        assert changed["id"] != proposal["id"]
        assert owner.post(changed_url + "/execute", json=proof, headers=headers(owner)).status_code == 409
        assert owner.delete(changed_url, headers=headers(owner)).is_success
        assert owner.get(changed_url + "/mail-status").json()["status"] == "cancelled"
        assert "canceló" in propose({**payload, "email": "another-customer@example.com", "message": "Otro mensaje."}).json()["message"]
        grant_scope("Mail.Read")
        assert owner.post(url + "/execute", json=proof, headers=headers(owner)).status_code == 403
        assert not upstream.calls
        grant_scope("Mail.Send")
        confirmation = owner.post(url + "/execute", json=proof, headers=headers(owner))
        assert confirmation.status_code == (200 if acknowledgement == "accepted" else 502)
        assert owner.get(url + "/mail-status").json()["status"] == acknowledgement
        replay = owner.post(url + "/execute", json=proof, headers=headers(owner))
        assert replay.status_code == (200 if acknowledgement == "accepted" else 409)
        receipt = propose(payload).json()
        assert receipt["id"] == proposal["id"]
        assert receipt["status"] == ("done" if acknowledgement == "accepted" else "executing")
        assert ("aceptó" if acknowledgement == "accepted" else "por verificar") in receipt["message"]
        assert provider.call_count == 1
        assert json.loads(provider.calls.last.request.content) == {
            "message": {"subject": payload["title"], "body": {"contentType": "text", "content": payload["message"]},
                        "toRecipients": [{"emailAddress": {"address": payload["email"]}}]},
        }


@pytest.mark.parametrize("invite", [False, True])
def test_outlook_voice_meeting_needs_write_scope_and_separate_invite(env, invite):
    from datetime import UTC, datetime, timedelta

    from voz.db import Operation, ToolCredential
    from voz.security import digest, seal

    owner, foreign = account(), account("outside-outlook-meeting@example.com")
    wid = activate(env)
    with env() as db:
        grant = Connection(workspace_id=wid, provider="microsoft", scopes="Calendars.ReadBasic",
                           tokens=seal({"access_token": "calendar-fixture"}), expires=int(time.time()) + 1800)
        db.add_all([
            grant,
            Operation(id=wid + ":published-tools", workspace_id=wid, kind="published-tools",
                      status="done", data='["legacy:microsoft"]'),
            ToolCredential(workspace_id=wid, token_hash=digest("outlook-meeting-fixture"),
                           token=seal({"value": "outlook-meeting-fixture"})),
        ])
        db.commit()
        grant_id = grant.id

    def set_scope(scope):
        with env() as db:
            db.get(Connection, grant_id).scopes = scope
            db.commit()

    start = datetime.now(UTC).replace(microsecond=0) + timedelta(days=1)
    end = start + timedelta(minutes=30)
    voice = f"/agent-tools/{wid}/request"
    key = {"X-VOZ-Tool-Key": "outlook-meeting-fixture"}
    payload = {"provider": "microsoft", "action": "meeting", "start": start.isoformat(), "end": end.isoformat(),
               "email": "customer@example.com", "title": "Revisión de mantenimiento", "message": "Descripción exacta"}

    with respx.mock(assert_all_mocked=True, assert_all_called=False) as upstream:
        busy = upstream.get("https://graph.microsoft.com/v1.0/me/calendar/calendarView").respond(json={"value": []})
        created = upstream.post("https://graph.microsoft.com/v1.0/me/events").respond(201, json={"id": "fixture-event"})
        if invite:
            created.side_effect = httpx.ReadTimeout("Fixture acknowledgement lost")
        assert owner.post(voice, json=payload, headers=key).status_code == 403
        set_scope("Calendars.ReadWrite")
        assert owner.post(voice, json={**payload, "calendarId": "another"}, headers=key).status_code == 422
        review = owner.post(voice, json=payload, headers=key).json()
        assert review["status"] == "approval" and not upstream.calls
        base = f"/api/v1/actions/{review['id']}"
        assert foreign.post(base + "/calendar-invitation", json={"invite": True}, headers=headers(foreign)).status_code == 404
        execute = base + "/execute"
        assert owner.post(execute, json={"confirm": True, "calendarInvite": True}, headers=headers(owner)).status_code == 409
        assert not upstream.calls
        decision = {"confirm": True, "calendarInvite": False}
        if invite:
            proof = owner.post(base + "/calendar-invitation", json={"invite": True}, headers=headers(owner))
            assert proof.is_success
            decision = {"confirm": True, "calendarInvitationProof": proof.json()["proof"]}
            with env() as db:
                connection = db.get(Connection, grant_id)
                original = connection.tokens
                connection.tokens = seal({"access_token": "different-calendar-fixture"})
                db.commit()
            assert owner.post(execute, json=decision, headers=headers(owner)).status_code == 409
            with env() as db:
                db.get(Connection, grant_id).tokens = original
                db.commit()
        set_scope("Calendars.Read")
        assert owner.post(execute, json=decision, headers=headers(owner)).status_code == 403
        assert not upstream.calls
        set_scope("Calendars.ReadWrite")
        assert owner.post(execute, json=decision, headers=headers(owner)).status_code == (502 if invite else 200)
        assert foreign.get(base + "/status").status_code == 404
        assert owner.get(base + "/mail-status").status_code == 404
        assert owner.get(base + "/status").json()["status"] == ("uncertain" if invite else "accepted")
        assert owner.post(execute, json=decision, headers=headers(owner)).status_code == (409 if invite else 200)
        assert busy.call_count == created.call_count == 1
        request = json.loads(created.calls.last.request.content)
        assert request["subject"] == payload["title"] and request["body"]["content"] == payload["message"]
        assert request["start"] == {"dateTime": start.replace(tzinfo=None).isoformat(), "timeZone": "UTC"}
        if invite:
            assert request["attendees"] == [{"emailAddress": {"address": payload["email"]}, "type": "required"}]
        else:
            assert "attendees" not in request
