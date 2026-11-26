import hashlib
import hmac
import json
import time
from http.cookies import SimpleCookie
from urllib.parse import parse_qs, urlparse
import pytest
import respx
import httpx
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from voz.config import settings
from voz.db import Base, User, Workspace, Number, Operation, Call, Lead, Connection, ObAuthIdentity, get_db
from voz.main import app
from voz.security import passwords

ORIGIN = "http://localhost:3000"
PASSWORD = "test-password-12345"


@pytest.fixture()
def env():
    s = settings()
    before = s.model_dump()
    s.registration_enabled = True
    s.encryption_key = Fernet.generate_key().decode()
    s.elevenlabs_api_key = "test-secret-eleven"
    s.twilio_account_sid = "ACmain"
    s.twilio_auth_token = "test-secret-twilio"
    s.elevenlabs_voice_ids = "voice-approved"
    s.google_client_id = "google-test"
    s.google_client_secret = "google-secret"
    s.elevenlabs_webhook_secret = "hook-secret"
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
    price = respx.get("https://pricing.twilio.com/v1/PhoneNumbers/Countries/US").mock(
        return_value=httpx.Response(200, json=PRICE)
    )
    respx.get("https://api.twilio.com/2010-04-01/Accounts/ACmain/AvailablePhoneNumbers/US/Local.json").mock(
        return_value=httpx.Response(
            200, json={"available_phone_numbers": [{"phone_number": "+18382720000", "locality": "Test"}]}
        )
    )
    q = a.get("/api/v1/numbers/search").json()["numbers"][0]
    assert q["monthlyCents"] == 315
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
        return_value=httpx.Response(200, json={"available_phone_numbers": [{"phone_number": "+18382720000"}]})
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
        return_value=httpx.Response(200, json={"available_phone_numbers": [{"phone_number": "+18382720000"}]})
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
        db.commit()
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


@respx.mock
def test_agent_only_drafts_owner_approves_email(env):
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
                scopes="gmail.send",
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
    for _ in range(2):
        r = a.post(path, json=message, headers={"X-VOZ-Tool-Key": "scoped-tool-token"})
        assert r.status_code == 200, r.text
        assert r.json()["status"] == "approval"
    assert len(respx.calls) == 0
    actions = a.get("/api/v1/actions").json()["actions"]
    assert len(actions) == 1
    action_id = actions[0]["id"]
    endpoint = "/api/v1/actions/" + action_id + "/execute"
    assert b.post(endpoint, json={"confirm": True}, headers=headers(b)).status_code == 404
    send = respx.post("https://gmail.googleapis.com/gmail/v1/users/me/messages/send").mock(
        return_value=httpx.Response(200, json={"id": "sent"})
    )
    for _ in range(2):
        assert a.post(endpoint, json={"confirm": True}, headers=headers(a)).status_code == 200
    assert send.call_count == 1
    assert a.get("/api/v1/actions").json()["actions"] == []


@respx.mock
def test_outlook_no_content_response_is_success(env):
    from voz.providers import remote
    import asyncio

    respx.post("https://graph.microsoft.com/v1.0/me/sendMail").mock(return_value=httpx.Response(202))
    assert asyncio.run(remote("POST", "https://graph.microsoft.com/v1.0/me/sendMail", payload={})) == {}


@respx.mock
def test_google_link_requires_session_and_verified_claims(env, monkeypatch):
    import jwt
    from cryptography.hazmat.primitives.asymmetric import rsa
    from types import SimpleNamespace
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
