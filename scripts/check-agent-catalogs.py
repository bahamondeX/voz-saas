"""Exercise the compiled VOZ UI with isolated fixtures and capture its review images."""

import asyncio
import io
import json
import os
import sys
import wave
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from playwright.async_api import async_playwright, expect

CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
CAPTURES = Path(os.getenv("VOZ_CAPTURE_DIR", "docs/evidence/catalogos"))
VIEWPORTS = {"escritorio": {"width": 1280, "height": 900}, "movil": {"width": 390, "height": 844}}
DRAFT = {
    "business": "Taller Horizonte", "assistant": "Alba", "segment": "Servicios profesionales",
    "greeting": "Hola, soy Alba. ¿En qué puedo ayudarte?", "services": "Mantenimiento y reparación.",
    "instructions": "Confirma el motivo de la visita.", "voiceId": "", "timezone": "America/Lima",
    "language": "es", "hours": "Lunes a viernes", "fallback": "Toma un mensaje.",
}


def voice(index):
    name = {20: "Valeria", 21: "Mateo", 22: "Camille"}.get(index, f"Voz de laboratorio {index + 1}")
    return {
        "id": f"v-{index}", "name": name, "languages": [
            {"language": "es", "locale": "es-MX"} if index == 20 else
            {"language": "fr", "locale": "fr-FR"} if index == 22 else {"language": "es"},
        ] + ([{"language": "en", "locale": "en-US"}] if index == 20 else []),
        "descriptionEs": "Voz cálida y clara, con un ritmo tranquilo." if index == 20 else
        "Voz de estilo conversacional, con una dicción precisa.",
        "previewUrl": f"/fixtures/sample-{index}.wav" if index != 22 else None,
    }


def phone(index):
    return {
        "quote": f"quote-{index}", "number": f"+1415555{100 + index:04d}", "locality": "San Francisco, CA",
        "monthlyCents": 660, "minutePen": "0.4992", "chargeTodayCents": 660, "estimatedRenewAt": 1800000000,
        "expires": 2000000000,
    }


class Fixture:
    def __init__(self):
        self.profile = dict(DRAFT)
        self.version = 0
        self.balance = 0
        self.preview_starts = 0
        self.purchases = 0
        self.sample_gets = []
        self.files = []
        self.numbers = []
        self.paid_attempts = 0
        self.preview_payload = None
        self.provider_messages = []
        self.number_cursor_expired = False
        self.spanish_requested = asyncio.Event()
        self.sample = io.BytesIO()
        with wave.open(self.sample, "wb") as audio:
            audio.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
            audio.writeframes(b"\x00\x00" * 8000 * 8)

    async def audio(self, route):
        self.sample_gets.append(route.request.url)
        await route.fulfill(content_type="audio/wav", body=self.sample.getvalue())

    async def socket(self, websocket):
        async def receive(message):
            if not isinstance(message, str):
                return
            payload = json.loads(message)
            kind = payload.get("type")
            if kind:
                self.provider_messages.append(kind)
            if kind == "conversation_initiation_client_data":
                websocket.send(json.dumps({
                    "type": "conversation_initiation_metadata",
                    "conversation_initiation_metadata_event": {"conversation_id": "conv_fixture",
                        "agent_output_audio_format": "pcm_16000", "user_input_audio_format": "pcm_16000"},
                }))
                await asyncio.sleep(0.4)
                websocket.send(json.dumps({"type": "agent_response",
                    "agent_response_event": {"agent_response": "Tu documento indica que abrimos el martes."}}))
        websocket.on_message(receive)

    async def route(self, route):
        request = route.request
        path = urlsplit(request.url).path.removeprefix("/api/v1/")
        params = parse_qs(urlsplit(request.url).query)
        cursor = params.get("cursor", [""])[0]
        status = 200
        match path, request.method:
            case "state", _:
                result = {
                    "obAuth": False, "user": {"name": "Alba", "email": "alba@example.test", "emailVerified": True},
                    "studioSimulation": True, "workspaceId": "catalog-lab", "profile": self.profile, "draftVersion": self.version, "activated": True,
                    "numbers": self.numbers, "connections": [], "balancePenCents": self.balance,
                    "previewBudget": {"available": True, "maxSeconds": 90}, "rates": {"minutePen": "0.4992"},
                }
            case "voices", _:
                found = [voice(i) for i in range(23)]
                code = params.get("language", [""])[0]
                if code == "es":
                    self.spanish_requested.set()
                    await asyncio.sleep(0.3)
                if code:
                    found = [v for v in found if any(entry["language"] == code for entry in v["languages"])]
                result = {"voices": found[20:] if cursor else found[:20], "languages": ["es", "en", "fr"],
                          "nextCursor": None if cursor or len(found) <= 20 else "voices-2"}
            case str(value), _ if value.startswith("voices/v-"):
                result = voice(int(value.rsplit("-", 1)[1]))
            case "profile", "PUT":
                profile = request.post_data_json
                if profile.pop("baseVersion", None) != self.version:
                    status, result = 409, {"detail": "Otra pestaña cambió el borrador."}
                else:
                    self.profile = profile
                    self.version += 1
                    result = {"ok": True, "version": self.version}
            case "studio/proposals", "GET":
                result = {"proposal": None}
            case "studio/history", "GET":
                result = {"sessions": []}
            case "numbers/search", _:
                if cursor == "expired" and self.number_cursor_expired:
                    status, result = 400, {"detail": "La búsqueda venció. Inicia otra búsqueda."}
                elif cursor in ("empty", "expired"):
                    result = {"numbers": [], "nextCursor": "numbers-2"}
                elif cursor == "numbers-2":
                    result = {"numbers": [phone(i) for i in range(20, 26)], "nextCursor": None}
                else:
                    result = {"numbers": [phone(i) for i in range(20)],
                              "nextCursor": "expired" if self.number_cursor_expired else "empty"}
            case "documents", "POST":
                self.files = [{"id": "doc-fixture", "filename": "horario.txt", "name": "horario.txt",
                               "characters": 18}]
                result = self.files[0]
            case "documents", _:
                result = {"documents": self.files}
            case "numbers/buy", "POST":
                self.paid_attempts += 1
                if request.post_data_json["quote"] == "quote-0":
                    status, result = 409, {"detail": "El número ya no está disponible. Elige otro."}
                else:
                    self.purchases += 1
                    self.numbers = [{"number": phone(1)["number"], "status": "active", "monthlyCents": 660,
                                     "service": {"mode": "paid", "state": "active"}}]
                    result = {"ok": True}
            case "agent/preview", "POST":
                self.preview_starts += 1
                self.preview_payload = request.post_data_json
                result = {"sessionId": "fixture-preview", "ticket": "fixture", "maxSeconds": 90}
            case "billing", _:
                result = {"available": True, "orders": [], "entries": []}
            case _:
                result = {"ok": True}
        await route.fulfill(status=status, json=result)


async def page_for(browser, fixture, viewport):
    context = await browser.new_context(viewport=viewport, permissions=["microphone"])
    page = await context.new_page()
    await page.route("**/api/v1/**", fixture.route)
    await page.route("**/fixtures/sample-*.wav", fixture.audio)
    await page.route_web_socket("**/api/v1/agent/preview/stream/**", fixture.socket)
    return context, page


async def panel(page, port):
    await page.goto(f"http://127.0.0.1:{port}/panel/")
    await expect(page.get_by_role("heading", name="Mi agente" if port==3071 else "Voz Studio", exact=True)).to_be_visible()


async def capture_before(browser, label, viewport):
    context, page = await page_for(browser, Fixture(), viewport)
    await panel(page, 3071)
    await expect(page.get_by_role("heading", name="Elige tu número")).to_be_visible()
    await page.screenshot(path=str(CAPTURES / f"antes-{label}.png"), animations="disabled")
    await context.close()


async def exercise(browser, label, viewport):
    fixture = Fixture()
    context, page = await page_for(browser, fixture, viewport)
    await panel(page, int(os.getenv("VOZ_CATALOG_PORT","3072")))
    voice_button = page.get_by_role("button", name="Elegir voz", exact=True)
    await expect(voice_button).to_be_visible()
    await page.screenshot(path=str(CAPTURES / f"despues-{label}.png"), animations="disabled")
    if label == "movil":
        assert await page.locator("body").evaluate("(body) => body.scrollWidth <= window.innerWidth")
    await voice_button.focus()
    await page.keyboard.press("Enter")
    dialog = page.get_by_role("dialog")
    await expect(dialog.get_by_role("heading", name="Elegir voz", exact=True)).to_be_focused()
    await expect(dialog.get_by_role("heading", name="Voz de laboratorio 1", exact=True)).to_be_visible()
    await expect(dialog.get_by_label("Idioma", exact=True)).to_have_value("")
    next_page = dialog.get_by_role("button", name="Siguiente", exact=True)
    await next_page.focus()
    await page.keyboard.press("Enter")
    await expect(dialog.get_by_text("Página 2", exact=True)).to_be_visible()
    await expect(dialog.get_by_text("Español · México", exact=False)).to_be_visible()
    await expect(dialog.get_by_role("button", name="Siguiente")).to_have_attribute("aria-disabled", "true")
    await page.screenshot(path=str(CAPTURES / f"voces-pagina-2-{label}.png"), animations="disabled")
    await dialog.get_by_role("button", name="Escuchar muestra: Valeria").click()
    await expect(dialog.get_by_role("button", name="Detener muestra: Valeria")).to_be_visible()
    await dialog.get_by_role("button", name="Escuchar muestra: Mateo").click()
    await expect(dialog.get_by_role("button", name="Escuchar muestra: Valeria")).to_be_visible()
    await dialog.get_by_role("button", name="Detener muestra: Mateo").click()
    await expect(dialog.get_by_text("Muestra no disponible")).to_be_attached()
    await dialog.get_by_role("button", name="Elegir voz: Valeria").click()
    await expect(dialog.get_by_role("button", name="Voz elegida: Valeria")).to_have_attribute("aria-pressed", "true")
    await dialog.get_by_role("button", name="Anterior", exact=True).click()
    await next_page.click()
    await expect(dialog.get_by_role("button", name="Voz elegida: Valeria")).to_be_visible()
    await dialog.get_by_role("button", name="Español", exact=True).click()
    await asyncio.wait_for(fixture.spanish_requested.wait(), 3)
    await dialog.get_by_label("Idioma", exact=True).select_option("fr")
    await expect(dialog.get_by_role("heading", name="Camille")).to_be_visible()
    await asyncio.sleep(0.35)
    await expect(dialog.get_by_role("heading", name="Camille")).to_be_visible()
    await expect(dialog.get_by_role("heading", name="Valeria")).to_have_count(0)
    await expect(dialog.get_by_text("Elegida: Valeria")).to_be_visible()
    await page.keyboard.press("Escape")
    await expect(page.get_by_role("button", name="Cambiar voz", exact=True)).to_be_focused()
    assert len(fixture.sample_gets) == 2 and fixture.profile["voiceId"] == "v-20"
    await page.reload()
    await expect(page.get_by_text("Valeria", exact=True)).to_be_visible()

    if label == "escritorio":
        await page.get_by_role("navigation", name="Pasos de configuración").get_by_role("button", name="Archivos").click()
        await page.locator('input[type="file"]').set_input_files({"name": "horario.txt", "mimeType": "text/plain", "buffer": b"Abrimos el martes."})
        add_button = page.get_by_role("button", name="Subir archivo")
        if await add_button.count():
            await add_button.click()
        await expect(page.get_by_text("horario.txt", exact=True)).to_be_visible()

    await page.get_by_role("button", name="Elegir número", exact=True).click()
    await expect(dialog.get_by_text("Estados Unidos (+1)", exact=False)).to_be_attached()
    await expect(dialog.get_by_role("heading", name="+1 (415) 555-0100")).to_be_visible()
    await next_page.click()
    await expect(dialog.get_by_text("Página 2", exact=True)).to_be_visible()
    await dialog.get_by_role("button", name="Anterior", exact=True).click()
    await expect(dialog.get_by_text("Página 1", exact=True)).to_be_visible()
    fixture.number_cursor_expired = True
    async with page.expect_response(lambda response: "numbers/search" in response.url and "cursor=" not in response.url):
        await dialog.get_by_role("button", name="Aplicar filtros").click()
    await next_page.click()
    await expect(dialog.get_by_role("alert")).to_contain_text("venció")
    fixture.number_cursor_expired = False
    await dialog.get_by_role("button", name="Volver a la primera página").click()
    await expect(dialog.get_by_role("heading", name="+1 (415) 555-0100")).to_be_visible()
    await dialog.get_by_role("button", name="Elegir número +1 (415) 555-0100").click()
    await expect(dialog.get_by_text("Cobro de VOZ hoy")).to_be_visible()
    await expect(dialog.get_by_text("Primera renovación estimada")).to_be_visible()
    await expect(dialog.get_by_text("Te faltan", exact=False)).to_be_visible()
    await expect(dialog.get_by_role("button", name="Confirmar adquisición")).to_be_disabled()
    await page.screenshot(path=str(CAPTURES / f"confirmacion-{label}.png"), animations="disabled")
    assert fixture.preview_starts == fixture.purchases == fixture.paid_attempts == 0
    await dialog.get_by_role("button", name="Volver al borrador").click()

    await page.get_by_role("button", name="Probar mi agente", exact=True).click()
    await expect(page.get_by_role("heading", name="Habla con tu borrador.")).to_be_focused()
    await page.get_by_role("button", name="Iniciar prueba web").click()
    await expect(page.get_by_text("Tu documento indica que abrimos el martes.", exact=False)).to_be_visible(timeout=15000)
    await page.get_by_role("button", name="Terminar prueba").click()
    assert fixture.preview_starts == 1 and fixture.purchases == 0
    assert fixture.preview_payload["voiceId"] == "v-20"
    assert "conversation_initiation_client_data" in fixture.provider_messages

    fixture.balance = 2000
    await page.reload()
    await page.get_by_role("button", name="Cambiar número", exact=True).click()
    await expect(dialog.get_by_text("Página 1", exact=True)).to_be_visible()
    await dialog.get_by_role("button", name="Elegir número +1 (415) 555-0100").click()
    await dialog.get_by_role("button", name="Confirmar adquisición").click()
    await expect(dialog.get_by_role("alert")).to_contain_text("ya no está disponible")
    await dialog.get_by_role("button", name="Volver a los números").click()
    await expect(dialog.get_by_text("Ya no disponible")).to_be_visible()
    await dialog.get_by_role("button", name="Elegir número +1 (415) 555-0101").click()
    await dialog.get_by_role("button", name="Confirmar adquisición").dispatch_event("click")
    await expect(dialog).not_to_be_visible()
    assert fixture.purchases == 1
    await expect(page.get_by_role("button", name="Ver números", exact=True)).to_be_visible()
    await context.close()
    print(f"{label}: catálogo, muestras, borrador, número, cotización y preview verificados con fixtures")


async def main():
    CAPTURES.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as playwright:
        endpoint = os.getenv("VOZ_LAB_CDP")
        browser = await playwright.chromium.connect_over_cdp(endpoint) if endpoint else await playwright.chromium.launch(executable_path=CHROME, headless=True,
                                                     args=["--use-fake-device-for-media-stream"])
        for label, viewport in VIEWPORTS.items():
            if "--candidate-only" not in sys.argv:
                await capture_before(browser, label, viewport)
            await exercise(browser, label, viewport)
        if not endpoint:
            await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
