# ruff: noqa: F811
from uuid import uuid4

import pytest
from test_platform import account, env, headers  # noqa: F401

from voz.config import settings

FLAGS = (
    "studio_calendar_fixture", "studio_drive_fixture", "studio_drive_fixture_file_write", "studio_drive_fixture_sheet_confirm",
    "studio_woocommerce_fixture", "studio_woocommerce_fixture_note", "studio_shopify_fixture", "studio_shopify_fixture_note",
    "studio_drive_fixture_sheet_ui_save", "studio_notion_fixture", "studio_notion_fixture_write",
    "studio_gmail_draft_fixture", "studio_gmail_draft_fixture_save", "studio_gmail_draft_fixture_attach",
    "studio_slack_draft_fixture", "studio_slack_draft_fixture_save",
    "studio_zendesk_fixture", "studio_zendesk_fixture_note",
    "studio_hubspot_fixture", "studio_hubspot_fixture_note",
)

STATE_KEYS = (
    "calendarFixture", "driveFixture", "notionFixture", "gmailDraftFixture", "slackDraftFixture",
    "hubspotFixture", "zendeskFixture", "woocommerceFixture", "shopifyFixture",
)


@pytest.mark.parametrize(("environment", "acceptance", "force_flags"), [
    ("development", False, False),
    ("development", True, True),
    ("staging", False, True),
    ("production", False, True),
])
def test_inactive_fixture_routes_and_panel_flags(env, monkeypatch, environment, acceptance, force_flags):
    with env() as db:
        if db.get_bind().dialect.name != "postgresql":
            pytest.skip("Run release guard acceptance through check-studio-postgres.sh.")
    assert all(type(settings()).model_fields[flag].default is False for flag in FLAGS)
    client = account()
    if environment == "production":
        client.cookies.set("__Host-voz_session", client.cookies["voz_session"])
    for flag in FLAGS:
        monkeypatch.setattr(settings(), flag, force_flags)
    monkeypatch.setattr(settings(), "environment", environment)
    monkeypatch.setattr(settings(), "acceptance_environment", acceptance)

    state = client.get("/api/v1/state")
    assert state.is_success
    assert all(state.json()[key] is False for key in STATE_KEYS)
    prefix = "/api/v1/studio/fixtures"
    for route in (
        "/calendar/calendars", "/drive/state", f"/notion/mutations/{uuid4()}", "/gmail/recipients", "/slack/channels",
    ):
        assert client.get(prefix + route).status_code == 404, route
    for provider in ("notion", "zendesk", "hubspot", "woocommerce", "shopify"):
        response = client.post(prefix + f"/{provider}/search", headers=headers(client), json={"query": "fixture"})
        assert response.status_code == 404, provider
    sheets = client.post(prefix + "/drive/sheets/fixture-confirm", headers=headers(client), json={})
    assert sheets.status_code == 404
    file_write = client.post(prefix + "/drive/file-writes/confirm", headers=headers(client), json={
        "confirmation": str(uuid4()), "digest": "0" * 64, "confirm": True,
    })
    assert file_write.status_code == 404
