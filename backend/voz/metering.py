"""Server-side, idempotent wallet accounting. No client-provided duration or price."""

import calendar
import re
import time
from datetime import UTC, datetime
from decimal import ROUND_CEILING, Decimal

from sqlalchemy import or_, select, update
from sqlalchemy.exc import IntegrityError

from .config import settings
from .db import (
    CallCorrelation,
    Number,
    NumberContinuity,
    NumberRenewal,
    NumberRentalPeriod,
    NumberTariff,
    WalletEntry,
    WelcomeCall,
    WelcomeGrant,
    Workspace,
)
from .providers import twilio
from .security import unseal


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


def retail_charge_units(rate, seconds):
    return int((Decimal(seconds) / 60 * Decimal(rate) * 100).to_integral_value(rounding=ROUND_CEILING))


async def charge_call(db, workspace_id, data):
    s = settings()
    metadata = data.get("metadata", {})
    initiation = data.get("conversation_initiation_client_data") or {}
    phone_call = metadata.get("phone_call") or {}
    call_sid = (initiation.get("dynamic_variables") or {}).get("voz_call_sid") or phone_call.get("call_sid")
    welcome = db.get(WelcomeCall, call_sid) if call_sid else None
    if welcome and welcome.workspace_id == workspace_id:
        return  # Twilio settles promotional calls in their own balance.
    start = metadata.get("start_time_unix_secs", data.get("start_time_unix_secs", 0))
    # No historical billing, no web previews; only completed telephone conversations.
    if (
        not s.usage_billing_enabled
        or not s.usage_billing_start
        or not isinstance(start, (int, float))
        or start < s.usage_billing_start
        or phone_call.get("type") != "twilio"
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
    key = "call:" + cid
    if db.get(WalletEntry, key) or not isinstance(call_sid, str) or not re.fullmatch(r"CA[0-9a-fA-F]{32}", call_sid):
        return
    if db.get(CallCorrelation, call_sid):
        return
    called = phone_call.get("agent_number")
    number = db.scalar(select(Number).where(Number.workspace_id == workspace_id, Number.number == called))
    workspace = db.get(Workspace, workspace_id)
    if not number or not workspace.twilio_token or not workspace.twilio_sid:
        return
    if db.get(NumberContinuity, number.sid) or db.scalar(select(WelcomeGrant.workspace_id).where(WelcomeGrant.phone_sid == number.sid)):
        return
    twilio_call = await twilio(
        f"Accounts/{workspace.twilio_sid}/Calls/{call_sid}.json", sid=workspace.twilio_sid,
        token=unseal(workspace.twilio_token)["token"], timeout=6,
    )
    if (twilio_call.get("sid") != call_sid or twilio_call.get("account_sid") != workspace.twilio_sid
            or twilio_call.get("status") != "completed" or twilio_call.get("phone_number_sid") != number.sid
            or twilio_call.get("direction") != "inbound"):
        return
    seconds = min(seconds, max(0, int(twilio_call.get("duration") or 0)))
    tariff = db.get(NumberTariff, number.sid)
    rate = tariff.minute_usd if tariff else rates()["minuteUsd"]
    amount = retail_charge_units(rate, seconds)
    try:
        # Savepoint makes a duplicate webhook safe without losing other changes in its transaction.
        with db.begin_nested():
            db.add(CallCorrelation(provider_sid=call_sid, conversation_id=cid, workspace_id=workspace_id,
                                   number_sid=number.sid, billed_seconds=seconds))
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


def renew_numbers(db, *, now=None):
    from .continuity import lock_workspace

    now = int(time.time()) if now is None else now
    numbers = list(db.scalars(select(Number).where(or_(
        ~Number.sid.in_(select(WelcomeGrant.phone_sid).where(WelcomeGrant.phone_sid.is_not(None))),
        Number.sid.in_(select(NumberContinuity.number_sid).where(NumberContinuity.state == "paid")),
    ))))
    for number in numbers:
        workspace = lock_workspace(db, number.workspace_id)
        continuity = db.get(NumberContinuity, number.sid)
        renewal = db.get(NumberRenewal, number.sid)
        if not renewal:
            db.add(NumberRenewal(number_sid=number.sid, due=next_month(now)))
            db.commit()
            continue
        # Serialize workers and balance changes. A number is retained until explicitly released.
        renewal = db.scalar(
            select(NumberRenewal).where(NumberRenewal.number_sid == number.sid).with_for_update()
        )
        if continuity and renewal.due < continuity.covered_until:
            renewal.due = continuity.covered_until
        while renewal.due <= now:
            key = f"rent:{number.sid}:{renewal.due}"
            if not db.get(WalletEntry, key):
                if continuity and workspace.balance_cents < number.monthly_cents:
                    break  # A paid number is suspended until this period is funded.
                if continuity:
                    db.add(NumberRentalPeriod(number_sid=number.sid, starts=renewal.due,
                                              ends=next_month(renewal.due), amount_cents=number.monthly_cents,
                                              funding="paid"))
                db.add(
                    WalletEntry(
                        id=key,
                        workspace_id=number.workspace_id,
                        kind="number",
                        description="Alquiler mensual " + number.number,
                        amount_cents=-number.monthly_cents,
                    )
                )
                workspace.balance_cents -= number.monthly_cents
            renewal.due = next_month(renewal.due)
        db.commit()
