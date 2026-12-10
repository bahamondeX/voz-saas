"""Exercise connected Notion settings in Chromium using only synthesized Notion HTTP."""

import json
import os
import re
import socket
import sys
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

import httpx
import respx
import uvicorn
from playwright.sync_api import expect, sync_playwright
from starlette.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "backend/tests")]
from test_platform import account, env  # noqa: F401
from voz import notion
from voz.config import settings
from voz.db import AppResource, Connection
from voz.main import app


def test_connected_notion_settings_pagination(env, monkeypatch):  # noqa: F811
    client = account()
    workspace = client.get("/api/v1/state").json()["workspaceId"]
    page_id, other_id, block_id = (str(uuid4()) for _ in range(3))
    monkeypatch.setattr(settings(), "notion_client_id", "fixture-notion")
    monkeypatch.setattr(settings(), "notion_client_secret", "fixture-notion-secret")
    with env() as db:
        assert db.get_bind().dialect.name == "postgresql"
        row = Connection(workspace_id=workspace, provider="notion")
        notion.write_tokens(row, {"bot_id": "fixture-install", "workspace_id": "fixture-team", "access_token": "fake"})
        db.add(row)
        db.add(AppResource(workspace_id=workspace, app="notion", resource_id=page_id, label="Taller elegido"))
        db.commit()
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
    monkeypatch.setattr(settings(), "app_url", origin)
    app.mount("/", StaticFiles(directory=ROOT / "frontend/.output/public", html=True))
    server = uvicorn.Server(uvicorn.Config(app, access_log=False, log_level="warning"))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)

    def result(items, cursor=None):
        return httpx.Response(200, json={"results": items, "has_more": bool(cursor), "next_cursor": cursor})

    def page(pid, title):
        return {"object": "page", "id": pid, "in_trash": False, "last_edited_time": "2026-12-10T00:00:00.000Z",
                "properties": {"title": {"type": "title", "title": [{"plain_text": title}]}}}

    searches = []
    reads = []

    def search(request):
        assert request.headers["Notion-Version"] == "2026-03-11"
        body = json.loads(request.content)
        searches.append(body["query"])
        if not body.get("start_cursor"):
            return result([page(page_id, "Taller elegido")], "s-1")
        assert body["start_cursor"] == "s-1"
        return result([page(page_id, "Taller elegido"), page(other_id, "Taller adicional")])

    def children(request):
        cursor = request.url.params.get("start_cursor")
        reads.append(cursor)
        if not cursor:
            return result([], "b-1")
        if len(reads) == 2:
            return httpx.Response(503)
        block = {"id": block_id, "type": "paragraph", "in_trash": False,
                 "paragraph": {"rich_text": [{"plain_text": "<b>Texto literal</b>"}]}}
        return result([block], "b-2") if cursor == "b-1" else result([block])

    thread.start()
    try:
        with respx.mock(assert_all_mocked=True) as mocked, sync_playwright() as pw:
            mocked.post(notion.ORIGIN + "search").mock(side_effect=search)
            current_page = mocked.get(notion.ORIGIN + f"pages/{page_id}").respond(200, json=page(page_id, "Taller elegido"))
            mocked.get(notion.ORIGIN + f"blocks/{page_id}/children").mock(side_effect=children)
            for _ in range(100):
                if server.started:
                    break
                time.sleep(0.02)
            assert server.started
            browser = pw.chromium.launch(executable_path=os.environ["VOZ_BROWSER_EXECUTABLE"])
            context = browser.new_context(viewport={"width": 390, "height": 844}, reduced_motion="reduce")
            context.add_cookies([{"name": key, "value": value, "url": origin} for key, value in client.cookies.items()])
            context.route("**/*", lambda route: (
                route.continue_() if urlsplit(route.request.url).netloc == urlsplit(origin).netloc else route.abort()
            ))
            web = context.new_page()
            web.set_default_timeout(8000)
            web.goto(origin + "/panel/?vista=conexiones")
            expect(web.get_by_role("tab", name="Herramientas", exact=True)).to_have_attribute("aria-selected", "true")
            web.get_by_role("button", name=re.compile(r"\bNotion\b")).click()
            dialog = web.get_by_role("dialog")
            dialog.get_by_role("button", name="Añadir integración", exact=True).click()
            dialog.get_by_text("Gestionar páginas autorizadas de Notion", exact=True).click()
            field = dialog.get_by_label("Nombre de la página", exact=True)
            field.fill("Taller")
            field.press("Enter")
            expect(dialog.get_by_role("heading", name="Páginas encontradas")).to_be_focused()
            field.fill("Otro texto sin buscar")
            dialog.get_by_role("button", name="Cargar más páginas", exact=True).press("Enter")
            expect(dialog.get_by_text("Taller adicional", exact=True)).to_be_visible()
            assert searches == ["Taller", "Taller"]
            expect(dialog.get_by_text("Taller elegido", exact=True)).to_have_count(2)  # result + selection
            dialog.get_by_role("button", name="Consultar", exact=True).press("Enter")
            more = dialog.get_by_role("button", name="Cargar más texto de Notion", exact=True)
            expect(more).to_be_visible()
            more.press("Enter")
            expect(dialog.get_by_role("alert")).to_be_focused()
            dialog.get_by_role("button", name="Reintentar", exact=True).press("Enter")
            content = dialog.get_by_role("region", name="Contenido de la página Notion")
            expect(content.get_by_text("<b>Texto literal</b>", exact=True)).to_be_visible()
            more.press("Enter")
            expect(more).to_have_count(0)
            expect(content.get_by_text("<b>Texto literal</b>", exact=True)).to_have_count(1)
            assert reads == [None, "b-1", "b-1", "b-2"]
            current_page.respond(403)
            dialog.get_by_role("button", name="Consultar", exact=True).press("Enter")
            expect(dialog.get_by_role("alert")).to_be_focused()
            expect(content).to_have_count(0)
            expect(more).to_have_count(0)
            assert reads == [None, "b-1", "b-1", "b-2"]
            browser.close()
    finally:
        server.should_exit = True
        thread.join(8)
        listener.close()
        app.router.routes.pop()


def test_notion_b2b_citation_visible_on_mobile(env, monkeypatch):  # noqa: F811
    from pydantic import SecretStr
    from test_crm_lab import REF

    client = account()
    workspace = client.get("/api/v1/state").json()["workspaceId"]
    page_id, parent_id, block_id, child_id = (str(uuid4()) for _ in range(4))
    monkeypatch.setattr(settings(), "studio_crm_lab", True)
    monkeypatch.setattr(settings(), "acceptance_crm_json", SecretStr(json.dumps({
        "workspace": workspace, "reference": REF,
        "notion": {"page": page_id, "parent": parent_id, "scopes": ["read_content"], "token": "fixture-token"},
    })))
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
    monkeypatch.setattr(settings(), "app_url", origin)
    app.mount("/", StaticFiles(directory=ROOT / "frontend/.output/public", html=True))
    server = uvicorn.Server(uvicorn.Config(app, access_log=False, log_level="warning"))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
    thread.start()
    try:
        with respx.mock(assert_all_mocked=True, assert_all_called=False) as mocked, sync_playwright() as pw:
            page = {"object": "page", "id": page_id, "in_trash": False, "parent": {"page_id": parent_id},
                    "last_edited_time": "2026-12-10T00:00:00Z",
                    "properties": {"title": {"type": "title", "title": [{"plain_text": REF}]}}}
            mocked.get(notion.ORIGIN + f"pages/{page_id}").respond(json=page)
            cursors = []

            def children(request):
                assert request.headers["Notion-Version"] == "2026-03-11"
                cursor = request.url.params.get("start_cursor")
                cursors.append(cursor)
                if not cursor:
                    return httpx.Response(200, json={
                        "has_more": True, "next_cursor": "next-b2b",
                        "results": [{"type": "child_page", "id": child_id, "has_children": True}],
                    })
                assert cursor == "next-b2b"
                return httpx.Response(200, json={"has_more": False, "next_cursor": None, "results": [{
                    "id": block_id, "type": "paragraph",
                    "paragraph": {"rich_text": [
                        {"plain_text": REF + " · Revisar el inventario antes de confirmar la solicitud."},
                    ]},
                }]})

            mocked.get(notion.ORIGIN + f"blocks/{page_id}/children").mock(side_effect=children)
            for _ in range(100):
                if server.started:
                    break
                time.sleep(0.02)
            assert server.started
            # The local-auth browser harness emulates only the lab gate after development startup.
            monkeypatch.setattr(settings(), "acceptance_environment", True)
            browser = pw.chromium.launch(executable_path=os.environ["VOZ_BROWSER_EXECUTABLE"])
            context = browser.new_context(viewport={"width": 390, "height": 844}, reduced_motion="reduce")
            context.add_cookies([{"name": key, "value": value, "url": origin} for key, value in client.cookies.items()])
            context.route("**/*", lambda route: (
                route.continue_() if urlsplit(route.request.url).netloc == urlsplit(origin).netloc else route.abort()
            ))
            web = context.new_page()
            errors = []
            web.on("pageerror", lambda error: errors.append(str(error)))
            web.goto(origin + "/panel/")
            web.get_by_role("tab", name="Probar", exact=True).press("Enter")
            lab = web.get_by_role("region", name="Consultas y seguimiento")
            lab.get_by_label("Proveedor del caso").select_option("Notion")
            lab.get_by_label("Origen del caso").select_option("sandbox")
            lab.get_by_role("button", name="Consultar Notion").press("Enter")
            citation = lab.get_by_text(f"bloque {block_id}", exact=False)
            expect(citation).to_be_visible()
            expect(lab.get_by_text(child_id, exact=False)).to_have_count(0)
            with web.expect_response(lambda response: response.url.endswith("/prepare")) as prepared:
                lab.get_by_role("button", name="Preparar cambios de Notion").press("Enter")
            draft = prepared.value.json()
            assert draft["read_outcome"].endswith(f"bloque {block_id}") and not draft["executed"]
            expect(lab.get_by_text("Borrador local · Pendiente de aprobación")).to_be_visible()
            assert cursors == [None, "next-b2b"]
            assert web.evaluate("document.documentElement.scrollWidth <= innerWidth")
            assert not errors, errors
            browser.close()
    finally:
        server.should_exit = True
        thread.join(8)
        listener.close()
        app.router.routes.pop()
