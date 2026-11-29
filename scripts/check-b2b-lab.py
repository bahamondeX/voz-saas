"""Check the actual compiled Studio in a temporary browser profile, using only fixtures."""

import json
import os
import re
import sys
import threading
import time
from pathlib import Path

import uvicorn
from playwright.sync_api import expect, sync_playwright
from starlette.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "backend/tests")]
from test_platform import account, env  # noqa: F401
from voz.config import settings
from voz.main import app

ORIGIN = "http://127.0.0.1:3091"


def test_compiled_studio_demo(env, monkeypatch, tmp_path):  # noqa: F811
    client = account()
    monkeypatch.setattr(settings(), "studio_b2b_lab", True)
    monkeypatch.setattr(settings(), "app_url", ORIGIN)
    app.mount(
        "/",
        StaticFiles(directory=ROOT / "frontend/.output/public", html=True),
        name="b2b-ui-fixture",
    )
    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=3091, log_level="warning")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    out = Path(os.environ.get("VOZ_B2B_CAPTURE_DIR", tmp_path))
    out.mkdir(parents=True, exist_ok=True)
    try:
        for _ in range(150):
            if server.started:
                break
            time.sleep(0.05)
        assert server.started
        with sync_playwright() as pw:
            browser = pw.chromium.launch(args=["--disable-background-networking"])
            for label, width, height in (("desktop", 1280, 900), ("mobile", 390, 844)):
                profile = browser.new_context(
                    viewport={"width": width, "height": height}
                )
                profile.add_cookies(
                    [
                        {"name": k, "value": v, "url": ORIGIN}
                        for k, v in client.cookies.items()
                    ]
                )
                profile.route(
                    re.compile(r"^https?://(?!127\.0\.0\.1:3091/)"), lambda r: r.abort()
                )
                page = profile.new_page()
                errors = []
                page.on("pageerror", lambda e, captured=errors: captured.append(str(e)))
                page.goto(ORIGIN + "/panel/")
                page.get_by_role("button", name="Probar", exact=True).click()
                card = page.get_by_role("region", name="Atención y escalación B2B")
                expect(card).to_be_visible()
                with page.expect_response("**/studio/b2b-lab/read") as read:
                    card.get_by_role("button", name="Consultar caso B2B").click()
                reads = read.value.json()
                assert {item["provider"] for item in reads["receipts"]} == {
                    "HubSpot",
                    "Zendesk",
                    "Slack",
                }
                assert {item["provenance"] for item in reads["receipts"]} == {
                    "Simulación"
                }
                drafts = {}
                for provider, button in (
                    ("HubSpot", "Preparar seguimiento de HubSpot"),
                    ("Zendesk", "Preparar nota de Zendesk"),
                    ("Slack", "Preparar escalación de Slack"),
                ):
                    with page.expect_response(
                        re.compile(r"/studio/b2b-lab/[^/]+/prepare(?:\?.*)?$")
                    ) as prepare:
                        card.get_by_role("button", name=button, exact=True).click()
                    pending = prepare.value.json()
                    assert (
                        pending["provider"] == provider
                        and pending["status"] == "pending_approval"
                    )
                    assert pending["sent"] is pending["executed"] is False
                    expect(
                        card.get_by_role(
                            "heading",
                            name=f"Borrador de {provider} · Pendiente de aprobación",
                        )
                    ).to_be_visible()
                    drafts[provider] = pending
                with page.expect_response("**/studio/b2b-lab/*/approve") as approve:
                    card.get_by_role("button", name="Aprobar ensayo sin enviar").click()
                approved = approve.value.json()
                assert (
                    approved["status"] == "approved_simulation"
                    and approved["sent"] is approved["executed"] is False
                )
                expect(
                    card.get_by_role("heading", name=re.compile("Aprobado sin enviar"))
                ).to_be_visible()
                assert not errors
                card.screenshot(path=out / f"b2b-{label}.png", animations="disabled")
                (out / f"b2b-{label}.json").write_text(
                    json.dumps(
                        {
                            "viewport": label,
                            "reads": reads,
                            "pending": drafts["Slack"],
                            "drafts": drafts,
                            "approved": approved,
                        },
                        indent=2,
                        ensure_ascii=False,
                    )
                )
                profile.close()
            browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=10)
