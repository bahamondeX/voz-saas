# ruff: noqa: F811
from unittest.mock import patch

import httpx
import pytest
from test_crm_lab import prepare, read, setup_lab
from test_platform import account, env  # noqa: F401

from voz import catalog_agenda
from voz.b2b_connectors import ConnectorFailure

PROVIDERS = list(catalog_agenda.CHANGES)


@pytest.mark.parametrize("provider", PROVIDERS)
def test_authenticated_fixture_blocked_sandbox_and_isolation(env, provider):
    owner, other = account(), account("separate-catalog@example.com")
    setup_lab(owner)
    with patch.object(httpx.AsyncClient, "send", side_effect=AssertionError) as outbound:
        assert read(other, provider, "sandbox").status_code == 409
        assert read(other, provider, "fixture").status_code == 409
        blocked = read(owner, provider, "sandbox").json()
        assert blocked["status"] == "blocked" and prepare(owner, blocked["id"]).status_code == 409
        row = read(owner, provider, "fixture").json()
        assert row["status"] == "done" and row["origin"] == "Simulación"
        assert prepare(other, row["id"]).status_code == 409
        draft = prepare(owner, row["id"]).json()
        assert draft["status"] == "pending_approval" and draft["sent"] is draft["executed"] is False
        assert draft["changes"] and draft["read_outcome"] == row["outcome"]
        assert draft == prepare(owner, row["id"]).json()
        assert outbound.call_count == 0


def test_foreign_telegram_callback_and_zoom_topic_are_rejected():
    with pytest.raises(ConnectorFailure):
        catalog_agenda.telegram_status("fixture", {"data": "ack:other"})
    with pytest.raises(ConnectorFailure):
        catalog_agenda.zoom_status("fixture", {"topic": "other"})
