# ruff: noqa: F811
from unittest.mock import patch

import httpx
import pytest
from test_crm_lab import prepare, read, setup_lab
from test_platform import account, env  # noqa: F401

from voz import catalog_agenda, catalog_cases, catalog_work
from voz.b2b_connectors import ConnectorFailure

PROVIDERS = [*catalog_agenda.CHANGES, *catalog_work.CHANGES, *catalog_cases.CHANGES]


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


@pytest.mark.parametrize("balance", [-1, 81, "sensitive", float("nan")])
def test_unexpected_invoice_fields_are_rejected(balance):
    with pytest.raises(ConnectorFailure):
        catalog_work.invoice_status(
            "ref", {"DocNumber": "ref", "CurrencyRef": {"value": "USD"}, "TotalAmt": 80, "Balance": balance}
        )


def test_airtable_request_cannot_reference_another_item():
    with pytest.raises(ConnectorFailure):
        catalog_work.inventory_status(
            "ref", {"Reference": "ref", "Units": 4}, {"Reference": "ref", "Inventory": ["other"]}, "item"
        )


@pytest.mark.parametrize(
    "count, expected", [(0, "Sin coincidencias"), (1, "Una coincidencia"), (2, "Varias coincidencias")]
)
def test_linear_duplicate_cardinality(count, expected):
    item = {"title": "case", "team": {"id": "lab"}, "state": {"type": "started"}}
    assert catalog_cases.issue_status(
        "case", "lab", {"nodes": [item] * count, "pageInfo": {"hasNextPage": False}}
    ).startswith(expected)


def test_docusign_rejects_foreign_template():
    with pytest.raises(ConnectorFailure):
        catalog_cases.signature_status(
            "fixture", {"emailSubject": "fixture", "status": "signed"}, {"name": "other"}
        )
