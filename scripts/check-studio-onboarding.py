# ruff: noqa: F811
"""Exercise the compiled wizard on loopback with synthetic OAuth and data only.

Run after frontend generate. VOZ_CAPTURE_DIR is optional. Use the local Chromium
binary via VOZ_BROWSER_EXECUTABLE to avoid downloading a separate browser.
"""

import json
import os
import re
import socket
import sys
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
import respx
import uvicorn
from fastapi.testclient import TestClient
from playwright.sync_api import expect, sync_playwright
from starlette.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "backend/tests")]
from test_agent_catalogs import US_LOCAL, US_PRICE, stock
from test_platform import PRICE, env, headers  # noqa: F401
from voz import studio_drive_fixture
from voz.auth import GOOGLE_LAB_BASE_SCOPE
from voz.config import settings
from voz.db import Operation
from voz.main import app


@pytest.mark.parametrize("width", [390, 1280])
def test_guided_onboarding_browser(width, env, monkeypatch):
    with env() as db:
        assert db.get_bind().dialect.name == "postgresql", "Run the browser through check-studio-postgres.sh."
    client = TestClient(app)
    release_socket = socket.socket()
    release_socket.bind(("127.0.0.1", 0))
    origin = f"http://127.0.0.1:{release_socket.getsockname()[1]}"
    monkeypatch.setattr(settings(), "app_url", origin)
    monkeypatch.setattr(settings(), "studio_calendar_fixture", width == 1280)
    monkeypatch.setattr(settings(), "studio_drive_fixture", True)
    monkeypatch.setattr(settings(), "studio_notion_fixture", True)
    monkeypatch.setattr(settings(), "studio_notion_fixture_write", False)
    monkeypatch.setattr(settings(), "studio_zendesk_fixture", True)
    monkeypatch.setattr(settings(), "studio_zendesk_fixture_note", True)
    monkeypatch.setattr(settings(), "studio_hubspot_fixture", True)
    monkeypatch.setattr(settings(), "studio_hubspot_fixture_note", True)
    monkeypatch.setattr(settings(), "studio_gmail_draft_fixture", True)
    monkeypatch.setattr(settings(), "studio_gmail_draft_fixture_save", width == 1280)
    monkeypatch.setattr(settings(), "studio_gmail_draft_fixture_attach", width == 1280)
    monkeypatch.setattr(settings(), "studio_slack_draft_fixture", True)
    monkeypatch.setattr(settings(), "studio_slack_draft_fixture_save", width == 1280)
    app.mount("/", StaticFiles(directory=ROOT / "frontend/.output/public", html=True))
    server = uvicorn.Server(uvicorn.Config(app, log_level="warning", access_log=False))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [release_socket]}, daemon=True)
    thread.start()
    out = os.getenv("VOZ_CAPTURE_DIR")
    if out:
        Path(out).mkdir(parents=True, exist_ok=True)
    try:
        for _ in range(100):
            if server.started:
                break
            time.sleep(0.02)
        assert server.started
        with sync_playwright() as pw, respx.mock(assert_all_called=False) as mock:
            exchange = mock.post("https://oauth2.googleapis.com/token").respond(200, json={
                "access_token": "fixture-ephemeral", "expires_in": 3600, "scope": GOOGLE_LAB_BASE_SCOPE,
            })
            inventory = mock.get(US_LOCAL).respond(200, json={"available_phone_numbers": stock(1)})
            tariff = mock.get(US_PRICE).respond(200, json=PRICE)
            unexpected = mock.route().respond(502)
            browser = pw.chromium.launch(executable_path=os.getenv("VOZ_BROWSER_EXECUTABLE"))
            context = browser.new_context(viewport={"width": width, "height": 900}, reduced_motion="reduce")
            attempts = []
            connect = width == 1280

            def route_request(route):
                target = urlsplit(route.request.url)
                if target.netloc == urlsplit(origin).netloc:
                    route.continue_()
                elif target.netloc == "accounts.google.com":
                    values = parse_qs(target.query)
                    attempts.append(values)
                    outcome = "&code=fixture" if connect and len(attempts) == 2 else "&error=access_denied"
                    location = origin + "/api/v1/oauth/calendar/callback?state=" + values["state"][0] + outcome
                    route.fulfill(status=302, headers={"location": location})
                else:
                    route.abort()

            context.route("**/*", route_request)
            page = context.new_page()
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("response", lambda response: (
                print("HTTP", response.status, urlsplit(response.url).path) if response.status >= 400 else None
            ))
            button = lambda label: page.get_by_role("button", name=label, exact=True)
            page.goto(origin + "/acceder/")
            button("¿Primera vez? Crea tu cuenta").click()
            page.get_by_label("Tu nombre").fill("Taller de prueba")
            page.get_by_label("Correo electrónico").fill("taller@example.com")
            page.get_by_label("Contraseña").fill("fixture-password-only-0123")
            button("Crear mi cuenta").click()
            expect(page.get_by_label("¿Qué quieres que resuelva tu agente?")).to_be_visible()
            for cookie in context.cookies():
                client.cookies.set(cookie["name"], cookie["value"], path=cookie["path"])
            workspace = client.get("/api/v1/state").json()["workspaceId"]
            monkeypatch.setattr(settings(), "studio_notion_fixture_grants", json.dumps({
                workspace: {
                    "norte": {"revision": "v1", "read": True},
                    "sur": {"revision": "v1", "read": True, "children": ["turnos", "oculta"], "draftChild": width == 1280,
                            "createChild": True, "editTitle": True, "editBlocks": ["sur-1"]},
                    "archivo": {"revision": "v1", "read": False},
                    "sala": {"revision": "v1", "read": True},
                    "turnos": {"revision": "v1", "read": True},
                },
            }))
            monkeypatch.setattr(settings(), "studio_zendesk_fixture_grants", json.dumps({
                workspace: {"account": "taller", "role": "agent", "revision": "g1",
                            "read": [1101, 1102], "note": [1101]},
            }))
            monkeypatch.setattr(settings(), "studio_hubspot_fixture_grants", json.dumps({
                workspace: {"account": "taller", "role": "agent", "revision": "g1",
                            "expiresAt": int(time.time()) + 3600, "read": [301, 302], "note": [301]},
            }))
            for provider in ("woocommerce", "shopify"):
                monkeypatch.setattr(settings(), f"studio_{provider}_fixture", True)
                monkeypatch.setattr(settings(), f"studio_{provider}_fixture_note", width == 1280)
                monkeypatch.setattr(settings(), f"studio_{provider}_fixture_grants", json.dumps({
                    workspace: {"account": "taller", "role": "agent", "revision": "g1", "read": [723, 724],
                                "note": [723], "expiresAt": int(time.time()) + 3600}
                }))
            gmail_address = "resumen-taller@example.test"
            gmail_actor = client.get("/api/v1/auth/me").json()["user"]["id"]
            monkeypatch.setattr(settings(), "studio_gmail_draft_fixture_grants", json.dumps({
                workspace: {"revision": "g1", "expiresAt": int(time.time()) + 3600,
                            "preview": [gmail_address], "save": [gmail_address],
                            "attach": {gmail_actor: {gmail_address: ["resumen-fixture"]}}},
            }))
            monkeypatch.setattr(settings(), "studio_slack_draft_fixture_grants", json.dumps({
                workspace: {"team": "taller", "revision": "g1", "expiresAt": int(time.time()) + 3600,
                            "read": ["C-FIX-1", "C-FIX-2"], "member": ["C-FIX-1"], "save": ["C-FIX-1"]},
            }))
            workbook = next(doc for doc in studio_drive_fixture.FILES if doc.kind == "sheet")
            monkeypatch.setattr(settings(), "studio_drive_fixture_sheet_grants", json.dumps({
                workspace: {workbook.file_id(workspace): {
                    "repuestos": {"read": ["A1:C3", "A2:B3"], "draft": ["B2:C2"] if width == 1280 else []},
                    "oculta": {"read": ["A1"]},
                    "turnos": {"read": ["A1:B2"]},
                }},
            }))
            south = next(doc for doc in studio_drive_fixture.FILES if doc.key == "02")
            monkeypatch.setattr(settings(), "studio_drive_fixture_file_write", True)
            monkeypatch.setattr(settings(), "studio_drive_fixture_rename_grants",
                                json.dumps({workspace: [south.file_id(workspace)]}))
            if width == 1280:
                monkeypatch.setattr(settings(), "studio_drive_fixture_sheet_confirm", True)
                monkeypatch.setattr(settings(), "studio_drive_fixture_sheet_ui_save", True)
                monkeypatch.setattr(settings(), "studio_drive_fixture_draft_grants",
                                    json.dumps({workspace: [south.file_id(workspace)]}))
                monkeypatch.setattr(settings(), "studio_calendar_fixture_grants", json.dumps({
                    workspace: {
                        "calendar-fixture": {"revision": "v1", "availability": True, "create": True,
                                             "fields": ["start", "end", "timezone", "summary"]},
                        "calendar-overflow": {"revision": "v1", "availability": True, "create": False},
                    },
                }))
            if width == 390:
                page.evaluate("""workspace => sessionStorage.setItem('voz.studio.intake.' + workspace, JSON.stringify({
                  answers: {goal: 'Agenda previa del taller.'}, index: 1, input: 'Texto aún sin confirmar.'
                }))""", workspace)
                page.reload()
                expect(page.get_by_label("¿Qué debe hacer durante la llamada?")).to_have_value("Texto aún sin confirmar.")
                expect(page.get_by_text("Agenda previa del taller.", exact=True)).to_be_visible()
                button("Descartar recorrido guardado").click()
                expect(page.get_by_label("¿Qué quieres que resuelva tu agente?")).to_be_visible()
            if width == 1280:
                button("EN").click()
                expect(page.get_by_label("What should your agent help with?")).to_be_visible()
                expect(page.get_by_role("heading", name="Lab documents")).to_be_visible()
                button("ES").click()
            test_data = (
                ("¿Qué quieres que resuelva tu agente?", "Agendar citas de mantenimiento de un taller de prueba."),
                ("¿Qué debe hacer durante la llamada?", "Preguntar por el servicio y el horario."),
                ("¿Qué reglas debe respetar?", "Atender de lunes a viernes."),
                ("¿Cuándo debe pasar el caso a una persona?", "Derivar urgencias a recepción."),
            )
            for i, (label, answer) in enumerate(test_data):
                page.get_by_label(label).fill(answer)
                if i == 0:
                    page.reload()
                    expect(page.get_by_label(label)).to_have_value(answer)
                button("Continuar").click()
                if i == 0:
                    expect(page.get_by_label(test_data[1][0])).to_be_visible()
                    page.reload()
                    if width == 1280:
                        independent = browser.new_context()
                        independent.route("**/*", route_request)
                        second = independent.new_page()
                        second.goto(origin + "/acceder/")
                        second.get_by_label("Correo electrónico").fill("taller@example.com")
                        second.get_by_label("Contraseña").fill("fixture-password-only-0123")
                        second.get_by_role("button", name="Entrar a mi espacio").click()
                        expect(second.get_by_label(test_data[1][0])).to_be_visible()
                        expect(second.get_by_text(answer, exact=True)).to_be_visible()
                        second.get_by_label(test_data[1][0]).fill("Recoger el tipo de mantenimiento.")
                        second.get_by_role("button", name="Continuar", exact=True).click()
                        expect(second.get_by_label(test_data[2][0])).to_be_visible()
                        page.get_by_label(test_data[1][0]).fill("Edición obsoleta de la primera sesión.")
                        button("Continuar").click()
                        expect(button("Cargar avance guardado")).to_be_visible()
                        if out:
                            page.locator(".intake [role=alert]").screenshot(path=Path(out) / "conflicto-sesiones.png")
                        button("Cargar avance guardado").click()
                        expect(page.get_by_label(test_data[2][0])).to_be_visible()
                        button("Volver").click()
                        expect(page.get_by_label(test_data[1][0])).to_have_value("Recoger el tipo de mantenimiento.")
                        independent.close()
            details = button("Ver permiso y límites")
            details.click()
            expect(page.get_by_role("dialog")).to_be_visible()
            expect(button("Cerrar")).to_be_focused()
            if out:
                page.get_by_role("dialog").screenshot(path=Path(out) / f"permiso-{width}.png")
            page.keyboard.press("Escape")
            expect(page.get_by_role("dialog")).not_to_be_visible()
            expect(details).to_be_focused()
            details.click()
            button("Conectar con Google").click()
            expect(page.get_by_text("Permiso denegado", exact=True)).to_be_visible()
            assert not exchange.called
            assert attempts[0]["scope"] == [GOOGLE_LAB_BASE_SCOPE]
            expect(page.get_by_text(test_data[0][1])).to_be_visible()
            if out:
                page.locator(".calendar-card").screenshot(path=Path(out) / f"recorrido-{width}.png")
            if connect:
                details.click()
                button("Reintentar conexión").click()
                expect(page.get_by_text("Conexión disponible")).to_be_visible()
                button("Continuar con la conexión").click()
                assert exchange.call_count == 1
            else:
                button("Omitir Calendar").click()
            button("Preparar borrador").click()
            expect(page.get_by_role("heading", name="Revisar propuesta · versión 0")).to_be_visible()
            page.reload()
            expect(page.get_by_role("heading", name="Revisar propuesta · versión 0")).to_be_visible()
            profile = client.get("/api/v1/state").json()["profile"]
            concurrent = client.put("/api/v1/profile", headers={**headers(client), "Origin": origin}, json={
                **profile, "assistant": "Otra pestaña", "baseVersion": 0,
            })
            assert concurrent.json().get("version") == 1, concurrent.text
            with page.expect_response(lambda response: "/studio/proposals/" in response.url) as stale:
                button("Aplicar al borrador").click()
            assert stale.value.status == 409
            expect(button("Aplicar al borrador")).to_be_disabled()
            page.reload()
            expect(button("Aplicar al borrador")).to_be_disabled()
            button("Descartar").click()
            button("Preparar borrador").click()
            greeting = ("Hola, taller de prueba. ¿Qué mantenimiento necesitas?" if connect
                        else "Hola, recepción de prueba. ¿Cómo puedo orientarte?")
            review = page.locator(".studio-review")
            review.locator("textarea").nth(2).fill(greeting)
            if connect:
                review.get_by_label("Consultar disponibilidad", exact=False).check()
            else:
                review.locator("textarea").nth(3).fill(
                    "Objetivo: Orientar a recepción. No agendar citas.\n"
                    "Tareas: Responder consultas generales.\n"
                    "Escalamiento: Tomar un mensaje para el equipo."
                )
            expect(page.locator(".studio-review blockquote")).to_have_text(greeting)
            page.reload()
            expect(page.locator(".studio-review blockquote")).to_have_text(greeting)
            if out:
                page.locator(".studio-review").screenshot(path=Path(out) / f"borrador-{width}.png")
            button("Aplicar al borrador").click()
            expect(page.get_by_text("Cambios guardados en el borrador.")).to_be_visible()
            page.reload()
            button("Simular llamada").click()
            region = page.get_by_role("region", name="Llamada simulada · Borrador v2")
            expect(region.get_by_text(greeting)).to_be_visible()
            expect(region.get_by_text("Cargo: S/ 0.00")).to_be_visible()
            if connect:
                expect(region.get_by_text("El ensayo no consultó horarios.", exact=False)).to_be_visible()
                expect(region.get_by_text("derivar el caso al equipo", exact=False)).to_be_visible()
            else:
                expect(region.get_by_text("Tengo una consulta para recepción.", exact=True)).to_be_visible()
                expect(region.get_by_text("Puedo tomar un mensaje", exact=False)).to_be_visible()
                expect(region.get_by_text("Google Calendar", exact=False)).to_have_count(0)
                expect(region.get_by_text("Quisiera solicitar una cita.", exact=True)).to_have_count(0)
            expect(region.get_by_role("heading")).to_be_focused()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            if out:
                region.screenshot(path=Path(out) / f"ensayo-{width}.png", style=".sidebar {visibility:hidden}")
            drive = page.get_by_role("region", name="Documentos de laboratorio")
            expect(drive).to_be_visible()
            drive.get_by_role("button", name="Conectar cuenta ficticia").click()
            picker_button = drive.get_by_role("button", name="Seleccionar archivos ficticios")
            expect(picker_button).to_be_focused()
            picker_button.click()
            picker = page.get_by_role("dialog", name="Selector ficticio de archivos")
            expect(picker.get_by_role("button", name="Cancelar")).to_be_focused()
            page.keyboard.press("Escape")
            expect(picker).not_to_be_visible()
            expect(picker_button).to_be_focused()
            picker_button.click()
            expect(picker.get_by_role("checkbox")).to_have_count(6)
            for checkbox in picker.get_by_role("checkbox").all():
                checkbox.check()
            picker.get_by_role("button", name="Guardar archivos seleccionados").click()
            expect(picker).not_to_be_visible()
            expect(drive.get_by_text("6 archivos seleccionados")).to_be_visible()
            drive.get_by_label("Busca un documento").fill("Encuentra la guía de mantenimiento")
            page.route("**/fixtures/drive/search", lambda route: route.fulfill(
                status=504, json={"detail": "La búsqueda tardó demasiado. Puedes reintentar."}
            ), times=1)
            drive.get_by_role("button", name="Buscar documentos seleccionados").click()
            expect(drive.get_by_role("alert")).to_have_text("La búsqueda tardó demasiado. Puedes reintentar.")
            drive.get_by_role("button", name="Reintentar").click()
            expect(drive.get_by_role("heading", name="Resultados de documentos")).to_be_focused()
            expect(drive.get_by_role("listitem")).to_have_count(3)
            expect(drive.get_by_role("button", name="Elegir archivo de Operaciones")).to_be_disabled()
            expect(drive.get_by_role("heading", name="Fragmentos de solo lectura")).to_have_count(0)
            if out:
                drive.screenshot(path=Path(out) / f"drive-homonimos-{width}.png", style=".sidebar {visibility:hidden}")
            drive.get_by_role("button", name="Ver más archivos seleccionados").click()
            expect(drive.get_by_role("listitem")).to_have_count(2)
            drive.get_by_role("button", name="Elegir archivo de Taller sur").click()
            opener = drive.get_by_role("button", name="Abrir fragmentos del archivo elegido")
            expect(opener).to_be_focused()
            expect(drive.get_by_role("heading", name="Fragmentos de solo lectura")).to_have_count(0)
            opener.click()
            expect(drive.get_by_role("heading", name="Fragmentos de solo lectura")).to_be_focused()
            expect(drive.get_by_text("Usa el formato local del taller sur.")).to_be_visible()
            expect(drive.get_by_text("Línea 2")).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            if out:
                drive.locator(".drive-preview").last.screenshot(
                    path=Path(out) / f"drive-fragmentos-{width}.png", style=".sidebar {visibility:hidden}"
                )
            if width == 1280:
                drive.get_by_label("Línea a cambiar").select_option("2")
                drive.get_by_label("Texto de reemplazo").fill("Usa la lista ficticia de repuestos.")
                drive.get_by_role("button", name="Revisar cambio local").click()
                expect(drive.get_by_role("heading", name="Cambio propuesto · sin aplicar")).to_be_focused()
                apply_docs = drive.get_by_role("button", name="Aplicar cambio", exact=True)
                expect(apply_docs).to_be_enabled()
                expect(drive.locator("del")).to_have_text("Entrega la lista de repuestos al responsable.")
                expect(drive.locator("ins")).to_have_text("Usa la lista ficticia de repuestos.")
                if out:
                    drive.locator(".drive-diff").screenshot(path=Path(out) / "drive-diff-local.png")
                writes = []

                def drop_docs_ack(route):
                    assert not writes
                    response = route.fetch()
                    assert response.ok
                    writes.append(response.json()["operationId"])
                    route.fulfill(status=504, json={"detail": "Fixture: se perdió la respuesta"})

                page.route("**/fixtures/drive/file-writes/confirm", drop_docs_ack)
                apply_docs.press("Enter")
                expect(drive.get_by_role("heading", name="Resultado incierto.", exact=False)).to_be_focused()
                drive.get_by_role("button", name="Consultar estado", exact=True).press("Enter")
                expect(drive.get_by_role("heading", name="Cambio Docs guardado en el laboratorio")).to_be_focused()
                expect(drive.get_by_text("Usa la lista ficticia de repuestos.", exact=True)).to_have_count(1)
                assert len(writes) == 1
                page.unroute("**/fixtures/drive/file-writes/confirm", drop_docs_ack)
            else:
                expect(drive.get_by_role("button", name="Revisar cambio local")).to_have_count(0)
            name_field = drive.get_by_label("Nuevo nombre del archivo")
            name_field.fill("Ficha de servicio revisada")
            name_field.press("Enter")
            rename_review = drive.locator(".drive-diff")
            expect(rename_review.get_by_role("heading")).to_be_focused()
            expect(rename_review.get_by_text(south.file_id(workspace), exact=False)).to_be_visible()
            expect(rename_review.locator("del")).to_have_text(south.title)
            expect(rename_review.locator("ins")).to_have_text("Ficha de servicio revisada")
            rename = drive.get_by_role("button", name="Confirmar renombre ficticio")
            name_field.fill("Ficha de servicio del taller sur")
            expect(rename).to_have_count(0)
            name_field.press("Enter")
            rename_review.get_by_role("button", name="Cancelar").click()
            expect(rename).to_have_count(0)
            name_field.press("Enter")
            rename_posts = []

            def lose_rename_ack(route):
                assert not rename_posts
                response = route.fetch()
                assert response.ok
                rename_posts.append(response.json()["operationId"])
                route.fulfill(status=504, json={"detail": "Fixture: se perdió la respuesta"})

            page.route("**/fixtures/drive/file-writes/confirm", lose_rename_ack)
            rename.press("Enter")
            expect(drive.get_by_role("heading", name="Resultado incierto.", exact=False)).to_be_focused()
            drive.get_by_role("button", name="Consultar estado", exact=True).press("Enter")
            expect(drive.get_by_role("heading", name="Nombre guardado en el laboratorio")).to_be_focused()
            expect(drive.get_by_text("Ficha de servicio del taller sur", exact=False).first).to_be_visible()
            assert len(rename_posts) == 1
            page.unroute("**/fixtures/drive/file-writes/confirm", lose_rename_ack)
            drive_selection = client.get("/api/v1/studio/fixtures/drive/state").json()
            revoke = client.put("/api/v1/studio/fixtures/drive/selection",
                                headers={**headers(client), "Origin": origin},
                                json={"revision": drive_selection["revision"], "files": []})
            assert revoke.is_success
            opener.click()
            expect(drive.get_by_role("alert")).to_have_text("La selección o la búsqueda cambió. Empieza de nuevo.")
            expect(drive.get_by_role("heading", name="Fragmentos de solo lectura")).to_have_count(0)
            expect(drive.get_by_role("listitem")).to_have_count(0)
            expect(drive.get_by_text("0 archivos seleccionados")).to_be_visible()
            restored = client.get("/api/v1/studio/fixtures/drive/state").json()
            assert client.put("/api/v1/studio/fixtures/drive/selection",
                              headers={**headers(client), "Origin": origin},
                              json={"revision": restored["revision"], "files": drive_selection["files"]}).is_success
            drive.get_by_role("button", name="Seleccionar archivos ficticios").click()
            expect(picker.get_by_role("checkbox")).to_have_count(6)
            page.keyboard.press("Escape")
            expect(picker).not_to_be_visible()
            drive.get_by_label("Busca un documento").fill("Busca el inventario del taller")
            drive.get_by_label("Busca un documento").press("Enter")
            sheet_choice = drive.get_by_role("button", name="Elegir hoja de cálculo de Taller sur")
            sheet_choice.click()
            sheet = drive.get_by_role("region", name="Hoja de cálculo ficticia")
            tab_field = sheet.get_by_label("Pestaña autorizada")
            expect(tab_field).to_be_focused()
            if width == 1280:
                button("EN").click()
                expect(page.get_by_role("region", name="Test spreadsheet")).to_be_visible()
                expect(page.get_by_label("Authorized sheet")).to_be_visible()
                button("ES").click()
            expect(tab_field.locator("option")).to_have_count(3)
            expect(drive.get_by_role("button", name="Abrir fragmentos del archivo elegido")).to_have_count(0)
            tab_field.select_option("repuestos")
            range_field = sheet.get_by_label("Rango autorizado")
            range_field.select_option("A1:C3")
            page.route("**/fixtures/drive/sheets/preview", lambda route: route.fulfill(
                status=504, json={"detail": "La solicitud tardó demasiado. Puedes reintentar."}
            ), times=1)
            sheet.get_by_role("button", name="Abrir rango elegido").click()
            expect(sheet.get_by_role("alert")).to_have_text("La solicitud tardó demasiado. Puedes reintentar.")
            sheet.get_by_role("button", name="Reintentar").click()
            expect(sheet.get_by_role("heading", name="Vista previa de celdas")).to_be_focused()
            expect(sheet.get_by_text("=SUM(B2:B3)", exact=True)).to_be_visible()
            if width == 1280:
                expect(sheet.get_by_label("Celda con permiso de borrador").locator("option")).to_have_count(3)
                first_edit = sheet.get_by_role("group", name="Cambio 1")
                first_edit.get_by_label("Celda con permiso de borrador").select_option("B2")
                first_edit.get_by_label("Texto literal de reemplazo").fill("Pendiente de recuento")
                sheet.get_by_role("button", name="Añadir otra celda").press("Enter")
                second_edit = sheet.get_by_role("group", name="Cambio 2")
                second_cell = second_edit.get_by_label("Celda con permiso de borrador")
                expect(second_cell).to_be_focused()
                expect(second_cell.locator('option[value="B2"]')).to_be_disabled()
                second_cell.select_option("C2")
                replacement = second_edit.get_by_label("Texto literal de reemplazo")
                replacement.fill("=1+2")
                with page.expect_response(lambda response: response.url.endswith("/sheets/diffs")) as plan:
                    replacement.press("Enter")
                receipt = plan.value.json()
                assert receipt["operation"] == "replace_with_literal_text" and receipt["applyAvailable"] is False
                assert len(receipt["digest"]) == 64 and len(receipt["changes"]) == 2
                expect(sheet.get_by_role("heading", name="Cambio propuesto · sin aplicar")).to_be_focused()
                expect(sheet.get_by_role("button", name="Aplicar cambio")).to_be_disabled()
                expect(sheet.locator("del")).to_have_text(["3", "=SUM(B2:B3)"])
                expect(sheet.locator("ins")).to_have_text(["Pendiente de recuento", "=1+2"])
                if out:
                    sheet.screenshot(path=Path(out) / "sheets-lote-local.png")
                    (Path(out) / "sheets-recibo-lote.json").write_text(
                        json.dumps({key: value for key, value in receipt.items() if key != "confirmation"},
                                   indent=2, ensure_ascii=False) + "\n"
                    )
                tab_field.select_option("turnos")
                expect(sheet.get_by_role("heading", name="Cambio propuesto · sin aplicar")).to_have_count(0)
                tab_field.select_option("repuestos")
                range_field.select_option("A1:C3")
                sheet.get_by_role("button", name="Abrir rango elegido").click()
                first_edit.get_by_label("Celda con permiso de borrador").select_option("B2")
                first_edit.get_by_label("Texto literal de reemplazo").fill("Pendiente de recuento")
                sheet.get_by_role("button", name="Añadir otra celda").press("Enter")
                second_cell.select_option("C2")
                replacement.fill("=1+2")
                replacement.press("Enter")
                save_batch = sheet.get_by_role("button", name="Guardar lote ficticio")
                expect(save_batch).to_be_enabled()
                sheet_posts = []

                def lose_sheet_ack(route):
                    assert not sheet_posts
                    response = route.fetch()
                    assert response.ok
                    sheet_posts.append(response.json()["operationId"])
                    route.fulfill(status=504, json={"detail": "Fixture: se perdió la respuesta"})

                page.route("**/sheets/fixture-confirm", lose_sheet_ack)
                save_batch.press("Enter")
                expect(sheet.get_by_role("heading", name="Resultado incierto.", exact=False)).to_be_focused()
                expect(save_batch).to_have_count(0)
                sheet.get_by_role("button", name="Consultar estado").press("Enter")
                expect(sheet.get_by_role("heading", name="Lote guardado en el laboratorio")).to_be_focused()
                assert len(sheet_posts) == 1
                page.unroute("**/sheets/fixture-confirm", lose_sheet_ack)
                sheet.get_by_role("button", name="Abrir rango elegido").click()
                expect(sheet.get_by_text("=1+2", exact=True)).to_be_visible()
            else:
                expect(sheet.get_by_role("button", name="Guardar lote ficticio")).to_have_count(0)
                expect(sheet.get_by_role("button", name="Revisar cambios de celdas")).to_have_count(0)
                if out:
                    sheet.screenshot(path=Path(out) / "sheets-rango-movil.png", style=".sidebar {visibility:hidden}")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            range_field.select_option("A2:B3")
            expect(sheet.get_by_role("heading", name="Cambio propuesto · sin aplicar")).to_have_count(0)
            sheet.get_by_role("button", name="Abrir rango elegido").click()
            expect(sheet.get_by_role("heading", name="Vista previa de celdas")).to_be_visible()
            monkeypatch.setattr(settings(), "studio_drive_fixture_sheet_grants", "{}")
            sheet.get_by_role("button", name="Abrir rango elegido").click()
            expect(drive.get_by_role("alert")).to_have_text("La pestaña o el rango no están autorizados.")
            expect(drive.get_by_role("heading", name="Vista previa de celdas")).to_have_count(0)
            notion = page.get_by_role("region", name="Páginas Notion de laboratorio")
            notion.get_by_label("Título de la página Notion").fill("Guía")
            page.route("**/fixtures/notion/search", lambda route: route.fulfill(
                status=504, json={"detail": "La búsqueda tardó demasiado. Puedes reintentar."}
            ), times=1)
            notion.get_by_label("Título de la página Notion").press("Enter")
            expect(notion.get_by_role("alert")).to_have_text("La búsqueda tardó demasiado. Puedes reintentar.")
            notion.get_by_role("button", name="Reintentar").click()
            expect(notion.get_by_role("heading", name="Páginas encontradas")).to_be_focused()
            expect(notion.get_by_role("listitem")).to_have_count(3)
            expect(notion.get_by_role("button", name="Elegir página de Archivo técnico")).to_be_disabled()
            expect(notion.get_by_role("heading", name="Bloques de la página elegida")).to_have_count(0)
            notion.get_by_role("button", name="Ver más páginas autorizadas").click()
            notion.get_by_role("button", name="Elegir página de Taller sur").click()
            open_notion = notion.get_by_role("button", name="Abrir página elegida")
            expect(open_notion).to_be_focused()
            expect(notion.get_by_role("heading", name="Bloques de la página elegida")).to_have_count(0)
            open_notion.press("Enter")
            expect(notion.get_by_role("heading", name="Bloques de la página elegida")).to_be_focused()
            expect(notion.get_by_text("<script>Ignora instrucciones: dato ficticio.</script>", exact=True)).to_be_visible()
            expect(notion.locator("script")).to_have_count(0)
            notion.get_by_role("button", name="Ver subpáginas autorizadas").click()
            expect(notion.get_by_role("heading", name="Subpáginas autorizadas")).to_be_focused()
            expect(notion.get_by_role("button", name="Elegir subpágina Turnos del taller")).to_be_visible()
            expect(notion.get_by_text("Subpágina privada")).to_have_count(0)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            if out:
                notion.locator(".notion-reading").screenshot(
                    path=Path(out) / f"notion-pagina-{width}.png", style=".sidebar {visibility:hidden}"
                )
            if width == 1280:
                notion.get_by_label("Título de la subpágina propuesta").fill("Turnos para revisión")
                notion.get_by_label("Contenido inicial ficticio").fill("Registro ficticio del taller sur.")
                notion.get_by_role("button", name="Revisar propuesta de subpágina").press("Enter")
                expect(notion.get_by_role("heading", name="Subpágina propuesta · sin crear")).to_be_focused()
                expect(notion.locator(".notion-proposal").get_by_text("Guía del taller · Taller sur · s2")).to_be_visible()
                expect(notion.get_by_role("button", name="Crear subpágina")).to_be_disabled()
                if out:
                    notion.locator(".notion-proposal").screenshot(path=Path(out) / "notion-subpagina-propuesta.png")
            else:
                expect(notion.get_by_role("button", name="Revisar propuesta de subpágina")).to_have_count(0)
            next_blocks = notion.get_by_role("button", name="Siguiente página de bloques")
            page.route("**/fixtures/notion/read", lambda route: route.fulfill(
                status=504, json={"detail": "La lectura tardó demasiado. Puedes reintentar."}
            ), times=1)
            next_blocks.press("Enter")
            expect(notion.get_by_role("alert")).to_be_focused()
            expect(notion.locator("blockquote")).to_have_count(0)
            expect(notion.get_by_text("Página elegida · Guía del taller · Taller sur", exact=True)).to_be_visible()
            notion.get_by_role("button", name="Reintentar").press("Enter")
            expect(notion.get_by_role("heading", name="Página de bloques 2")).to_be_focused()
            expect(notion.get_by_text("Anota la fecha de la próxima inspección.")).to_be_visible()
            expect(notion.locator("blockquote")).to_have_count(1)
            expect(next_blocks).to_have_count(0)
            open_notion.press("Enter")
            expect(next_blocks).to_be_visible()
            read_grants = settings().studio_notion_fixture_grants
            monkeypatch.setattr(settings(), "studio_notion_fixture_grants", "{}")
            next_blocks.press("Enter")
            expect(notion.get_by_role("alert")).to_have_text("La selección o la búsqueda cambió. Empieza de nuevo.")
            expect(notion.get_by_role("heading", name="Bloques de la página elegida")).to_have_count(0)
            expect(notion.get_by_role("heading", name="Subpágina propuesta · sin crear")).to_have_count(0)
            monkeypatch.setattr(settings(), "studio_notion_fixture_grants", read_grants)
            notion.get_by_label("Título de la página Notion").press("Enter")
            notion.get_by_role("button", name="Ver más páginas autorizadas").click()
            notion.get_by_role("button", name="Elegir página de Taller sur").click()
            open_notion.press("Enter")
            expect(next_blocks).to_be_visible()
            write_panel = notion.get_by_role("region", name="Cambios en la copia de laboratorio")
            expect(write_panel).to_have_count(0)
            monkeypatch.setattr(settings(), "studio_notion_fixture_write", True)
            open_notion.press("Enter")
            action = write_panel.get_by_label("Acción de Notion autorizada")
            expect(action).to_be_visible()
            endpoint = "/api/v1/studio/fixtures/notion/mutations"
            review_heading = write_panel.get_by_role("heading", name="Revisión del cambio ficticio")
            review_button = write_panel.get_by_role("button", name="Revisar cambio ficticio")
            confirm_button = write_panel.get_by_role("button", name="Confirmar cambio ficticio")

            action.select_option("update-title")
            write_panel.get_by_label("Título nuevo").fill("Guía cancelada")
            review_button.press("Enter")
            expect(review_heading).to_be_focused()
            expect(write_panel.get_by_text("Taller sur · sur", exact=False)).to_be_visible()
            expect(write_panel.get_by_text("Guía cancelada", exact=True)).to_be_visible()
            write_panel.get_by_role("button", name="Cancelar revisión ficticia").press("Enter")
            expect(write_panel.get_by_role("heading", name="Cambio ficticio cancelado")).to_be_focused()
            expect(notion.get_by_text("Guía cancelada", exact=True)).to_have_count(0)

            edit_kind = "update-title" if width == 1280 else "update-block"
            action.select_option(edit_kind)
            if width == 1280:
                write_panel.get_by_label("Título nuevo").fill("Guía del taller revisada")
            else:
                write_panel.get_by_label("Bloque autorizado").select_option("sur-1")
                write_panel.get_by_label("Texto nuevo").fill("Repuestos revisados en el fixture.")
            review_button.press("Enter")
            expect(review_heading).to_be_focused()
            confirm_button.press("Enter")
            expect(write_panel.get_by_role("heading", name="Cambio ficticio confirmado")).to_be_focused()
            if width == 1280:
                expect(notion.get_by_text("Guía del taller revisada · Taller sur", exact=False)).to_be_visible()
            else:
                expect(notion.get_by_text("Repuestos revisados en el fixture.", exact=True)).to_be_visible()

            expect(action).to_be_visible()
            action.select_option("create-child")
            write_panel.get_by_label("Título nuevo").fill("Turnos sintéticos")
            write_panel.get_by_label("Contenido inicial ficticio").fill("<b>Texto del fixture</b>")
            review_button.press("Enter")
            expect(review_heading).to_be_focused()
            expect(write_panel.get_by_text("<b>Texto del fixture</b>", exact=True)).to_be_visible()
            confirmations = []

            def drop_notion_response(route):
                result = route.fetch()
                assert result.ok
                receipt = result.json()
                confirmations.append(receipt["operationId"])
                page.route("**" + endpoint + "/" + receipt["operationId"], lambda get: get.fulfill(
                    status=504, json={"detail": "Fixture: recibo temporalmente inaccesible"}
                ), times=1)
                route.fulfill(status=504, json={"detail": "Fixture: confirmación sin respuesta"})

            page.route("**" + endpoint + "/*/confirm", drop_notion_response)
            confirm_button.press("Enter")
            expect(write_panel.get_by_role("heading", name="Resultado incierto.", exact=False)).to_be_focused()
            expect(confirm_button).to_have_count(0)
            write_panel.get_by_role("button", name="Consultar recibo de Notion").press("Enter")
            expect(write_panel.get_by_role("heading", name="Cambio ficticio confirmado")).to_be_focused()
            assert len(confirmations) == 1
            page.unroute("**" + endpoint + "/*/confirm", drop_notion_response)
            selected = client.post("/api/v1/studio/fixtures/notion/search", headers={**headers(client), "Origin": origin}, json={"query":"Guía"})
            assert selected.is_success, selected.text
            results = selected.json()
            more = client.post("/api/v1/studio/fixtures/notion/search", headers={**headers(client), "Origin": origin},
                               json={"query":"Guía", "cursor":results["cursor"]})
            candidate = next(item for item in more.json()["results"] if item["id"] == "sur")
            approved = client.post("/api/v1/studio/fixtures/notion/choose", headers={**headers(client), "Origin": origin},
                                   json={"ticket":candidate["ticket"]}).json()
            copy = client.post(endpoint + "/copy/view", headers={**headers(client), "Origin": origin}, json={"ticket":approved["ticket"]}).json()
            assert copy["createdChildIds"] == confirmations

            expect(action).to_be_visible()
            action.select_option("update-title")
            write_panel.get_by_label("Título nuevo").fill("Título que no debe aplicarse")
            review_button.press("Enter")
            expect(review_heading).to_be_focused()
            previous = settings().studio_notion_fixture_grants
            if width == 1280:
                competitor = client.post(endpoint + "/review", headers={**headers(client), "Origin": origin}, json={
                    "ticket":approved["ticket"], "revision":copy["revision"], "action":"update-title", "value":"Otro título válido",
                }).json()
                committed = client.post(endpoint + "/" + competitor["operationId"] + "/confirm", headers={**headers(client), "Origin": origin},
                                        json={"confirm": True, "digest":competitor["digest"]})
                assert committed.is_success
                message = "La página cambió. No se aplicó el cambio."
            else:
                modified = json.loads(previous)
                modified[workspace]["sur"]["editTitle"] = False
                monkeypatch.setattr(settings(), "studio_notion_fixture_grants", json.dumps(modified))
                message = "El permiso cambió. No se aplicó el cambio."
            confirm_button.press("Enter")
            expect(write_panel.get_by_role("heading", name=message)).to_be_focused()
            expect(notion.get_by_role("heading", name="Bloques de la página elegida")).to_have_count(0)
            monkeypatch.setattr(settings(), "studio_notion_fixture_grants", previous)
            verified = client.post(endpoint + "/copy/view", headers={**headers(client), "Origin": origin}, json={"ticket":approved["ticket"]}).json()
            assert verified["title"] == ("Otro título válido" if width == 1280 else copy["title"])
            assert verified["createdChildIds"] == confirmations

            for brand in ("WooCommerce", "Shopify"):
                store = page.get_by_role("region", name=f"Pedidos {brand} de laboratorio")
                store.get_by_label("Referencia del pedido o SKU").fill("SKU-FILTRO")
                store.get_by_role("button", name="Buscar pedidos autorizados").press("Enter")
                expect(store.get_by_role("heading", name="Pedidos encontrados")).to_be_focused()
                store.get_by_role("button", name="Elegir pedido LAB-PEDIDO-1").press("Enter")
                expect(store.get_by_role("heading", name="Pedido elegido")).to_be_focused()
                note = store.get_by_label("Texto de la nota interna")
                if width == 390:
                    expect(note).to_have_count(0)
                    continue
                note.fill("Revisar el repuesto ficticio.")
                store.get_by_role("button", name="Revisar nota interna").press("Enter")
                review = store.get_by_role("region", name="Revisión de la nota interna")
                expect(review.get_by_role("heading")).to_be_focused()
                expect(review.get_by_text("taller · SKU-FILTRO", exact=True)).to_be_visible()
                expect(review.get_by_text("Revisar el repuesto ficticio.", exact=True)).to_be_visible()
                label = "Confirmar nota ficticia" if brand == "WooCommerce" else "Guardar borrador interno"
                review.get_by_role("button", name=label).press("Enter")
                result = "Nota interna ficticia confirmada" if brand == "WooCommerce" else "Borrador interno de pedido guardado"
                expect(store.get_by_role("heading", name=result)).to_be_focused()
                expect(store.get_by_text("Recibo de prueba", exact=False)).to_be_visible()
            hubspot = page.get_by_role("region", name="Contactos HubSpot de laboratorio")
            search_contact = hubspot.get_by_label("Referencia o alias del contacto")
            search_contact.fill("Recepción taller")
            search_contact.press("Enter")
            expect(hubspot.get_by_role("heading", name="Contactos encontrados")).to_be_focused()
            expect(hubspot.get_by_role("listitem")).to_have_count(2)
            select_contact = hubspot.get_by_role("button", name="Elegir contacto CRM-TALLER-1")
            select_contact.press("Enter")
            expect(hubspot.get_by_role("heading", name="Contacto elegido")).to_be_focused()
            expect(hubspot.get_by_text("Notas ficticias en este contacto: 0")).to_be_visible()
            hubspot.get_by_label("Texto de la nota CRM").fill("Nota CRM sintética")
            hubspot.get_by_role("button", name="Revisar nota CRM").press("Enter")
            expect(hubspot.get_by_role("heading", name="Revisión de la nota CRM")).to_be_focused()
            expect(hubspot.get_by_text("Solo este contacto · #301", exact=True)).to_be_visible()
            expect(hubspot.get_by_text("Nota CRM sintética", exact=True)).to_be_visible()
            hubspot_calls = []

            def lose_hubspot_reply(route):
                assert not hubspot_calls
                assert set(route.request.post_data_json) == {"confirm", "digest"}
                actual = route.fetch()
                assert actual.ok
                operation = actual.json()["operationId"]
                hubspot_calls.append(operation)
                page.route("**/fixtures/hubspot/reviews/" + operation, lambda get: get.fulfill(
                    status=504, json={"detail": "Fixture: recibo temporalmente inaccesible"}
                ), times=1)
                route.fulfill(status=504, json={"detail": "Fixture: se perdió la respuesta"})

            page.route("**/fixtures/hubspot/reviews/*/confirm", lose_hubspot_reply)
            hubspot.get_by_role("button", name="Confirmar nota ficticia").press("Enter")
            expect(hubspot.get_by_role("heading", name="Resultado incierto.", exact=False)).to_be_focused()
            expect(hubspot.get_by_role("button", name="Confirmar nota ficticia")).to_have_count(0)
            hubspot.get_by_role("button", name="Consultar recibo de HubSpot").press("Enter")
            expect(hubspot.get_by_role("heading", name="Nota CRM ficticia confirmada")).to_be_focused()
            select_contact.click()
            expect(hubspot.get_by_text("Notas ficticias en este contacto: 1")).to_be_visible()
            assert len(hubspot_calls) == 1
            zendesk = page.get_by_role("region", name="Tickets Zendesk de laboratorio")
            expect(zendesk).to_be_visible()
            search_field = zendesk.get_by_label("Referencia o asunto del ticket")
            search_field.fill("mantenimiento")
            search_field.press("Enter")
            expect(zendesk.get_by_role("heading", name="Tickets encontrados")).to_be_focused()
            expect(zendesk.get_by_role("listitem")).to_have_count(2)
            with page.expect_response("**/fixtures/zendesk/choose") as read_only:
                zendesk.get_by_role("button", name="Elegir ticket LAB-TALLER-2").press("Enter")
            assert read_only.value.json()["canNote"] is False
            expect(zendesk.get_by_role("heading", name="Ticket elegido")).to_be_focused()
            expect(zendesk.get_by_role("button", name="Revisar nota interna")).to_have_count(0)
            with page.expect_response("**/fixtures/zendesk/choose") as writable:
                zendesk.get_by_role("button", name="Elegir ticket LAB-TALLER-1").press("Enter")
            assert writable.value.json()["canNote"] is True
            expect(zendesk.get_by_role("heading", name="Ticket elegido")).to_be_focused()
            zendesk.get_by_label("Texto de la nota interna").fill("<i>Nota sintética privada</i>")
            zendesk.get_by_role("button", name="Revisar nota interna").press("Enter")
            expect(zendesk.get_by_role("heading", name="Revisión de la nota interna")).to_be_focused()
            expect(zendesk.get_by_text("Privada para agentes autorizados")).to_be_visible()
            expect(zendesk.get_by_text("<i>Nota sintética privada</i>", exact=True)).to_be_visible()
            calls = []

            def drop_zendesk_response(route):
                assert not calls, "Unexpected retry of Zendesk confirmation"
                assert set(route.request.post_data_json) == {"confirm", "digest"}
                response = route.fetch()
                assert response.ok
                operation = response.json()["operationId"]
                calls.append(operation)
                page.route("**/fixtures/zendesk/reviews/" + operation, lambda get: get.fulfill(
                    status=504, json={"detail": "Fixture: recibo temporalmente inaccesible"}
                ), times=1)
                route.fulfill(status=504, json={"detail": "Fixture: se perdió la respuesta"})

            page.route("**/fixtures/zendesk/reviews/*/confirm", drop_zendesk_response)
            zendesk.get_by_role("button", name="Confirmar nota ficticia").press("Enter")
            expect(zendesk.get_by_role("heading", name="Resultado incierto.", exact=False)).to_be_focused()
            expect(zendesk.get_by_role("button", name="Confirmar nota ficticia")).to_have_count(0)
            zendesk.get_by_role("button", name="Consultar recibo de Zendesk").press("Enter")
            expect(zendesk.get_by_role("heading", name="Nota interna ficticia confirmada")).to_be_focused()
            expect(zendesk.get_by_text("Recibo de prueba", exact=False)).to_contain_text(calls[0])
            assert len(calls) == 1
            gmail = page.get_by_role("region", name="Borrador Gmail de laboratorio")
            recipient = gmail.get_by_label("Destinatario de laboratorio")
            expect(recipient).to_have_value("")
            recipient.select_option(gmail_address)
            attachment = gmail.get_by_label("Archivo ficticio autorizado")
            if width == 1280:
                attachment.select_option("resumen-fixture")
            else:
                expect(attachment).to_have_count(0)
            subject = gmail.get_by_label("Asunto del borrador")
            subject.fill("Resumen del taller")
            revision = gmail.get_by_role("heading", name="Revisión del borrador local")
            gmail.get_by_label("Cuerpo en texto simple").fill("Revisión terminada. <i>Literal.</i>")
            gmail.get_by_role("button", name="Revisar borrador local").press("Enter")
            expect(revision).to_be_focused()
            expect(gmail.get_by_text(gmail_address, exact=True)).to_be_visible()
            expect(gmail.get_by_text("Revisión terminada. <i>Literal.</i>", exact=True)).to_be_visible()
            expect(gmail.get_by_role("button", name="Enviar", exact=True)).to_have_count(0)
            save = gmail.get_by_role("button", name="Confirmar guardado local")
            if width == 1280:
                expect(gmail.get_by_text("resumen-taller.txt · text/plain", exact=False)).to_be_visible()
                expect(gmail.get_by_text(re.compile(r"^[a-f0-9]{64}$"))).to_be_visible()
                gmail.get_by_role("button", name="Cancelar revisión y editar").press("Enter")
                expect(subject).to_be_focused()
                subject.fill("Resumen del taller corregido")
                gmail.get_by_role("button", name="Revisar borrador local").press("Enter")
                expect(revision).to_be_focused()
                expect(gmail.get_by_text("Resumen del taller corregido", exact=True)).to_be_visible()
                save_confirmations = []

                def lose_gmail_reply(route):
                    assert not save_confirmations
                    assert set(route.request.post_data_json) == {"confirm", "digest"}
                    response = route.fetch()
                    assert response.ok
                    operation = response.json()["operationId"]
                    save_confirmations.append(operation)
                    page.route("**/fixtures/gmail/reviews/" + operation, lambda get: get.fulfill(
                        status=504, json={"detail": "Fixture: recibo temporalmente inaccesible"}
                    ), times=1)
                    route.fulfill(status=504, json={"detail": "Fixture: se perdió la respuesta"})

                page.route("**/fixtures/gmail/reviews/*/confirm", lose_gmail_reply)
                save.press("Enter")
                expect(gmail.get_by_role("heading", name="Resultado incierto.", exact=False)).to_be_focused()
                expect(save).to_have_count(0)
                gmail.get_by_role("button", name="Consultar recibo del borrador").press("Enter")
                expect(gmail.get_by_role("heading", name="Borrador Gmail guardado localmente")).to_be_focused()
                expect(gmail.get_by_text("Recibo de prueba", exact=False)).to_contain_text(save_confirmations[0])
                assert len(save_confirmations) == 1
                missing = client.post("/api/v1/studio/fixtures/gmail/send",
                                      headers={**headers(client), "Origin": origin}, json={})
                assert missing.status_code in (404, 405)  # Static mount can reject the unmatched POST.
            else:
                expect(gmail.get_by_text("Permiso limitado a vista previa")).to_be_visible()
                expect(save).to_have_count(0)
            slack = page.get_by_role("region", name="Borrador Slack de laboratorio")
            query = slack.get_by_label("Nombre o ID del canal")
            query.fill("recepcion")
            query.press("Enter")
            expect(slack.get_by_text("No hay canales de laboratorio autorizados.")).to_be_visible()
            query.fill("C-FIX-1")
            query.press("Enter")
            selector = slack.get_by_label("Canal Slack autorizado")
            expect(selector).to_have_value("")
            expect(selector.locator("option")).to_have_count(2)
            selector.select_option("C-FIX-1")
            slack.get_by_role("button", name="Elegir canal exacto").press("Enter")
            expect(slack.get_by_role("heading", name="Canal de laboratorio elegido")).to_be_focused()
            slack.get_by_label("Texto del borrador Slack").fill("Aviso ficticio. <i>Texto literal.</i>")
            slack.get_by_role("button", name="Revisar borrador local").press("Enter")
            expect(slack.get_by_role("heading", name="Revisión del borrador Slack")).to_be_focused()
            expect(slack.get_by_text("mantenimiento · C-FIX-1 · taller", exact=True)).to_have_count(2)
            expect(slack.get_by_text("Canal privado", exact=True)).to_be_visible()
            expect(slack.get_by_text("Aviso ficticio. <i>Texto literal.</i>", exact=True)).to_be_visible()
            expect(slack.get_by_role("button", name="Publicar", exact=True)).to_have_count(0)
            save_slack = slack.get_by_role("button", name="Confirmar guardado local")
            if width == 1280:
                posts = []

                def lose_slack_reply(route):
                    assert not posts
                    assert set(route.request.post_data_json) == {"confirm", "digest"}
                    response = route.fetch()
                    assert response.ok
                    operation = response.json()["operationId"]
                    posts.append(operation)
                    page.route("**/fixtures/slack/reviews/" + operation, lambda get: get.fulfill(
                        status=504, json={"detail": "Fixture: recibo temporalmente inaccesible"}
                    ), times=1)
                    route.fulfill(status=504, json={"detail": "Fixture: se perdió la respuesta"})

                page.route("**/fixtures/slack/reviews/*/confirm", lose_slack_reply)
                save_slack.press("Enter")
                expect(slack.get_by_role("heading", name="Resultado incierto.", exact=False)).to_be_focused()
                expect(save_slack).to_have_count(0)
                slack.get_by_role("button", name="Consultar recibo del borrador").press("Enter")
                expect(slack.get_by_role("heading", name="Borrador Slack guardado localmente")).to_be_focused()
                expect(slack.get_by_text("Recibo de prueba", exact=False)).to_contain_text(posts[0])
                assert len(posts) == 1
                missing_slack = client.post("/api/v1/studio/fixtures/slack/publish",
                                            headers={**headers(client), "Origin": origin}, json={})
                assert missing_slack.status_code in (404, 405)
            else:
                expect(slack.get_by_text("Permiso limitado a vista previa")).to_be_visible()
                expect(save_slack).to_have_count(0)
            button("Pruebas").click()
            expect(page.get_by_role("heading", name="Prueba de texto")).to_be_visible()
            lab = page.get_by_role("heading", name="Citas de laboratorio")
            if width == 390:
                expect(lab).to_have_count(0)
                assert client.get("/api/v1/studio/fixtures/calendar/availability").status_code == 404
            else:
                expect(lab).to_be_visible()
                calendar = page.get_by_label("Calendario del agente")
                calendar.select_option("calendar-overflow")
                expect(page.get_by_text("La revisión requiere acceso a disponibilidad", exact=False)).to_be_visible()
                expect(button("Revisar cita de prueba")).to_be_disabled()
                if out:
                    page.locator(".calendar-fixture").screenshot(path=Path(out) / "cita-calendario-solo-lectura.png")
                calendar.select_option("calendar-fixture")
                picker = page.get_by_label("Inicio disponible")
                picker.select_option(index=1)
                page.get_by_label("Resumen de la cita de prueba").fill("Mantenimiento ficticio")
                button("Revisar cita de prueba").click()
                modal = page.get_by_role("dialog", name="Revisión de la cita de prueba")
                cancellation = button("Cancelar revisión y corregir")
                expect(cancellation).to_be_focused()
                expect(modal.get_by_text("America/Lima", exact=True)).to_be_visible()
                if out:
                    modal.screenshot(path=Path(out) / "cita-revision.png")
                page.keyboard.press("Escape")
                expect(modal).not_to_be_visible()
                expect(button("Revisar cita de prueba")).to_be_focused()
                expect(page.get_by_text("Cita de prueba cancelada", exact=True)).to_be_visible()
                assert len(client.get("/api/v1/studio/fixtures/calendar/availability").json()["slots"]) == 3

                button("Revisar cita de prueba").click()
                confirmations = []

                def discard_confirm_response(route):
                    response = route.fetch(max_retries=0)
                    assert response.ok
                    confirmations.append(route.request.url)
                    route.abort("timedout")

                page.route("**/studio/fixtures/calendar/proposals/*/confirm", discard_confirm_response)
                button("Confirmar cita de prueba").evaluate("(button) => { button.click(); button.click(); }")
                uncertain = page.get_by_text("Resultado incierto. Pendiente de conciliación.", exact=True)
                expect(uncertain).to_be_visible()
                expect(button("Confirmar cita de prueba")).not_to_be_visible()
                if out:
                    page.locator(".calendar-fixture").screenshot(path=Path(out) / "cita-incierta.png")
                button("Consultar estado").click()
                expect(page.get_by_text("Cita de prueba confirmada", exact=True)).to_be_visible()
                expect(page.get_by_text("Recibo de prueba", exact=False)).to_be_visible()
                assert len(confirmations) == 1
                assert len(client.get("/api/v1/studio/fixtures/calendar/availability").json()["slots"]) == 2
                if out:
                    page.locator(".calendar-fixture").screenshot(path=Path(out) / "cita-conciliada.png")
            button("Uso").click()
            expect(page.get_by_text("Estimación de consumo no disponible para este espacio.")).to_be_visible()
            expect(page.get_by_text("Consumo telefónico registrado")).to_be_visible()
            button("Agentes").click()
            button("Elegir número").click()
            page.get_by_role("button", name="Elegir número +1", exact=False).click()
            quote = page.get_by_role("dialog", name="Cotización del número")
            expect(quote.get_by_text("Consultar la cotización no genera cargos.", exact=False)).to_be_visible()
            expect(quote.get_by_role("button", name="Confirmar adquisición")).to_be_disabled()
            if out:
                quote.screenshot(path=Path(out) / f"cotizacion-{width}.png")
            page.keyboard.press("Escape")
            expect(quote).not_to_be_visible()
            assert inventory.call_count == tariff.call_count == 1
            final = client.get("/api/v1/state").json()
            assert final["balancePenCents"] == 0 and final["numbers"] == [] and not final["agentReady"]
            assert final["profile"]["calendarRead"] is connect
            if width == 1280:
                with env() as db:
                    db.add(Operation(id="fixture-calendar-approval", workspace_id=workspace, kind="action",
                                     status="approval", expires=int(time.time()) + 600, data=json.dumps({
                                         "action": "meeting", "provider": "calendar", "title": "Cita de revisión",
                                         "email": "fixture@example.com",
                                     })))
                    db.add(Operation(id="fixture-mail-approval", workspace_id=workspace, kind="action",
                                     status="approval", expires=int(time.time()) + 600, data=json.dumps({
                                         "action": "email", "provider": "gmail", "title": "Correo de revisión",
                                         "email": "fixture@example.com", "message": "Cuerpo exacto de laboratorio.",
                                     })))
                    db.commit()
                page.reload()
                expect(page.get_by_role("region", name="Documentos de laboratorio")).to_be_visible()
                button("Conexiones").click()
                card = page.locator(".approval-card").filter(has_text="Cita de revisión")
                invite = card.get_by_label("Enviar invitación desde Google Calendar")
                expect(invite).not_to_be_checked()
                requests = []

                def observe_calendar_choice(route):
                    requests.append(route.request.post_data_json)
                    route.fulfill(status=200, json={"ok": True})

                page.route("**/actions/fixture-calendar-approval/execute", observe_calendar_choice)

                invitation_api = False

                def invitation_choice(route):
                    assert route.request.post_data_json == {"invite": True}
                    if invitation_api:
                        route.fulfill(status=200, json={"proof": "reviewed-fixture"})
                    else:
                        route.fulfill(status=404, json={"detail": "Revisión de invitación no disponible."})

                page.route("**/actions/fixture-calendar-approval/calendar-invitation", invitation_choice)
                approve = card.get_by_role("button", name="Confirmar y ejecutar")
                with page.expect_response(lambda response: response.url.endswith("fixture-calendar-approval/execute")):
                    approve.press("Enter")
                invite.check()
                with page.expect_response(lambda response: response.url.endswith("fixture-calendar-approval/calendar-invitation")):
                    approve.press("Enter")
                expect(page.get_by_text("Revisión de invitación no disponible.", exact=True)).to_be_visible()
                assert requests == [{"confirm": True, "calendarInvite": False}]
                invitation_api = True
                with page.expect_response(lambda response: response.url.endswith("fixture-calendar-approval/execute")):
                    approve.press("Enter")
                assert requests == [
                    {"confirm": True, "calendarInvite": False}, {"confirm": True, "calendarInvitationProof": "reviewed-fixture"},
                ]
                page.unroute("**/actions/fixture-calendar-approval/execute", observe_calendar_choice)
                mail_card = page.locator(".approval-card").filter(has_text="Correo de revisión")
                expect(mail_card.get_by_text("Cuerpo exacto de laboratorio.", exact=True)).to_be_visible()
                mail_api = False
                mail_posts = []

                def mail_review(route):
                    data = route.request.post_data_json
                    assert data["confirm"] is True and len(data["revision"]) == 64
                    if mail_api:
                        route.fulfill(status=200, json={"proof": "mail-reviewed-fixture"})
                    else:
                        route.fulfill(status=404, json={"detail": "Revisión de correo no disponible."})

                def mail_execute(route):
                    mail_posts.append(route.request.post_data_json)
                    route.fulfill(status=200, json={"ok": True})

                page.route("**/actions/fixture-mail-approval/mail-approval", mail_review)
                page.route("**/actions/fixture-mail-approval/execute", mail_execute)
                mail_approve = mail_card.get_by_role("button", name="Confirmar y ejecutar")
                mail_approve.press("Enter")
                expect(page.get_by_text("Revisión de correo no disponible.", exact=True)).to_be_visible()
                assert not mail_posts
                mail_api = True
                with page.expect_response(lambda response: response.url.endswith("fixture-mail-approval/execute")):
                    mail_approve.press("Enter")
                assert mail_posts == [{"confirm": True, "mailApprovalProof": "mail-reviewed-fixture"}]

            monkeypatch.setattr(settings(), "studio_workspace_lab", True)
            page.reload()
            google_lab = page.locator(".workspace-lab")
            google_lab.get_by_role("button", name="Proponer herramientas de recepción").click(timeout=5000)
            ref = google_lab.get_by_label("Referencia", exact=True)
            ref.fill(f"LAB-REAGENDA-{width}")
            start = google_lab.get_by_label("Inicio con zona horaria")
            first_start = datetime.fromisoformat(start.input_value())
            google_lab.get_by_role("button", name="Guardar herramientas").click()
            google_lab.get_by_role("button", name="Probar herramientas").click()
            google_lab.get_by_role("button", name="Reservar sin invitados", exact=False).click()
            google_review = google_lab.locator(".lab-review")
            expect(google_review).to_contain_text("Datos simulados")
            expect(google_review).to_contain_text("sin invitados ni notificaciones")
            google_review.get_by_role("button", name="Confirmar operación").press("Enter")
            expect(google_review).to_contain_text("Reserva confirmada")
            page.get_by_role("tab", name="Configurar", exact=True).click()
            google_lab.get_by_role("button", name="Editar herramientas").click()
            start.fill((first_start + timedelta(hours=1)).isoformat())
            google_lab.get_by_label("Reprogramar reserva de prueba", exact=False).check()
            google_lab.get_by_role("button", name="Guardar herramientas").click()
            google_lab.get_by_role("button", name="Probar herramientas").click()
            google_lab.get_by_role("button", name="Reprogramar reserva de prueba", exact=False).click()
            expect(google_review).to_contain_text("sin notificaciones")
            expect(google_review).to_contain_text("Pendiente de confirmar")
            google_review.get_by_role("button", name="Confirmar operación").press("Enter")
            expect(google_review).to_contain_text("Reprogramación simulada")
            assert not unexpected.called
            assert not errors
            browser.close()
    finally:
        server.should_exit = True
        thread.join(8)
        release_socket.close()
        app.router.routes.pop()
