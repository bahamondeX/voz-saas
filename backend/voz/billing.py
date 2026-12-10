"""Hosted PEN checkout; only independently verified payments grant USD service credit."""

import hashlib
import hmac
import json
import re
import time
from datetime import UTC, datetime
from decimal import ROUND_CEILING, Decimal, InvalidOperation
from urllib.parse import quote, urlencode, urlsplit
from uuid import NAMESPACE_URL, UUID, uuid5

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, StrictInt, ValidationError, model_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as DB

from .config import settings
from .continuity import checkout_protection, convert_after_payment, lock_workspace
from .db import BillingOrder, BillingPayment, CreditRenewal, WalletEntry, get_db
from .providers import remote
from .retail import PEN_CENTS_PER_UNIT, customer_cents, customer_rates
from .security import current_user, workspace_for
from .welcome import promotion_status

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


def test_checkout():
    # Test-account APP_USR tokens can return live_mode=true for fictitious funds.
    # Keep the provider flag strict and the customer's checkout mode separate.
    s = settings()
    return not s.mercado_pago_live_mode or s.mercado_pago_test_account


async def validate_test_account():
    s = settings()
    if not s.mercado_pago_test_account:
        return
    if not s.acceptance_environment:
        raise RuntimeError("Test-account payments require the isolated acceptance environment.")
    profile = await mercado("users/me")
    if ("test_user" not in profile.get("tags", [])
            or str(profile.get("id")) != s.mercado_pago_collector_id):
        raise RuntimeError("The configured payment account is not the expected test merchant.")


@router.get("/billing")
def overview(request: Request, user=Depends(current_user), db: DB = Depends(get_db)):
    w = workspace_for(db, user)
    promo = promotion_status(db, w.id)
    promotion_ready = bool(promo and (promo["remainingCents"] or promo["pendingCall"]))
    verified = can_top_up(request, w)
    ready = configured() and verified and not promotion_ready
    offers = catalog() if ready else []
    orders = db.scalars(
        select(BillingOrder)
        .where(BillingOrder.workspace_id == w.id)
        .order_by(BillingOrder.created.desc())
        .limit(25)
    )
    seconds, usage_delta = db.execute(
        select(func.coalesce(func.sum(WalletEntry.seconds), 0),
               func.coalesce(func.sum(WalletEntry.amount_cents), 0))
        .where(WalletEntry.workspace_id == w.id, WalletEntry.kind == "usage")
    ).one()
    return {
        "available": ready,
        "reason": ("promotion_available" if promotion_ready else "email_verification" if not verified
                   else "provider_setup" if not ready else None),
        "minimumSoles": 20,
        "maximumSoles": 5000,
        "rates": customer_rates(),
        "balanceCents": customer_cents(w.balance_cents),
        "recordedUsage": {"seconds": seconds, "chargedCents": customer_cents(-usage_delta)},
        "entries": [{"id": e.id, "kind": e.kind, "description": e.description,
                     "amountCents": customer_cents(e.amount_cents), "created": e.created}
                    for e in db.scalars(select(WalletEntry).where(WalletEntry.workspace_id == w.id)
                                        .order_by(WalletEntry.created.desc()).limit(50))],
        "live": not test_checkout(),
        "offers": [item.model_dump() for item in offers],
        "orders": [
            {
                "id": o.id,
                "title": o.title,
                "priceCents": o.price_cents,
                "creditCents": customer_cents(o.credit_cents),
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
    sku: str | None = Field(default=None, min_length=1, max_length=60)
    amountSoles: StrictInt | None = Field(default=None, ge=20, le=5000)
    confirm: bool = False
    requestId: UUID

    @model_validator(mode="after")
    def one_offer(self):
        if (self.sku is None) == (self.amountSoles is None):
            raise ValueError("Elige un importe o un paquete.")
        if self.amountSoles is not None and not self.confirm:
            raise ValueError("Confirma el importe de la recarga.")
        return self


def can_top_up(request, workspace):
    return workspace.purchase_enabled or getattr(request.state, "ob_email_verified", False)


def checkout_offer(body):
    if body.amountSoles is not None:
        amount = body.amountSoles * 100
        return Offer(sku=f"custom-pen-{body.amountSoles}", title="Recarga VOZ",
                     priceCents=amount, creditCents=amount // PEN_CENTS_PER_UNIT)
    return next((o for o in catalog() if o.sku == body.sku), None)


def checkout_result(order):
    if order.status != "ready" or order.expires <= int(time.time()):
        raise HTTPException(409, "Esta orden requiere revisión o ya finalizó. Actualiza tu historial.")
    return {"orderId": order.id, "url": order.checkout_url}


@router.post("/billing/checkout")
async def checkout(body: Checkout, request: Request, user=Depends(current_user), db: DB = Depends(get_db)):
    w = lock_workspace(db, workspace_for(db, user).id)
    promo = promotion_status(db, w.id)
    if promo and (promo["remainingCents"] or promo["pendingCall"]):
        raise HTTPException(409, "Tu crédito de bienvenida está disponible. Úsalo antes de recargar.")
    if not configured() or not can_top_up(request, w):
        raise HTTPException(503, "El cobro todavía no está habilitado para tu espacio.")
    offer = checkout_offer(body)
    if not offer:
        raise HTTPException(400, "Paquete no disponible.")
    key = str(body.requestId)
    existing = db.get(BillingOrder, key)
    if existing:
        if existing.workspace_id != w.id:
            raise HTTPException(404, "Orden no encontrada.")
        if existing.sku != offer.sku or existing.price_cents != offer.priceCents:
            raise HTTPException(409, "La orden pertenece a otro paquete.")
        return checkout_result(existing)
    checkout_protection(db, w)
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
        url = data.get("sandbox_init_point" if test_checkout() else "init_point", "")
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
        db.refresh(order, with_for_update=True)
        if order.status == "creating":
            order.preference_id, order.checkout_url, order.status = str(data["id"]), url, "ready"
        db.commit()
    except (HTTPException, ValueError, IntegrityError):
        db.rollback()
        order = db.get(BillingOrder, key, with_for_update=True, populate_existing=True)
        if order.status == "creating":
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
    return apply_payment(db, data, payment_id)


def apply_payment(db, data, payment_id, order_id=None):
    s = settings()
    if (
        str(data.get("id")) != payment_id
        or str(data.get("collector_id")) != s.mercado_pago_collector_id
        or data.get("live_mode") is not s.mercado_pago_live_mode
    ):
        raise HTTPException(400, "Pago ajeno al comercio o al entorno configurado.")
    order = db.get(BillingOrder, order_id or data.get("external_reference")) if order_id or data.get("external_reference") else None
    if order:
        workspace = lock_workspace(db, order.workspace_id)
        order = db.scalar(select(BillingOrder).where(BillingOrder.id == order.id)
                          .with_for_update().execution_options(populate_existing=True))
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
    if payment.reversed_cents:
        payment.status = "charged_back" if "charged_back" in (status, payment.status) else "refunded"
    elif payment.granted_cents:
        payment.status = "approved"
    elif payment.status not in ("rejected", "cancelled") or status not in ("pending", "in_process"):
        payment.status = status[:30]
    new_net = payment.granted_cents - min(payment.granted_cents, payment.reversed_cents)
    if new_net != old_net:
        workspace.balance_cents += new_net - old_net
    if order.paid_payment_id == payment_id:
        order.status = "reversed" if payment.reversed_cents else "paid"
    elif not order.paid_payment_id:
        if payment.status in ("refunded", "charged_back"):
            order.status = "reversed"
        elif order.status != "reversed" and status in ("pending", "in_process", "rejected", "cancelled"):
            order.status = "pending" if payment.status == "in_process" else payment.status
    if new_net != old_net:
        db.add(WalletEntry(id=f"mp:{payment_id}:{new_net}", workspace_id=order.workspace_id,
                           kind="paid" if new_net > old_net else "refund",
                           description="Recarga Mercado Pago" if new_net > old_net else "Reversión Mercado Pago",
                           amount_cents=new_net - old_net))
    if order.paid_payment_id == payment_id and new_net > 0:
        workspace.purchase_enabled = True
        if new_net > old_net:
            convert_after_payment(db, workspace, order)
    db.commit()
    return {"ok": True}


async def reconcile_workspace_renewals(db, workspace_id):
    """Continue accounting only for previously authorized subscriptions."""
    prior = select(CreditRenewal).where(
        CreditRenewal.workspace_id == workspace_id, CreditRenewal.provider_id.is_not(None),
    )
    for renewal in list(db.scalars(prior)):
        ref = renewal.provider_id
        item = await mercado("preapproval/" + quote(ref, safe=""))
        authorized = item.get("auto_recurring", {})
        if (str(item.get("collector_id")) != settings().mercado_pago_collector_id
                or str(item.get("external_reference")) != renewal.id
                or authorized.get("currency_id") != "PEN"
                or amount_cents(authorized.get("transaction_amount")) != renewal.price_cents
                or authorized.get("frequency") != 1 or authorized.get("frequency_type") != "months"):
            raise HTTPException(409, "La autorización histórica no coincide con la recarga.")
        if item.get("status") in ("pending", "authorized", "paused", "cancelled"):
            renewal.status = item["status"]
            db.commit()
        offset = 0
        for _ in range(20):
            page = await mercado("authorized_payments/search?" + urlencode({
                "preapproval_id": ref, "limit": 50, "offset": offset,
            }))
            invoices = page.get("results", [])
            for invoice in invoices:
                await reconcile_renewal_invoice(db, renewal, invoice)
            offset += len(invoices)
            if not invoices or offset >= page.get("paging", {}).get("total", offset):
                break


async def reconcile_renewal_invoice(db, renewal, invoice):
    if (invoice.get("preapproval_id") != renewal.provider_id or invoice.get("currency_id") != "PEN"
            or amount_cents(invoice.get("transaction_amount")) != renewal.price_cents):
        raise HTTPException(409, "El cobro recurrente no coincide con la autorización.")
    payment_id = str((invoice.get("payment") or {}).get("id", ""))
    if not re.fullmatch(r"[0-9]{1,80}", payment_id):
        return
    data = await mercado("v1/payments/" + payment_id)
    if str(data.get("external_reference")) != renewal.id:
        raise HTTPException(409, "El pago no corresponde a esta autorización.")
    order_id = str(uuid5(NAMESPACE_URL, "voz:renewal:" + renewal.id + ":" + payment_id))
    if not db.get(BillingOrder, order_id):
        try:
            with db.begin_nested():
                db.add(BillingOrder(id=order_id, workspace_id=renewal.workspace_id, sku=renewal.sku,
                                    title="Recarga mensual autorizada", price_cents=renewal.price_cents,
                                    credit_cents=renewal.credit_cents, expires=int(time.time())))
        except IntegrityError:
            pass
    apply_payment(db, data, payment_id, order_id)
