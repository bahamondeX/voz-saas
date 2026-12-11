# Imported pytest fixtures are also test parameters.
# ruff: noqa: F811
"""Run explicitly with pytest. A real compiled panel/API/SDK, synthetic upstreams only."""

import asyncio
import base64
import io
import json
import math
import os
import re
import struct
import subprocess
import sys
import threading
import time
import wave
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

import httpx
import pytest
import respx
import uvicorn
from playwright.sync_api import expect, sync_playwright
from sqlalchemy import select
from starlette.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "backend/tests")]
from test_platform import PASSWORD, account, env  # noqa: F401
from test_studio_delivery import pilot  # noqa: F401
from voz import billing, preview
from voz.config import settings
from voz.db import Connection, Number, PreviewSession, WalletEntry, Workspace
from voz.main import app
from voz.security import seal
from voz.workspaces import simulated_providers

ORIGIN = "http://127.0.0.1:3089"
OUT = Path(os.getenv("VOZ_CAPTURE_DIR", ROOT / "docs/evidence/studio"))


class SpeechFixture:
    def __init__(self, cut=False, phases=None):
        self.phases = phases
        self.cut = cut
        self.ready = asyncio.Event()
        self.read = asyncio.Event()

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        pass

    async def send(self, raw):
        event = json.loads(raw)
        if event.get("type") == "conversation_initiation_client_data":
            self.ready.set()
        if event.get("type") == "client_tool_result" and not event["is_error"]:
            self.read.set()

    async def __aiter__(self):
        await self.ready.wait()
        yield json.dumps(
            {
                "type": "conversation_initiation_metadata",
                "conversation_initiation_metadata_event": {
                    "conversation_id": "conv_" + uuid4().hex,
                    "user_input_audio_format": "pcm_16000",
                    "agent_output_audio_format": "pcm_16000",
                },
            }
        )
        if self.phases:
            await asyncio.to_thread(self.phases["listen"].wait, 10)
            yield json.dumps({"type": "user_transcript", "user_transcription_event": {
                "user_transcript": "Consulta un horario de laboratorio."}})
            await asyncio.to_thread(self.phases["think"].wait, 10)
        await asyncio.sleep(0.25)
        start = datetime.now(UTC) + timedelta(days=1)
        yield json.dumps(
            {
                "type": "client_tool_call",
                "client_tool_call": {
                    "tool_name": preview.TOOL,
                    "tool_call_id": "fixture",
                    "parameters": {
                        "start": start.isoformat(),
                        "end": (start + timedelta(hours=1)).isoformat(),
                    },
                },
            }
        )
        await asyncio.wait_for(self.read.wait(), 10)
        yield json.dumps(
            {
                "type": "agent_response",
                "agent_response_event": {
                    "agent_response": "El calendario de laboratorio está disponible."
                },
            }
        )
        pcm = b"".join(
            struct.pack("<h", round(2500 * math.sin(2 * math.pi * 440 * i / 16000)))
            for i in range(4800)
        )
        yield json.dumps(
            {
                "type": "audio",
                "audio_event": {
                    "audio_base_64": base64.b64encode(pcm).decode(),
                    "event_id": 1,
                },
            }
        )
        if self.cut:
            await asyncio.sleep(0.6)
            raise OSError("Synthetic lab disconnect")
        await asyncio.Event().wait()


@pytest.mark.parametrize(
    "label,size", [("escritorio", (1280, 900)), ("movil", (390, 844))]
)
def test_studio_browser(label, size, env, monkeypatch, tmp_path):
    if env.kw["bind"].dialect.name != "postgresql":
        pytest.skip(
            "El navegador necesita TEST_VOZ_PLATFORM_DATABASE_URL en PostgreSQL desechable."
        )
    client = account()
    wid = client.get("/api/v1/state").json()["workspaceId"]
    monkeypatch.setattr(settings(), "app_url", ORIGIN)
    monkeypatch.setattr(preview, "SessionLocal", env)
    monkeypatch.setattr(
        billing, "configured", lambda: True
    )  # Checkout presentation only.
    monkeypatch.setitem(app.dependency_overrides, simulated_providers, lambda: True)
    monkeypatch.setattr(settings(), "preview_daily_workspace_limit", 8)
    monkeypatch.setattr(settings(), "preview_workspace_budget_cents", 100)
    lab_calendar = "fixture@group.calendar.google.com"
    monkeypatch.setattr(settings(), "acceptance_calendar_id", lab_calendar)
    phases = {key: threading.Event() for key in ("listen", "think", "calendar")}
    fault = {"cut": False}
    monkeypatch.setattr(
        preview, "connect", lambda *_a, **_kw: SpeechFixture(fault["cut"], phases)
    )
    with env() as db:
        db.get(Workspace, wid).purchase_enabled = True
        db.add(
            Connection(
                workspace_id=wid,
                provider="calendar",
                scopes="https://www.googleapis.com/auth/calendar.freebusy",
                expires=int(time.time()) + 3600,
                tokens=seal({"access_token": "fixture"}),
            )
        )
        db.commit()
    voice = {
        "voice_id": "v-studio",
        "name": "Alba de laboratorio",
        "labels": {"language": "es"},
        "preview_url": "https://samples.example.test/studio.wav",
    }
    audio = io.BytesIO()
    with wave.open(audio, "wb") as wav:
        wav.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
        wav.writeframes(bytes(16000 * 3))
    app.mount(
        "/",
        StaticFiles(directory=ROOT / "frontend/.output/public", html=True),
        name="studio-test-static",
    )
    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=3089, log_level="warning")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    OUT.mkdir(parents=True, exist_ok=True)
    try:
        with respx.mock(assert_all_called=False) as mock, sync_playwright() as pw:
            mock.get(url__startswith="https://api.elevenlabs.io/v2/voices").respond(
                200, json={"voices": [voice]}
            )
            mock.get("https://api.elevenlabs.io/v1/voices/v-studio").respond(
                200, json=voice
            )
            mock.post("https://api.elevenlabs.io/v1/convai/agents/create").respond(
                200, json={"agent_id": "fixture"}
            )
            mock.patch("https://api.elevenlabs.io/v1/convai/agents/fixture").respond(
                200, json={"agent_id": "fixture"}
            )
            mock.get(
                url__startswith="https://api.elevenlabs.io/v1/convai/conversation/get_signed_url"
            ).respond(
                200,
                json={
                    "signed_url": "wss://api.elevenlabs.io/v1/convai/conversation?agent_id=fixture"
                },
            )
            async def free_busy(request):
                assert json.loads(request.content)["items"] == [{"id": lab_calendar}]
                await asyncio.to_thread(phases["calendar"].wait, 6)
                return httpx.Response(200, json={"calendars": {lab_calendar: {"busy": []}}})

            free = mock.post("https://www.googleapis.com/calendar/v3/freeBusy").mock(side_effect=free_busy)
            thread.start()
            for _ in range(100):
                if server.started:
                    break
                time.sleep(0.05)
            assert server.started
            endpoint = os.getenv("VOZ_LAB_CDP")
            browser = (
                pw.chromium.connect_over_cdp(endpoint)
                if endpoint
                else pw.chromium.launch(
                    executable_path=os.getenv("VOZ_BROWSER_EXECUTABLE"),
                    args=[
                        "--use-fake-device-for-media-stream",
                        "--use-fake-ui-for-media-stream",
                    ]
                )
            )
            # The guest draft crosses the actual same-origin sign-in and PostgreSQL
            # profile PUT before the same workspace opens its voice preview.
            guest = browser.new_context(viewport={"width": size[0], "height": size[1]}, permissions=["microphone"])
            guest.route("**/*", lambda route: route.continue_()
                        if route.request.url.startswith(ORIGIN + "/") else route.abort())
            onboarding = guest.new_page()
            onboarding.set_default_timeout(12000)
            onboarding.goto(ORIGIN + "/studio-preview/", wait_until="networkidle")
            for answer in ("Agenda mantenimiento de autos", "Deriva a recepción",
                           "Consultar disponibilidad en Calendar"):
                textbox = onboarding.get_by_role("textbox", name="Tu respuesta")
                textbox.fill(answer)
                textbox.press("Enter")
                expect(textbox).to_have_count(0 if "Calendar" in answer else 1, timeout=4000)
                if "Calendar" not in answer:
                    expect(textbox).to_have_value("")
            onboarding.get_by_role("button", name="Revisar permisos").click()
            onboarding.get_by_role("button", name="Omitir y seguir").click()
            onboarding.get_by_role("button", name="Continuar en mi cuenta").click()
            onboarding.get_by_role("link", name="Volver a mi borrador").click()
            expect(onboarding.get_by_label("Instrucciones propuestas")).to_have_value(
                re.compile("Deriva a recepción")
            )
            onboarding.get_by_role("button", name="Continuar en mi cuenta").click()
            onboarding.get_by_label("Correo electrónico").fill("one@example.com")
            onboarding.get_by_label("Contraseña").fill(PASSWORD)
            onboarding.get_by_role("button", name="Entrar a mi espacio").click()
            apply_handoff = onboarding.get_by_role("button", name="Usar borrador en este espacio")
            expect(apply_handoff).to_be_visible()
            assert client.get("/api/v1/state").json()["draftVersion"] == 0
            apply_handoff.click()
            expect(apply_handoff).to_have_count(0)
            assert client.get("/api/v1/state").json()["draftVersion"] == 1
            assert "Deriva a recepción" in client.get("/api/v1/state").json()["profile"]["instructions"]
            onboarding.reload()
            expect(onboarding.get_by_label("Instrucciones", exact=True)).to_have_value(
                re.compile("Deriva a recepción")
            )
            expect(apply_handoff).to_have_count(0)
            assert client.get("/api/v1/state").json()["draftVersion"] == 1
            onboarding.screenshot(path=OUT / f"retorno-borrador-{label}.png")
            context = guest
            context.route(
                "https://samples.example.test/**",
                lambda route: route.fulfill(
                    body=audio.getvalue(), content_type="audio/wav"
                ),
            )
            page = onboarding
            page.set_default_timeout(10000)
            errors = []
            page.on(
                "response",
                lambda r: (
                    print("HTTP", r.status, urlsplit(r.url).path, flush=True)
                    if r.status >= 400
                    else None
                ),
            )
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(ORIGIN + "/panel/")
            button = lambda name: page.get_by_role("button", name=name, exact=True)
            tab = lambda name: page.get_by_role("tab", name=name, exact=True)
            review = page.locator(".studio-review")
            button("Crear").focus()
            page.keyboard.press("Enter")
            button("Usar editor manual o plantilla").click()
            button("Recepción y agenda").click()
            review.get_by_label(re.compile("^Nombre")).fill("Alba")
            review.get_by_label(re.compile("^Instrucciones")).fill(
                client.get("/api/v1/state").json()["profile"]["instructions"]
            )
            review.get_by_label("Tiempo de respuesta").select_option("patient")
            review.get_by_label("Continuar hablando", exact=False).check()
            button("Revisar voces y muestras").click()
            button("Escuchar muestra: Alba de laboratorio").click()
            button("Elegir voz: Alba de laboratorio").click()
            expect(page.get_by_text("Voz propuesta · Alba de laboratorio")).to_be_visible()
            draft = client.get("/api/v1/state").json()
            assert draft["draftVersion"] == 1 and not draft["profile"]["voiceId"]
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.locator(".studio-review").screenshot(path=OUT / f"propuesta-{label}.png",
                style=".sidebar {visibility:hidden}")
            button("Aplicar al borrador").click()
            expect(page.get_by_label("Nombre del asistente")).to_have_value("Alba")
            page.get_by_label("Nombre del negocio").fill("Taller del barrio")
            page.reload()
            expect(page.get_by_label("Nombre del asistente")).to_have_value("Alba")
            expect(page.get_by_label("Nombre del negocio")).to_have_value(
                "Taller del barrio"
            )
            expect(page.get_by_text("Borrador guardado", exact=True)).to_be_visible()
            # Two genuine browser tabs competing against the same authenticated API.
            other = context.new_page()
            other.goto(ORIGIN + "/panel/")
            other.get_by_label("Nombre del asistente").fill("Luz")
            expect(other.get_by_text("Borrador guardado", exact=True)).to_be_visible()
            page.get_by_label("Nombre del asistente").fill("Sol")
            button("Descartar mis cambios y cargar versión guardada").click()
            expect(page.get_by_label("Nombre del asistente")).to_have_value("Luz")
            other.close()
            button("Cambiar voz").click()
            button("Escuchar muestra: Alba de laboratorio").click()
            expect(button("Detener muestra: Alba de laboratorio")).to_be_visible()
            button("Voz elegida: Alba de laboratorio").click()
            button("Volver al borrador").click()
            tab("Herramientas").click()
            page.get_by_label("Consultar disponibilidad en Google Calendar").check()
            tab("Configurar").click()
            expect(page.get_by_text("Borrador guardado", exact=True)).to_be_visible()
            page.get_by_text(
                "Diseña la conversación", exact=True
            ).scroll_into_view_if_needed()
            page.screenshot(path=OUT / f"studio-{label}.png")
            tab("Herramientas").click()
            expect(page.locator(".app-header small")).to_contain_text("Simulación de laboratorio")
            expect(page.locator(".integration-catalog > .app-grid button.app-card").first).to_be_visible()
            page.locator(".integration-catalog > .app-grid").screenshot(path=OUT / f"herramientas-{label}.png")
            tab("Configurar").click()
            button("Probar mi agente").click()
            requests = []
            page.on(
                "request", lambda request: requests.append(urlsplit(request.url).path)
            )
            # Deny exactly one permission request and then allow the real SDK to acquire a fake device.
            page.evaluate("""() => { const d=navigator.mediaDevices, get=d.getUserMedia.bind(d);
                window.labTracks=[]; let deny=true; d.getUserMedia=async opts=>{
                if(deny){deny=false;throw new DOMException('fixture','NotAllowedError')}
                const stream=await get(opts);window.labTracks.push(...stream.getTracks());return stream;}; }""")
            button("Iniciar prueba web").click()
            expect(
                page.get_by_text("Permite el micrófono", exact=False)
            ).to_be_visible()
            with env() as db:
                assert not db.scalar(select(PreviewSession))
            # Hold browser-owned streams at two distinct boundaries. The first preflight
            # returns two tracks. The second gate is inside the real SDK before its socket.
            page.evaluate("""() => {
                const media=navigator.mediaDevices, acquire=media.getUserMedia.bind(media);
                window.gates={};
                window.holdMic=(key, count)=>{
                  let remaining=count;
                  media.getUserMedia=async options=>{
                    const hold=--remaining===0;
                    const stream=await acquire(options);
                    if(hold){
                      if(key==='permission'){
                        const clone=stream.getAudioTracks()[0].clone();
                        stream.addTrack(clone);
                        window.labTracks.push(clone);
                      }
                      await new Promise(resolve=>{window.gates[key]={tracks:stream.getTracks(),resolve}});
                    }
                    return stream;
                  };
                };
            }""")
            admission_path = "/api/v1/agent/preview"
            page.evaluate("holdMic('permission', 1)")
            button("Iniciar prueba web").click()
            page.wait_for_function("!!window.gates.permission")
            button("Cancelar").click()
            assert requests.count(admission_path) == 0
            with env() as db:
                assert not db.scalar(select(PreviewSession))
            assert client.get("/api/v1/studio/history").json()["sessions"] == []

            page.evaluate("holdMic('sdk', 2)")
            button("Iniciar prueba web").click()
            page.wait_for_function("!!window.gates.sdk")
            assert requests.count(admission_path) == 1
            with page.expect_response(lambda r: r.url.endswith("/cancel") and r.ok):
                button("Cancelar").click()
            assert client.get("/api/v1/studio/history").json()["sessions"] == []
            page.get_by_label("Guardar fragmentos", exact=False).check()
            button("Iniciar prueba web").click()
            indicator = page.locator(".preview-indicator")
            expect(indicator).to_have_text("Escuchando")
            phases["listen"].set()
            expect(indicator).to_have_text("Procesando")
            phases["think"].set()
            expect(indicator).to_have_text("Ejecutando herramienta")
            phases["calendar"].set()
            expect(indicator).to_have_text("Respondiendo")
            expect(
                page.get_by_text(
                    "El calendario de laboratorio está disponible.", exact=False
                )
            ).to_be_visible(timeout=20000)
            expect(page.get_by_role("log", name="Conversación de prueba")).to_contain_text("Consulta un horario de laboratorio.")
            # Resolve both old requests while the replacement is already speaking.
            page.evaluate("Object.values(gates).forEach(g => g.resolve())")
            page.wait_for_function("Object.values(gates).every(g=>g.tracks.every(t=>t.readyState==='ended'))")
            assert requests.count(admission_path) == 2
            history = client.get("/api/v1/studio/history").json()["sessions"]
            assert len(history) == 1 and history[0]["started"]
            with env() as db:
                cancelled = db.scalar(select(PreviewSession).where(PreviewSession.status == "cancelled"))
                assert cancelled and not cancelled.started and not cancelled.conversation_id
            expect(page.get_by_role("log", name="Eventos de herramientas")).to_contain_text("Calendario consultado")
            button("Silenciar micrófono").click()
            expect(button("Activar micrófono")).to_have_attribute(
                "aria-pressed", "true"
            )
            page.screenshot(path=OUT / f"prueba-{label}.png")
            button("Terminar prueba").click()
            page.wait_for_function(
                "window.labTracks.length > 0 && window.labTracks.every(t=>t.readyState==='ended')"
            )
            expect(page.get_by_text("Uso definitivo pendiente de conciliación")).to_be_visible()
            # A second bounded admission tests cleanup on section exit. Only the
            # fixture supplies the terminal provider result for the first session.
            with env() as db:
                row = db.scalar(select(PreviewSession).where(PreviewSession.started.is_not(None)))
                assert preview.settle_preview(
                    row,
                    row.conversation_id,
                    {
                        "agent_id": row.agent_id,
                        "conversation_id": row.conversation_id,
                        "status": "done",
                        "metadata": {"call_duration_secs": 4},
                    },
                )
                db.commit()
            expect(page.get_by_text("Recibo confirmado", exact=False)).to_be_visible()
            expect(page.get_by_text("Último saldo confirmado", exact=False)).to_be_visible()
            assert requests.count(admission_path) == 2
            tab("Activar").click()
            expect(page.get_by_text("Falta un número activo", exact=False)).to_be_visible()
            page.get_by_role("heading", name="Activar llamadas").locator("..").screenshot(path=OUT / f"activar-{label}.png")
            button("Historial").click()
            summary = page.locator("details summary").first
            summary.click()
            expect(page.get_by_text("Consulta confirmada", exact=True)).to_be_visible()
            expect(
                page.get_by_text("Calendario consultado · disponible.", exact=False)
            ).to_be_visible()
            page.screenshot(path=OUT / f"historial-{label}.png")
            assert free.call_count == 1 and not errors, errors
            button("Agentes").click()
            tab("Probar").click()
            # Let an obsolete SDK handshake SUCCEED after the replacement is live.
            # Only the obsolete socket and its admission are fixtures in this scenario.
            late = {}
            def accept_late(socket):
                late["socket"] = socket
                socket.on_message(lambda _: late.update(initiated=True))
                socket.on_close(lambda *_: late.update(closed=True))

            page.route_web_socket("**/stream/late-sdk*", accept_late)
            page.route("**/api/v1/agent/preview", lambda route: route.fulfill(
                json={"sessionId": "late-sdk", "ticket": "x"*43, "maxSeconds": 90}
            ), times=1)
            button("Iniciar prueba web").click()
            expect(button("Cancelar")).to_be_visible()
            for _ in range(100):
                if late.get("initiated"):
                    break
                page.wait_for_timeout(50)
            assert late.get("initiated")
            old_count = page.evaluate("labTracks.length")
            with page.expect_response(lambda r: r.url.endswith("/late-sdk/cancel") and r.ok):
                button("Cancelar").click()
            button("Iniciar prueba web").click()
            expect(button("Silenciar micrófono")).to_be_visible(timeout=15000)
            before_release = page.evaluate("labTracks.length")
            late["socket"].send(json.dumps({
                "type": "conversation_initiation_metadata",
                "conversation_initiation_metadata_event": {"conversation_id": "conv_late",
                    "user_input_audio_format": "pcm_16000", "agent_output_audio_format": "pcm_16000"}
            }))
            page.wait_for_function("""([old, boundary])=>labTracks.length>boundary &&
                labTracks.slice(0,old).concat(labTracks.slice(boundary)).every(t=>t.readyState==='ended') &&
                labTracks.slice(old,boundary).some(t=>t.readyState==='live')""", arg=[old_count, before_release])
            expect(button("Silenciar micrófono")).to_be_visible()
            assert late.get("closed")
            page.get_by_role("link", name="Ver página principal").click()
            page.wait_for_url(ORIGIN + "/")
            page.wait_for_function("window.labTracks.every(t=>t.readyState==='ended')")
            if label == "escritorio":
                with env() as db:
                    row = db.scalar(
                        select(PreviewSession).where(PreviewSession.status.not_in(("settled", "cancelled")))
                    )
                    assert preview.settle_preview(
                        row,
                        row.conversation_id,
                        {
                            "agent_id": row.agent_id,
                            "conversation_id": row.conversation_id,
                            "status": "done",
                            "metadata": {"call_duration_secs": 3},
                        },
                    )
                    db.commit()
                fault["cut"] = True
                page.goto(ORIGIN + "/panel/")
                button("Probar mi agente").click()
                button("Iniciar prueba web").click()
                expect(page.locator(".subtle-note")).to_contain_text(
                    re.compile("perdió la conexión|se interrumpió|No se pudo conectar"),
                    timeout=15000,
                )
                expect(button("Iniciar prueba web")).to_be_enabled()
            assert not any(
                path.endswith(("billing/checkout", "numbers/buy", "agent/publish"))
                for path in requests
            )
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            if os.getenv("VOZ_LAB_REA") and endpoint:
                session = context.new_cdp_session(page)
                target = session.send("Target.getTargetInfo")["targetInfo"]["targetId"]
                scenario = {
                    "browser": {
                        "mode": "connect",
                        "target_id": target,
                        "cdp_endpoint": endpoint,
                    },
                    "start_url": {"url": ORIGIN + "/panel/"},
                    "actions": [
                        {
                            "step_id": "open",
                            "action": "click",
                            "locator": {
                                "kind": "role",
                                "role": "button",
                                "name": "Crear",
                            },
                        },
                        {
                            "step_id": "open-manual",
                            "action": "click",
                            "locator": {"kind": "role", "role": "button", "name": "Usar editor manual o plantilla"},
                        },
                        {
                            "step_id": "template",
                            "action": "wait_for",
                            "locator": {
                                "kind": "role",
                                "role": "button",
                                "name": "Recepción y agenda",
                            },
                            "state": "visible",
                        },
                        {
                            "step_id": "probar",
                            "action": "click",
                            "locator": {
                                "kind": "role",
                                "role": "tab",
                                "name": "Probar",
                            },
                        },
                        {
                            "step_id": "activar",
                            "action": "click",
                            "locator": {
                                "kind": "role",
                                "role": "button",
                                "name": "Activar",
                            },
                        },
                    ],
                    "capture": {
                        "at_end": ["url", "accessibility"],
                        "events": ["network"],
                    },
                }
                path = tmp_path / "scenario.json"
                path.write_text(json.dumps(scenario))
                evidence = subprocess.run(
                    [
                        os.environ["VOZ_LAB_REA"],
                        "capture-browser-scenario",
                        str(path),
                        "--format",
                        "json",
                    ],
                    capture_output=True,
                    text=True,
                    timeout=50,
                    check=False,
                )
                record = json.loads(evidence.stdout)
                print(
                    "REA",
                    record.get("evidence_id") or record.get("code"),
                    record.get("message", ""),
                )
                (tmp_path / "rea-result.json").write_text(evidence.stdout)
                assert all(
                    step["status"] == "completed"
                    for step in record["normalized_result"]["steps"]
                )
            context.close()
            if not endpoint:
                browser.close()
        with env() as db:
            assert (
                db.get(Workspace, wid).agent_id is None
                and not db.scalar(select(Number))
                and not db.scalar(select(WalletEntry))
            )
    finally:
        server.should_exit = True
        if thread.is_alive():
            thread.join(8)
        app.router.routes.pop()


def test_voice_connector_reviews_browser(env, monkeypatch):
    """One local conversation reviews Calendar, Notion and Zendesk without egress."""
    from test_platform import headers
    from test_studio_notion_fixture import grant, permissions, policy
    from voz import studio_calendar_fixture as calendar
    from voz import voice_calendar_fixture, voice_notion_fixture

    assert env.kw["bind"].dialect.name == "postgresql"
    client = account()
    state = client.get("/api/v1/state").json()
    wid = state["workspaceId"]
    monkeypatch.setattr(settings(), "studio_calendar_fixture", True)
    monkeypatch.setattr(settings(), "studio_notion_fixture", True)
    monkeypatch.setattr(settings(), "studio_notion_fixture_write", True)
    monkeypatch.setattr(settings(), "studio_zendesk_fixture", True)
    monkeypatch.setattr(settings(), "studio_zendesk_fixture_note", True)
    monkeypatch.setattr(settings(), "studio_calendar_fixture_grants", json.dumps({
        wid: {calendar.RESOURCE: {"revision": "voice-test", "availability": True, "create": True,
                                 "reschedule": True, "fields": sorted(calendar.WRITE_FIELDS)}},
    }))
    monkeypatch.setattr(settings(), "studio_zendesk_fixture_grants", json.dumps({
        wid: {"account": "taller", "revision": "voice-test", "role": "agent", "read": [1101], "note": [1101]},
    }))
    policy(monkeypatch, grant(client, {"sur": permissions(createChild=True)}))
    slots = client.get(calendar.PREFIX + "/availability").json()["slots"]
    booking = client.post(calendar.PREFIX + "/proposals", headers=headers(client), json={
        "resource": calendar.RESOURCE, "start": slots[0], "timezone": "UTC", "summary": "Cita sintética", "baseVersion": 0,
    }).json()
    assert client.post(calendar.PREFIX + f"/proposals/{booking['id']}/confirm",
                       headers=headers(client), json={"digest": booking["digest"]}).is_success
    profile = {**state["profile"], "voiceId": "voice-approved"}
    with respx.mock(assert_all_called=False) as setup:
        setup.get("https://api.elevenlabs.io/v1/voices/voice-approved").respond(
            200, json={"voice_id": "voice-approved", "name": "Voz sintética"},
        )
        assert client.put("/api/v1/profile", headers=headers(client), json=profile).is_success
    monkeypatch.setattr(settings(), "app_url", ORIGIN)
    for module in (preview, voice_calendar_fixture, voice_notion_fixture):
        monkeypatch.setattr(module, "SessionLocal", env)
    monkeypatch.setitem(app.dependency_overrides, simulated_providers, lambda: True)

    sent = []

    class Connectors(SpeechFixture):
        async def send(self, raw):
            await super().send(raw)
            if json.loads(raw).get("type") == "client_tool_result":
                sent.append(json.loads(raw))

        async def __aiter__(self):
            await self.ready.wait()
            yield json.dumps({"type": "conversation_initiation_metadata", "conversation_initiation_metadata_event": {
                "conversation_id": "connectors_" + uuid4().hex,
                "user_input_audio_format": "pcm_16000", "agent_output_audio_format": "pcm_16000",
            }})
            await asyncio.sleep(0.25)
            for tool, params in (
                (voice_calendar_fixture.TOOL, {"start": slots[1], "timezone": "UTC"}),
                (voice_notion_fixture.TOOL, {"title": "Subpágina sintética", "content": "Contenido sintético de Notion"}),
                (preview.ZENDESK_NOTE, {"text": "Nota sintética Zendesk"}),
            ):
                yield json.dumps({"type": "client_tool_call", "client_tool_call": {
                    "tool_call_id": tool, "tool_name": tool, "parameters": params,
                }})
            await asyncio.Future()

    monkeypatch.setattr(preview, "connect", lambda *_a, **_kw: Connectors())
    app.mount("/", StaticFiles(directory=ROOT / "frontend/.output/public", html=True))
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=3089, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    voice = {"voice_id": "voice-approved", "name": "Voz sintética", "labels": {"language": "es"}}
    try:
        with respx.mock(assert_all_called=False) as mock, sync_playwright() as pw:
            mock.get(url__startswith="https://api.elevenlabs.io/v2/voices").respond(200, json={"voices": [voice]})
            mock.get("https://api.elevenlabs.io/v1/voices/voice-approved").respond(200, json=voice)
            create = mock.post("https://api.elevenlabs.io/v1/convai/agents/create").respond(200, json={"agent_id": "fixture"})
            signed = mock.get(url__startswith="https://api.elevenlabs.io/v1/convai/conversation/get_signed_url").respond(
                200, json={"signed_url": "wss://api.elevenlabs.io/v1/convai/conversation?agent_id=fixture"},
            )
            thread.start()
            for _ in range(100):
                if server.started:
                    break
                time.sleep(0.05)
            assert server.started
            with pw.chromium.launch(executable_path=os.getenv("VOZ_BROWSER_EXECUTABLE"),
                                    args=["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"]) as browser:
                context = browser.new_context(permissions=["microphone"], viewport={"width": 1280, "height": 900})
                context.route("**/*", lambda route: route.continue_()
                              if route.request.url.startswith(ORIGIN + "/") else route.abort())
                context.add_cookies([{"name": c.name, "value": c.value, "url": ORIGIN}
                                     for c in client.cookies.jar])
                page = context.new_page()
                page.set_default_timeout(12000)
                page.goto(ORIGIN + "/panel/", wait_until="networkidle")
                button = page.get_by_role
                button("button", name="Probar mi agente").click()
                calendar_panel = page.get_by_role("region", name="Reprogramar cita de laboratorio")
                notion_panel = page.get_by_role("region", name="Páginas Notion de laboratorio").filter(
                    has=page.get_by_role("heading", name="Páginas Notion de laboratorio"),
                ).filter(visible=True)
                desk_panel = page.get_by_role("region", name="Tickets Zendesk de laboratorio").filter(visible=True)
                calendar_panel.get_by_role("button", name="Buscar citas autorizadas").click()
                select_event = calendar_panel.get_by_label("Cita exacta")
                expect(select_event.locator("option")).to_have_count(2)
                select_event.select_option(index=1)
                notion_panel.get_by_label("Título de la página Notion").fill("guía del taller")
                notion_panel.get_by_role("button", name="Buscar páginas autorizadas").click()
                notion_panel.get_by_role("button", name=re.compile("Elegir página de .*Sur", re.IGNORECASE)).click()
                notion_panel.get_by_role("button", name="Abrir página elegida").click()
                expect(notion_panel.get_by_text("Bloques de la página elegida", exact=False)).to_be_visible()
                desk_panel.get_by_label("Referencia o asunto del ticket").fill("mantenimiento")
                desk_panel.get_by_role("button", name="Buscar tickets autorizados").click()
                desk_panel.get_by_role("button", name="Elegir ticket LAB-TALLER-1").click()
                with page.expect_response(lambda res: urlsplit(res.url).path == "/api/v1/agent/preview") as attempt:
                    button("button", name="Iniciar prueba web").click()
                response = attempt.value
                assert response.ok, (response.status, response.json().get("detail"))
                for _ in range(80):
                    if len(sent) == 3:
                        break
                    time.sleep(0.05)
                with env() as db:
                    statuses = db.scalars(select(PreviewSession.status)).all()
                assert len(sent) == 3, (create.called, signed.called, statuses,
                                       [(result["tool_call_id"], result["is_error"]) for result in sent])
                expect(page.get_by_text("Notion · subpágina pendiente de revisión.", exact=False)).to_be_visible()
                expect(page.get_by_text("Zendesk · nota interna pendiente de revisión.", exact=False)).to_be_visible()
                expect(page.get_by_text("Calendar · reprogramación pendiente de revisión.", exact=False)).to_be_visible()
                assert len(sent) == 3 and all(not result["is_error"] for result in sent)
                assert create.called
                calendar_panel.get_by_role("button", name="Consultar revisión o recibo").click()
                expect(calendar_panel.get_by_text("Sin cambios de asistentes ni notificaciones.")).to_be_visible()
                calendar_panel.get_by_role("button", name="Confirmar reprogramación ficticia").click()
                expect(calendar_panel.get_by_role("status")).to_contain_text("done")
                notion_panel.get_by_role("button", name="Consultar revisión o recibo").click()
                expect(notion_panel.get_by_text("Contenido sintético de Notion")).to_be_visible()
                notion_panel.get_by_role("button", name="Confirmar cambio ficticio").click()
                expect(notion_panel.get_by_text("Cambio ficticio confirmado")).to_be_visible()
                desk_panel.get_by_role("button", name="Revisar nota interna").click()
                expect(desk_panel.get_by_text("Nota sintética Zendesk")).to_be_visible()
                desk_panel.get_by_role("button", name="Confirmar nota ficticia").click()
                expect(desk_panel.get_by_text("Nota interna ficticia confirmada")).to_be_visible()
    finally:
        server.should_exit = True
        if thread.is_alive():
            thread.join(8)
        app.router.routes.pop()


def test_composer_provider_delivery_browser(pilot, monkeypatch):
    """Run both Composer delivery flows with the real HTTP adapter intercepted."""
    from email import policy
    from email.parser import BytesParser

    from voz import studio_delivery

    client, _, _, _, tokens, targets = pilot
    monkeypatch.setattr(settings(), "app_url", ORIGIN)
    app.mount("/", StaticFiles(directory=ROOT / "frontend/.output/public", html=True))
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=3089, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)

    def gmail(request):
        assert request.headers["Authorization"] == "Bearer " + tokens["gmail"]
        raw = base64.urlsafe_b64decode(json.loads(request.content)["raw"])
        message = BytesParser(policy=policy.default).parsebytes(raw)
        assert str(message["From"]) == "sender@example.com"
        assert str(message["To"]) == targets["gmail"]
        assert message["Subject"] == "Entrega de prueba"
        assert message.get_content().splitlines() == ["Texto Gmail", "Segunda línea"]
        return httpx.Response(200, json={"id": "accepted-gmail-fixture"})

    def slack(request):
        assert request.headers["Authorization"] == "Bearer " + tokens["slack"]
        assert json.loads(request.content) == {
            "channel": "CCHANNEL", "text": "Texto Slack", "mrkdwn": False, "parse": "none",
            "unfurl_links": False, "unfurl_media": False,
        }
        return httpx.Response(200, json={"ok": True, "channel": "CCHANNEL", "ts": "100.000100"})

    try:
        with respx.mock(assert_all_called=False, assert_all_mocked=True) as net, sync_playwright() as pw:
            gmail_post = net.post(studio_delivery.GMAIL_URL).mock(side_effect=gmail)
            slack_post = net.post(studio_delivery.SLACK_URL).mock(side_effect=slack)
            thread.start()
            for _ in range(100):
                if server.started:
                    break
                time.sleep(0.05)
            assert server.started
            with pw.chromium.launch(executable_path=os.getenv("VOZ_BROWSER_EXECUTABLE")) as browser:
                context = browser.new_context(viewport={"width": 1280, "height": 900})
                context.route("**/*", lambda route: route.continue_()
                              if route.request.url.startswith(ORIGIN + "/") else route.abort())
                context.add_cookies([{"name": cookie.name, "value": cookie.value, "url": ORIGIN}
                                     for cookie in client.cookies.jar])
                page = context.new_page()
                page.set_default_timeout(12000)
                page.goto(ORIGIN + "/panel/", wait_until="networkidle")
                panel = page.get_by_role("region", name="Entrega por conector")
                expect(panel).to_be_visible()
                panel.get_by_label("Asunto").fill("Entrega de prueba")
                panel.get_by_label("Contenido del mensaje").fill("Texto Gmail\nSegunda línea")
                panel.get_by_role("button", name="Revisar entrega", exact=True).click()
                expect(panel.get_by_text("sender@example.com", exact=True)).to_be_visible()
                expect(panel.get_by_text(targets["gmail"], exact=True)).to_be_visible()
                expect(panel.get_by_text("Entrega de prueba", exact=True)).to_be_visible()
                expect(panel.locator(".delivery-body")).to_have_text("Texto Gmail\nSegunda línea")
                panel.get_by_role("button", name="Cancelar", exact=True).click()
                expect(panel.get_by_role("status")).to_have_text("Entrega cancelada")
                assert not gmail_post.called
                panel.get_by_role("button", name="Preparar otro mensaje").click()
                panel.get_by_role("button", name="Revisar entrega", exact=True).click()
                panel.get_by_role("button", name="Confirmar envío real").click()
                expect(panel.get_by_role("status")).to_have_text("El proveedor aceptó la solicitud de entrega.")
                panel.get_by_role("button", name="Consultar recibo", exact=True).click()
                expect(panel.get_by_role("status")).to_have_text("El proveedor aceptó la solicitud de entrega.")
                assert gmail_post.call_count == 1
                panel.get_by_role("button", name="Preparar otro mensaje").click()
                panel.get_by_label("Conector").select_option("slack")
                panel.get_by_label("Contenido del mensaje").fill("Texto Slack")
                panel.get_by_role("button", name="Revisar entrega", exact=True).click()
                expect(panel.get_by_text("TTEST", exact=True)).to_be_visible()
                expect(panel.get_by_text(targets["slack"], exact=True)).to_be_visible()
                expect(panel.locator(".delivery-body")).to_have_text("Texto Slack")
                assert not slack_post.called

                lost = []

                def lose_response(route):
                    result = route.fetch(max_retries=0)
                    lost.append(result.status)
                    route.abort("failed")

                page.route(re.compile(r"/studio/delivery/slack/reviews/[^/]+/confirm$"), lose_response, times=1)
                panel.get_by_role("button", name="Confirmar publicación real").click()
                expect(panel.get_by_role("status")).to_have_text("El proveedor aceptó la solicitud de entrega.")
                assert lost == [200]
                assert slack_post.call_count == 1
                page.reload()
                panel.get_by_label("Conector").select_option("slack")
                panel.get_by_role("button", name="Consultar último recibo").click()
                expect(panel.get_by_role("status")).to_have_text("El proveedor aceptó la solicitud de entrega.")
                assert slack_post.call_count == gmail_post.call_count == 1
    finally:
        server.should_exit = True
        if thread.is_alive():
            thread.join(8)
        app.router.routes.pop()
