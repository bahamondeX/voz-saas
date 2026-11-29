"""Authenticated Studio contracts for the 20-app acceptance catalog."""

import json
from dataclasses import dataclass
from typing import get_args
from unittest.mock import Mock

import httpx
import pytest
import test_b2b_lab as b2b
import test_crm_lab as crm
import test_retail_lab as retail
from fastapi.testclient import TestClient
from pydantic import SecretStr
from test_catalog_http import contracts
from test_platform import account, env, headers  # noqa: F401

from voz.b2b_connectors import CONNECTORS
from voz.config import settings
from voz.crm_connectors import Provider as CrmProvider
from voz.crm_lab import CHANGES
from voz.main import app
from voz.retail_connectors import Provider as RetailProvider
from voz.retail_lab import PROPOSALS


@dataclass(frozen=True)
class Integration:
    name: str
    family: str

    @property
    def id(self):
        return self.name.lower().replace(" ", "-")


CATALOG = (
    Integration("HubSpot", "b2b"),
    Integration("Zendesk", "b2b"),
    Integration("Slack", "b2b"),
    Integration("Shopify", "retail"),
    Integration("Stripe", "retail"),
    Integration("WhatsApp", "retail"),
    Integration("Salesforce", "crm"),
    Integration("Pipedrive", "crm"),
    Integration("Intercom", "crm"),
    Integration("Freshdesk", "crm"),
    Integration("Telegram", "crm"),
    Integration("Calendly", "crm"),
    Integration("Zoom", "crm"),
    Integration("WooCommerce", "crm"),
    Integration("QuickBooks Online", "crm"),
    Integration("Notion", "crm"),
    Integration("Airtable", "crm"),
    Integration("Asana", "crm"),
    Integration("Linear", "crm"),
    Integration("DocuSign", "crm"),
)
CRM_ORIGINAL = {"Salesforce", "Pipedrive", "Intercom", "Freshdesk"}
WIRE_GRANTS = {type(grant).__name__.lower(): grant for _, grant, _, _ in contracts()}


class MissingContract(Exception):
    """Only the verified baseline contract gaps may trigger a strict xfail."""


def catalog_cases(gaps=None):
    gaps = gaps or {}
    return [
        pytest.param(
            entry,
            id=entry.id,
            marks=pytest.mark.xfail(strict=True, raises=MissingContract, reason=gaps[entry.name])
            if entry.name in gaps
            else (),
        )
        for entry in CATALOG
    ]


@pytest.fixture
def no_provider_io(monkeypatch):
    blocked = Mock(side_effect=AssertionError("Provider transport must receive zero requests"))
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", blocked)
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", blocked)
    yield blocked
    blocked.assert_not_called()


@dataclass
class StudioCase:
    integration: Integration
    owner: TestClient
    other: TestClient
    workspace: str
    other_workspace: str
    private_fixture_values: tuple[str, ...]

    def read_request(self, mode):
        name = self.integration.name
        if self.integration.family == "b2b":
            return b2b.BASE + "/read", {"mode": "simulation" if mode == "fixture" else "sandbox"}
        if self.integration.family == "retail":
            proof = ("CLIENTE-DEMO" if mode == "fixture" else retail.proof) if name == "Shopify" else None
            return retail.ROOT + "/read", {"provider": name, "mode": mode, "proof": proof}
        return crm.BASE + "/read", {"provider": name, "mode": mode}

    def read(self, client, mode="fixture"):
        endpoint, body = self.read_request(mode)
        return client.post(endpoint, headers=headers(client), json=body)

    def prepare(self, client, receipt_id):
        endpoint, _ = self.read_request("fixture")
        return client.post(endpoint.removesuffix("/read") + f"/{receipt_id}/prepare", headers=headers(client))

    def fixture_receipt(self):
        response = self.read(self.owner)
        assert response.status_code == 201 and response.json()["status"] == "done"
        return response


@pytest.fixture
def studio(env, integration, no_provider_io):  # noqa: F811
    owner = account()
    other = account("separate-catalog20@example.com")
    workspace = owner.get("/api/v1/state").json()["workspaceId"]
    other_workspace = other.get("/api/v1/state").json()["workspaceId"]
    assert workspace != other_workspace

    name, family = integration.name, integration.family
    if family == "b2b":
        b2b.enable(owner)
        assert owner.get(b2b.BASE).json()["sandbox"] is True
        assert other.get(b2b.BASE).json()["sandbox"] is False
        inventory = json.loads(settings().acceptance_b2b_json.get_secret_value())
    elif family == "retail":
        inventory = retail.setup_lab(owner)
    else:
        inventory = crm.setup_lab(owner, name if name in CRM_ORIGINAL else None)
        key = name.lower().replace(" ", "_")
        if grant := WIRE_GRANTS.get(name.lower().replace(" ", "")):
            inventory[key] = grant.model_dump(mode="json", exclude={"token"}) | {
                "token": grant.token.get_secret_value()
            }
            settings().acceptance_crm_json = SecretStr(json.dumps(inventory))

    assert inventory["workspace"] == workspace
    private_values = tuple(
        value
        for entry in inventory.values()
        if isinstance(entry, dict)
        for field in ("token", "identity_proof", "key")
        if (value := entry.get(field))
    )
    return StudioCase(integration, owner, other, workspace, other_workspace, private_values)


def assert_redacted(response, studio):
    for value in (*studio.private_fixture_values, studio.workspace, studio.other_workspace):
        assert value not in response.text


@pytest.mark.parametrize("integration", catalog_cases())
def test_authenticated_fixture_read(integration, studio):
    endpoint, body = studio.read_request("fixture")
    assert TestClient(app).post(endpoint, json=body).status_code == 401
    response = studio.fixture_receipt()
    row = response.json()
    if integration.family == "b2b":
        assert row["mode"] == "simulation"
        receipts = {item["provider"]: item for item in row["receipts"]}
        receipt = receipts[integration.name]
        assert (receipt["transport"], receipt["provenance"], receipt["status"]) == (
            "fixture",
            "Simulación",
            "Completada",
        )
        assert receipt["outcome"] == ("Canal habilitado" if integration.name == "Slack" else "Encontrado")
    else:
        assert (row["provider"], row["mode"], row["origin"]) == (integration.name, "fixture", "Simulación")
        assert isinstance(row["outcome"], str) and row["outcome"].strip()
    assert_redacted(response, studio)


DRAFT_GAPS = {
    "HubSpot": "B2B only prepares a shared Slack escalation. HubSpot has no local draft of its own.",
    "Zendesk": "B2B only prepares a shared Slack escalation. Zendesk has no local draft of its own.",
    "Slack": "The Slack escalation includes sent=false but the API omits executed.",
}


@pytest.mark.parametrize("integration", catalog_cases(DRAFT_GAPS))
def test_owner_draft_is_local_pending_and_unexecuted(integration, studio, no_provider_io):
    receipt_id = studio.fixture_receipt().json()["id"]
    response = studio.prepare(studio.owner, receipt_id)
    assert response.status_code == 201
    draft = response.json()
    assert draft["status"] == "pending_approval" and draft["sent"] is False
    assert draft.get("origin", draft.get("provenance")) == "Borrador local"
    assert studio.prepare(studio.owner, receipt_id).json() == draft
    assert_redacted(response, studio)
    no_provider_io.assert_not_called()

    if integration.family == "b2b":
        assert draft["preview"] == "B2B-LAB-1A · Atención B2B: revisar el caso de soporte verificado."
        if draft["provider"] == "Slack" and integration.name != "Slack":
            raise MissingContract(DRAFT_GAPS[integration.name])
        if integration.name == "Slack" and "executed" not in draft:
            raise MissingContract(DRAFT_GAPS[integration.name])
    elif integration.family == "retail":
        assert draft["outcome"] == PROPOSALS[integration.name]
    else:
        assert [(item["target"], item["proposal"]) for item in draft["changes"]] == CHANGES[integration.name]
    assert draft["provider"] == integration.name and draft["executed"] is False


B2B_READ_GAP = (
    "The foreign workspace receives HTTP 201 with blocked receipts in sandbox mode, rather than 409."
)
B2B_PREPARE_GAP = "The foreign workspace receives HTTP 404 for the owner's read receipt, rather than 409."


@pytest.mark.parametrize(
    "integration", catalog_cases({connector.provider: B2B_READ_GAP for connector in CONNECTORS})
)
def test_other_workspace_read_returns_409(integration, studio, no_provider_io):
    studio.fixture_receipt()
    response = studio.read(studio.other, "sandbox")
    fixture = studio.read(studio.other, "fixture")
    no_provider_io.assert_not_called()
    statuses = (response.status_code, fixture.status_code)
    if integration.family == "b2b" and statuses == (201, 201):
        row = response.json()
        assert row["status"] == "incomplete"
        assert {receipt["status"] for receipt in row["receipts"]} == {"Bloqueada"}
        assert {receipt["provenance"] for receipt in row["receipts"]} == {"Sin ejecución verificada"}
        assert fixture.json()["status"] == "done"
        assert {receipt["provenance"] for receipt in fixture.json()["receipts"]} == {"Simulación"}
        raise MissingContract(B2B_READ_GAP)
    assert statuses == (409, 409)


@pytest.mark.parametrize(
    "integration", catalog_cases({connector.provider: B2B_PREPARE_GAP for connector in CONNECTORS})
)
def test_other_workspace_prepare_returns_409(integration, studio, no_provider_io):
    receipt_id = studio.fixture_receipt().json()["id"]
    response = studio.prepare(studio.other, receipt_id)
    no_provider_io.assert_not_called()
    if integration.family == "b2b" and response.status_code == 404:
        assert response.json() == {"detail": "Recibo no disponible."}
        raise MissingContract(B2B_PREPARE_GAP)
    assert response.status_code == 409


def test_parity_with_studio_lab_registries():
    registered = {
        "b2b": {connector.provider for connector in CONNECTORS},
        "retail": set(get_args(RetailProvider)),
        "crm": set(get_args(CrmProvider)),
    }
    assert registered["retail"] == PROPOSALS.keys()
    assert registered["crm"] == CHANGES.keys()
    assert len(CATALOG) == len({entry.id for entry in CATALOG}) == sum(map(len, registered.values())) == 20
    assert {
        family: {entry.name for entry in CATALOG if entry.family == family} for family in registered
    } == registered
