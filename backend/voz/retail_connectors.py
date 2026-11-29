"""Read-only, pinned commerce sandbox resources. Credentials never come from Studio inputs."""

import asyncio
import hmac
import time
from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field, SecretStr, model_validator

from .b2b_connectors import ConnectorFailure, provider_request


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ShopifyGrant(Strict):
    shop: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,60}\.myshopify\.com$")
    token: SecretStr
    order: str = Field(pattern=r"^gid://shopify/Order/[0-9]+$")
    # A short-lived random proof issued out of band to this designated test identity.
    identity_proof: SecretStr = Field(min_length=24)
    proof_expires: int
    subject_tag: str = Field(pattern=r"^VOZ-LAB-[A-Za-z0-9-]{6,64}$")


class RetailSandbox(Strict):
    workspace: str = Field(min_length=1, max_length=64)
    shopify: ShopifyGrant | None = None

    @model_validator(mode="before")
    @classmethod
    def discard_retired_grant(cls, value):
        # Older lab inventories can still contain a credential for the retired provider.
        if isinstance(value, dict) and "stripe" in value:
            return {key: item for key, item in value.items() if key != "stripe"}
        return value


Provider = Literal["Shopify", "WhatsApp"]
Mode = Literal["fixture", "sandbox"]
FIXTURE_PROOF = "CLIENTE-DEMO"
FULFILLMENT = {
    "FULFILLED": "enviado",
    "UNFULFILLED": "pendiente de envío",
    "PARTIALLY_FULFILLED": "enviado parcialmente",
    "IN_PROGRESS": "en preparación",
    "ON_HOLD": "en espera",
    "SCHEDULED": "programado",
}


async def shopify(client: httpx.AsyncClient, grant: ShopifyGrant, proof: SecretStr | None) -> str:
    if (
        not grant
        or not proof
        or grant.proof_expires <= time.time()
        or not hmac.compare_digest(
            proof.get_secret_value().encode(), grant.identity_proof.get_secret_value().encode()
        )
    ):
        raise ConnectorFailure("denied")
    url = f"https://{grant.shop}/admin/api/2026-10/graphql.json"
    headers = {"X-Shopify-Access-Token": grant.token.get_secret_value()}

    async def query(document, variables):
        result, _ = await provider_request(
            client, "POST", url, headers=headers, json={"query": document, "variables": variables}
        )
        if not result or result.get("errors") or not isinstance(result.get("data"), dict):
            raise ConnectorFailure("protocol")
        return result["data"]

    identity = await query(
        "query { shop { myshopifyDomain plan { partnerDevelopment } } currentAppInstallation { accessScopes { handle } } }",
        {},
    )
    store = identity["shop"]
    scopes = {x["handle"] for x in identity["currentAppInstallation"]["accessScopes"]}
    if (
        store["myshopifyDomain"] != grant.shop
        or store["plan"]["partnerDevelopment"] is not True
        or scopes != {"read_orders"}
    ):
        raise ConnectorFailure("denied")
    order = (
        await query(
            "query($id: ID!) { order(id: $id) { id test tags displayFulfillmentStatus } }",
            {"id": grant.order},
        )
    )["order"]
    if (
        not order
        or order["test"] is not True
        or order["id"] != grant.order
        or grant.subject_tag not in order["tags"]
    ):
        raise ConnectorFailure("denied")
    return "Pedido de prueba · " + FULFILLMENT[order["displayFulfillmentStatus"]]


class DeliveryStatus(BaseModel):
    id: str
    status: Literal["sent", "delivered", "read", "failed"]


def fixture_delivery() -> str:
    # Synthetic status in the provider webhook shape. It belongs to a previous fictitious message.
    event = {
        "entry": [
            {
                "changes": [
                    {
                        "field": "messages",
                        "value": {"statuses": [{"id": "wamid.VOZLAB", "status": "delivered"}]},
                    }
                ]
            }
        ]
    }
    status = DeliveryStatus.model_validate(event["entry"][0]["changes"][0]["value"]["statuses"][0])
    assert status.id == "wamid.VOZLAB" and status.status == "delivered"
    return "Fixture local · estado de ejemplo: entregado"


async def lookup(provider: Provider, mode: Mode, lab: RetailSandbox, proof: SecretStr | None) -> str:
    if mode == "fixture":
        if provider == "Shopify" and (not proof or proof.get_secret_value() != FIXTURE_PROOF):
            raise ConnectorFailure("denied")
        if provider == "WhatsApp":
            return fixture_delivery()
        return "Pedido de prueba · enviado"
    if provider == "WhatsApp" or not lab.shopify:
        raise ConnectorFailure("blocked")
    async with (
        asyncio.timeout(6),
        httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=2) as client,
    ):
        return await shopify(client, lab.shopify, proof)
