# Imported pytest fixtures are also test parameters.
# ruff: noqa: F811
import hashlib
import hmac
import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
import respx
from sqlalchemy import select
from test_platform import account, activate, env, headers, mail_approval  # noqa: F401

from voz import preview
from voz.config import settings
from voz.db import Connection, Number, Operation, PreviewSession, ToolCredential
from voz.security import digest, seal


def propose(c, version=0, source="reception", **extra):
    payload = dict(requestId=str(uuid4()), source=source, baseVersion=version, **extra)
    response = c.post("/api/v1/studio/proposals", headers=headers(c), json=payload)
    assert response.status_code == 200, response.text
    return next(
        json.loads(line[6:])["proposal"] for line in response.text.splitlines() if '"draft.proposed"' in line
    )


def test_two_tabs_explicit_apply_retry_and_owner(env):
    a, b = account(), account("two@example.com")
    proposal = propose(a)
    path = "/api/v1/studio/proposals/" + proposal["id"]
    assert a.get("/api/v1/studio/proposals").json()["proposal"] == proposal
    assert b.post(path, headers=headers(b), json={"action": "apply"}).status_code == 404
    assert (
        a.post(path, headers=headers(a), json={"action": "apply", "changes": {"html": "x"}}).status_code
        == 422
    )
    for _ in range(2):
        result = a.post(path, headers=headers(a), json={"action": "apply", "changes": {"assistant": "Alba"}})
        assert result.json()["version"] == 1
    stale = propose(a, version=1)
    data = a.get("/api/v1/state").json()
    body = {**data["profile"], "assistant": "Sol", "baseVersion": 1}
    assert a.put("/api/v1/profile", headers=headers(a), json=body).json()["version"] == 2
    assert a.put("/api/v1/profile", headers=headers(a), json=body).status_code == 409
    path = "/api/v1/studio/proposals/" + stale["id"]
    assert a.post(path, headers=headers(a), json={"action": "apply"}).status_code == 409
    assert a.post(path, headers=headers(a), json={"action": "cancel"}).status_code == 200
    assert a.get("/api/v1/state").json()["profile"]["assistant"] == "Sol"
    assert not a.get("/api/v1/state").json()["agentReady"]


def test_proposal_catalog_and_tool_boundaries(env):
    from voz.providers import agent_config

    owner, other = account(), account("two@example.com")
    wid = owner.get("/api/v1/state").json()["workspaceId"]
    foreign = other.get("/api/v1/state").json()["workspaceId"]
    with env() as db:
        for workspace, number in ((wid, "+15550000001"), (foreign, "+15550000002")):
            db.add(Number(sid=workspace, workspace_id=workspace, number=number, status="active", monthly_cents=0))
        db.commit()
    proposal = propose(owner)
    path = "/api/v1/studio/proposals/" + proposal["id"]
    def apply(changes):
        return owner.post(path, headers=headers(owner), json={"action": "apply", "changes": changes})
    for change in ({"reviewNumber": "+15550000002"}, {"allowMail": True}, {"model": "not-enabled"},
                   {"ignoreAcknowledgements": "on"}):
        assert apply(change).status_code == 422
    result = apply({"reviewNumber": "+15550000001", "ignoreAcknowledgements": True, "turnPace": "patient"})
    assert result.is_success
    profile = result.json()["profile"]
    assert profile["reviewNumber"] == "+15550000001"
    assert agent_config(profile)["conversation_config"]["turn"] == {
        "turn_eagerness": "patient", "interruption_ignore_terms": ["ajá", "entiendo"]
    }
    assert not owner.get("/api/v1/state").json()["agentReady"]


def test_simultaneous_edits_and_model_failure(env, monkeypatch):
    a = account()
    if env.kw["bind"].dialect.name == "postgresql":

        def write(name):
            return a.put(
                "/api/v1/profile", headers=headers(a), json={"assistant": name, "baseVersion": 0}
            ).status_code

        with ThreadPoolExecutor(2) as pool:
            assert sorted(pool.map(write, ["Luz", "Mar"])) == [200, 409]
    from voz.config import settings

    monkeypatch.setattr(settings(), "studio_local_model", "lab")
    with respx.mock() as mock:
        mock.post("http://127.0.0.1:11434/api/chat").respond(
            200, json={"message": {"content": '{"url":"bad"}'}}
        )
        version = a.get("/api/v1/state").json()["draftVersion"]
        response = a.post(
            "/api/v1/studio/proposals",
            headers=headers(a),
            json={
                "requestId": str(uuid4()),
                "baseVersion": version,
                "source": "idea",
                "idea": "Recibir consultas",
            },
        )
        assert response.status_code == 200 and '"type": "error"' in response.text
        assert a.put(
            "/api/v1/profile", headers=headers(a), json={"assistant": "Manual", "baseVersion": version}
        ).is_success


def test_preview_history_scoped_and_redacted(env, monkeypatch):
    a, b = account(), account("two@example.com")
    wid = a.get("/api/v1/state").json()["workspaceId"]
    plan = preview.PreviewPlan(
        draft_digest="fixture", document_digest="fixture", revision=3, keep_transcript=True
    )
    with env() as db:
        row = PreviewSession(
            workspace_id=wid,
            status="settled",
            ticket_hash="test",
            expires=int(time.time()) + 30,
            max_seconds=90,
            cost_cents=1,
            per_minute="0.2",
            fixed_cents=1,
            plan=plan.model_dump_json(),
        )
        db.add(row)
        db.commit()
        sid = row.id
    monkeypatch.setattr(preview, "SessionLocal", env)
    preview.record_event(sid, "assistant", "Bienvenida al taller")
    preview.record_event(sid, "user", "alguien@example.test")
    preview.record_event(sid, "tool.done", "Calendario disponible", 28)
    result = a.get("/api/v1/studio/history")
    assert "Bienvenida" in result.text and "@example" not in result.text and "ticket" not in result.text
    assert result.json()["sessions"][0]["version"] == 3
    assert b.get("/api/v1/studio/history").json()["sessions"] == []


@pytest.mark.parametrize("mail_status,receipt", [(503, {}), (200, {}), (200, {"id": "mail-fixture"})])
@respx.mock
@pytest.mark.parametrize("lab", [False, True])
def test_competing_appointments_expired_consent_and_failed_mail(env, mail_status, receipt, lab):
    client = account()
    wid = activate(env)
    target = "fixture@group.calendar.google.com" if lab else "primary"
    settings().acceptance_environment = lab
    settings().acceptance_calendar_id = target if lab else ""
    now = datetime.now(UTC)
    slot = {
        "action": "meeting",
        "provider": "calendar",
        "email": "lab@example.com",
        "start": (now + timedelta(hours=1)).isoformat(),
        "end": (now + timedelta(hours=2)).isoformat(),
    }
    mail = {
        "action": "email",
        "provider": "gmail",
        "title": "Seguimiento",
        "message": "Gracias",
        "email": "lab@example.com",
    }
    with env() as db:
        for provider in ("gmail", "calendar"):
            db.add(
                Connection(
                    workspace_id=wid,
                    provider=provider,
                    tokens=seal({"access_token": "fixture"}),
                    expires=int(time.time()) + 4000,
                    scopes=f"https://www.googleapis.com/auth/{'calendar' if provider == 'calendar' else 'gmail.send'}",
                )
            )
        db.add(
            ToolCredential(
                workspace_id=wid, token=seal({"value": "fixture-tool"}), token_hash=digest("fixture-tool")
            )
        )
        db.commit()
    if lab:
        for forbidden in ("primary", "other@group.calendar.google.com"):
            for action in ("meeting", "availability"):
                response = client.post("/agent-tools/" + wid + "/request",
                    headers={"x-voz-tool-key": "fixture-tool"},
                    json={**slot, "title": "Cita", "action": action, "calendarId": forbidden})
                assert response.status_code == 403
    ids = {}
    for name, data in (
        ("a", {**slot, "title": "Cita A"}),
        ("b", {**slot, "title": "Cita B"}),
        ("mail", mail),
    ):
        for _ in range(2):
            response = client.post(
                "/agent-tools/" + wid + "/request", headers={"x-voz-tool-key": "fixture-tool"}, json=data
            )
            assert response.is_success
            assert response.json()["id"] == ids.setdefault(name, response.json()["id"])
    with env() as db:
        db.scalar(select(Connection).where(Connection.provider == "gmail")).expires = 0
        db.commit()
    query = respx.post("https://www.googleapis.com/calendar/v3/freeBusy").respond(
        200, json={"calendars": {target: {"busy": []}}}
    )
    calendar = respx.post(
        url__startswith="https://www.googleapis.com/calendar/v3/calendars/"
    ).respond(200, json={"id": "lab"})

    mail_proof = mail_approval(client, ids["mail"])

    def approve(key):
        return client.post(
            "/api/v1/actions/" + ids[key] + "/execute", headers=headers(client),
            json=mail_proof if key == "mail" else {"confirm": True, "calendarInvite": False},
        )

    if lab:
        path = "/api/v1/actions/" + ids["a"] + "/execute"
        assert client.post(path, headers=headers(client), json={"confirm": True}).status_code == 403
        for changed, status in (("", 503), ("primary", 503), ("other@group.calendar.google.com", 403)):
            settings().acceptance_calendar_id = changed
            assert approve("a").status_code == status
        settings().acceptance_calendar_id = target
        assert not query.called and not calendar.called

    if env.kw["bind"].dialect.name == "postgresql":
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(approve, ["a", "b"]))
    else:
        results = [approve("a"), approve("b")]
    assert sorted(r.status_code for r in results) == [200, 409]
    winner = "a" if results[0].is_success else "b"
    assert approve(winner).is_success and calendar.call_count == 1
    assert all(json.loads(call.request.content)["items"] == [{"id": target}] for call in query.calls)
    assert calendar.calls.last.request.url.path == f"/calendar/v3/calendars/{target}/events"
    assert "attendees" not in json.loads(calendar.calls.last.request.content)
    assert calendar.calls.last.request.url.params["sendUpdates"] == "none"
    if lab:
        assert approve("mail").status_code == 403
        settings().acceptance_gmail_recipient = "other@example.com"
        assert approve("mail").status_code == 403
        settings().acceptance_gmail_recipient = mail["email"]
    assert approve("mail").status_code == 409
    with env() as db:
        db.scalar(select(Connection).where(Connection.provider == "gmail")).expires = int(time.time()) + 4000
        db.commit()
    send = respx.post("https://gmail.googleapis.com/gmail/v1/users/me/messages/send").respond(mail_status, json=receipt)
    assert approve("mail").is_success == bool(receipt)
    assert approve("mail").status_code == (200 if receipt else 409)
    assert send.call_count == 1
    with env() as db:
        assert db.get(Operation, ids[winner]).status == "done"
        assert db.get(Operation, ids["mail"]).status == ("done" if receipt else "executing")
    payload = json.dumps(
        {
            "type": "post_call_transcription",
            "data": {
                "agent_id": "agent-one",
                "conversation_id": "conv-studio",
                "metadata": {"call_duration_secs": 4},
                "analysis": {"transcript_summary": "Resumen de laboratorio"},
            },
        }
    ).encode()
    stamp = str(int(time.time()))
    sig = hmac.new(b"hook-secret", stamp.encode() + b"." + payload, hashlib.sha256).hexdigest()
    for _ in range(2):
        result = client.post(
            "/api/v1/hooks/elevenlabs",
            content=payload,
            headers={"elevenlabs-signature": f"t={stamp},v0={sig}"},
        )
        assert result.is_success
    assert calendar.call_count == send.call_count == 1


@respx.mock
def test_published_tool_policy_changes_only_at_activation(env, monkeypatch):
    from voz.config import settings

    client = account()
    wid = activate(env)
    with env() as db:
        db.add(
            ToolCredential(
                workspace_id=wid,
                tool_id="scoped",
                token_hash=digest("fixture"),
                token=seal({"value": "fixture"}),
            )
        )
        for provider, scope in (("calendar", "calendar.freebusy"), ("gmail", "gmail.send")):
            db.add(
                Connection(
                    workspace_id=wid,
                    provider=provider,
                    expires=int(time.time()) + 3600,
                    tokens=seal({"access_token": "fixture"}),
                    scopes="https://www.googleapis.com/auth/" + scope,
                )
            )
        db.commit()
    voice = respx.get("https://api.elevenlabs.io/v1/voices/voice-approved").respond(
        200, json={"voice_id": "voice-approved"}
    )
    update = respx.patch("https://api.elevenlabs.io/v1/convai/agents/agent-one").respond(200, json={})
    body = {
        "voiceId": "voice-approved",
        "model": "gpt-4o-mini",
        "calendarRead": True,
        "turnPace": "patient",
        "baseVersion": 0,
    }
    assert client.put("/api/v1/profile", headers=headers(client), json=body).status_code == 422
    monkeypatch.setattr(settings(), "studio_voice_models", "gpt-4o-mini")
    revision = client.put("/api/v1/profile", headers=headers(client), json=body).json()["version"]
    assert voice.called and not update.called
    assert (
        client.post("/api/v1/agent/publish", headers=headers(client), json={"baseVersion": 0}).status_code
        == 409
    )
    assert client.post(
        "/api/v1/agent/publish", headers=headers(client), json={"baseVersion": revision}
    ).is_success
    payload = json.loads(update.calls.last.request.content)["conversation_config"]
    assert (
        payload["agent"]["prompt"]["llm"] == "gpt-4o-mini" and payload["turn"]["turn_eagerness"] == "patient"
    )
    tool_path = "/agent-tools/" + wid + "/request"
    forbidden = {
        "action": "email",
        "provider": "gmail",
        "title": "Laboratorio",
        "email": "test@example.com",
        "message": "Solo prueba",
    }
    assert client.post(tool_path, headers={"x-voz-tool-key": "fixture"}, json=forbidden).status_code == 403
    with env() as db:
        assert json.loads(db.get(Operation, wid + ":published-tools").data) == ["availability"]


@pytest.mark.parametrize("invite", [None, True])
@respx.mock
def test_legacy_calendar_approval_checks_scope_and_requires_invite_opt_in(env, invite):
    client, outsider = account(), account("foreign-calendar@example.com")
    wid = activate(env)
    read = "https://www.googleapis.com/auth/calendar.freebusy"
    write = "https://www.googleapis.com/auth/calendar.events"
    start = datetime.now(UTC) + timedelta(days=1)
    with env() as db:
        db.add(Connection(workspace_id=wid, provider="calendar", scopes=f"{read} {write}",
                          tokens=seal({"access_token": "calendar-bound-fixture"}),
                          expires=int(time.time()) + 3600))
        db.add(ToolCredential(workspace_id=wid, token_hash=digest("calendar-tool"), token=seal({"value": "calendar-tool"})))
        db.add(Operation(id=wid + ":published-tools", kind="published-tools", workspace_id=wid,
                         data='["availability","meeting"]'))
        db.commit()

    path = f"/agent-tools/{wid}/request"
    key = {"x-voz-tool-key": "calendar-tool"}
    payload = {"provider": "calendar", "action": "meeting", "title": "Cita de prueba", "email": "fixture@example.com",
               "start": start.isoformat(), "end": (start + timedelta(minutes=30)).isoformat()}
    assert client.post(path, headers=key, json={**payload, "calendarId": "foreign"}).status_code == 403
    assert client.post(path, headers=key, json={**payload, "action": "reschedule"}).status_code == 422
    draft = client.post(path, headers=key, json=payload)
    assert draft.status_code == 200 and draft.json()["status"] == "approval"
    assert not respx.calls
    endpoint = "/api/v1/actions/" + draft.json()["id"] + "/execute"
    assert outsider.post(endpoint, headers=headers(outsider), json={"confirm": True}).status_code == 404
    body = {"confirm": True}
    proof_path = endpoint.removesuffix("/execute") + "/calendar-invitation"
    assert client.post(endpoint, headers=headers(client), json={**body, "calendarInvite": True}).status_code == 409
    assert outsider.post(proof_path, headers=headers(outsider), json={"invite": True}).status_code == 404
    assert client.post(proof_path, headers=headers(client), json={"invite": False}).status_code == 409
    if invite:
        ticket = client.post(proof_path, headers=headers(client), json={"invite": True})
        assert ticket.is_success
        body["calendarInvitationProof"] = ticket.json()["proof"]
        assert client.post(endpoint, headers=headers(client), json={**body, "calendarInvite": False}).status_code == 409
    with env() as db:
        conn = db.scalar(select(Connection).where(Connection.workspace_id == wid))
        conn.tokens = seal({"access_token": "read-only-fixture", "scope": read})
        db.commit()
    # The stored grant still advertises write, while the effective token lost it.
    assert client.post(endpoint, headers=headers(client), json=body).status_code == 403
    assert not respx.calls

    query = respx.post("https://www.googleapis.com/calendar/v3/freeBusy").respond(
        json={"calendars": {"primary": {"busy": []}}},
    )
    settings_row = next(row for row in client.get("/api/v1/state").json()["connections"] if row["id"] == "calendar")
    assert settings_row["canPreview"] and not settings_row["canBook"]
    assert client.post(path, headers=key, json={**payload, "action": "availability"}).is_success
    assert json.loads(query.calls.last.request.content)["items"] == [{"id": "primary"}]
    assert query.calls.last.request.headers["authorization"] == "Bearer read-only-fixture"
    assert client.post(path, headers=key, json=payload).status_code == 403
    settings().google_client_id, settings().google_client_secret = "oauth-fixture", "oauth-fixture-secret"
    with env() as db:
        conn = db.scalar(select(Connection).where(Connection.workspace_id == wid))
        conn.tokens = seal({"access_token": "expired-fixture", "refresh_token": "refresh-fixture", "scope": f"{read} {write}"})
        conn.expires = 1
        db.commit()
    refresh = respx.post("https://oauth2.googleapis.com/token").respond(
        json={"access_token": "refreshed-read-only", "scope": read, "expires_in": 3600}
    )
    assert client.post(endpoint, headers=headers(client), json=body).status_code == 403
    assert refresh.call_count == 1 and query.call_count == 1
    assert client.post(endpoint, headers=headers(client), json=body).status_code == 403
    assert refresh.call_count == 1

    with env() as db:
        conn = db.scalar(select(Connection).where(Connection.workspace_id == wid))
        conn.tokens = seal({"access_token": "calendar-bound-fixture", "scope": f"{read} {write}"})
        conn.scopes = f"{read} {write}"
        conn.expires = int(time.time()) + 3600
        db.commit()
    endpoint_mode = "all" if invite else "none"
    insert = respx.post(f"https://www.googleapis.com/calendar/v3/calendars/primary/events?sendUpdates={endpoint_mode}")
    insert.respond(200, json={"id": "fixture-event"})
    assert client.post(endpoint, headers=headers(client), json=body).is_success
    assert client.post(endpoint, headers=headers(client), json=body).is_success
    assert insert.call_count == 1
    request = insert.calls.last.request
    assert request.headers["authorization"] == "Bearer calendar-bound-fixture"
    event = json.loads(request.content)
    assert event.get("attendees", []) == ([{"email": payload["email"]}] if invite else [])



@respx.mock
def test_calendar_invitation_proof_rejects_changed_revision_and_expired_or_rejected_action(env, monkeypatch):
    from voz import actions

    client = account()
    wid = activate(env)
    start = datetime.now(UTC) + timedelta(days=1)
    payload = {"provider": "calendar", "action": "meeting", "title": "Cita inicial", "email": "fixture@example.com",
               "start": start.isoformat(), "end": (start + timedelta(minutes=30)).isoformat()}
    with env() as db:
        for identifier in ("changed", "expired", "discarded"):
            db.add(Operation(id=identifier, kind="action", workspace_id=wid, status="approval",
                             expires=int(time.time()) + 600, data=json.dumps(payload)))
        db.commit()
    base = "/api/v1/actions/"

    def proof(identifier):
        response = client.post(base + identifier + "/calendar-invitation", headers=headers(client), json={"invite": True})
        assert response.is_success
        return {"confirm": True, "calendarInvitationProof": response.json()["proof"]}

    changed, expired, discarded = (proof(key) for key in ("changed", "expired", "discarded"))
    with env() as db:
        db.get(Operation, "changed").data = json.dumps({**payload, "title": "Cita revisada"})
        db.commit()
    client.delete(base + "discarded", headers=headers(client)).raise_for_status()
    assert client.post(base + "changed/execute", headers=headers(client), json=changed).status_code == 409
    assert client.post(base + "discarded/execute", headers=headers(client), json=discarded).status_code == 409
    clock = time.time
    monkeypatch.setattr(actions.time, "time", lambda: clock() + 121)
    assert client.post(base + "expired/execute", headers=headers(client), json=expired).status_code == 409
    assert not respx.calls


@respx.mock
def test_outlook_legacy_exact_review_and_uncertain_send_are_one_attempt(env, monkeypatch):
    import httpx

    from voz import actions
    from voz.security import unseal

    owner, foreign = account(), account("foreign-outlook-review@example.com")
    wid = activate(env)
    read_scope = "Mail.Read"
    write_scope = "Mail.Send"
    with env() as db:
        db.add(Connection(workspace_id=wid, provider="microsoft", scopes=read_scope,
                          tokens=seal({"access_token": "microsoft-fixture"}), expires=int(time.time()) + 3600))
        db.add(ToolCredential(workspace_id=wid, token_hash=digest("microsoft-fixture"),
                              token=seal({"value": "microsoft-fixture"})))
        db.commit()
    path = f"/agent-tools/{wid}/request"
    key = {"x-voz-tool-key": "microsoft-fixture"}
    data = {"provider": "microsoft", "action": "email", "email": "reviewer@EXAMPLE.COM",
            "title": "Asunto ficticio", "message": "Mensaje ficticio"}
    assert owner.post(path, headers=key, json=data).status_code == 403
    assert owner.post(path, headers=key, json={**data, "title": "Tema\nCc: fixture@example.com"}).status_code == 422
    for forbidden in ("cc", "bcc", "attachments", "threadId"):
        assert owner.post(path, headers=key, json={**data, forbidden: ["fixture"]}).status_code == 422
    with env() as db:
        grant = db.scalar(select(Connection).where(Connection.workspace_id == wid))
        grant.scopes = f"{read_scope} {write_scope}"
        db.commit()
    action_id = owner.post(path, headers=key, json=data).json()["id"]
    approval = mail_approval(owner, action_id)
    endpoint = f"/api/v1/actions/{action_id}/execute"
    assert foreign.post(endpoint, headers=headers(foreign), json=approval).status_code == 404
    assert owner.post(endpoint, headers=headers(owner), json={"confirm": True}).status_code == 409
    with env() as db:
        row = db.get(Operation, action_id)
        row.data = json.dumps({**json.loads(row.data), "message": "Texto posterior"})
        db.commit()
    assert owner.post(endpoint, headers=headers(owner), json=approval).status_code == 409
    approval = mail_approval(owner, action_id)
    expired = unseal(approval["mailApprovalProof"])
    expired["expires"] = actions.time.time() - 1
    assert owner.post(endpoint, headers=headers(owner), json={
        "confirm": True, "mailApprovalProof": seal(expired),
    }).status_code == 409
    assert not respx.calls
    outbound = respx.post("https://graph.microsoft.com/v1.0/me/sendMail").mock(
        side_effect=httpx.ReadTimeout("respuesta ficticia perdida"))
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda _: owner.post(endpoint, headers=headers(owner), json=approval), range(2)))
    assert sorted(result.status_code for result in results) == [409, 502]
    assert owner.post(endpoint, headers=headers(owner), json=approval).status_code == 409
    status_path = endpoint.removesuffix("/execute") + "/mail-status"
    assert owner.get(status_path).json() == {"id": action_id, "status": "uncertain"}
    assert foreign.get(status_path).status_code == 404
    assert outbound.call_count == 1
    message = json.loads(outbound.calls.last.request.content)["message"]
    assert message == {
        "subject": data["title"], "body": {"contentType": "text", "content": "Texto posterior"},
        "toRecipients": [{"emailAddress": {"address": "reviewer@example.com"}}],
    }
