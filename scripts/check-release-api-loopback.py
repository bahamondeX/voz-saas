"""Smoke the candidate API and optional local Worker against disposable PostgreSQL."""

import json
import os
import socket
import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

import httpx
import uvicorn
from cryptography.fernet import Fernet
from fastapi import HTTPException
from platform_postgres import disposable_url, verify_cluster
from sqlalchemy import select, text

disposable_url(os.environ["DATABASE_URL"])
assert os.environ["ENVIRONMENT"] == "production"

from voz import actions
from voz.config import Settings, settings
from voz.db import (
    Base,
    Connection,
    Operation,
    SessionLocal,
    User,
    WelcomeCall,
    Workspace,
    engine,
)
from voz.main import app
from voz.security import digest, passwords, seal


def fixture_password(email):
    return "synthetic-loopback-only:" + email


def sign_in(client, email):
    for header in ("Cookie", "X-CSRF-Token"):
        client.headers.pop(header, None)
    client.cookies.clear()
    response = client.post("/api/v1/auth/login", json={"email": email, "password": fixture_password(email), "name": "Smoke local"})
    assert response.is_success, response.status_code
    cookies = response.cookies
    client.headers["Cookie"] = f"__Host-voz_session={cookies['__Host-voz_session']}; voz_csrf={cookies['voz_csrf']}"
    client.headers["X-CSRF-Token"] = cookies["voz_csrf"]


def click_reviewed_mail(client, operation, title):
    from playwright.sync_api import expect, sync_playwright

    executable = Path(os.environ["VOZ_BROWSER_EXECUTABLE"])
    assert executable.is_absolute() and os.access(executable, os.X_OK), "Supply an existing Chromium executable."
    origin = "http://127.0.0.1:8191"
    assert str(client.base_url).rstrip("/") == origin
    target = urlsplit(origin)
    cookies = [
        {"name": name, "value": value, "url": origin, "secure": True, "httpOnly": name == "__Host-voz_session"}
        for name, value in (cookie.split("=", 1) for cookie in client.headers["Cookie"].split("; "))
    ]
    assert {cookie["name"] for cookie in cookies} == {"__Host-voz_session", "voz_csrf"}

    def keep_loopback(route):
        url = urlsplit(route.request.url)
        if (url.scheme, url.netloc) != (target.scheme, target.netloc):
            route.abort()
            return
        headers = route.request.headers
        if route.request.method not in {"GET", "HEAD"}:
            headers = {**headers, "origin": "https://voz-smoke.invalid"}
        route.continue_(headers=headers)

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=str(executable), args=["--disable-dev-shm-usage"])
        try:
            context = browser.new_context(
                viewport={"width": 1280, "height": 900}, locale="es-PE",
                reduced_motion="reduce", service_workers="block",
            )
            context.route("**/*", keep_loopback)
            context.add_cookies(cookies)
            page = context.new_page()
            page.goto(origin + "/panel/?vista=conexiones", wait_until="domcontentloaded")
            card = page.locator(".approval-card").filter(has_text=title)
            expect(card.get_by_text("Recibo de laboratorio", exact=True)).to_be_visible(timeout=8000)
            review_path = f"/api/v1/actions/{operation}/mail-approval"
            execute_path = f"/api/v1/actions/{operation}/execute"
            with (
                page.expect_response(lambda response: urlsplit(response.url).path == review_path) as review,
                page.expect_response(lambda response: urlsplit(response.url).path == execute_path) as execute,
            ):
                card.get_by_role("button", name="Confirmar y ejecutar").click()
            assert review.value.ok and execute.value.ok
            proof = review.value.json()["proof"]
            assert execute.value.request.post_data_json == {"confirm": True, "mailApprovalProof": proof}
            expect(card).to_have_count(0)
        finally:
            browser.close()


def main():
    version = os.getenv("RELEASE_PROBE_VERSION", "calendar")
    assert version in {"baseline", "candidate", "fallback", "calendar", "paused", "recovery", "browser"}
    receipt = Path(os.environ["RELEASE_PROBE_RECEIPT"]) if version in {"candidate", "fallback", "recovery"} else None
    verify_cluster(engine, os.environ["TEST_VOZ_DISPOSABLE_PGDATA"])
    Base.metadata.create_all(engine)
    config = settings()
    assert config.secure and not config.ob_auth_enabled and not config.registration_enabled
    if version in {"paused", "recovery"}:
        assert config.legacy_action_dispatch_paused
    fixture_flags = [name for name, field in Settings.model_fields.items()
                     if field.annotation is bool and name.startswith("studio_") and "fixture" in name]
    assert (version == "baseline" or fixture_flags) and all(not getattr(config, flag) for flag in fixture_flags)
    config.encryption_key = Fernet.generate_key().decode()
    worker = os.getenv("RELEASE_PROBE_VIA_WORKER") == "1"
    if version == "browser":
        assert worker and not config.legacy_action_dispatch_paused
    if worker:
        assert config.app_url == "https://voz-smoke.invalid"
        assert len(config.proxy_secret) >= 32
    else:
        config.proxy_secret = uuid4().hex
    proxy = config.proxy_secret
    email = f"release-{uuid4().hex}@example.com"
    password = fixture_password(email)
    with SessionLocal() as db:
        postgres = db.scalar(text("SHOW server_version"))
        if version in {"fallback", "recovery"}:
            held = json.loads(receipt.read_text())
            operation = db.get(Operation, held["id"])
            assert operation and operation.status == held["status"] == "executing"
            assert digest(operation.data) == held["digest"]
            previous_email = db.get(User, db.get(Workspace, operation.workspace_id).owner_id).email
            assert previous_email.startswith("release-") and previous_email.endswith("@example.com")
        assert db.scalar(select(WelcomeCall.sid).where(WelcomeCall.status.in_(("reserved", "ready"))).limit(1)) is None
        user = User(email=email, name="Smoke local", password_hash=passwords.hash(password))
        db.add(user)
        db.flush()
        workspace = Workspace(owner_id=user.id)
        db.add(workspace)
        db.flush()
        workspace_id = workspace.id
        db.add(Connection(workspace_id=workspace.id, provider="calendar", scopes="https://www.googleapis.com/auth/calendar",
                          tokens=seal({"access_token": "synthetic-cal-release"}), expires=int(time.time()) + 3600))
        start = datetime.now(UTC) + timedelta(days=1)
        review_ids = []
        for offset in (0, 60):
            identifier = str(uuid4())
            begin = start + timedelta(minutes=offset)
            db.add(Operation(id=identifier, workspace_id=workspace.id, kind="action", status="approval",
                             expires=int(time.time()) + 300, data=json.dumps({
                                 "action": "meeting", "provider": "calendar", "title": "Prueba local programada",
                                 "email": "synthetic@example.com", "start": begin.isoformat(),
                                 "end": (begin + timedelta(minutes=15)).isoformat(),
                             })))
            review_ids.append(identifier)
        mail_ids = {}
        if version != "calendar":
            for provider, scope in (("gmail", "https://www.googleapis.com/auth/gmail.send"), ("microsoft", "Mail.Send")):
                db.add(Connection(workspace_id=workspace.id, provider=provider, scopes=scope,
                                  tokens=seal({"access_token": "synthetic-" + provider}), expires=int(time.time()) + 3600))
                identifier = str(uuid4())
                mail_ids[provider] = identifier
                db.add(Operation(id=identifier, workspace_id=workspace.id, kind="action", status="approval",
                                 expires=int(time.time()) + 300, data=json.dumps({
                                     "action": "email", "provider": provider, "title": "Correo de prueba local · " + provider,
                                     "email": "synthetic@example.com", "message": "Recibo de laboratorio",
                                 })))
        if version == "paused":
            contact_id = str(uuid4())
            db.add(Operation(id=contact_id, workspace_id=workspace.id, kind="action", status="approval",
                             expires=int(time.time()) + 300, data=json.dumps({
                                 "action": "contact", "provider": "hubspot",
                                 "email": "synthetic@example.com", "name": "Fixture",
                             })))
        db.commit()

    calls = []

    async def mock_calendar(method, url, *, headers, payload):
        assert method == "POST"
        calls.append(url)
        if url == "https://gmail.googleapis.com/gmail/v1/users/me/messages/send":
            assert headers == {"Authorization": "Bearer synthetic-gmail"}
            return {"id": "synthetic-gmail-accepted"}
        if url == "https://graph.microsoft.com/v1.0/me/sendMail":
            assert headers == {"Authorization": "Bearer synthetic-microsoft"}
            raise HTTPException(502, "Se perdió el acuse ficticio.")
        assert headers == {"Authorization": "Bearer synthetic-cal-release"}
        if url.endswith("/freeBusy"):
            assert payload["items"] == [{"id": "primary"}]
            return {"calendars": {"primary": {"busy": []}}}
        assert url.startswith("https://www.googleapis.com/calendar/v3/calendars/primary/events?sendUpdates=")
        if url.endswith("=all"):
            assert payload["attendees"] == [{"email": "synthetic@example.com"}]
        else:
            assert url.endswith("=none") and "attendees" not in payload
        return {"id": "synthetic-receipt"}

    actions.remote = mock_calendar

    listener = socket.socket()
    if worker:
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", 8192 if worker else 0))
    url = f"http://127.0.0.1:{listener.getsockname()[1]}"
    server = uvicorn.Server(uvicorn.Config(app, access_log=False, proxy_headers=False, log_level="warning"))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
    thread.start()
    try:
        for _ in range(100):
            if server.started:
                break
            time.sleep(0.02)
        assert server.started
        with httpx.Client(base_url=url, trust_env=False, timeout=5) as direct:
            assert direct.get("/health").json() == {"ok": True, "service": "voz-api"}
            assert direct.get("/api/v1/state").status_code == 403
        with httpx.Client(base_url="http://127.0.0.1:8191" if worker else url, trust_env=False, timeout=5) as client:
            if worker:
                panel = client.get("/panel")
                assert panel.is_success and panel.headers["x-robots-tag"] == "noindex, nofollow"
                assert "_nuxt/" in panel.text and len(panel.content) > 100
            client.headers.update({"x-voz-proxy-secret": "caller-override" if worker else proxy, "Origin": config.app_url})
            assert client.get("/api/v1/auth/me").status_code == 401
            # Forward the secure session cookie to the loopback as the trusted edge would.
            sign_in(client, email)
            assert client.get("/api/v1/auth/me").json()["user"]["email"] == email
            state = client.get("/api/v1/state").json()
            assert state["workspaceId"] == workspace_id
            fixture_keys = ("calendarFixture", "driveFixture", "notionFixture", "gmailDraftFixture", "slackDraftFixture",
                            "zendeskFixture", "hubspotFixture", "shopifyFixture", "woocommerceFixture")
            assert all(state.get(key, False) is False for key in fixture_keys)
            catalog = client.get("/api/v1/studio/integrations").json()
            assert any(entry["id"] == "servicedesk" for entry in catalog["apps"])
            roster = client.get("/api/v1/studio/integrations/servicedesk/agents").json()
            assert [agent["id"] for agent in roster] == [workspace_id]
            prefix = "/api/v1/studio/fixtures"
            probes = [client.get(prefix + path) for path in (
                "/calendar/calendars", "/drive/state", f"/notion/mutations/{uuid4()}", "/gmail/recipients", "/slack/channels",
            )]
            probes.extend(client.post(prefix + f"/{provider}/search", json={"query": "fixture"})
                          for provider in ("notion", "zendesk", "hubspot", "woocommerce", "shopify"))
            probes.append(client.post(prefix + "/drive/sheets/fixture-confirm", json={}))
            assert [probe.status_code for probe in probes] == [404] * len(probes)
            first, second = ("/api/v1/actions/" + identifier for identifier in review_ids)
            if version == "baseline":
                assert client.post(first + "/calendar-invitation", json={"invite": True}).status_code == 404
            elif version != "browser":
                assert client.post(first + "/execute", json={"confirm": True, "calendarInvite": True}).status_code == 409
                assert not calls
                assert client.post(first + "/execute", json={"confirm": True, "calendarInvite": False}).is_success
                proof = client.post(second + "/calendar-invitation", json={"invite": True}).json()["proof"]
                assert client.post(second + "/execute", json={"confirm": True, "calendarInvitationProof": proof}).is_success
                assert [url.rsplit("/", 1)[-1] for url in calls] == [
                    "freeBusy", "events?sendUpdates=none", "freeBusy", "events?sendUpdates=all",
                ]
            before_mail = len(calls)
            if version == "browser":
                identifier = mail_ids["gmail"]
                click_reviewed_mail(client, identifier, "Correo de prueba local · gmail")
                assert client.get(f"/api/v1/actions/{identifier}/status").json() == {
                    "id": identifier, "status": "accepted",
                }
                assert calls == ["https://gmail.googleapis.com/gmail/v1/users/me/messages/send"]
            elif version == "candidate":
                revisions = {row["id"]: row["revision"] for row in client.get("/api/v1/actions").json()["actions"]}
                for provider, identifier in mail_ids.items():
                    endpoint = "/api/v1/actions/" + identifier
                    assert client.post(endpoint + "/execute", json={"confirm": True}).status_code == 409
                    ticket = client.post(endpoint + "/mail-approval", json={"confirm": True, "revision": revisions[identifier]})
                    assert ticket.is_success
                    body = {"confirm": True, "mailApprovalProof": ticket.json()["proof"]}
                    expected = 200 if provider == "gmail" else 502
                    assert client.post(endpoint + "/execute", json=body).status_code == expected
                    assert client.post(endpoint + "/execute", json=body).status_code == (200 if provider == "gmail" else 409)
                    outcome = "accepted" if provider == "gmail" else "uncertain"
                    assert client.get(endpoint + "/mail-status").json() == {"id": identifier, "status": outcome}
                assert len(calls) == before_mail + 2
                with SessionLocal() as db:
                    held = db.get(Operation, mail_ids["microsoft"])
                    receipt.write_text(json.dumps({"id": held.id, "status": held.status, "digest": digest(held.data)}))
            elif version == "paused":
                revisions = {row["id"]: row["revision"] for row in client.get("/api/v1/actions").json()["actions"]}
                for identifier in (*mail_ids.values(), contact_id):
                    endpoint = "/api/v1/actions/" + identifier
                    body = {"confirm": True}
                    if identifier != contact_id:
                        ticket = client.post(endpoint + "/mail-approval", json={**body, "revision": revisions[identifier]})
                        assert ticket.is_success
                        body["mailApprovalProof"] = ticket.json()["proof"]
                    assert client.post(endpoint + "/execute", json=body).status_code == 503
                    assert client.get(endpoint + "/status").json() == {"id": identifier, "status": "pending"}
                assert client.delete(endpoint).is_success
                assert client.get(endpoint + "/status").json()["status"] == "cancelled"
                assert len(calls) == before_mail
            elif version == "recovery":
                endpoint = "/api/v1/actions/" + held["id"]
                assert client.get(endpoint + "/status").status_code == 404
                sign_in(client, previous_email)
                for status_path in ("/status", "/mail-status"):
                    assert client.get(endpoint + status_path).json() == {"id": held["id"], "status": "uncertain"}
                assert client.post(endpoint + "/execute", json={"confirm": True}).status_code == 409
                assert client.delete(endpoint).status_code == 409
                assert len(calls) == before_mail
            elif version in {"baseline", "fallback"}:
                for identifier in mail_ids.values():
                    endpoint = "/api/v1/actions/" + identifier
                    assert client.post(endpoint + "/mail-approval", json={"confirm": True, "revision": "0" * 64}).status_code == 404
                if version == "fallback":
                    # Existing executing operations were claimed before the lost reply.
                    endpoint = "/api/v1/actions/" + held["id"]
                    assert client.post(endpoint + "/execute", json={"confirm": True}).status_code == 404
                    sign_in(client, previous_email)
                    assert client.post(endpoint + "/execute", json={"confirm": True}).status_code == 409
                assert len(calls) == before_mail
            print(f"PostgreSQL {postgres}; {len(fixture_flags)} flags OFF; {version} compatibility verified.")
            routes = [path for path in app.openapi()["paths"] if path.startswith("/api/v1")]
            print(f"Loopback HTTP smoke passed: schema, health, proxy gate, auth, roster, "
                  f"{len(catalog['apps'])} catalog entries, {len(routes)} registered API paths, "
                  f"{len(probes)} inactive fixture probes (404).")
    finally:
        server.should_exit = True
        thread.join(8)
        listener.close()
        engine.dispose()


if __name__ == "__main__":
    main()
