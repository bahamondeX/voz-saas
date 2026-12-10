"""Smoke the candidate API process against disposable PostgreSQL, without a container."""

import json
import os
import socket
import threading
import time
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
import uvicorn
from cryptography.fernet import Fernet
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
from voz.security import passwords, seal


def main():
    verify_cluster(engine, os.environ["TEST_VOZ_DISPOSABLE_PGDATA"])
    Base.metadata.create_all(engine)
    config = settings()
    assert config.secure and not config.ob_auth_enabled and not config.registration_enabled
    fixture_flags = [name for name, field in Settings.model_fields.items()
                     if field.annotation is bool and name.startswith("studio_") and "fixture" in name]
    assert fixture_flags and all(not getattr(config, flag) for flag in fixture_flags)
    config.encryption_key = Fernet.generate_key().decode()
    proxy = config.proxy_secret = uuid4().hex
    email, password = f"release-{uuid4().hex}@example.com", uuid4().hex
    with SessionLocal() as db:
        postgres = db.scalar(text("SHOW server_version"))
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
        db.commit()

    calls = []

    async def mock_calendar(method, url, *, headers, payload):
        assert method == "POST" and headers == {"Authorization": "Bearer synthetic-cal-release"}
        calls.append(url)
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
    listener.bind(("127.0.0.1", 0))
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
        with httpx.Client(base_url=url, trust_env=False, timeout=5) as client:
            assert client.get("/health").json() == {"ok": True, "service": "voz-api"}
            assert client.get("/api/v1/state").status_code == 403
            client.headers.update({"x-voz-proxy-secret": proxy, "Origin": config.app_url})
            assert client.get("/api/v1/auth/me").status_code == 401
            login = client.post("/api/v1/auth/login", json={"email": email, "password": password, "name": "Smoke local"})
            assert login.is_success, login.status_code

            # Production cookies are Secure. Model the already trusted edge in this HTTP loopback.
            cookies = login.cookies
            client.headers["Cookie"] = f"__Host-voz_session={cookies['__Host-voz_session']}; voz_csrf={cookies['voz_csrf']}"
            client.headers["X-CSRF-Token"] = cookies["voz_csrf"]
            assert client.get("/api/v1/auth/me").json()["user"]["email"] == email
            state = client.get("/api/v1/state").json()
            assert state["workspaceId"] == workspace_id
            fixture_keys = ("calendarFixture", "driveFixture", "notionFixture", "gmailDraftFixture", "slackDraftFixture",
                            "zendeskFixture", "hubspotFixture", "shopifyFixture", "woocommerceFixture")
            assert all(state[key] is False for key in fixture_keys)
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
            assert client.post(first + "/execute", json={"confirm": True, "calendarInvite": True}).status_code == 409
            assert not calls
            assert client.post(first + "/execute", json={"confirm": True, "calendarInvite": False}).is_success
            proof = client.post(second + "/calendar-invitation", json={"invite": True}).json()["proof"]
            assert client.post(second + "/execute", json={"confirm": True, "calendarInvitationProof": proof}).is_success
            assert [url.rsplit("/", 1)[-1] for url in calls] == [
                "freeBusy", "events?sendUpdates=none", "freeBusy", "events?sendUpdates=all",
            ]
            print(f"PostgreSQL {postgres}; {len(fixture_flags)} flags OFF; Calendar old/no invite/new proofs verified.")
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
