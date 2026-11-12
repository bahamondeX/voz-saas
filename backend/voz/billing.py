"""Hosted PEN checkout; only independently verified payments grant USD service credit."""

import hashlib
import hmac
import json
import re
import time
from datetime import UTC, datetime
from decimal import ROUND_CEILING, Decimal, InvalidOperation
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, StrictInt, ValidationError
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as DB

from .config import settings
from .db import BillingOrder, BillingPayment, Workspace, get_db
from .providers import remote
from .security import current_user, workspace_for

router = APIRouter(prefix="/api/v1")


class Offer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sku: str = Field(pattern=r"^[a-z0-9_-]{1,60}$")
    title: str = Field(min_length=1, max_length=120)
    priceCents: StrictInt = Field(ge=100, le=1_000_000)
    creditCents: StrictInt = Field(ge=100, le=1_000_000)


def catalog():
    try:
        raw = json.loads(settings().billing_catalog_json)
        if not isinstance(raw, list) or len(raw) > 20:
            raise ValueError()
        offers = [Offer.model_validate(item) for item in raw]
        if len({item.sku for item in offers}) != len(offers):
            raise ValueError()
        return offers
    except (ValueError, TypeError, ValidationError):
        raise HTTPException(503, "VOZ debe revisar las tarifas antes de habilitar pagos.")


def configured():
    s = settings()
    return bool(
        s.payments_enabled
        and s.providers_ready
        and s.mercado_pago_access_token
        and s.mercado_pago_webhook_secret
        and s.mercado_pago_collector_id
        and s.api_url.startswith("https://")
        and s.app_url.startswith("https://")
    )


async def mercado(path, method="GET", payload=None):
    return await remote(
        method,
        "https://api.mercadopago.com/" + path,
        headers={"Authorization": "Bearer " + settings().mercado_pago_access_token},
        payload=payload,
        timeout=10,
    )


@router.get("/billing")
def overview(user=Depends(current_user), db: DB = Depends(get_db)):
    w = workspace_for(db, user)
    ready = configured() and w.purchase_enabled
    offers = catalog() if ready else []
    orders = db.scalars(
        select(BillingOrder)
        .where(BillingOrder.workspace_id == w.id)
        .order_by(BillingOrder.created.desc())
        .limit(25)
    )
    return {
        "available": bool(ready and offers),
        "live": settings().mercado_pago_live_mode,
        "offers": [item.model_dump() for item in offers],
        "orders": [
            {
                "id": o.id,
                "title": o.title,
                "priceCents": o.price_cents,
                "creditCents": o.credit_cents,
                "currency": o.currency,
                "status": o.status,
                "created": o.created,
                "checkoutUrl": o.checkout_url if o.status == "ready" and o.expires > time.time() else None,
            }
            for o in orders
        ],
    }


class Checkout(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sku: str = Field(min_length=1, max_length=60)
    requestId: UUID


def checkout_result(order):
    if order.status != "ready" or order.expires <= int(time.time()):
        raise HTTPException(409, "Esta orden requiere revisión o ya finalizó. Actualiza tu historial.")
    return {"orderId": order.id, "url": order.checkout_url}


@router.post("/billing/checkout")
async def checkout(body: Checkout, user=Depends(current_user), db: DB = Depends(get_db)):
    w = workspace_for(db, user)
    if not configured() or not w.purchase_enabled:
        raise HTTPException(503, "El cobro todavía no está habilitado para tu espacio.")
    key = str(body.requestId)
    existing = db.get(BillingOrder, key)
    if existing:
        if existing.workspace_id != w.id:
            raise HTTPException(404, "Orden no encontrada.")
        if existing.sku != body.sku:
            raise HTTPException(409, "La orden pertenece a otro paquete.")
        return checkout_result(existing)
    offer = next((o for o in catalog() if o.sku == body.sku), None)
    if not offer:
        raise HTTPException(400, "Paquete no disponible.")
    now = int(time.time())
    order = BillingOrder(
        id=key,
        workspace_id=w.id,
        sku=offer.sku,
        title=offer.title,
        price_cents=offer.priceCents,
        credit_cents=offer.creditCents,
        created=now,
        expires=now + 86400,
    )
    db.add(order)
    try:
        db.commit()  # Persist before the external side effect; never blindly recreate a preference.
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "La orden ya se está procesando. Actualiza tu historial.")
    s = settings()
    try:
        data = await mercado(
            "checkout/preferences",
            "POST",
            {
                "items": [
                    {
                        "id": offer.sku,
                        "title": offer.title,
                        "quantity": 1,
                        "currency_id": "PEN",
                        "unit_price": offer.priceCents / 100,
                    }
                ],
                "external_reference": order.id,
                "notification_url": s.api_url.rstrip("/") + "/api/v1/hooks/mercadopago",
                "back_urls": {
                    key: s.app_url.rstrip("/") + "/panel?billing=" + key
                    for key in ("success", "pending", "failure")
                },
                "auto_return": "approved",
                "expires": True,
                "expiration_date_to": datetime.fromtimestamp(order.expires, UTC).isoformat(),
            },
        )
        url = data.get("init_point" if s.mercado_pago_live_mode else "sandbox_init_point", "")
        parsed = urlsplit(url)
        if (
            parsed.scheme != "https"
            or parsed.hostname
            not in {
                "www.mercadopago.com.pe",
                "www.mercadopago.com",
                "sandbox.mercadopago.com.pe",
                "sandbox.mercadopago.com",
            }
            or parsed.username
            or parsed.password
            or parsed.port not in (None, 443)
            or not data.get("id")
        ):
            raise ValueError("invalid checkout response")
        order.preference_id, order.checkout_url, order.status = str(data["id"]), url, "ready"
        db.commit()
    except (HTTPException, ValueError, IntegrityError):
        db.rollback()
        order = db.get(BillingOrder, key)
        order.status = "review"
        db.commit()
        raise HTTPException(502, "El checkout quedó pendiente de revisión. No repitas el pago.")
    return checkout_result(order)


def signed_payment_id(request):
    s = settings()
    if not (s.mercado_pago_webhook_secret and s.mercado_pago_access_token and s.mercado_pago_collector_id):
        raise HTTPException(503, "Webhook de pagos pendiente de configuración.")
    payment_id = request.query_params.get("data.id", "")
    request_id = request.headers.get("x-request-id", "")
    try:
        parts = [part.strip().split("=", 1) for part in request.headers.get("x-signature", "").split(",")]
        ts = next(value for key, value in parts if key == "ts")
        signatures = [value for key, value in parts if key == "v1"]
        # Only payment IDs are handled here, not IPN or merchant_order callbacks.
        # Current notifications use milliseconds; older examples use seconds.
        stamp = int(ts)
        seconds = stamp / 1000 if stamp >= 1_000_000_000_000 else stamp
        if (
            not re.fullmatch(r"[0-9]{1,80}", payment_id)
            or not request_id
            or len(request_id) > 200
            or abs(time.time() - seconds) > 600
        ):
            raise ValueError()
        template = f"id:{payment_id};request-id:{request_id};ts:{ts};"
        expected = hmac.new(
            s.mercado_pago_webhook_secret.encode(), template.encode(), hashlib.sha256
        ).hexdigest()
        if not any(hmac.compare_digest(expected, value) for value in signatures):
            raise ValueError()
        return payment_id
    except (ValueError, StopIteration):
        raise HTTPException(401, "Firma de pago no válida.")


def amount_cents(value):
    try:
        amount = Decimal(str(value)) * 100
        if not amount.is_finite() or amount != amount.to_integral_value() or amount < 0:
            raise ValueError()
        return int(amount)
    except (InvalidOperation, ValueError, TypeError):
        raise HTTPException(400, "Importe del proveedor no válido.")


@router.post("/hooks/mercadopago")
async def payment_hook(request: Request, db: DB = Depends(get_db)):
    payment_id = signed_payment_id(request)
    # The notification and redirect cannot grant credit. Read the authoritative payment.
    data = await mercado("v1/payments/" + payment_id)
    s = settings()
    if (
        str(data.get("id")) != payment_id
        or str(data.get("collector_id")) != s.mercado_pago_collector_id
        or data.get("live_mode") is not s.mercado_pago_live_mode
    ):
        raise HTTPException(400, "Pago ajeno al comercio o al entorno configurado.")
    order = db.scalar(
        select(BillingOrder).where(BillingOrder.id == data.get("external_reference")).with_for_update()
    )
    if not order:
        return {"ok": True}  # A legitimate payment in this merchant account, outside VOZ.
    if (
        data.get("currency_id") != order.currency
        or amount_cents(data.get("transaction_amount")) != order.price_cents
    ):
        raise HTTPException(400, "El pago no coincide con la orden.")
    payment = db.get(BillingPayment, payment_id)
    if payment and payment.order_id != order.id:
        raise HTTPException(409, "El pago ya está asociado a otra orden.")
    if not payment:
        payment = BillingPayment(
            id=payment_id, order_id=order.id, status="pending", granted_cents=0, reversed_cents=0
        )
        db.add(payment)
    status = str(data.get("status", ""))
    refunded = min(order.price_cents, amount_cents(data.get("transaction_amount_refunded", 0)))
    reversal = int(
        (Decimal(order.credit_cents) * refunded / order.price_cents).to_integral_value(rounding=ROUND_CEILING)
    )
    if status in ("refunded", "charged_back"):
        reversal = order.credit_cents
    old_net = payment.granted_cents - min(payment.granted_cents, payment.reversed_cents)
    payment.reversed_cents = max(payment.reversed_cents, reversal)
    if status == "approved" and not payment.granted_cents:
        if order.paid_payment_id and order.paid_payment_id != payment_id:
            payment.status = "duplicate_review"  # Never double-credit a second real payment.
            db.commit()
            return {"ok": True, "review": True}
        order.paid_payment_id = payment_id
        payment.granted_cents = order.credit_cents
    payment.status = status[:30]
    new_net = payment.granted_cents - min(payment.granted_cents, payment.reversed_cents)
    if new_net != old_net:
        # Atomic balance arithmetic also serializes against a concurrent phone purchase.
        db.execute(
            update(Workspace)
            .where(Workspace.id == order.workspace_id)
            .values(balance_cents=Workspace.balance_cents + new_net - old_net)
        )
    if order.paid_payment_id == payment_id:
        order.status = "reversed" if payment.reversed_cents else "paid"
    elif status in ("refunded", "charged_back") and not order.paid_payment_id:
        order.status = "reversed"
    db.commit()
    return {"ok": True}
