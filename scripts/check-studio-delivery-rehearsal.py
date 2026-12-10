# ruff: noqa: F811
"""Exercise only the local Composer delivery rehearsal in an existing Chromium."""

import json
import os
import socket
import sys
import threading
import time
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

import httpx
import pytest
import uvicorn
from playwright.sync_api import expect, sync_playwright
from starlette.routing import Mount, Router
from starlette.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "backend/tests")]
from test_platform import account, env  # noqa: F401
from voz import studio_gmail_draft_fixture as gmail
from voz import studio_slack_draft_fixture as slack
from voz.config import settings
from voz.main import app


@pytest.mark.parametrize("width", [390, 1280])
def test_delivery_rehearsal_visible_only_in_development(width, env, monkeypatch):
    static = Path(os.environ["VOZ_REHEARSAL_STATIC"]).resolve(strict=True)
    executable = Path(os.environ["VOZ_BROWSER_EXECUTABLE"]).resolve(strict=True)
    assert (static / "panel/index.html").is_file() and os.access(executable, os.X_OK)
    with env() as db:
        assert db.get_bind().dialect.name == "postgresql"
    owner = account()
    workspace = owner.get("/api/v1/state").json()["workspaceId"]
    actor = owner.get("/api/v1/auth/me").json()["user"]["id"]
    expires = int(time.time()) + 600
    recipient = "resumen-taller@example.test"
    channel = "C-FIX-1"
    grants = {
        "gmail": {"revision": "g1", "expiresAt": expires, "preview": [recipient], "save": [recipient],
                  "attach": {actor: {recipient: ["resumen-fixture"]}}},
        "slack": {"revision": "s1", "expiresAt": expires, "team": "taller",
                  "read": [channel], "member": [channel], "save": [channel]},
    }
    for provider, grant in grants.items():
        monkeypatch.setattr(settings(), f"studio_{provider}_draft_fixture", True)
        monkeypatch.setattr(settings(), f"studio_{provider}_draft_fixture_save", True)
        monkeypatch.setattr(settings(), f"studio_{provider}_draft_fixture_grants", json.dumps({workspace: grant}))
    monkeypatch.setattr(settings(), "studio_gmail_draft_fixture_attach", True)
    monkeypatch.setattr(settings(), "studio_delivery_rehearsal_fixture", True)
    monkeypatch.setattr(settings(), "studio_delivery_rehearsal_fixture_grants", json.dumps({
        workspace: {
            provider: {"actor": actor, "target": target, "revision": "r1", "expiresAt": expires}
            for provider, target in (("gmail", recipient), ("slack", "taller/" + channel))
        },
    }))

    stale_confirmation = threading.Event()

    async def local_ui(scope, receive, send):
        path = scope["path"]
        if not path.startswith("/api/"):
            await public(scope, receive, send)
            return
        if (scope.get("method") == "POST" and "/delivery-rehearsal/" in path and path.endswith("/confirm")
                and stale_confirmation.is_set()):
            stale_confirmation.clear()
            with monkeypatch.context() as changed:
                if "/gmail/" in path:
                    original = gmail.FILES["resumen-fixture"]
                    changed.setitem(gmail.FILES, "resumen-fixture", (*original[:2], b"changed fixture"))
                else:
                    target = slack.CHANNELS["taller"][channel]
                    changed.setitem(slack.CHANNELS["taller"], channel, replace(target, revision="changed"))
                await app(scope, receive, send)
            return
        await app(scope, receive, send)

    public = Router([Mount("/", app=StaticFiles(directory=static, html=True))])
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
    monkeypatch.setattr(settings(), "app_url", origin)
    server = uvicorn.Server(uvicorn.Config(local_ui, log_level="warning", access_log=False, lifespan="off"))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
    thread.start()
    try:
        for _ in range(100):
            if server.started:
                break
            time.sleep(.02)
        assert server.started
        with sync_playwright() as pw, patch.object(httpx.AsyncClient, "send", side_effect=AssertionError("Unexpected provider HTTP")):
            browser = pw.chromium.launch(executable_path=str(executable))
            try:
                context = browser.new_context(viewport={"width": width, "height": 900}, locale="es-PE",
                                              reduced_motion="reduce", service_workers="block")
                context.add_cookies([{"name": cookie.name, "value": cookie.value, "url": origin}
                                     for cookie in owner.cookies.jar])
                context.route("**/*", lambda route: route.continue_()
                              if urlsplit(route.request.url).netloc == urlsplit(origin).netloc else route.abort())
                page = context.new_page()
                page.goto(origin + "/panel/?vista=asistente")
                gmail_panel = page.get_by_role("region", name="Borrador Gmail de laboratorio")
                gmail_panel.get_by_label("Destinatario de laboratorio").select_option(recipient)
                gmail_panel.get_by_label("Archivo ficticio autorizado").select_option("resumen-fixture")
                gmail_panel.get_by_label("Asunto del borrador").fill("Resumen sintético")
                gmail_panel.get_by_label("Cuerpo en texto simple").fill("Texto Gmail <i>literal</i>")
                gmail_panel.get_by_role("button", name="Revisar borrador local").press("Enter")
                gmail_panel.get_by_role("button", name="Confirmar guardado local").press("Enter")

                slack_panel = page.get_by_role("region", name="Borrador Slack de laboratorio")
                slack_panel.get_by_role("button", name="Consultar canales autorizados").press("Enter")
                slack_panel.get_by_label("Canal Slack autorizado").select_option(channel)
                slack_panel.get_by_role("button", name="Elegir canal exacto").press("Enter")
                slack_panel.get_by_label("Texto del borrador Slack").fill("Texto Slack <i>literal</i>")
                slack_panel.get_by_role("button", name="Revisar borrador local").press("Enter")
                slack_panel.get_by_role("button", name="Confirmar guardado local").press("Enter")

                for provider, panel, body in (
                    ("gmail", gmail_panel, "Texto Gmail <i>literal</i>"),
                    ("slack", slack_panel, "Texto Slack <i>literal</i>"),
                ):
                    section = panel.locator(".delivery-rehearsal")
                    prepare = section.get_by_role("button", name="Revisar simulación de entrega")
                    confirm = section.get_by_role("button", name="Confirmar solo la simulación")
                    prepare.press("Enter")
                    expect(section.get_by_role("heading", name="Simulación: no enviado")).to_be_focused()
                    expect(section.get_by_text(body, exact=True)).to_be_visible()
                    expect(section.get_by_text(recipient if provider == "gmail" else channel, exact=provider == "gmail")).to_be_visible()
                    if provider == "gmail":
                        expect(section.get_by_text("resumen-taller.txt", exact=False)).to_be_visible()

                    stale_confirmation.set()
                    with page.expect_response(lambda response: response.request.method == "POST" and
                                              response.url.endswith("/confirm") and
                                              "/delivery-rehearsal/" in response.url) as rejected:
                        confirm.press("Enter")
                    assert rejected.value.status == 403, rejected.value.text()
                    expect(section.get_by_role("alert")).to_be_visible()
                    expect(confirm).to_have_count(0)
                    section.get_by_role("button", name="Consultar recibo del borrador").press("Enter")
                    section.get_by_role("button", name="Cancelar", exact=True).press("Enter")
                    expect(prepare).to_be_visible()
                    prepare.press("Enter")
                    with page.expect_response(lambda response: response.url.endswith("/confirm") and
                                              "/delivery-rehearsal/" in response.url) as accepted:
                        confirm.press("Enter")
                    assert accepted.value.json()["sent"] is False
                    expect(section.get_by_text("Simulación registrada. No se envió nada.", exact=False)).to_be_visible()
                    expect(section.get_by_role("heading", name="Simulación: no enviado")).to_be_focused()
                    expect(confirm).to_have_count(0)

                monkeypatch.setattr(settings(), "studio_delivery_rehearsal_fixture", False)
                page.reload()
                expect(gmail_panel).to_be_visible()
                expect(slack_panel).to_be_visible()
                expect(page.locator(".delivery-rehearsal")).to_have_count(0)
            finally:
                browser.close()
    finally:
        server.should_exit = True
        thread.join(8)
        listener.close()
