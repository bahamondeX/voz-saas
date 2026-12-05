"""Exercise Studio consent, assignment, web voice relay and SDP v3 with synthetic providers."""

# ruff: noqa: F811
import asyncio
import json
from contextlib import asynccontextmanager
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
import respx
from fastapi import HTTPException
from pydantic import SecretStr
from test_platform import ORIGIN, account, env, headers  # noqa: F401

from voz import preview
from voz import servicedesk as desk
from voz import servicedesk_voice as voice
from voz.config import settings
from voz.db import Operation, PreviewSession, Workspace
from voz.security import unseal

CATALOG = "/api/v1/studio/integrations"
API = "https://sdpondemand.manageengine.eu/app/soporte/api/v3/requests"
TOKEN = "https://accounts.zoho.eu/oauth/v2/token"
OK = {"status_code": 2000, "status": "success"}
DRAFT = {
    "subject": "[VOZ TEST] Impresora",
    "summary": "La impresora de prueba está sin papel",
    "priority": "Baja",
}
TICKET = {
    "id": "717171",
    "display_id": "42",
    "requester": {"id": "801"},
    "status": {"name": "Abierto"},
    "last_updated_time": {"display_value": "09:15"},
}


def configured(env, *, region="EU", portal="soporte"):
    client = account()
    wid = client.get("/api/v1/state").json()["workspaceId"]
    with env() as db:
        actor = db.get(Workspace, wid).owner_id
    config = {
        "region": region,
        "portal": portal,
        "client_id": "test-client",
        "client_secret": "test-secret",
        "requesters": {actor: "801"},
        "priorities": {"Baja": "2"},
    }
    settings().servicedesk_workspaces = SecretStr(json.dumps({wid: config}))
    return client, wid, actor


def authorize(client, transport):
    start = client.get("/api/v1/servicedesk/oauth/start", follow_redirects=False)
    url = urlsplit(start.headers["location"])
    params = parse_qs(url.query)
    assert (url.netloc, url.path) == ("accounts.zoho.eu", "/oauth/v2/auth")
    assert set(params["scope"][0].split(",")) == desk.SCOPES
    assert params["redirect_uri"] == [ORIGIN + desk.CALLBACK] and params["access_type"] == ["offline"]
    assert params["code_challenge_method"] == ["S256"] and "test-secret" not in url.query
    token = transport.post(TOKEN).respond(
        json={
            "access_token": "fixture-access",
            "refresh_token": "fixture-refresh",
            "scope": ",".join(desk.SCOPES),
            "expires_in": 3600,
        }
    )
    callback = {"state": params["state"][0], "code": "fixture-code", "location": "eu"}
    response = client.get(desk.CALLBACK, params=callback, follow_redirects=False)
    assert response.status_code == 302 and response.headers["location"] == "/panel?oauth=success"
    assert "code_verifier" in parse_qs(token.calls.last.request.content.decode())
    assert client.get(desk.CALLBACK, params=callback).status_code == 400
    return token


def assign(client, transport):
    catalog = client.get(CATALOG).json()
    app = next(item for item in catalog["apps"] if item["id"] == desk.ID)
    assert app["resources"][0]["label"] == "soporte"
    selection = {"workspace": catalog["workspace"], "resource": app["resources"][0]["id"]}
    transport.get(API).respond(json={"response_status": [OK], "requests": []})
    verify = client.post(CATALOG + "/servicedesk/verify", headers=headers(client), json=selection)
    assert verify.status_code == 200, verify.text
    result = client.put(
        CATALOG + "/servicedesk/assignment",
        headers=headers(client),
        json={
            **selection,
            "verification": verify.json()["id"],
            "agent": catalog["agent"]["id"],
            "operations": [voice.CREATE, voice.STATUS],
        },
    )
    assert result.status_code == 200
    return selection


def call(name, parameters, n=1):
    return {
        "type": "client_tool_call",
        "client_tool_call": {"tool_call_id": str(n), "tool_name": name, "parameters": parameters},
    }


def speech(role, text):
    if role == "user":
        return {"type": "user_transcript", "user_transcription_event": {"user_transcript": text}}
    return {"type": "agent_response", "agent_response_event": {"agent_response": text}}


class VoiceProvider:
    def __init__(self, events):
        self.events, self.results = events, []

    async def send(self, raw):
        event = json.loads(raw)
        if event.get("type") == "client_tool_result":
            self.results.append(json.loads(event["result"]))

    async def __aiter__(self):
        for event in self.events:
            yield json.dumps(event)


def test_studio_voice_round_trip_and_repeated_action(env, monkeypatch):
    client, wid, _actor = configured(env)
    with respx.mock(assert_all_called=False) as transport:
        authorize(client, transport)
        assign(client, transport)
        transport.get("https://api.elevenlabs.io/v1/voices/voice-approved").respond(
            json={"voice_id": "voice-approved", "category": "professional"}
        )
        agent = transport.post("https://api.elevenlabs.io/v1/convai/agents/create").respond(
            json={"agent_id": "test-agent"}
        )
        signed = "wss://api.elevenlabs.io/v1/convai/conversation"
        transport.get("https://api.elevenlabs.io/v1/convai/conversation/get_signed_url").respond(
            json={"signed_url": signed}
        )
        transport.get(API).respond(json={"response_status": [OK], "requests": [TICKET]})
        transport.get(API + "/717171").respond(json={"response_status": OK, "request": TICKET})
        post = transport.post(API).respond(201, json={"response_status": OK, "request": TICKET})
        admission = client.post(
            "/api/v1/agent/preview", headers=headers(client), json={"voiceId": "voice-approved"}
        )
        assert admission.status_code == 200, admission.text
        plan = admission.json()
        tools = json.loads(agent.calls.last.request.content)["conversation_config"]["agent"]["prompt"][
            "tools"
        ]
        assert {t["name"] for t in tools} == {voice.CREATE, voice.STATUS}
        assert tools[0]["parameters"]["properties"]["priority"]["enum"] == ["Baja"]
        prompt = voice.Draft(**DRAFT).readback
        provider = VoiceProvider(
            [
                speech("user", "Necesito soporte para la impresora"),
                call(voice.CREATE, DRAFT),
                speech("assistant", prompt),
                speech("user", "No, cancela"),
                call(voice.CREATE, DRAFT),
                speech("assistant", prompt),
                speech("user", "Sí, confirmo."),
                call(voice.CREATE, DRAFT),
                call(voice.CREATE, DRAFT, 2),
                call(voice.STATUS, {"reference": "42"}),
            ]
        )

        @asynccontextmanager
        async def connect(url, **kwargs):
            assert url == signed
            yield provider

        monkeypatch.setattr(preview, "connect", connect)
        monkeypatch.setattr(preview, "SessionLocal", env)
        with client.websocket_connect(
            "/api/v1/agent/preview/stream/" + plan["sessionId"],
            headers={"Origin": ORIGIN},
            subprotocols=["convai", "bearer." + plan["ticket"]],
        ) as ws:
            while ws.receive()["type"] != "websocket.close":
                pass
        assert provider.results == [
            {"readback": prompt},
            {"readback": prompt},
            {"reference": "42"},
            {"reference": "42"},
            {"reference": "42", "status": "Abierto", "last_updated": "09:15"},
        ]
        assert post.call_count == 1
        request = post.calls.last.request
        assert request.headers["authorization"] == "Zoho-oauthtoken fixture-access"
        assert request.headers["content-type"] == "application/x-www-form-urlencoded"
        assert json.loads(parse_qs(request.content.decode())["input_data"][0]) == {
            "request": {
                "subject": DRAFT["subject"],
                "description": DRAFT["summary"],
                "requester": {"id": "801"},
                "priority": {"id": "2"},
            }
        }
        with env() as db:
            row = desk.connection(db, wid)
            assert (
                "fixture-access" not in row.tokens
                and unseal(row.tokens)["refresh_token"] == "fixture-refresh"
            )
            receipt = db.query(Operation).filter_by(kind="servicedesk-create").one()
            assert receipt.status == "created" and json.loads(receipt.data) == {"reference": "42"}
        assert client.delete("/api/v1/connections/servicedesk", headers=headers(client)).status_code == 200
        with env() as db:
            assert desk.connection(db, wid) is None


def test_renewal_throttling_provider_and_reconnect_states(env):
    client, wid, _actor = configured(env)
    with respx.mock(assert_all_called=False) as transport:
        token = authorize(client, transport)
        selection = assign(client, transport)

        def verify():
            return client.post(CATALOG + "/servicedesk/verify", headers=headers(client), json=selection)

        with env() as db:
            desk.connection(db, wid).expires = 0
            db.commit()
        token.respond(json={"access_token": "renewed", "expires_in": 3600})
        route = transport.get(API).respond(json={"requests": [], "response_status": [OK]})
        assert verify().status_code == 200 and token.call_count == 2
        assert "refresh_token" in parse_qs(token.calls.last.request.content.decode())
        assert route.calls.last.request.headers["authorization"] == "Zoho-oauthtoken renewed"
        for code, message in [(429, desk.LIMIT), (403, desk.DENIED), (503, desk.UNAVAILABLE)]:
            route.respond(code)
            assert verify().json()["detail"] == message
        route.respond(401)
        token.respond(400, json={"error": "invalid_grant"})
        assert verify().json()["detail"] == desk.RECONNECT


@pytest.mark.parametrize("reconcile", [True, False])
def test_timeout_only_reconciles_by_read(env, reconcile):
    client, wid, actor = configured(env)
    with respx.mock(assert_all_called=False) as transport, env() as db:
        authorize(client, transport)
        if reconcile:
            configs = json.loads(settings().servicedesk_workspaces.get_secret_value())
            configs[wid]["correlation_field"] = "udf_sline_7"
            settings().servicedesk_workspaces = SecretStr(json.dumps(configs))
        generation, _ = desk.resource(db, wid)
        transport_client = desk.Desk(db, wid, generation)
        draft, gate = voice.Draft(**DRAFT), voice.Confirmation()

        def invoke():
            return asyncio.run(
                voice.create(db, transport_client, "801", actor, "synthetic-session", draft, gate, authorize_read=lambda: None)
            )

        assert invoke() == {"readback": draft.readback}
        gate.observe("assistant", draft.readback)
        gate.observe("user", "Sí")
        post = transport.post(API).mock(side_effect=httpx.ReadTimeout("test"))
        search = transport.get(API).respond(json={"requests": [], "response_status": [OK]})
        assert invoke()["outcome"] == "incierto"
        if reconcile:
            correlation = json.loads(parse_qs(post.calls.last.request.content.decode())["input_data"][0])[
                "request"
            ]["udf_fields"]["udf_sline_7"]
            found = {**TICKET, "udf_fields": {"udf_sline_7": correlation}}
            search.respond(json={"requests": [found], "response_status": [OK]})
            transport.get(API + "/717171").respond(json={"request": found, "response_status": OK})
            assert invoke() == {"reference": "42"}
        else:
            assert invoke()["outcome"] == "incierto" and search.call_count == 0
        assert post.call_count == 1


def test_caller_portal_and_tenant_boundaries(env):
    owner, wid, actor = configured(env)
    other = account("another@example.com")
    foreign = other.get("/api/v1/state").json()["workspaceId"]
    with respx.mock(assert_all_called=False) as transport, env() as db:
        authorize(owner, transport)
        selection = assign(owner, transport)
        assert (
            other.post(CATALOG + "/servicedesk/verify", headers=headers(other), json=selection).status_code
            == 409
        )
        plan = preview.PreviewPlan(
            draft_digest="draft",
            document_digest="doc",
            desk_actor=actor,
            desk_requester="801",
            desk_tools=[voice.CREATE, voice.STATUS],
            desk_generation=selection["resource"],
        )
        session = PreviewSession(id="test", workspace_id=wid, status="started")

        def invoke(params, name=voice.STATUS):
            return asyncio.run(voice.dispatch(db, session, plan, name, params, voice.Confirmation()))

        route = transport.get(API).respond(json={"response_status": [OK], "requests": [TICKET]})
        transport.get(API + "/717171").respond(
            json={"response_status": OK, "request": {**TICKET, "requester": {"id": "802"}}}
        )
        with pytest.raises(HTTPException, match=desk.HIDDEN):
            invoke({"reference": "42"})
        count = route.call_count
        request = route.calls.last.request
        assert json.loads(request.url.params["input_data"])["list_info"]["search_criteria"]["value"] == "801"
        with pytest.raises(HTTPException, match="Prioridad"):
            invoke({**DRAFT, "priority": "Crítica"}, voice.CREATE)
        from pydantic import ValidationError

        with pytest.raises(ValidationError):
            invoke({"reference": "42", "portal": "other"})
        session.workspace_id = foreign
        with pytest.raises(HTTPException, match=desk.HIDDEN):
            invoke({"reference": "42"})
        session.workspace_id = wid
        plan.desk_actor = None
        with pytest.raises(HTTPException, match=desk.HIDDEN):
            invoke({"reference": "42"})
        assert route.call_count == count


def test_callback_rejects_changed_owner_and_portal(env):
    client, _wid, _actor = configured(env)
    other = account("another@example.com")

    def begin():
        start = client.get("/api/v1/servicedesk/oauth/start", follow_redirects=False)
        return parse_qs(urlsplit(start.headers["location"]).query)["state"][0]

    with respx.mock(assert_all_called=False) as transport:
        route = transport.post(TOKEN)
        state = begin()
        other.cookies.set("voz_oauth", client.cookies["voz_oauth"], path="/api/v1/servicedesk/oauth/")
        assert other.get(desk.CALLBACK, params={"state": state, "code": "fixture"}).status_code == 403
        state = begin()
        assert (
            client.get(
                desk.CALLBACK, params={"state": state, "location": "us", "code": "fixture"}
            ).status_code
            == 409
        )
        assert route.call_count == 0


def test_readback_then_explicit_assent_for_exact_action(env):
    client, wid, actor = configured(env)
    with respx.mock(assert_all_called=False) as transport, env() as db:
        authorize(client, transport)
        generation, _portal = desk.resource(db, wid)
        target = desk.Desk(db, wid, generation)
        gate, draft = voice.Confirmation(), voice.Draft(**DRAFT)
        post = transport.post(API).respond(429)

        def create(payload):
            return asyncio.run(voice.create(db, target, "801", actor, "fixture", payload, gate))

        create(draft)
        gate.observe("user", "Sí")
        assert create(draft) == {"readback": draft.readback}
        gate.observe("assistant", draft.readback)
        gate.observe("user", "Sí")
        amended = draft.model_copy(update={"summary": "Otro problema"})
        assert create(amended) == {"readback": amended.readback}
        gate.observe("assistant", amended.readback)
        gate.observe("interruption")
        gate.observe("user", "Sí")
        assert create(amended) == {"readback": amended.readback}
        assert post.call_count == 0
        gate.observe("assistant", amended.readback)
        gate.observe("user", "Confirmo")
        for _ in range(2):
            with pytest.raises(HTTPException, match=desk.LIMIT):
                create(amended)
        assert post.call_count == 1


def test_ambiguous_workspace_binding_and_reported_api_domain(env):
    _client, wid, _actor = configured(env)
    configs = json.loads(settings().servicedesk_workspaces.get_secret_value())
    config = desk.binding(wid)
    with respx.mock as transport:
        transport.post(TOKEN).respond(
            json={"access_token": "synthetic", "api_domain": "https://servicedeskplus.ca"}
        )
        with pytest.raises(HTTPException, match=desk.RECONNECT):
            asyncio.run(desk.exchange(config, {"grant_type": "refresh_token", "refresh_token": "synthetic"}))
    settings().servicedesk_workspaces = SecretStr(json.dumps({**configs, "other": configs[wid]}))
    with pytest.raises(HTTPException, match="otro espacio"):
        desk.binding(wid)


def domain_callback(client, transport, accounts, tokens):
    start = client.get("/api/v1/servicedesk/oauth/start", follow_redirects=False)
    state = parse_qs(urlsplit(start.headers["location"]).query)["state"][0]
    transport.post(accounts + "/oauth/v2/token").respond(200, json=tokens)
    return client.get(
        desk.CALLBACK,
        params={"state": state, "code": "fixture-code", "accounts-server": accounts},
        follow_redirects=False,
    )


@pytest.mark.parametrize(
    "domain", ["https://api.zoho.com", "https://www.zohoapis.com", "https://sdpondemand.manageengine.com"]
)
def test_us_domain_and_pinned_request(env, domain):
    client, wid, actor = configured(env, region="US", portal="fixture-support-us")
    tokens = {
        "access_token": "synthetic",
        "refresh_token": "offline",
        "api_domain": domain,
        "scope": ",".join(desk.SCOPES),
    }
    api = "https://sdpondemand.manageengine.com/app/fixture-support-us/api/v3/requests"
    ticket = {**TICKET, "display_id": "35"}
    with respx.mock as transport:
        response = domain_callback(client, transport, "https://accounts.zoho.com", tokens)
        assert response.status_code == 302 and response.headers["location"] == "/panel?oauth=success"
        app = next(a for a in client.get(CATALOG).json()["apps"] if a["id"] == desk.ID)
        assert app["hasGrant"] and app["resources"][0]["label"] == "fixture-support-us"
        lookup = transport.get(api).respond(json={"response_status": [OK], "requests": [ticket]})
        detail = transport.get(api + "/" + ticket["id"]).respond(
            json={"response_status": OK, "request": ticket}
        )
        with env() as db:
            reader = desk.Desk(db, wid, app["resources"][0]["id"])
            result = asyncio.run(reader.match(reader.config.requesters[actor], "display_id", "35"))
        assert result["id"] == ticket["id"]
        for route in (lookup, detail):
            assert route.call_count == 1
            assert route.calls.last.request.headers["authorization"] == "Zoho-oauthtoken synthetic"


@pytest.mark.parametrize(
    ("region", "domain", "refresh"),
    [
        ("US", "https://unrecognized.invalid", True),
        ("US", "https://www.zohoapis.eu", True),
        ("EU", "https://www.zohoapis.com", True),
        ("US", "https://api.zoho.com/other", True),
        ("US", "https://api.zoho.com", False),
    ],
)
def test_domain_callback_fails_closed(env, region, domain, refresh):
    client, wid, _ = configured(env, region=region)
    tokens = {"access_token": "synthetic", "api_domain": domain, "scope": ",".join(desk.SCOPES)}
    if refresh:
        tokens["refresh_token"] = "offline"
    with respx.mock as transport:
        response = domain_callback(client, transport, desk.binding(wid).accounts, tokens)
        assert response.status_code == 302 and response.headers["location"] == "/panel?oauth=reconnect"
        assert len(transport.calls) == 1
    with env() as db:
        assert desk.connection(db, wid) is None


def confirmed(draft):
    gate = voice.Confirmation()
    gate.prepare(draft)
    gate.observe("assistant", draft.readback)
    gate.observe("user", "Sí, confirmo.")
    return gate


@pytest.mark.parametrize("interrupted", [False, True], ids=["completed", "worker-restarted"])
def test_overlapping_confirmations_and_fresh_worker(env, interrupted):
    client, wid, actor = configured(env)
    draft = voice.Draft(**DRAFT)
    with respx.mock(assert_all_called=False) as transport:
        authorize(client, transport)

        async def run():
            sent, finish = asyncio.Event(), asyncio.Event()

            posts_received = 0

            async def delayed_post(request):
                nonlocal posts_received
                posts_received += 1
                sent.set()
                await finish.wait()
                return httpx.Response(201, json={"response_status": OK, "request": TICKET})

            transport.post(API).mock(side_effect=delayed_post)

            async def invoke(gate):
                # Each relay opens its own database session, including after restart.
                with env() as db:
                    generation, _ = desk.resource(db, wid)
                    return await voice.create(
                        db, desk.Desk(db, wid, generation), "801", actor, "same-session", draft, gate
                    )

            first = asyncio.create_task(invoke(confirmed(draft)))
            await asyncio.wait_for(sent.wait(), 5)
            try:
                assert (await invoke(confirmed(draft)))["outcome"] == "incierto"
                if interrupted:
                    first.cancel()
                    with pytest.raises(asyncio.CancelledError):
                        await first
                else:
                    finish.set()
                    assert await first == {"reference": "42"}
            finally:
                finish.set()
            recovered = await invoke(voice.Confirmation())
            if interrupted:
                assert recovered["outcome"] == "incierto"
            else:
                assert recovered == {"reference": "42"}
            assert posts_received == 1

        asyncio.run(run())


def test_create_requires_current_assignment_scope_and_server_requester(env):
    from pydantic import ValidationError

    client, wid, actor = configured(env)
    draft = voice.Draft(**DRAFT)
    with respx.mock(assert_all_called=False) as transport, env() as db:
        authorize(client, transport)
        selection = assign(client, transport)
        plan = preview.PreviewPlan(
            draft_digest="draft",
            document_digest="doc",
            desk_actor=actor,
            desk_requester="801",
            desk_tools=[voice.CREATE, voice.STATUS],
            desk_generation=selection["resource"],
        )
        session = PreviewSession(id="create-boundaries", workspace_id=wid, status="started")
        post = transport.post(API).respond(401)

        def invoke(params=DRAFT):
            return asyncio.run(voice.dispatch(db, session, plan, voice.CREATE, params, confirmed(draft)))

        for field in ["workspace", "portal", "requester"]:
            with pytest.raises(ValidationError):
                invoke({**DRAFT, field: "other"})
        plan.desk_requester = "802"
        with pytest.raises(HTTPException) as err:
            invoke()
        assert err.value.status_code == 403
        plan.desk_requester = "801"
        session.workspace_id = "other"
        with pytest.raises(HTTPException) as err:
            invoke()
        assert err.value.status_code == 403
        session.workspace_id = wid
        grant = desk.connection(db, wid)
        grant.scopes = "SDPOnDemand.requests.READ"
        db.commit()
        with pytest.raises(HTTPException) as err:
            invoke()
        assert err.value.status_code == 403
        grant.scopes = " ".join(desk.SCOPES)
        db.commit()
        receipt = client.post(CATALOG + "/servicedesk/verify", headers=headers(client), json=selection)
        assert receipt.status_code == 200
        selection["verification"] = receipt.json()["id"]
        # A relay admitted before write permission was removed must check again.
        response = client.put(
            CATALOG + "/servicedesk/assignment",
            headers=headers(client),
            json={**selection, "agent": wid, "operations": [voice.STATUS]},
        )
        assert response.status_code == 200
        db.expire_all()
        with pytest.raises(HTTPException) as err:
            invoke()
        assert err.value.status_code == 403 and post.call_count == 0
        response = client.put(
            CATALOG + "/servicedesk/assignment",
            headers=headers(client),
            json={**selection, "agent": wid, "operations": [voice.CREATE]},
        )
        assert response.status_code == 200
        db.expire_all()
        for _ in range(2):
            with pytest.raises(HTTPException) as err:
                invoke()
            assert err.value.status_code == 409
        assert post.call_count == 1


def test_readback_preserves_meaningful_symbols():
    draft = voice.Draft(subject="Instalar en A+B", summary="Error de conexión")
    gate = voice.Confirmation()
    gate.prepare(draft)
    gate.observe("assistant", draft.readback.replace("A+B", "A-B"))
    gate.observe("user", "Confirmo")
    assert gate.stage != "confirmed"
    gate.prepare(draft)
    gate.observe("assistant", draft.readback)
    gate.observe("user", "¿Sí?")
    assert gate.stage != "confirmed"


@pytest.mark.parametrize("selected", [[], [voice.STATUS], [voice.CREATE], [voice.CREATE, voice.STATUS]])
def test_saved_agent_permissions_and_direct_calls(env, selected):
    owner, wid, actor = configured(env)
    other = account("another@example.com")
    with respx.mock(assert_all_called=False) as http, env() as db:
        consent = authorize(owner, http)
        generation, _ = desk.resource(db, wid)
        assert voice.permissions(db, wid, actor) is None
        payload = {"workspace": wid, "resource": generation, "operations": selected}
        endpoint = CATALOG + "/servicedesk/assignment"
        # Preserve the original single-agent, read-only record on reopening and after other saves.
        from voz import integration_catalog as catalog
        db.add(Operation(id=catalog.local_key(wid, desk.ID, catalog.ASSIGNMENT), workspace_id=wid,
                         kind=catalog.ASSIGNMENT, data=json.dumps({"agent": wid, "resource": generation,
                         "operations": [voice.STATUS], "credential": ""})))
        db.commit()
        response = owner.put(endpoint, headers=headers(owner), json={**payload, "agent": "", "newAgentName": "Segundo"})
        assert response.status_code == 200
        agent = response.json()["agent"]
        app = next(item for item in owner.get(CATALOG).json()["apps"] if item["id"] == desk.ID)
        assert {a["id"]: a["selected"] for a in app["agents"]} == {wid: [voice.STATUS], agent: sorted(selected)}
        allowed = voice.permissions(db, wid, actor, agent)
        assert set(allowed["tools"]) == set(selected)
        config = {"conversation_config": {"agent": {"prompt": {"prompt": ""}}}}
        voice.attach(config, allowed["tools"], {})
        assert {t["name"] for t in config["conversation_config"]["agent"]["prompt"]["tools"]} == set(selected)
        assert other.put(endpoint, headers=headers(other), json={**payload, "agent": agent}).status_code == 409
        foreign = other.get("/api/v1/state").json()["workspaceId"]
        forged = {**payload, "workspace": foreign, "agent": agent, "operations": []}
        assert other.put(endpoint, headers=headers(other), json=forged).status_code == 403
        assert other.post("/api/v1/agent/preview", headers=headers(other),
                          json={"studioAgent": agent, "voiceId": "voice-approved"}).status_code == 403
        assert agent not in {a["id"] for a in other.get(CATALOG + "/servicedesk/agents").json()}
        session = PreviewSession(id="one-session", workspace_id=wid, status="started")
        plan = preview.PreviewPlan(draft_digest="d", document_digest="doc", desk_actor=actor, desk_agent=agent,
                                   desk_requester="801", desk_tools=[voice.CREATE, voice.STATUS], desk_generation=generation)
        draft = voice.Draft(**DRAFT)
        def invoke(name):
            params = DRAFT if name == voice.CREATE else {"reference": "42"}
            return asyncio.run(voice.dispatch(db, session, plan, name, params, confirmed(draft)))
        post = http.post(API).respond(201, json={"response_status": OK, "request": TICKET})
        search = http.get(API).respond(json={"response_status": [OK], "requests": [TICKET]})
        detail = http.get(API + "/" + TICKET["id"]).respond(json={"response_status": OK, "request": TICKET})
        for tool in (voice.CREATE, voice.STATUS):
            if tool in selected:
                assert invoke(tool)["reference"] == "42"
            else:
                with pytest.raises(HTTPException, match=desk.HIDDEN):
                    invoke(tool)
        assert post.call_count == int(voice.CREATE in selected)
        assert detail.call_count == search.call_count == int(voice.STATUS in selected)
        assert owner.put(endpoint, headers=headers(owner), json={**payload, "agent": agent, "operations": []}).status_code == 200
        for tool in (voice.CREATE, voice.STATUS):
            with pytest.raises(HTTPException, match=desk.HIDDEN):
                invoke(tool)
        assert post.call_count == int(voice.CREATE in selected)
        assert search.call_count == int(voice.STATUS in selected)
        assert voice.permissions(db, wid, actor)["tools"] == [voice.STATUS]
        assert desk.resource(db, wid)[0] == generation and consent.call_count == 1


@pytest.mark.parametrize("scope,tool,missing", [(desk.READ, voice.STATUS, voice.CREATE), (desk.CREATE, voice.CREATE, voice.STATUS)])
def test_single_scope_assignment_and_refresh(env, scope, tool, missing):
    owner, wid, actor = configured(env)
    with respx.mock(assert_all_called=False) as http, env() as db:
        token = authorize(owner, http)
        selection = assign(owner, http)
        row = desk.connection(db, wid)
        row.expires = 0
        db.commit()
        token.respond(json={"access_token": "renewed", "scope": scope})
        client = desk.Desk(db, wid, selection["resource"])
        method = "GET" if tool == voice.STATUS else "POST"
        http.request(method, API).respond(json={"response_status": OK})
        asyncio.run(client.request(method))
        assert voice.permissions(db, wid, actor)["tools"] == [tool]
        payload = {**selection, "agent": wid, "operations": [missing]}
        response = owner.put(CATALOG + "/servicedesk/assignment", headers=headers(owner), json=payload)
        assert response.status_code == 403 and desk.TOOL_SCOPES[missing] in response.json()["detail"]
        response = owner.put(CATALOG + "/servicedesk/assignment", headers=headers(owner), json={**payload, "operations": [tool]})
        assert response.status_code == 200
        assert token.call_count == 2


def test_create_only_timeout_never_reads_or_reposts(env):
    owner, wid, actor = configured(env)
    bindings = json.loads(settings().servicedesk_workspaces.get_secret_value())
    bindings[wid]["correlation_field"] = "udf_sline_7"
    settings().servicedesk_workspaces = SecretStr(json.dumps(bindings))
    with respx.mock as http, env() as db:
        authorize(owner, http)
        generation, _ = desk.resource(db, wid)
        payload = {"workspace": wid, "resource": generation, "operations": [voice.CREATE], "agent": wid}
        assert owner.put(CATALOG + "/servicedesk/assignment", headers=headers(owner), json=payload).status_code == 200
        post = http.post(API).mock(side_effect=httpx.ReadTimeout("simulated"))
        session = PreviewSession(id="timeout", workspace_id=wid, status="started")
        plan = preview.PreviewPlan(draft_digest="d", document_digest="doc", desk_actor=actor,
                                   desk_requester="801", desk_tools=[voice.CREATE], desk_generation=generation)
        for _ in range(2):
            result = asyncio.run(voice.dispatch(db, session, plan, voice.CREATE, DRAFT, confirmed(voice.Draft(**DRAFT))))
            assert result["outcome"] == "incierto"
        assert post.call_count == 1
        assert all(call.request.method != "GET" for call in http.calls)
