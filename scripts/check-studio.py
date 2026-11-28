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

import pytest
import respx
import uvicorn
from playwright.sync_api import expect, sync_playwright
from sqlalchemy import select
from starlette.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "backend/tests")]
from test_platform import account, env  # noqa: F401
from voz import billing, preview
from voz.config import settings
from voz.db import Connection, Number, PreviewSession, WalletEntry, Workspace
from voz.main import app
from voz.security import seal

ORIGIN = "http://127.0.0.1:3089"
OUT = ROOT / "docs/evidence/studio"


class SpeechFixture:
    def __init__(self, cut=False):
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
    fault = {"cut": False}
    monkeypatch.setattr(
        preview, "connect", lambda *_a, **_kw: SpeechFixture(fault["cut"])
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
            free = mock.post("https://www.googleapis.com/calendar/v3/freeBusy").respond(
                200, json={"calendars": {"primary": {"busy": []}}}
            )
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
                    args=[
                        "--use-fake-device-for-media-stream",
                        "--use-fake-ui-for-media-stream",
                    ]
                )
            )
            context = browser.new_context(
                viewport={"width": size[0], "height": size[1]},
                permissions=["microphone"],
            )
            context.add_cookies(
                [
                    {"name": k, "value": v, "url": ORIGIN}
                    for k, v in client.cookies.items()
                ]
            )
            context.route(
                "https://samples.example.test/**",
                lambda route: route.fulfill(
                    body=audio.getvalue(), content_type="audio/wav"
                ),
            )
            page = context.new_page()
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
            button("Crear").focus()
            page.keyboard.press("Enter")
            button("Recepción y agenda").click()
            page.get_by_label("Nombre propuesto").fill("Alba")
            page.screenshot(path=OUT / f"propuesta-{label}.png")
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
            button("Elegir voz").click()
            button("Escuchar muestra: Alba de laboratorio").click()
            expect(button("Detener muestra: Alba de laboratorio")).to_be_visible()
            button("Elegir voz: Alba de laboratorio").click()
            button("Volver al borrador").click()
            button("Herramientas").click()
            page.get_by_label("Consultar disponibilidad en Google Calendar").check()
            button("Configurar").click()
            expect(page.get_by_text("Borrador guardado", exact=True)).to_be_visible()
            page.get_by_text(
                "Diseña la conversación", exact=True
            ).scroll_into_view_if_needed()
            page.screenshot(path=OUT / f"studio-{label}.png")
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
            page.get_by_label("Guardar fragmentos", exact=False).check()
            button("Iniciar prueba web").click()
            expect(
                page.get_by_text(
                    "El calendario de laboratorio está disponible.", exact=False
                )
            ).to_be_visible(timeout=20000)
            button("Silenciar micrófono").click()
            expect(button("Activar micrófono")).to_have_attribute(
                "aria-pressed", "true"
            )
            page.screenshot(path=OUT / f"prueba-{label}.png")
            button("Terminar prueba").click()
            page.wait_for_function(
                "window.labTracks.length > 0 && window.labTracks.every(t=>t.readyState==='ended')"
            )
            button("Revisar historial").click()
            summary = page.locator("details summary").first
            summary.click()
            expect(page.get_by_text("Consulta confirmada", exact=True)).to_be_visible()
            expect(
                page.get_by_text("Calendario consultado · disponible.", exact=False)
            ).to_be_visible()
            page.screenshot(path=OUT / f"historial-{label}.png")
            assert free.call_count == 1 and not errors, errors
            # A second bounded admission tests cleanup on section exit. Only the
            # fixture supplies the terminal provider result for the first session.
            with env() as db:
                row = db.scalar(select(PreviewSession))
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
            button("Agentes").click()
            button("Probar mi agente").click()
            button("Iniciar prueba web").click()
            expect(button("Silenciar micrófono")).to_be_visible(timeout=15000)
            page.get_by_role("link", name="Ver página principal").click()
            page.wait_for_url(ORIGIN + "/")
            page.wait_for_function("window.labTracks.every(t=>t.readyState==='ended')")
            if label == "escritorio":
                with env() as db:
                    row = db.scalar(
                        select(PreviewSession).where(PreviewSession.status != "settled")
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
            if os.getenv("VOZ_LAB_REA") and endpoint and label == "escritorio":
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
                            "step_id": "saldo",
                            "action": "click",
                            "locator": {
                                "kind": "role",
                                "role": "button",
                                "name": "Saldo",
                            },
                        },
                        {
                            "step_id": "checkout",
                            "action": "wait_for",
                            "locator": {
                                "kind": "role",
                                "role": "button",
                                "name": "Continuar a Mercado Pago",
                            },
                            "state": "visible",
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
