"""Read-only, pinned commerce sandbox resources. Credentials never come from Studio inputs."""

import asyncio
import hmac
import time
from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field, SecretStr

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


class StripeGrant(Strict):
    token: SecretStr
    invoice: str = Field(pattern=r"^in_[A-Za-z0-9]+$")
    payment: str = Field(pattern=r"^pi_[A-Za-z0-9]+$")
    case: str = Field(pattern=r"^VOZ-LAB-[A-Za-z0-9-]{6,64}$")


class RetailSandbox(Strict):
    workspace: str = Field(min_length=1, max_length=64)
    shopify: ShopifyGrant | None = None
    stripe: StripeGrant | None = None


Provider = Literal["Shopify", "Stripe", "WhatsApp"]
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


async def stripe(client: httpx.AsyncClient, grant: StripeGrant) -> str:
    if not grant or not grant.token.get_secret_value().startswith("rk_test_"):
        raise ConnectorFailure("denied")
    headers = {"Authorization": "Bearer " + grant.token.get_secret_value()}
    states = []
    for kind, path, ref, statuses in (
        (
            "invoice",
            "invoices",
            grant.invoice,
            {
                "open": "abierta",
                "paid": "pagada",
                "draft": "borrador",
                "void": "anulada",
                "uncollectible": "incobrable",
            },
        ),
        (
            "payment_intent",
            "payment_intents",
            grant.payment,
            {
                "succeeded": "completado",
                "requires_payment_method": "pendiente de método",
                "requires_confirmation": "pendiente de confirmación",
                "processing": "en proceso",
                "requires_action": "pendiente de acción",
                "requires_capture": "pendiente de captura",
                "canceled": "cancelado",
            },
        ),
    ):
        data, _ = await provider_request(
            client, "GET", f"https://api.stripe.com/v1/{path}/{ref}", headers=headers
        )
        if (
            not data
            or data.get("livemode") is not False
            or data.get("object") != kind
            or data.get("id") != ref
            or (data.get("metadata") or {}).get("voz_lab_case") != grant.case
        ):
            raise ConnectorFailure("denied")
        states.append(statuses[data["status"]])
    return f"Factura {states[0]} · pago {states[1]}"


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
        return {
            "Shopify": "Pedido de prueba · enviado",
            "Stripe": "Factura abierta · pago pendiente de confirmación",
        }[provider]
    if provider == "WhatsApp" or not getattr(lab, provider.lower()):
        raise ConnectorFailure("blocked")
    async with (
        asyncio.timeout(6),
        httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=2) as client,
    ):
        if provider == "Shopify":
            return await shopify(client, lab.shopify, proof)
        return await stripe(client, lab.stripe)
