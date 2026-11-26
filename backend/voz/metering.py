"""Server-side, idempotent wallet accounting. No client-provided duration or price."""

import calendar
import time
from datetime import UTC, datetime
from decimal import ROUND_CEILING, Decimal

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from .config import settings
from .db import Number, NumberRenewal, NumberTariff, WalletEntry, Workspace


def retail_rate(telephony):
    s = settings()
    base = Decimal(s.agent_base_usd_per_minute) + Decimal(telephony)
    rate = (base * (1 + Decimal(s.usage_markup_percent) / 100)).quantize(
        Decimal("0.0001"), rounding=ROUND_CEILING
    )
    if not rate.is_finite() or rate <= 0:
        raise ValueError("Invalid usage tariff")
    return str(rate)


def rates():
    s = settings()
    rate = retail_rate(s.telephony_usd_per_minute)
    return {
        "plan": "VOZ por consumo",
        "currency": "USD",
        "minuteUsd": str(rate),
        "numberMarginUsd": s.phone_monthly_margin_usd,
        "markupPercent": s.usage_markup_percent,
        "meteringEnabled": s.usage_billing_enabled,
        "billingRule": "Segundos de conversación; importe redondeado al centavo superior por llamada.",
        "costBasis": "Tarifa comercial basada en costos estimados, no en una factura del proveedor.",
    }


def charge_call(db, workspace_id, data):
    s = settings()
    metadata = data.get("metadata", {})
    start = metadata.get("start_time_unix_secs", data.get("start_time_unix_secs", 0))
    # No historical billing, no web previews; only completed telephone conversations.
    if (
        not s.usage_billing_enabled
        or not s.usage_billing_start
        or not isinstance(start, (int, float))
        or start < s.usage_billing_start
        or not metadata.get("phone_call")
    ):
        return
    seconds = metadata.get("call_duration_secs", 0)
    cid = data.get("conversation_id")
    if (
        not isinstance(cid, str)
        or not cid
        or len(cid) > 120
        or not isinstance(seconds, int)
        or not 0 <= seconds <= 86400
    ):
        return
    rate = rates()["minuteUsd"]
    called = metadata.get("phone_call", {})
    called = called.get("agent_number") if isinstance(called, dict) else None
    if called:
        number = db.scalar(select(Number).where(Number.workspace_id == workspace_id, Number.number == called))
        tariff = db.get(NumberTariff, number.sid) if number else None
        if tariff:
            rate = tariff.minute_usd
    amount = int((Decimal(seconds) / 60 * Decimal(rate) * 100).to_integral_value(rounding=ROUND_CEILING))
    key = "call:" + cid
    if db.get(WalletEntry, key):
        return
    try:
        # Savepoint makes a duplicate webhook safe without losing other changes in its transaction.
        with db.begin_nested():
            db.add(
                WalletEntry(
                    id=key,
                    workspace_id=workspace_id,
                    kind="usage",
                    description="Conversación telefónica",
                    amount_cents=-amount,
                    seconds=seconds,
                    rate=rate,
                )
            )
            db.flush()
            db.execute(
                update(Workspace)
                .where(Workspace.id == workspace_id)
                .values(balance_cents=Workspace.balance_cents - amount)
            )
    except IntegrityError:
        pass


def next_month(stamp):
    d = datetime.fromtimestamp(stamp, UTC)
    month = d.month % 12 + 1
    year = d.year + (d.month == 12)
    return int(
        d.replace(year=year, month=month, day=min(d.day, calendar.monthrange(year, month)[1])).timestamp()
    )


def renew_numbers(db):
    for number in db.scalars(select(Number)):
        renewal = db.get(NumberRenewal, number.sid)
        if not renewal:
            db.add(NumberRenewal(number_sid=number.sid, due=next_month(int(time.time()))))
            db.commit()
            continue
        # Serialize workers and balance changes. A number is retained until explicitly released.
        renewal = db.scalar(
            select(NumberRenewal).where(NumberRenewal.number_sid == number.sid).with_for_update()
        )
        while renewal.due <= time.time():
            key = f"rent:{number.sid}:{renewal.due}"
            if not db.get(WalletEntry, key):
                db.add(
                    WalletEntry(
                        id=key,
                        workspace_id=number.workspace_id,
                        kind="number",
                        description="Alquiler mensual " + number.number,
                        amount_cents=-number.monthly_cents,
                    )
                )
                db.execute(
                    update(Workspace)
                    .where(Workspace.id == number.workspace_id)
                    .values(balance_cents=Workspace.balance_cents - number.monthly_cents)
                )
            renewal.due = next_month(renewal.due)
        db.commit()
