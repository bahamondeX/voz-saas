# The imported fixture's name is also its pytest injection parameter.
# ruff: noqa: F811

import asyncio
import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier

import pytest
import respx
from fastapi import HTTPException
from test_platform import account, activate, env  # noqa: F401

from voz import preview
from voz.config import settings
from voz.db import Connection, PreviewSession, Workspace
from voz.security import seal


def plan():
    return preview.PreviewPlan(draft_digest="draft", document_digest="document")


def test_one_use_ticket_and_uncertain_conversation_hold_the_budget(env):
    account()
    wid = activate(env)
    with env() as db:
        row, ticket = preview.reserve(db, wid, plan(), 90)
        assert row.cost_cents == 35
        row.status = "issued"
        row.agent_id = "fixture-agent"
        db.commit()
        assert preview.claim(db, row.id, "foreign-workspace", ticket) is None
        assert preview.claim(db, row.id, wid, "wrong") is None
        assert preview.claim(db, row.id, wid, ticket).status == "started"
        assert preview.claim(db, row.id, wid, ticket) is None
        row.started = int(time.time()) - 120
        row.status = "uncertain"
        row.conversation_id = "conv-fixture"
        db.commit()
    with respx.mock as mock, env() as db:
        endpoint = mock.get("https://api.elevenlabs.io/v1/convai/conversations/conv-fixture")
        endpoint.respond(200, json={"status": "processing", "agent_id": "fixture-agent", "conversation_id": "conv-fixture"})
        asyncio.run(preview.reconcile_previews(db))
        row = db.get(PreviewSession, row.id)
        assert row.cost_cents == 35 and row.status == "uncertain"
        with pytest.raises(HTTPException):
            preview.reserve(db, wid, plan(), 90)
        db.rollback()
        endpoint.respond(200, json={"status": "done", "agent_id": "fixture-agent", "conversation_id": "conv-fixture",
                                    "metadata": {"call_duration_secs": 30}})
        asyncio.run(preview.reconcile_previews(db))
        assert row.cost_cents == 15 and row.seconds == 30
        second, _ = preview.reserve(db, wid, plan(), 90)
        assert second.max_seconds == 45
        assert second.cost_cents == 20


def test_expiry_before_consumption_only_charges_setup(env):
    account()
    wid = activate(env)
    with env() as db:
        row, ticket = preview.reserve(db, wid, plan(), 90)
        row.status = "issued"
        row.expires = int(time.time()) - 1
        db.commit()
        assert preview.claim(db, row.id, wid, ticket) is None
        asyncio.run(preview.reconcile_previews(db))
        assert row.status == "expired" and row.seconds == 0 and row.cost_cents == 5


def test_unknown_preview_requires_terminal_provider_evidence_from_the_same_agent(env):
    account()
    wid = activate(env)
    with respx.mock as mock, env() as db:
        row, _ = preview.reserve(db, wid, plan(), 90)
        row.status, row.started, row.agent_id = "uncertain", int(time.time()) - 120, "fixture-agent"
        db.commit()
        conversation = "conv_recovered"
        endpoint = mock.get("https://api.elevenlabs.io/v1/convai/conversations/" + conversation)
        payload = {"agent_id": "foreign-agent", "conversation_id": conversation, "status": "done",
                   "metadata": {"start_time_unix_secs": row.started + 1, "call_duration_secs": 12}}
        endpoint.respond(200, json=payload)
        with pytest.raises(ValueError):
            asyncio.run(preview.resolve_unknown_preview(db, wid, row.id, conversation))
        db.rollback()
        assert row.status == "uncertain" and row.cost_cents == 35
        endpoint.respond(200, json={**payload, "agent_id": "fixture-agent"})
        with pytest.raises(ValueError):
            asyncio.run(preview.resolve_unknown_preview(db, "another-workspace", row.id, conversation))
        asyncio.run(preview.resolve_unknown_preview(db, wid, row.id, conversation))
        assert (row.status, row.cost_cents, row.conversation_id) == ("settled", 9, conversation)


@pytest.mark.parametrize("total_limit", [0, 1])
def test_two_workspaces_cannot_overlap_the_global_budget(env, total_limit):
    if env.kw["bind"].dialect.name != "postgresql":
        pytest.skip("Uses PostgreSQL row locks")
    account()
    account("two@example.com")
    ids = [activate(env), activate(env, "two@example.com")]
    settings().preview_budget_cents = 350 if total_limit else 35
    settings().preview_total_session_limit = total_limit
    gate = Barrier(2)
    def book(wid):
        with env() as db:
            gate.wait()
            try:
                return preview.reserve(db, wid, plan(), 90)[0].max_seconds
            except HTTPException as exc:
                return exc.status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        accepted = list(pool.map(book, ids))
    assert sorted(accepted) == [90, 429]


def test_total_attempt_cap_survives_settlement_and_day_changes(env):
    account()
    wid = activate(env)
    s = settings()
    s.preview_budget_cents = s.preview_workspace_budget_cents = 350
    s.preview_total_session_limit = 1
    with env() as db:
        row, _ = preview.reserve(db, wid, plan(), 90)
        row.status, row.cost_cents, row.seconds = "settled", 5, 0
        row.started = int(time.time()) - 3 * 86400
        db.commit()
        assert preview.budget_status(db, wid) == {"available": False, "maxSeconds": 0}
        with pytest.raises(HTTPException) as blocked:
            preview.reserve(db, wid, plan(), 90)
        assert blocked.value.status_code == 429
        assert "beta" in blocked.value.detail
        db.rollback()
        s.preview_total_session_limit = 0
        assert preview.budget_status(db, wid)["available"]


def test_insufficient_workspace_budget_and_concurrency_are_independent(env):
    account()
    account("two@example.com")
    first, second = activate(env), activate(env, "two@example.com")
    s = settings()
    s.preview_workspace_budget_cents = 9
    with env() as db:
        with pytest.raises(HTTPException) as blocked:
            preview.reserve(db, first, plan(), 90)
        assert blocked.value.status_code == 429
    s.preview_workspace_budget_cents = 35
    s.preview_platform_concurrency = 1
    with env() as db:
        preview.reserve(db, first, plan(), 90)
    with env() as db, pytest.raises(HTTPException):
        preview.reserve(db, second, plan(), 90)


@pytest.mark.parametrize("lab", [False, True])
def test_authorized_primary_calendar_graph_and_workspace_isolation(env, lab):
    client = account()
    account("two@example.com")
    wid, other = activate(env), activate(env, "two@example.com")
    target = "fixture@group.calendar.google.com" if lab else "primary"
    settings().acceptance_environment = lab
    settings().acceptance_calendar_id = target if lab else ""
    scope = "https://www.googleapis.com/auth/calendar.freebusy"
    start = datetime.now(UTC) + timedelta(days=1)
    params = {"start": start.isoformat(), "end": (start + timedelta(hours=1)).isoformat()}
    with env() as db:
        live_workspace = db.get(Workspace, wid)
        existing_agent = live_workspace.agent_id
        source = Connection(workspace_id=wid, provider="calendar", scopes=scope, expires=int(time.time()) + 1000,
                            tokens=seal({"access_token": "synthetic-calendar-token"}))
        db.add(source)
        db.commit()
        compiled = preview.compile_plan(db, wid, {"voiceId": "fixture"}, "Sello documental: 7FQ", True)
        assert compiled.document_digest != preview.compile_plan(db, wid, {"voiceId": "fixture"}, "Cambio: 41K", True).document_digest
        row, _ = preview.reserve(db, wid, compiled, 90)
        row.status = "started"
        db.commit()
        forged, _ = preview.reserve(db, other, compiled, 90)
        forged.status = "started"
        db.commit()
        base = {"db": db, "params": params}
        with respx.mock as mock:
            query = mock.post("https://www.googleapis.com/calendar/v3/freeBusy").respond(
                200, json={"calendars": {target: {"busy": []}}})
            assert asyncio.run(preview.calendar_graph.ainvoke({**base, "session": row}))["result"]["available"] is True
            assert json.loads(query.calls.last.request.content)["items"] == [{"id":target}]
            with pytest.raises(HTTPException):
                asyncio.run(preview.calendar_graph.ainvoke({**base, "session": forged}))
            if lab:
                for wrong in ("primary", "other@group.calendar.google.com"):
                    with pytest.raises(HTTPException):
                        asyncio.run(preview.calendar_graph.ainvoke({**base, "session": row,
                            "params": {**params, "calendarId": wrong}}))
                settings().acceptance_calendar_id = "changed@group.calendar.google.com"
                with pytest.raises(HTTPException):
                    asyncio.run(preview.calendar_graph.ainvoke({**base, "session": row}))
            assert query.call_count == 1
        assert db.get(Workspace, wid).agent_id == existing_agent
    assert client.get("/api/v1/state").json()["agentReady"]


def test_client_cannot_forward_tool_results_or_prompt_overrides():
    assert preview.client_message('{"type":"conversation_initiation_client_data","dynamic_variables":{"secret":"x"}}', False) == {
        "type":"conversation_initiation_client_data",
    }
    for kind in ("client_tool_result", "contextual_update", "user_message", "conversation_initiation_client_data"):
        assert preview.client_message(json.dumps({"type":kind,"result":"external write"}), True) is None


@pytest.mark.parametrize("fixture_flags", [False, True])
def test_audio_relay_binds_session_and_redemption_and_returns_calendar_tool(env, monkeypatch, fixture_flags):
    from starlette.websockets import WebSocketDisconnect

    client = account()
    outsider = account("other-preview@example.com")
    for flag in ("studio_notion_fixture", "studio_notion_fixture_write",
                 "studio_zendesk_fixture", "studio_zendesk_fixture_note"):
        monkeypatch.setattr(settings(), flag, fixture_flags)
    wid = activate(env)
    with env() as db:
        source = Connection(workspace_id=wid, provider="calendar",
                            scopes="https://www.googleapis.com/auth/calendar.freebusy",
                            expires=int(time.time()) + 1000, tokens=seal({"access_token": "fixture-calendar"}))
        db.add(source)
        db.commit()
        compiled = preview.compile_plan(db, wid, {"voiceId": "fixture"}, "archivo de prueba", True)
        config = {"conversation_config": {"agent": {"prompt": {"prompt": "Fixture", "tools": []}}}}
        preview.attach_calendar(config, compiled)
        assert [tool["name"] for tool in config["conversation_config"]["agent"]["prompt"]["tools"]] == [preview.TOOL]
        row, ticket = preview.reserve(db, wid, compiled, 90)
        row.status, row.agent_id = "issued", "fixture-agent"
        db.commit()
        session_id = row.id

    monkeypatch.setattr(preview, "SessionLocal", env)
    transcript = []
    start = datetime.now(UTC) + timedelta(days=1)
    params = {"start": start.isoformat(), "end": (start + timedelta(hours=1)).isoformat()}

    class Provider:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return None

        async def send(self, raw):
            transcript.append(json.loads(raw))

        async def __aiter__(self):
            yield json.dumps({"type":"conversation_initiation_metadata",
                              "conversation_initiation_metadata_event":{"conversation_id":"conv-integration"}})
            yield json.dumps({"type":"client_tool_call", "client_tool_call":{
                "tool_name":preview.TOOL, "tool_call_id":"safe-read", "parameters":params,
            }})
            yield json.dumps({"type":"client_tool_call", "client_tool_call":{
                "tool_name":"crear_cita", "tool_call_id":"rejected-write", "parameters":params,
            }})
            for name in ("notion_create_child", "zendesk_append_internal_note", "reagendar_cita"):
                yield json.dumps({"type": "client_tool_call", "client_tool_call": {
                    "tool_name": name, "tool_call_id": name,
                    "parameters": {"target": "fixture", "confirm": True, "digest": "0" * 64},
                }})
            yield json.dumps({"type":"agent_response", "agent_response_event":{"agent_response":"Calendario consultado"}})

    monkeypatch.setattr(preview, "connect", lambda *_a, **_kw: Provider())
    origin = settings().app_url
    path = "/api/v1/agent/preview/stream/" + session_id
    protocols = ["convai", "bearer." + ticket]
    with respx.mock as mock:
        mock.get("https://api.elevenlabs.io/v1/convai/conversation/get_signed_url").respond(200, json={
            "signed_url":"wss://api.elevenlabs.io/v1/convai/conversation?agent_id=fixture-agent",
        })
        read = mock.post("https://www.googleapis.com/calendar/v3/freeBusy").respond(
            200, json={"calendars":{"primary":{"busy":[]}}},
        )
        with pytest.raises(WebSocketDisconnect), client.websocket_connect(
            path, subprotocols=protocols, headers={"Origin": "https://foreign.example"},
        ):
            pass
        with pytest.raises(WebSocketDisconnect), outsider.websocket_connect(
            path, subprotocols=protocols, headers={"Origin": origin},
        ):
            pass
        with client.websocket_connect(path, subprotocols=protocols, headers={"Origin":origin}) as socket:
            assert socket.accepted_subprotocol == "convai"
            socket.send_json({"type":"conversation_initiation_client_data"})
            assert socket.receive_json()["type"] == "conversation_initiation_metadata"
            assert socket.receive_json()["type"] == "agent_response"
        assert read.call_count == 1
        replies = {event["tool_call_id"]: event for event in transcript if event.get("type") == "client_tool_result"}
        assert replies["safe-read"]["is_error"] is False
        for call in ("rejected-write", "notion_create_child", "zendesk_append_internal_note", "reagendar_cita"):
            assert replies[call]["is_error"] is True
            assert json.loads(replies[call]["result"]) == {"detail": "Acción fuera de la política de la prueba."}
        with pytest.raises(WebSocketDisconnect), client.websocket_connect(
            path, subprotocols=protocols, headers={"Origin": origin},
        ):
            pass
    with env() as db:
        row = db.get(PreviewSession, session_id)
        assert row.status == "uncertain" and row.conversation_id == "conv-integration"
        assert db.get(Workspace, wid).agent_id == "agent-one"
