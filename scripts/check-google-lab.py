"""Playwright verification against the compiled panel and disposable FastAPI database."""

import json
import os
import re
import sys
import threading
import time
from pathlib import Path

import httpx
import pytest
import respx
import uvicorn
from playwright.sync_api import expect, sync_playwright
from starlette.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "backend/tests")]
from test_platform import account, env  # noqa: F401
from voz.config import Settings, settings
from voz.db import Connection
from voz.google_lab import DRIVE, PREFIX
from voz.main import app
from voz.security import seal
from voz.workspaces import simulated_providers

ORIGIN = "http://127.0.0.1:3089"
OUT = Path(os.environ.get("VOZ_CAPTURE_DIR", ROOT / "docs/evidence/google-lab"))


@pytest.mark.parametrize(
    "label,width,height", [("escritorio", 1280, 900), ("movil", 390, 844)]
)
def test_google_workspace(label, width, height, env, monkeypatch):  # noqa: F811
    if env.kw["bind"].dialect.name != "postgresql":
        pytest.skip("Use the disposable PostgreSQL platform test database.")
    inventory_path = os.getenv("VOZ_LAB_INVENTORY")
    inventory = json.loads(Path(inventory_path).read_text()) if inventory_path else None
    fixture_folder = "carpeta-fixture"
    fixture_calendar = "fixture@group.calendar.google.com"
    if inventory:
        configured = Settings(_env_file=ROOT / "deploy/.env.acceptance")
        assert configured.acceptance_environment
        assert configured.acceptance_calendar_id == inventory["calendar"]["id"]
        assert configured.acceptance_google_folder == inventory["drive"]["id"]
        fixture_folder, fixture_calendar = (
            configured.acceptance_google_folder,
            configured.acceptance_calendar_id,
        )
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
            ref.fill(
                inventory["caso"] if inventory else "LAB-RECEPCION-" + label.upper()
            )
            if inventory:
                card.get_by_label("Inicio con zona horaria").fill(
                    inventory["calendar"]["inicio"]
                )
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
            if not physical:
                expect(mic.locator("meter")).to_be_visible()
                assert mic.locator("meter").evaluate("(m)=>m.value > 0")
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
                expect(preview).to_contain_text("Pendiente de confirmar")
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
            expect(card).to_contain_text("Bloqueado")
            card.screenshot(path=OUT / f"bloqueado-{label}.png", animations="disabled")
            assert len(upstream.calls) == 0
            monkeypatch.setitem(
                app.dependency_overrides, simulated_providers, lambda: True
            )
            # Exercise the real-adapter UI with intercepted HTTP in an isolated test workspace.
            wid = client.get("/api/v1/state").json()["workspaceId"]
            monkeypatch.setattr(settings(), "acceptance_environment", True)
            monkeypatch.setattr(settings(), "acceptance_google_workspace", wid)
            monkeypatch.setattr(settings(), "acceptance_google_folder", fixture_folder)
            monkeypatch.setattr(
                settings(),
                "acceptance_calendar_id",
                fixture_calendar,
            )
            with env() as db:
                db.add(
                    Connection(
                        workspace_id=wid,
                        provider="calendar",
                        scopes=PREFIX + "drive.file " + PREFIX + "calendar.freebusy",
                        expires=int(time.time()) + 3000,
                        tokens=seal({"access_token": "fixture"}),
                    )
                )
                db.commit()

            def busy_window(request):
                body = json.loads(request.content)
                assert body["items"] == [{"id": settings().acceptance_calendar_id}]
                return httpx.Response(
                    200,
                    json={
                        "calendars": {
                            settings().acceptance_calendar_id: {
                                "busy": [
                                    {"start": body["timeMin"], "end": body["timeMax"]}
                                ]
                            }
                        }
                    },
                )

            upstream.post("https://www.googleapis.com/calendar/v3/freeBusy").mock(
                side_effect=busy_window
            )
            upstream.get(DRIVE + "/" + fixture_folder).respond(
                200,
                json={
                    "id": fixture_folder,
                    "trashed": False,
                    "shared": False,
                    "mimeType": "application/vnd.google-apps.folder",
                },
            )
            lost = upstream.post(DRIVE).respond(503)

            def found(_request):
                payload = json.loads(lost.calls.last.request.content)
                return httpx.Response(
                    200,
                    json={
                        "files": [
                            {
                                **payload,
                                "id": "documento-fixture",
                                "shared": False,
                                "trashed": False,
                            }
                        ]
                    },
                )

            upstream.get(DRIVE).mock(side_effect=found)
            page.reload()
            page.get_by_role("button", name="Probar", exact=True).click()
            card.get_by_role("button", name=re.compile("Consultar horario")).click()
            preview = card.locator(".lab-review")
            preview.get_by_role("button", name="Confirmar operación").click()
            expect(preview).to_contain_text("Horario ocupado")
            expect(preview).to_contain_text("Proveedor simulado (fixture)")
            if inventory:
                assert settings().acceptance_calendar_id == inventory["calendar"]["id"]
                busy_call = upstream.calls.last
                body = json.loads(busy_call.request.content)
                assert (
                    body["timeMin"] == inventory["calendar"]["inicio"]
                    and body["timeMax"] == inventory["calendar"]["fin"]
                )
                (OUT / f"consulta-fixture-{label}.json").write_text(
                    json.dumps(
                        {
                            "origen": "Studio con sesión y proveedor de fixture",
                            "metodo": busy_call.request.method,
                            "ruta": busy_call.request.url.path,
                            "peticion": body,
                            "resultado": "Horario ocupado",
                        },
                        indent=2,
                        ensure_ascii=False,
                    )
                    + "\n"
                )
            preview.screenshot(
                path=OUT / f"consulta-fixture-{label}.png", animations="disabled"
            )
            card.get_by_role("button", name=re.compile("Crear ficha")).click()
            preview.get_by_role("button", name="Confirmar operación").click()
            expect(preview).to_contain_text("Resultado incierto")
            preview.get_by_role(
                "button", name="Buscar documento de esta operación"
            ).click()
            expect(preview).to_contain_text("Documento localizado · documento-fixture")
            expect(preview).to_contain_text("Proveedor simulado (fixture)")
            assert lost.call_count == 1
            preview.screenshot(
                path=OUT / f"fixture-conciliado-{label}.png", animations="disabled"
            )
            assert not errors, errors
            ctx.close()
    finally:
        server.should_exit = True
        thread.join(8)
        app.router.routes.pop()
