"""Playwright verification against the compiled panel and disposable FastAPI database."""

import os
import re
import sys
import threading
import time
from pathlib import Path

import pytest
import respx
import uvicorn
from playwright.sync_api import expect, sync_playwright
from starlette.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "backend/tests")]
from test_platform import account, env  # noqa: F401
from voz.config import settings
from voz.main import app

ORIGIN = "http://127.0.0.1:3089"
OUT = Path(os.environ.get("VOZ_CAPTURE_DIR", ROOT / "docs/evidence/google-lab"))


@pytest.mark.parametrize(
    "label,width,height", [("escritorio", 1280, 900), ("movil", 390, 844)]
)
def test_google_workspace(label, width, height, env, monkeypatch):  # noqa: F811
    if env.kw["bind"].dialect.name != "postgresql":
        pytest.skip("Use the disposable PostgreSQL platform test database.")
    client = account()
    monkeypatch.setattr(settings(), "studio_workspace_lab", True)
    monkeypatch.setattr(settings(), "app_url", ORIGIN)
    app.mount(
        "/",
        StaticFiles(directory=ROOT / "frontend/.output/public", html=True),
        name="test-google-static",
    )
    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=3089, log_level="warning")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    OUT.mkdir(parents=True, exist_ok=True)
    try:
        for _ in range(150):
            if server.started:
                break
            time.sleep(0.05)
        assert server.started
        with respx.mock(assert_all_mocked=True) as upstream, sync_playwright() as pw:
            endpoint = os.getenv("VOZ_LAB_CDP")
            browser = (
                pw.chromium.connect_over_cdp(endpoint)
                if endpoint
                else pw.chromium.launch()
            )
            ctx = browser.new_context(viewport={"width": width, "height": height})
            ctx.add_cookies(
                [
                    {"name": k, "value": v, "url": ORIGIN}
                    for k, v in client.cookies.items()
                ]
            )
            ctx.route(
                re.compile(r"^https?://(?!127\.0\.0\.1:3089/)"), lambda r: r.abort()
            )
            page = ctx.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(ORIGIN + "/panel/")
            card = page.locator(".workspace-lab")
            page.get_by_role("button", name="Crear", exact=True).click()
            page.get_by_role("button", name="Recepción y agenda", exact=True).click()
            ref = card.get_by_label("Referencia", exact=True)
            expect(ref).to_be_visible()
            ref.fill("LAB-RECEPCION-" + label.upper())
            expect(card.get_by_label("Nombre ficticio")).to_have_value("Elena Prado")
            expect(card.locator("input:checked")).to_have_count(9)
            card.screenshot(path=OUT / f"configurar-{label}.png", animations="disabled")
            card.get_by_role("button", name="Guardar herramientas").click()
            card.get_by_role("button", name="Probar herramientas").click()
            # Capture hardware identity and track state only. Audio stays on the device.
            mic = page.locator(".local-mic")
            physical = label == "escritorio" and os.getenv("VOZ_LAB_PHYSICAL_CHROMIUM")
            mic_ctx = ctx
            if physical:
                physical_browser = pw.chromium.launch(
                    executable_path=physical,
                    args=[
                        "--disable-background-networking",
                        "--disable-component-update",
                    ],
                )
                mic_ctx = physical_browser.new_context(
                    permissions=["microphone"],
                    viewport={"width": width, "height": height},
                )
                mic_ctx.add_cookies(ctx.cookies())
                mic_page = mic_ctx.new_page()
                mic_page.goto(ORIGIN + "/panel/")
                mic_page.get_by_role("button", name="Probar", exact=True).click()
                mic = mic_page.locator(".local-mic")
            else:
                mic_ctx.grant_permissions(["microphone"], origin=ORIGIN)
                mic_page = page
            mic_page.evaluate("""() => {
                const original=navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
                navigator.mediaDevices.getUserMedia=async (constraints)=>{
                    const stream=await original(constraints);
                    window.labMicTracks=stream.getTracks();
                    return stream;
                };
            }""")
            mic.get_by_role("button", name="Probar solo mi micrófono").click()
            expect(mic).to_contain_text("entrada local abierta")
            tracks = mic_page.evaluate(
                "window.labMicTracks.map(t=>({device:t.label,state:t.readyState}))"
            )
            assert all(t["state"] == "live" for t in tracks)
            if physical:
                assert all("fake" not in t["device"].lower() for t in tracks)
            mic.screenshot(path=OUT / f"microfono-{label}.png", animations="disabled")
            mic.get_by_role("button", name="Terminar prueba local").click()
            assert mic_page.evaluate(
                "window.labMicTracks.every(t=>t.readyState==='ended')"
            )
            print(
                "Micrófono",
                label,
                "físico" if physical else "fixture",
                tracks,
                "pistas cerradas",
            )
            if physical:
                physical_browser.close()
            for tool, receipt in [
                ("Consultar horario", "Horario disponible"),
                ("Reservar sin invitados", "Reserva confirmada"),
                ("Anexar fila", "Fila anexada"),
                ("Editar resumen", "Resumen editado"),
                ("Preparar borrador", "Borrador sin enviar"),
                ("Consultar seguimiento", "Borrador sin enviar"),
                ("Crear ficha", "Ficha creada"),
                ("Buscar fichas", "Ficha creada"),
                ("Generar diapositiva", "Diapositiva creada"),
            ]:
                card.get_by_role("button", name=re.compile(tool)).click()
                preview = card.locator(".lab-review")
                expect(preview).to_contain_text("Datos simulados")
                expect(preview).to_contain_text("Por confirmar")
                if tool == "Reservar sin invitados":
                    expect(preview).to_contain_text("sin invitados ni notificaciones")
                    preview.screenshot(
                        path=OUT / f"aprobar-{label}.png", animations="disabled"
                    )
                preview.get_by_role("button", name="Confirmar operación").click()
                expect(preview.locator(".lab-result")).to_contain_text(receipt)
            card.get_by_text("Eventos del caso", exact=False).click()
            expect(card.locator("details li")).to_have_count(9)
            card.screenshot(path=OUT / f"resultados-{label}.png", animations="disabled")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.get_by_role("button", name="Activar", exact=True).click()
            expect(card).to_contain_text("modo de simulación")
            card.screenshot(path=OUT / f"activar-{label}.png", animations="disabled")
            card.get_by_role("button", name="Revisar configuración de Google").click()
            card.get_by_role("button", name="Editar herramientas").click()
            card.get_by_label("Entorno de ejecución").select_option("real")
            card.get_by_role("button", name="Guardar herramientas").click()
            card.get_by_role("button", name="Probar herramientas").click()
            expect(
                card.get_by_role("button", name=re.compile("Reservar sin invitados"))
            ).to_be_disabled()
            expect(card).to_contain_text("Falta un destino autorizado")
            assert len(upstream.calls) == 0
            assert not errors, errors
            ctx.close()
    finally:
        server.should_exit = True
        thread.join(8)
        app.router.routes.pop()
