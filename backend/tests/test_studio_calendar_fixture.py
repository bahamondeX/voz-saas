# ruff: noqa: F811
import json
import time
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
import respx
from sqlalchemy import select
from test_platform import account, env, headers  # noqa: F401
from voz import studio_calendar_fixture as fixture
from voz.calendar_booking import Booking, BookingPayload, Rejected, Reserved, Uncertain
from voz.config import settings
from voz.db import Operation, WalletEntry
from voz.studio_calendar_fixture import EVENT, PREFIX


def grant(*, read=True, create=True, fields=None, revision="v1"):
    return {"revision": revision, "availability": read, "create": create,
            "fields": sorted(fixture.WRITE_FIELDS) if fields is None else fields}


def policies(monkeypatch, *entries):
    rules = {client.get("/api/v1/state").json()["workspaceId"]: calendars for client, calendars in entries}
    monkeypatch.setattr(settings(), "studio_calendar_fixture_grants", json.dumps(rules))


def test_fixture_only_review_confirmation_and_retry(env, monkeypatch):
    a, b = account(), account("other@example.com")
    path = PREFIX + "/availability"
    assert a.get(path).status_code == 404
    monkeypatch.setattr(settings(), "studio_calendar_fixture", True)
    monkeypatch.setattr(settings(), "environment", "production")
    assert a.get(path).status_code == 404
    monkeypatch.setattr(settings(), "environment", "development")
    policies(monkeypatch, (a, {fixture.RESOURCE: grant()}), (b, {fixture.RESOURCE: grant()}))
    available = a.get(path).json()
    assert available["fixture"] and len(available["slots"]) == 3
    payload = {
        "resource": available["resource"], "start": available["slots"][0],
        "timezone": "America/Lima", "summary": "Mantenimiento ficticio", "baseVersion": 0,
    }

    def proposal(body):
        return a.post(PREFIX + "/proposals", headers=headers(a), json=body)

    def confirm(review, client=a, fingerprint=None):
        route = PREFIX + f"/proposals/{review['id']}/confirm"
        return client.post(route, headers=headers(client), json={"digest": fingerprint or review["digest"]})

    with respx.mock(assert_all_called=False) as network:
        unexpected = network.route().respond(500)
        assert proposal({**payload, "timezone": "invalid-zone"}).status_code == 422
        a1 = proposal(payload).json()
        a2 = proposal(payload).json()
        assert a1["payload"]["start"].endswith("-05:00")
        assert a1["payload"]["end"].endswith("-05:00")
        assert a1["payload"]["summary"] == payload["summary"]
        assert confirm(a1, b).status_code == 404
        assert confirm(a1, fingerprint="0" * 64).status_code == 409
        assert confirm(a2, fingerprint=a1["digest"]).status_code == 409
        if env.kw["bind"].dialect.name == "postgresql":
            with ThreadPoolExecutor(2) as pool:
                first, second = list(pool.map(lambda _: confirm(a1), range(2)))
        else:
            first, second = confirm(a1), confirm(a1)
        assert first.is_success and second.is_success
        receipt = first.json()
        assert second.json() == receipt
        assert receipt["fixture"] and receipt["chargeCents"] == 0
        booking = Booking(a1["id"], a.get("/api/v1/state").json()["workspaceId"],
                          BookingPayload.model_validate(a1["payload"]))
        assert receipt["eventId"] == booking.event_id
        assert confirm(a1).json() == receipt
        assert confirm(a2).status_code == 409
        assert available["slots"][0] not in a.get(path).json()["slots"]
        assert available["slots"][0] in b.get(path).json()["slots"]

        expired = proposal({**payload, "start": available["slots"][1]}).json()
        with env() as db:
            db.get(Operation, expired["id"]).expires = int(time.time()) - 1
            db.commit()
        assert confirm(expired).status_code == 409

        stale = proposal({**payload, "start": available["slots"][2]}).json()
        profile = a.get("/api/v1/state").json()["profile"]
        assert a.put("/api/v1/profile", headers=headers(a), json={
            **profile, "assistant": "Cambió la revisión", "baseVersion": 0,
        }).json()["version"] == 1
        assert confirm(stale).status_code == 409

        revoked = proposal({**payload, "start": available["slots"][2], "baseVersion": 1}).json()
        monkeypatch.setattr(settings(), "studio_calendar_fixture", False)
        assert confirm(revoked).status_code == 404
        monkeypatch.setattr(fixture, "GENERATION", "restarted-local-fixture")
        monkeypatch.setattr(settings(), "studio_calendar_fixture", True)
        assert confirm(revoked).status_code == 409
        assert a.get(PREFIX + f"/proposals/{revoked['id']}").json()["status"] == "revoked"
        assert not unexpected.called

    with env() as db:
        assert len(db.scalars(select(Operation).where(Operation.kind == EVENT)).all()) == 1
        assert db.scalars(select(WalletEntry)).all() == []


def test_cancelled_and_ambiguous_results_never_resend(env, monkeypatch):
    client = account()
    monkeypatch.setattr(settings(), "studio_calendar_fixture", True)
    policies(monkeypatch, (client, {fixture.RESOURCE: grant()}))
    auth = headers(client)
    availability = client.get(PREFIX + "/availability").json()
    calls = []
    original = fixture.LocalCalendarFixture.reserve

    def fake_timeout(adapter, booking):
        calls.append(booking.operation_id)
        if booking.payload.summary == "Con recibo":
            original(adapter, booking)
        return Uncertain()

    monkeypatch.setattr(fixture.LocalCalendarFixture, "reserve", fake_timeout)

    def proposal(slot, summary):
        result = client.post(PREFIX + "/proposals", headers=auth, json={
            "resource": availability["resource"], "start": availability["slots"][slot],
            "timezone": "America/Lima", "summary": summary, "baseVersion": 0,
        })
        assert result.status_code == 201
        review = result.json()
        return PREFIX + "/proposals/" + review["id"], {"digest": review["digest"]}

    cancelled, body = proposal(0, "Descartar")
    assert client.post(cancelled + "/cancel", headers=auth, json={}).json()["status"] == "cancelled"
    assert client.get(cancelled).json()["status"] == "cancelled"
    assert client.post(cancelled + "/confirm", headers=auth, json=body).status_code == 409
    assert availability["slots"][0] in client.get(PREFIX + "/availability").json()["slots"]

    observed = []
    for slot, summary, outcome in [(1, "Sin recibo", "uncertain"), (2, "Con recibo", "done")]:
        path, body = proposal(slot, summary)
        assert client.post(path + "/confirm", headers=auth, json=body).status_code == 503
        result = client.get(path).json()
        assert result["status"] == outcome
        if outcome == "done":
            assert result["receipt"]["chargeCents"] == 0
        else:
            assert result["receipt"] is None
        assert client.post(path + "/confirm", headers=auth, json=body).status_code == 409
        assert client.post(path + "/cancel", headers=auth, json={}).status_code == 409
        assert client.get(path).json() == result
        observed.append((path, body, result))
    policies(monkeypatch, (client, {}))
    for path, body, result in observed:
        assert client.get(path).json() == result
        assert client.post(path + "/confirm", headers=auth, json=body).status_code == 409
    assert len(calls) == 2
    policies(monkeypatch, (client, {fixture.RESOURCE: grant()}))
    assert client.get(PREFIX + "/availability").json()["slots"] == availability["slots"][:1]
    with env() as db:
        assert len(db.scalars(select(Operation).where(Operation.kind == EVENT, Operation.status == "done")).all()) == 1
        assert db.scalars(select(WalletEntry)).all() == []


def test_resource_and_field_grants_are_separate_and_revocable(env, monkeypatch):
    a, b = account(), account("other@example.com")
    primary, overflow = fixture.RESOURCE, "calendar-overflow"
    monkeypatch.setattr(settings(), "studio_calendar_fixture", True)
    assert a.get(PREFIX + "/calendars").json() == {"calendars": []}
    assert a.get(PREFIX + "/availability").status_code == 403
    policies(monkeypatch, (a, {primary: grant(create=False), overflow: grant(read=False)}),
             (b, {overflow: grant()}))
    path = PREFIX + "/availability"
    slot = a.get(path, params={"resource": primary}).json()["slots"][0]
    assert a.get(path, params={"resource": overflow}).status_code == 403
    assert b.get(path, params={"resource": primary}).status_code == 403
    assert a.get(path, params={"resource": "not-in-catalog"}).status_code == 422
    assert [item["id"] for item in b.get(PREFIX + "/calendars").json()["calendars"]] == [overflow]

    def propose(client, resource, **extra):
        return client.post(PREFIX + "/proposals", headers=headers(client), json={
            "resource": resource, "summary": "Cita ficticia", "start": slot,
            "timezone": "America/Lima", "baseVersion": 0, **extra,
        })

    assert propose(a, primary).headers["X-VOZ-Calendar-Code"] == "create_denied"
    assert propose(b, primary).status_code == 403
    assert propose(a, overflow, attendees=["fixture@example.test"]).status_code == 422
    old = propose(a, overflow).json()  # Create alone grants no availability.
    url = PREFIX + f"/proposals/{old['id']}/confirm"
    policies(monkeypatch, (a, {overflow: grant(fields=["start", "end", "timezone"], revision="v2")}),
             (b, {overflow: grant()}))
    assert a.post(url, headers=headers(a), json={"digest": old["digest"]}).headers["X-VOZ-Calendar-Code"] == "create_revoked"
    assert a.get(url.removesuffix("/confirm")).json()["status"] == "revoked"
    policies(monkeypatch, (a, {primary: grant(), overflow: grant(revision="v3")}), (b, {overflow: grant()}))
    assert a.post(url, headers=headers(a), json={"digest": old["digest"]}).status_code == 403
    confirmed = []
    for client, resource in [(a, primary), (a, overflow), (b, overflow)]:
        review = propose(client, resource).json()
        confirm_url = PREFIX + f"/proposals/{review['id']}/confirm"
        accepted = client.post(confirm_url, headers=headers(client), json={"digest": review["digest"]})
        assert accepted.is_success
        assert client.post(confirm_url, headers=headers(client), json={
            "digest": review["digest"], "summary": "Intento de modificar la cita",
        }).status_code == 422
        assert client.post(confirm_url, headers=headers(client), json={"digest": review["digest"]}).json() == accepted.json()
        if client is a:
            confirmed.append((confirm_url, review["digest"], accepted.json()))

    profile = a.get("/api/v1/state").json()["profile"]
    assert a.put("/api/v1/profile", headers=headers(a), json={
        **profile, "assistant": "Revisión posterior", "baseVersion": 0,
    }).json()["version"] == 1
    policies(monkeypatch, (a, {}), (b, {overflow: grant()}))
    for confirm_url, digest, receipt in confirmed:
        assert a.get(confirm_url.removesuffix("/confirm")).json()["receipt"] == receipt
        assert a.post(confirm_url, headers=headers(a), json={"digest": digest}).json() == receipt

    with env() as db:
        rows = db.scalars(select(Operation).where(Operation.kind == EVENT)).all()
        assert len(rows) == 3
        assert all(json.loads(row.data)["payload"]["summary"] == "Cita ficticia" for row in rows)
        assert db.scalars(select(WalletEntry)).all() == []


@pytest.mark.parametrize("code", [403, 409, 429])
def test_definitive_adapter_rejection_has_no_receipt_and_is_never_retried(env, monkeypatch, code):
    a = account()
    monkeypatch.setattr(settings(), "studio_calendar_fixture", True)
    policies(monkeypatch, (a, {fixture.RESOURCE: grant()}))
    calls = []

    def reject(*_args):
        calls.append(code)
        return Rejected(code, retry_after=30 if code == 429 else None)

    monkeypatch.setattr(fixture.LocalCalendarFixture, "reserve", reject)
    slots = a.get(PREFIX + "/availability").json()["slots"]
    review = a.post(PREFIX + "/proposals", headers=headers(a), json={
        "resource": fixture.RESOURCE, "start": slots[0], "timezone": "America/Lima",
        "summary": "Cita ficticia", "baseVersion": 0,
    }).json()
    url = PREFIX + f"/proposals/{review['id']}"
    body = {"digest": review["digest"]}
    denied = a.post(url + "/confirm", headers=headers(a), json=body)
    assert denied.status_code == code
    assert denied.headers["X-VOZ-Calendar-Code"] == "adapter_rejected"
    if code == 429:
        assert denied.headers["Retry-After"] == "30"
    assert a.get(url).json() == {"status": "rejected", "receipt": None}
    assert a.post(url + "/confirm", headers=headers(a), json=body).status_code == 409
    assert calls == [code]
    assert a.get(PREFIX + "/availability").json()["slots"] == slots


def test_two_reviewed_proposals_cannot_book_the_same_resource_slot(env, monkeypatch):
    a = account()
    monkeypatch.setattr(settings(), "studio_calendar_fixture", True)
    policies(monkeypatch, (a, {fixture.RESOURCE: grant()}))
    slot = a.get(PREFIX + "/availability").json()["slots"][0]
    payload = {"resource": fixture.RESOURCE, "start": slot, "timezone": "America/Lima",
               "summary": "Cita ficticia", "baseVersion": 0}
    reviews = [a.post(PREFIX + "/proposals", headers=headers(a), json=payload).json() for _ in range(2)]

    def confirm(review):
        return a.post(PREFIX + f"/proposals/{review['id']}/confirm", headers=headers(a),
                      json={"digest": review["digest"]}).status_code

    if env.kw["bind"].dialect.name == "postgresql":
        with ThreadPoolExecutor(2) as pool:
            statuses = list(pool.map(confirm, reviews))
    else:
        statuses = list(map(confirm, reviews))
    assert sorted(statuses) == [200, 409]
    with env() as db:
        assert len(db.scalars(select(Operation).where(Operation.kind == EVENT)).all()) == 1


@pytest.mark.parametrize("binding", ["operationId", "resource", "payloadDigest", "eventId", "payload"])
def test_reconciliation_refuses_mismatched_evidence(env, monkeypatch, binding):
    client = account()
    monkeypatch.setattr(settings(), "studio_calendar_fixture", True)
    policies(monkeypatch, (client, {fixture.RESOURCE: grant()}))
    slot = client.get(PREFIX + "/availability").json()["slots"][0]
    review = client.post(PREFIX + "/proposals", headers=headers(client), json={
        "resource": fixture.RESOURCE, "summary": "Cita ficticia", "start": slot,
        "timezone": "America/Lima", "baseVersion": 0,
    }).json()
    url = PREFIX + f"/proposals/{review['id']}"
    body = {"digest": review["digest"]}
    confirmed = client.post(url + "/confirm", headers=headers(client), json=body)
    assert confirmed.is_success
    assert client.get(url).json() == {"status": "done", "receipt": confirmed.json()}
    with env() as db:
        row = db.scalars(select(Operation).where(Operation.kind == EVENT)).one()
        original = row.data
        evidence = json.loads(original)
        if binding == "payload":
            evidence["payload"]["summary"] = "Otro contenido"
        else:
            evidence["receipt"][binding] = "calendar-overflow" if binding == "resource" else "otra-operación"
        row.data = json.dumps(evidence)
        db.commit()
    assert client.get(url).json() == {"status": "uncertain", "receipt": None}
    assert client.post(url + "/confirm", headers=headers(client), json=body).status_code == 503
    with env() as db:
        row = db.scalars(select(Operation).where(Operation.kind == EVENT)).one()
        row.data = original
        db.commit()
    assert client.get(url).json()["receipt"] == confirmed.json()


def test_mismatched_adapter_receipt_is_uncertain_and_never_resent(env, monkeypatch):
    client = account()
    monkeypatch.setattr(settings(), "studio_calendar_fixture", True)
    policies(monkeypatch, (client, {fixture.RESOURCE: grant()}))
    start = client.get(PREFIX + "/availability").json()["slots"][0]
    calls = []
    original = fixture.LocalCalendarFixture.reserve

    def mismatched(adapter, booking):
        calls.append(booking.operation_id)
        result = original(adapter, booking)
        assert isinstance(result, Reserved)
        return Reserved(result.receipt.model_copy(update={"resource": "calendar-overflow"}))

    monkeypatch.setattr(fixture.LocalCalendarFixture, "reserve", mismatched)
    review = client.post(PREFIX + "/proposals", headers=headers(client), json={
        "resource": fixture.RESOURCE, "summary": "Cita ficticia", "start": start,
        "timezone": "America/Lima", "baseVersion": 0,
    }).json()
    url = PREFIX + f"/proposals/{review['id']}"
    body = {"digest": review["digest"]}
    assert client.post(url + "/confirm", headers=headers(client), json=body).status_code == 503
    booking = Booking(review["id"], client.get("/api/v1/state").json()["workspaceId"],
                      BookingPayload.model_validate(review["payload"]))
    assert client.get(url).json()["receipt"]["eventId"] == booking.event_id
    assert client.post(url + "/confirm", headers=headers(client), json=body).status_code == 409
    assert calls == [booking.operation_id]


def test_legacy_uncertain_receipt_is_preserved_only_with_matching_local_evidence(env, monkeypatch):
    client = account()
    monkeypatch.setattr(settings(), "studio_calendar_fixture", True)
    policies(monkeypatch, (client, {fixture.RESOURCE: grant()}))
    state = client.get("/api/v1/state").json()
    start = client.get(PREFIX + "/availability").json()["slots"][0]
    proposal = client.post(PREFIX + "/proposals", headers=headers(client), json={
        "resource": fixture.RESOURCE, "summary": "Cita ficticia", "start": start,
        "timezone": "America/Lima", "baseVersion": 0,
    }).json()
    url = PREFIX + f"/proposals/{proposal['id']}"
    receipt = {"fixture": True, "chargeCents": 0, "eventId": str(uuid4())}
    with env() as db:
        row = db.get(Operation, proposal["id"])
        review = json.loads(row.data)
        del review["bookingContract"]
        row.data = json.dumps(review)
        row.status = "uncertain"
        payload = BookingPayload.model_validate(review["payload"])
        event = Operation(
            id=fixture.slot_key(state["workspaceId"], payload.resource, payload.start),
            workspace_id=state["workspaceId"], kind=EVENT, status="done",
            data=json.dumps({"receipt": receipt, "payload": review["payload"], "proposalId": row.id}),
        )
        db.add(event)
        db.commit()
        event_key = event.id
    assert client.get(url).json() == {"status": "done", "receipt": receipt}
    with env() as db:
        event = db.get(Operation, event_key)
        evidence = json.loads(event.data)
        evidence["payload"]["resource"] = "calendar-overflow"
        event.data = json.dumps(evidence)
        db.commit()
    assert client.get(url).json() == {"status": "uncertain", "receipt": None}


@pytest.mark.parametrize("outcome", ["done", "uncertain", "cancelled", "revoked"])
def test_calendar_voice_move_keeps_exact_event_and_never_replays(env, monkeypatch, outcome):
    import asyncio

    import httpx
    from voz import preview, workspaces
    from voz import voice_calendar_fixture as voice
    from voz.main import app

    if env.kw["bind"].dialect.name != "postgresql":
        pytest.skip("Requires disposable PostgreSQL.")
    actor, outsider = account(), account("other@example.com")
    wid = actor.get("/api/v1/state").json()["workspaceId"]
    monkeypatch.setattr(settings(), "studio_calendar_fixture", True)
    policies(monkeypatch, (actor, {fixture.RESOURCE: {**grant(), "reschedule": True}}))
    monkeypatch.setattr(voice, "SessionLocal", env)
    monkeypatch.setattr(preview, "SessionLocal", env)
    slots = actor.get(PREFIX + "/availability").json()["slots"]
    original = actor.post(PREFIX + "/proposals", headers=headers(actor), json={
        "resource": fixture.RESOURCE, "start": slots[0], "timezone": "UTC", "summary": "Cita sintética", "baseVersion": 0,
    }).json()
    original_path = PREFIX + f"/proposals/{original['id']}"
    receipt = actor.post(original_path + "/confirm", headers=headers(actor), json={"digest": original["digest"]}).json()
    path = "/api/v1/agent/preview"
    async def approve_voice(_):
        return None

    async def intercept_agent(route, method, config):
        assert (route, method) == ("convai/agents/create", "POST")
        tools = config["conversation_config"]["agent"]["prompt"]["tools"]
        assert voice.TOOL in {tool["name"] for tool in tools}
        return {"agent_id": "agent-fixture"}

    monkeypatch.setattr(workspaces, "validate_voice", approve_voice)
    monkeypatch.setattr(workspaces, "eleven", intercept_agent)
    app.dependency_overrides[workspaces.simulated_providers] = lambda: True
    monkeypatch.setattr(settings(), "environment", "development")
    try:
        selection = actor.get(path + "/calendar-events").json()["events"][0]
        assert selection["eventId"] == receipt["eventId"]
        assert outsider.get(path + "/calendar-events").json()["events"] == []
        admission = actor.post(path, headers=headers(actor), json={
            "voiceId": "voice-approved",
            "previewCalendarMove": {key: selection[key] for key in ("eventId", "revision")},
        })
        assert admission.status_code == 200, admission.text
    finally:
        app.dependency_overrides.pop(workspaces.simulated_providers, None)
    plan = admission.json()
    sid = plan["sessionId"]
    with env() as db:
        assert preview.claim(db, sid, wid, plan["ticket"])

    class Provider:
        def __aiter__(self):
            async def events():
                for params in ({"start": slots[1], "timezone": "America/Lima"},
                               {"start": slots[1], "timezone": "UTC"}):
                    yield json.dumps({"type": "client_tool_call", "client_tool_call": {
                        "tool_name": voice.TOOL, "tool_call_id": str(uuid4()), "parameters": params,
                    }})
            return events()

        async def send(self, event):
            results.append(json.loads(event)["is_error"])

    calls, results = [], []

    def intercepted(request):
        calls.append(request)
        if outcome == "uncertain":
            raise httpx.ReadTimeout("fixture", request=request)
        return httpx.Response(204)

    asyncio.run(preview.from_provider(None, Provider(), sid))
    assert results == [True, False]
    route = f"{path}/{sid}/calendar-move"
    assert outsider.get(route).status_code == 404
    pending = actor.get(route).json()
    assert pending["status"] == "pending" and pending["before"]["start"] == selection["start"]
    assert not calls
    confirmation = {"digest": pending["digest"], "confirm": True}
    assert actor.post(route + "/confirm", headers=headers(actor), json={**confirmation, "confirm": False}).status_code == 422
    if outcome == "cancelled":
        assert actor.post(route + "/cancel", headers=headers(actor), json={}).json()["status"] == "cancelled"
    if outcome == "revoked":
        policies(monkeypatch, (actor, {fixture.RESOURCE: grant()}))
    app.dependency_overrides[voice.mock_transport] = lambda: httpx.MockTransport(intercepted)
    try:
        response = actor.post(route + "/confirm", headers=headers(actor), json=confirmation)
        again = actor.post(route + "/confirm", headers=headers(actor), json=confirmation)
    finally:
        app.dependency_overrides.pop(voice.mock_transport, None)
    if outcome in ("cancelled", "revoked"):
        assert response.status_code == 409
        assert again.status_code == 409
        assert not calls
        assert actor.get(original_path).json()["receipt"] == receipt
        return
    assert len(calls) == 1
    assert calls[0].method == "PATCH" and calls[0].url.path.endswith("/events/" + receipt["eventId"])
    assert calls[0].url.params["sendUpdates"] == "none"
    assert calls[0].headers["If-Match"]
    assert set(json.loads(calls[0].content)) == {"start", "end"}
    assert response.status_code == (503 if outcome == "uncertain" else 200)
    assert again.status_code == (409 if outcome == "uncertain" else 200)
    assert actor.get(route).json()["status"] == outcome
    assert actor.get(original_path).json()["receipt"] == receipt
    with env() as db:
        assert (db.get(Operation, fixture.slot_key(wid, fixture.RESOURCE,
                voice.datetime.fromisoformat(selection["start"]))) is not None) == (outcome == "uncertain")
