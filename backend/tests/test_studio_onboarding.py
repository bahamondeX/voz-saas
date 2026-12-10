# Imported pytest fixtures are also test parameters.
# ruff: noqa: F811
from urllib.parse import parse_qs, urlsplit

import respx
from sqlalchemy import select
from test_platform import account, env, headers  # noqa: F401
from test_studio import propose

from voz.auth import GOOGLE_LAB_BASE_SCOPE
from voz.db import Call, Connection, PreviewSession, WalletEntry
from voz.security import unseal

INTAKE = {
    "goal": "Agendar mantenimientos de un taller de prueba.",
    "tasks": "Preguntar por el servicio y el horario.",
    "rules": "Atender de lunes a viernes.",
    "escalation": "Derivar urgencias a recepción.",
    "language": "es",
    "reviewCalendar": True,
}


def propose_guided(client, version=0):
    path = "/api/v1/studio/onboarding/intake"
    current = client.get(path).json()["intake"]
    revision = current["revision"] if current else None
    saved = client.put(path, headers=headers(client), json={
        "revision": revision,
        "progress": {"step": 4, **{key: INTAKE[key] for key in ("goal", "tasks", "rules", "escalation")}},
    }).json()["intake"]
    return propose(client, version=version, source="guided", intake=INTAKE, intakeRevision=saved["revision"])


def test_guided_draft_recovery_stale_version_and_free_rehearsal(env):
    client, other = account(), account("other@example.com")
    original = client.get("/api/v1/state").json()
    proposals = "/api/v1/studio/proposals"
    simulate = "/api/v1/studio/onboarding/simulate"
    with respx.mock(assert_all_called=False) as upstream:
        log = upstream.route().respond(500)
        proposal = propose_guided(client)
        assert "calendarRead" not in proposal["changes"]
        assert "Derivar urgencias" in proposal["changes"]["instructions"]
        assert client.get(proposals).json()["proposal"] == proposal
        assert other.get(proposals).json()["proposal"] is None
        saved = client.put("/api/v1/profile", headers=headers(client), json={
            **original["profile"], "assistant": "Edición concurrente", "baseVersion": 0,
        })
        assert saved.json()["version"] == 1
        path = proposals + "/" + proposal["id"]
        assert client.post(path, headers=headers(client), json={"action": "apply"}).status_code == 409
        assert client.post(path, headers=headers(client), json={"action": "cancel"}).is_success
        proposal = propose_guided(client, version=1)
        path = proposals + "/" + proposal["id"]
        greeting = "Hola, taller de prueba. ¿Qué mantenimiento necesitas?"
        for _ in range(2):
            result = client.post(path, headers=headers(client), json={
                "action": "apply", "changes": {"greeting": greeting},
            })
            assert result.json()["version"] == 2
        assert client.get("/api/v1/state").json()["profile"]["greeting"] == greeting
        assert client.post(simulate, headers=headers(client), json={"baseVersion": 1}).status_code == 409
        assert other.post(simulate, headers=headers(other), json={"baseVersion": 2}).status_code == 409
        assert client.post(simulate, json={"baseVersion": 2}).status_code == 403
        rehearsal = client.post(simulate, headers=headers(client), json={"baseVersion": 2}).json()
        assert (rehearsal["version"], rehearsal["simulated"], rehearsal["chargeCents"]) == (2, True, 0)
        assert [turn["speaker"] for turn in rehearsal["turns"]] == ["agent", "caller", "agent", "caller", "agent"]
        # Applying only the greeting leaves the existing reception instructions and fallback intact.
        assert rehearsal["scenario"] == "reception"
        assert rehearsal["actions"] == []
        assert rehearsal["escalation"] == "message"
        assert rehearsal["turns"][0]["text"] == greeting
        assert not log.called
    final = client.get("/api/v1/state").json()
    assert final["balancePenCents"] == original["balancePenCents"]
    assert final["numbers"] == [] and not final["agentReady"]
    with env() as db:
        for table in (WalletEntry, Call, PreviewSession):
            assert db.scalars(select(table)).all() == []


def test_guided_calendar_oauth_denial_retry_and_tenant_binding(env):
    a, b = account(), account("other@example.com")
    card_url = "/api/v1/studio/onboarding/availability"
    start_url = "/api/v1/oauth/calendar/availability/start"
    assert a.get(card_url).json()["action"] == "read"
    assert a.get(card_url).json()["state"] == "available"
    assert a.post(start_url).status_code == 403

    def start():
        target = urlsplit(a.post(start_url, headers=headers(a)).json()["url"])
        query = parse_qs(target.query)
        assert (target.netloc, target.path) == ("accounts.google.com", "/o/oauth2/v2/auth")
        assert query["scope"] == [GOOGLE_LAB_BASE_SCOPE]
        assert query["include_granted_scopes"] == ["true"]
        assert query["code_challenge_method"] == ["S256"]
        assert query["redirect_uri"][0].endswith("/api/v1/oauth/calendar/callback")
        return "/api/v1/oauth/calendar/callback?state=" + query["state"][0]

    def callback(path, params, outcome):
        response = a.get(path + params, follow_redirects=False)
        assert response.status_code == 302
        assert urlsplit(response.headers["location"]).query == "vista=asistente&studioOauth=" + outcome

    path = start()
    assert b.get(path + "&code=foreign").status_code == 400
    b.cookies.set("voz_oauth", a.cookies["voz_oauth"], path="/api/v1/oauth/")
    assert b.get(path + "&code=foreign").status_code == 403
    assert a.get(path + "&code=used").status_code == 400
    path = start()
    callback(path, "&error=access_denied", "denied")
    assert a.get(path + "&code=replayed").status_code == 400
    callback(start(), "", "cancelled")
    with respx.mock() as mock:
        exchange = mock.post("https://oauth2.googleapis.com/token")
        exchange.respond(502)
        callback(start(), "&code=retry", "retry")
        exchange.respond(200, json={
            "access_token": "opaque", "expires_in": 3600,
            "scope": GOOGLE_LAB_BASE_SCOPE + " https://www.googleapis.com/auth/calendar.events",
        })
        callback(start(), "&code=overbroad", "denied")
        assert a.get(card_url).json()["state"] == "available"
        exchange.respond(200, json={
            "access_token": "opaque", "expires_in": 3600, "scope": GOOGLE_LAB_BASE_SCOPE,
        })
        path = start()
        workspace = a.get("/api/v1/state").json()["workspaceId"]
        with env() as db:
            db.add(Connection(
                workspace_id=workspace, provider="calendar",
                scopes="https://www.googleapis.com/auth/calendar.events",
                tokens="existing-connection", expires=0,
            ))
            db.commit()
        callback(path, "&code=parallel", "retry")
        with env() as db:
            row = db.scalars(select(Connection)).one()
            assert row.tokens == "existing-connection"
            db.delete(row)
            db.commit()
        callback(start(), "&code=fixture", "connected")
        assert b"code_verifier=" in exchange.calls.last.request.content

    assert a.get(card_url).json()["state"] == "connected"
    assert b.get(card_url).json()["state"] == "available"
    assert a.post(start_url, headers=headers(a)).status_code == 409
    assert not a.get("/api/v1/state").json()["profile"]["calendarRead"]
    proposal = propose_guided(a)
    assert proposal["changes"]["calendarRead"] is False
    path = "/api/v1/studio/proposals/" + proposal["id"]
    assert a.post(path, headers=headers(a), json={
        "action": "apply", "changes": {"allowMeeting": True},
    }).status_code == 422
    with env() as db:
        connection = db.scalars(select(Connection)).one()
        assert connection.scopes == GOOGLE_LAB_BASE_SCOPE
        assert "opaque" not in connection.tokens
        assert unseal(connection.tokens)["access_token"] == "opaque"
        db.delete(connection)
        db.commit()
    assert a.post(path, headers=headers(a), json={
        "action": "apply", "changes": {"calendarRead": True},
    }).status_code == 422


def test_usage_estimate_uses_configured_tariff_without_wallet_entries(env, monkeypatch):
    from voz.config import settings

    client = account()
    endpoint = "/api/v1/state"
    assert client.get(endpoint).json()["rates"]["estimate"] is None
    monkeypatch.setattr(settings(), "usage_billing_enabled", True)
    monkeypatch.setattr(settings(), "telephony_usd_per_minute", "0.01")
    monkeypatch.setattr(settings(), "agent_base_usd_per_minute", "0.01")
    monkeypatch.setattr(settings(), "usage_markup_percent", 0)
    state = client.get(endpoint).json()
    rates = state["rates"]
    estimate = rates["estimate"]
    assert rates["minutePen"] == "0.0800"
    assert (estimate["direction"], estimate["region"]) == ("inbound", "US")
    assert estimate["minutes"] == [150, 300]
    assert estimate["amountCents"] == [1200, 2400]
    assert state["balancePenCents"] == 0
    billing = "/api/v1/billing"
    assert client.get(billing).json()["recordedUsage"] == {"seconds": 0, "chargedCents": 0}
    other = account("other@example.com")
    foreign = other.get(endpoint).json()["workspaceId"]
    workspace = state["workspaceId"]
    with env() as db:
        assert db.scalars(select(WalletEntry)).all() == []
        db.add_all([
            WalletEntry(id="usage-a", workspace_id=workspace, kind="usage",
                        description="Fixture", amount_cents=-10, seconds=300),
            WalletEntry(id="rental-a", workspace_id=workspace, kind="rental",
                        description="Fixture", amount_cents=-50),
            WalletEntry(id="usage-b", workspace_id=foreign, kind="usage",
                        description="Fixture", amount_cents=-20, seconds=600),
        ])
        db.commit()
    assert client.get(billing).json()["recordedUsage"] == {"seconds": 300, "chargedCents": 40}


def test_intake_resumes_in_independent_session_and_rejects_stale_edits(env):
    import time

    from test_platform import ORIGIN, PASSWORD

    from voz.db import Operation

    path = "/api/v1/studio/onboarding/intake"
    a, b = account(), account("other@example.com")
    second = type(a)(a.app)
    assert second.post("/api/v1/auth/login", headers={"Origin": ORIGIN}, json={
        "email": "one@example.com", "password": PASSWORD,
    }).is_success
    assert a.cookies["voz_session"] != second.cookies["voz_session"]
    assert a.get(path).json() == {"intake": None}
    assert a.put(path, json={"revision": None, "progress": {"step": 1, "goal": "Agenda"}}).status_code == 403

    def save(client, revision, progress):
        return client.put(path, headers=headers(client), json={"revision": revision, "progress": progress})

    goal = {"step": 1, "goal": "Agendar mantenimientos"}
    snapshot = save(a, None, goal).json()["intake"]
    assert second.get(path).json()["intake"] == snapshot
    assert b.get(path).json()["intake"] is None
    assert save(b, snapshot["revision"], None).status_code == 409
    complete = {"step": 4, **{key: INTAKE[key] for key in ("goal", "tasks", "rules", "escalation")}}
    updated = save(second, snapshot["revision"], complete).json()["intake"]
    assert save(a, snapshot["revision"], goal).status_code == 409
    assert save(a, snapshot["revision"], None).status_code == 409
    proposal = propose(second, source="guided", intake=INTAKE, intakeRevision=updated["revision"])
    review = "/api/v1/studio/proposals/" + proposal["id"]
    assert save(a, updated["revision"], None).json()["intake"] is None
    assert second.post(review, headers=headers(second), json={"action": "apply"}).status_code == 409
    assert second.post(review, headers=headers(second), json={"action": "cancel"}).is_success
    assert a.get(path).json()["intake"] is None

    expiring = save(a, None, goal).json()["intake"]
    with env() as db:
        row = db.scalars(select(Operation).where(Operation.kind == "studio-intake")).one()
        row.expires = int(time.time()) - 1
        db.commit()
    assert second.get(path).json()["intake"] is None
    assert save(a, expiring["revision"], goal).status_code == 409
    with env() as db:
        assert db.scalars(select(Operation).where(Operation.kind == "studio-intake")).first() is None


def test_rehearsal_projects_calendar_and_reception_without_exposing_private_rules(env):
    import json
    import time

    from voz.security import seal

    workshop, reception = account(), account("reception@example.com")
    simulate = "/api/v1/studio/onboarding/simulate"

    def update(client, **changes):
        state = client.get("/api/v1/state").json()
        result = client.put("/api/v1/profile", headers=headers(client), json={
            **state["profile"], **changes, "baseVersion": state["draftVersion"],
        })
        assert result.is_success
        return result.json()["version"], state["workspaceId"]

    def run(client, version):
        return client.post(simulate, headers=headers(client), json={"baseVersion": version})

    with respx.mock(assert_all_called=False) as provider:
        calls = provider.route().respond(500)
        workshop_v1, wid = update(
            workshop, greeting="Hola, taller ficticio.", calendarRead=True, allowMeeting=True,
            instructions="Objetivo: Agendar mantenimiento.\nTareas: Recoger horario.\nEscalamiento: Derivar a PRIVADO.",
        )
        reception_v1, rid = update(
            reception, greeting="Hola, recepción ficticia.", calendarRead=True, allowMeeting=True,
            instructions="Objetivo: Orientar consultas. No agendar citas.\nTareas: Recibir consultas.",
            fallback="No transfieras. Toma un mensaje para PRIVADO.",
        )
        with env() as db:
            for workspace, scope in (
                (wid, GOOGLE_LAB_BASE_SCOPE),
                (rid, GOOGLE_LAB_BASE_SCOPE + " https://www.googleapis.com/auth/calendar.events"),
            ):
                db.add(Connection(
                    workspace_id=workspace, provider="calendar", scopes=scope,
                    tokens=seal({"access_token": "synthetic-credential"}),
                    expires=int(time.time()) + 3600,
                ))
            db.commit()

        appointment = run(workshop, workshop_v1).json()
        assert appointment == run(workshop, workshop_v1).json()
        assert appointment["actions"] == ["calendar_availability"]
        assert appointment["escalation"] == "team"
        assert appointment["turns"][0]["text"] == "Hola, taller ficticio."
        assert "El ensayo no consultó horarios." in json.dumps(appointment, ensure_ascii=False)

        desk = run(reception, reception_v1).json()
        assert desk["scenario"] == "reception"
        assert desk["actions"] == [] and desk["escalation"] == "message"
        assert desk["turns"][0]["text"] == "Hola, recepción ficticia."
        assert "Calendar" not in json.dumps(desk)
        for scenario in (appointment, desk):
            assert "PRIVADO" not in json.dumps(scenario)
            assert "synthetic-credential" not in json.dumps(scenario)
            assert scenario["simulated"] and scenario["chargeCents"] == 0

        workshop_v2, _ = update(workshop, greeting="Saludo revisado del taller.")
        assert run(workshop, workshop_v1).status_code == 409
        assert run(workshop, workshop_v2).json()["turns"][0]["text"] == "Saludo revisado del taller."
        with env() as db:
            db.scalar(select(Connection).where(Connection.workspace_id == wid)).expires = 0
            db.commit()
        assert run(workshop, workshop_v2).json()["actions"] == []
        assert not calls.called
