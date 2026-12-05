"""Run the compiled Studio, its API and microphone SDK against synthetic Zoho/SDP/voice providers."""

import asyncio
import json
import os
import re
import sys
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx
import pytest
import respx
import uvicorn
from playwright.sync_api import expect, sync_playwright
from starlette.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "backend/tests")]
from test_platform import env  # noqa: F401
from test_servicedesk import (
    API,
    DRAFT,
    OK,
    TICKET,
    TOKEN,
    VoiceProvider,
    call,
    configured,
    speech,
)
from voz import preview
from voz import servicedesk as desk
from voz import servicedesk_voice as voice
from voz.config import settings
from voz.db import Workspace
from voz.main import app
from voz.workspaces import simulated_providers

ORIGIN = "http://127.0.0.1:3095"


class Conversation(VoiceProvider):
    def __init__(self, post_count):
        super().__init__([])
        self.post_count = post_count
        self.ready = asyncio.Event()
        self.audio = asyncio.Event()

    async def send(self, raw):
        await super().send(raw)
        event = json.loads(raw)
        if event.get("type") == "conversation_initiation_client_data":
            self.ready.set()
        if event.get("user_audio_chunk"):
            self.audio.set()

    async def __aiter__(self):
        await asyncio.wait_for(self.ready.wait(), 10)
        yield json.dumps(
            {
                "type": "conversation_initiation_metadata",
                "conversation_initiation_metadata_event": {
                    "conversation_id": "conv_fixture",
                    "user_input_audio_format": "pcm_16000",
                    "agent_output_audio_format": "pcm_16000",
                },
            }
        )
        await asyncio.wait_for(self.audio.wait(), 15)
        yield json.dumps(speech("user", "Necesito un ticket para la impresora de prueba."))
        yield json.dumps(speech("assistant", "¿Qué asunto y descripción pongo en el ticket?"))
        yield json.dumps(speech("user", f"Asunto: {DRAFT['subject']}. {DRAFT['summary']}. Prioridad baja."))
        yield json.dumps(call(voice.CREATE, DRAFT))
        yield json.dumps(speech("assistant", self.results[-1]["readback"]))
        yield json.dumps(speech("user", "No, cancela."))
        yield json.dumps(call(voice.CREATE, DRAFT, 4))
        assert self.results[-1] == {"readback": voice.Draft(**DRAFT).readback}
        assert self.post_count() == 0
        yield json.dumps(speech("user", "Ahora sí quiero crear el ticket de prueba."))
        yield json.dumps(call(voice.CREATE, DRAFT, 5))
        yield json.dumps(speech("assistant", self.results[-1]["readback"]))
        yield json.dumps(speech("user", "Sí, confirmo."))
        yield json.dumps(call(voice.CREATE, DRAFT, 2))
        reference = self.results[-1]["reference"]
        yield json.dumps(speech("assistant", f"Ticket creado. Tu referencia es {reference}."))
        yield json.dumps(speech("user", f"Consulta el estado del ticket {reference}."))
        yield json.dumps(call(voice.STATUS, {"reference": reference}, 3))
        yield json.dumps(speech("assistant", f"El ticket {reference} está {self.results[-1]['status']}."))
        await asyncio.Event().wait()


@pytest.mark.parametrize("env", ["browser"], indirect=True)
def test_servicedesk_browser(env, monkeypatch, tmp_path):  # noqa: F811
    client, wid, _ = configured(env)
    monkeypatch.setattr(settings(), "app_url", ORIGIN)
    monkeypatch.setattr(preview, "SessionLocal", env)
    monkeypatch.setitem(app.dependency_overrides, simulated_providers, lambda: True)
    with env() as db:
        db.get(Workspace, wid).profile = json.dumps({"voiceId": "voice-approved"})
        db.commit()

    @asynccontextmanager
    async def connect(*args, **kwargs):
        yield Conversation(lambda: create.call_count)

    monkeypatch.setattr(preview, "connect", connect)
    app.mount("/", StaticFiles(directory=ROOT / "frontend/.output/public", html=True), name="desk-demo")
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=3095, access_log=False))
    thread = threading.Thread(target=server.run, daemon=True)
    try:
        with respx.mock(assert_all_called=False) as mock, sync_playwright() as pw:
            mock.post(TOKEN).respond(
                json={
                    "access_token": "fake",
                    "refresh_token": "fake-refresh",
                    "scope": " ".join(sorted(desk.SCOPES)),
                    "expires_in": 3600,
                }
            )
            create = mock.post(API).respond(201, json={"response_status": OK, "request": TICKET})

            def list_tickets(request):
                criteria = json.loads(request.url.params["input_data"])["list_info"]["search_criteria"]
                assert criteria["field"] == "requester.id" and criteria["condition"] == "is"
                assert criteria["value"] == TICKET["requester"]["id"]
                if create.called:
                    assert criteria["children"] == [{
                        "field": "display_id", "condition": "is", "value": TICKET["display_id"],
                        "logical_operator": "AND",
                    }]
                return httpx.Response(200, json={
                    "response_status": [OK], "requests": [TICKET] if create.called else [],
                })

            mock.get(API).mock(side_effect=list_tickets)
            detail = mock.get(API + "/" + TICKET["id"]).respond(json={"response_status": OK, "request": TICKET})
            sample = {"voice_id": "voice-approved", "name": "Voz de prueba", "category": "professional"}
            mock.get("https://api.elevenlabs.io/v1/voices/voice-approved").respond(json=sample)
            mock.get(url__startswith="https://api.elevenlabs.io/v2/voices").respond(json={"voices": [sample]})
            mock.post("https://api.elevenlabs.io/v1/convai/agents/create").respond(
                json={"agent_id": "synthetic"}
            )
            mock.get(
                url__startswith="https://api.elevenlabs.io/v1/convai/conversation/get_signed_url"
            ).respond(json={"signed_url": "wss://api.elevenlabs.io/v1/convai/conversation"})
            thread.start()
            for _ in range(100):
                if server.started:
                    break
                time.sleep(0.05)
            assert server.started
            browser = pw.chromium.launch(
                executable_path=os.environ.get("VOZ_TEST_CHROMIUM"),
                args=["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"],
            )
            context = browser.new_context(permissions=["microphone"], viewport={"width": 1280, "height": 900})
            context.add_cookies([{"name": k, "value": v, "url": ORIGIN} for k, v in client.cookies.items()])

            def network(route):
                url = urlsplit(route.request.url)
                if url.netloc == "127.0.0.1:3095" and url.path == "/api/v1/servicedesk/oauth/start":
                    start = route.fetch(max_redirects=0)
                    target = urlsplit(start.headers["location"])
                    assert (target.netloc, target.path) == ("accounts.zoho.eu", "/oauth/v2/auth")
                    params = parse_qs(target.query)
                    assert params["redirect_uri"] == [ORIGIN + desk.CALLBACK]
                    callback = (
                        desk.CALLBACK
                        + "?"
                        + urlencode({"state": params["state"][0], "location": "eu", "code": "fixture"})
                    )
                    return route.fulfill(
                        status=200,
                        headers={"Content-Type": "text/html", "Set-Cookie": start.headers["set-cookie"]},
                        body=f'<a href="{callback}">Autorizar acceso de prueba</a>',
                    )
                if url.netloc == "127.0.0.1:3095":
                    return route.continue_()
                return route.abort()

            context.route("**/*", network)
            page = context.new_page()
            page.set_default_timeout(15000)
            page.goto(ORIGIN + "/panel/?vista=conexiones")
            expect(page.get_by_role("tab", name="Herramientas", exact=True)).to_have_attribute("aria-selected", "true")
            button = lambda name: page.get_by_role("button", name=name, exact=True)
            card = page.get_by_role("button", name=re.compile("ServiceDesk Plus Cloud"))
            capture = Path(os.environ.get("VOZ_SDP_CAPTURE", tmp_path / "servicedesk-demo.png"))

            def capture_catalog(state, badge):
                expect(card.locator(".badge")).to_have_text(badge)
                logo = card.locator('[data-brand="servicedesk"][aria-hidden="true"] img[alt=""]')
                for width, height, device in [(390, 844, "movil"), (1280, 900, "escritorio")]:
                    page.set_viewport_size({"width": width, "height": height})
                    card.scroll_into_view_if_needed()
                    expect(logo).to_be_visible()
                    assert logo.evaluate("(img) => img.decode().then(() => img.naturalWidth)") == 144
                    bounds = logo.bounding_box()
                    assert bounds["width"] == bounds["height"] == 40
                    assert card.bounding_box()["x"] >= 0 and bounds["x"] + bounds["width"] <= width
                    page.screenshot(path=capture.with_name(f"catalogo-{device}-{state}.png"), animations="disabled")

            capture_catalog("desconectado", "Disponible")
            card.click()
            button("Añadir integración").click()
            button("Conectar").click()
            page.get_by_role("link", name="Autorizar acceso de prueba").click()
            expect(page.get_by_role("dialog")).to_be_visible()
            button("Continuar").click()
            expect(page.get_by_role("combobox", name="Recurso de ServiceDesk Plus Cloud")).to_contain_text(
                "soporte"
            )
            button("Continuar").click()
            button("Verificar conexión").click()
            expect(page.get_by_text("Lectura real confirmada.")).to_be_visible()
            button("Continuar").click()
            read = page.get_by_role("checkbox", name="Leer tickets", exact=True)
            write = page.get_by_role("checkbox", name="Crear tickets", exact=True)
            expect(read).to_be_checked()
            expect(write).to_be_checked()
            page.get_by_role("dialog").screenshot(path=capture.with_name("permisos-agente.png"), animations="disabled")
            write.uncheck()
            button("Guardar permisos en el agente").click()
            expect(page.get_by_role("dialog")).not_to_be_visible()
            capture_catalog("conectado", "Conectada")
            card.click()
            button("Permisos del agente").click()
            expect(read).to_be_checked()
            expect(write).not_to_be_checked()
            read.uncheck()
            button("Guardar permisos en el agente").click()
            expect(page.get_by_role("dialog")).not_to_be_visible()
            card.click()
            button("Permisos del agente").click()
            expect(read).not_to_be_checked()
            expect(write).not_to_be_checked()
            page.get_by_label("Agente de Voz Studio").select_option("new")
            page.get_by_label("Nombre del agente").fill("Agente de soporte")
            expect(read).to_be_checked()
            expect(write).to_be_checked()
            button("Guardar permisos en el agente").click()
            expect(page.get_by_role("dialog")).not_to_be_visible()
            page.get_by_role("tab", name="Probar", exact=True).click()
            page.get_by_role("combobox", name="Agente de Voz Studio").select_option(label="Agente de soporte")
            button("Iniciar prueba web").click()
            expect(page.get_by_text("El ticket 42 está Abierto.", exact=False)).to_be_visible(timeout=25000)
            assert create.call_count == detail.call_count == 1
            page.locator(".agent-preview").screenshot(path=capture, animations="disabled")
            button("Terminar prueba").click()
            browser.close()
    finally:
        server.should_exit = True
        if thread.is_alive():
            thread.join(10)
        app.router.routes[:] = [
            route for route in app.router.routes if getattr(route, "name", "") != "desk-demo"
        ]
