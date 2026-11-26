"""Allocate a welcome benefit without adding it to the paid wallet."""

import hashlib
import time
from decimal import ROUND_CEILING, Decimal

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError

from .config import settings
from .db import NumberContinuity, RelayCharge, WalletEntry, WelcomeCall, WelcomeCampaign, WelcomeGrant
from .metering import rates
from .retail import customer_cents

PROMO_CALL_SECONDS = 180
PROMO_ATTEMPTS = 3


def grant_welcome(db, workspace, issuer, subject):
    s = settings()
    if not s.welcome_campaign_id or s.welcome_budget_cost_cents <= 0:
        return
    cost = s.welcome_cost_per_grant_cents
    phone_voice = Decimal(s.welcome_voice_usd_per_minute)
    phone_model = Decimal(s.welcome_model_usd_per_minute)
    if not phone_voice.is_finite() or phone_voice < Decimal("0.16") or not phone_model.is_finite() or phone_model < 0:
        raise ValueError("Faltan tarifas para la campaña.")
    stream = Decimal(s.welcome_stream_usd_per_minute)
    if not stream.is_finite() or stream < Decimal("0.0044") or s.welcome_fixed_cost_cents < 0:
        raise ValueError("Faltan costes adicionales para la campaña.")
    # Budget every attempt for the agent's full safety ceiling, with one extra carrier minute for rounding.
    agent_minutes = PROMO_ATTEMPTS * (PROMO_CALL_SECONDS // 60)
    carrier_minutes = agent_minutes + PROMO_ATTEMPTS
    usage = (Decimal("0.0085") + stream) * carrier_minutes + (phone_voice + phone_model) * agent_minutes
    base_cost = s.welcome_max_rent_cost_cents + s.welcome_fixed_cost_cents + int(
        (usage * 100).to_integral_value(rounding=ROUND_CEILING)
    )
    if cost < base_cost or s.welcome_days <= 0:
        raise ValueError("El presupuesto por concesión o la vigencia de la campaña no son válidos.")
    units = s.welcome_credit_units
    if units <= 0:
        raise ValueError("Crédito de bienvenida no válido.")
    campaign_id = s.welcome_campaign_id
    if not db.get(WelcomeCampaign, campaign_id):
        try:
            with db.begin_nested():
                db.add(WelcomeCampaign(id=campaign_id, allocated_cost_cents=0, grant_count=0))
        except IntegrityError:
            # Another signup initialized the same campaign.
            pass
    allocated = db.execute(
        update(WelcomeCampaign)
        .where(WelcomeCampaign.id == campaign_id,
               WelcomeCampaign.allocated_cost_cents <= s.welcome_budget_cost_cents - cost)
        .values(allocated_cost_cents=WelcomeCampaign.allocated_cost_cents + cost,
                grant_count=WelcomeCampaign.grant_count + 1)
    ).rowcount
    if not allocated:
        return
    db.add(WelcomeGrant(
        workspace_id=workspace.id, campaign_id=campaign_id, cost_cents=cost, credit_units=units,
        identity_key=hashlib.sha256(f"{issuer}\0{subject}".encode()).hexdigest(),
        expires=int(time.time()) + s.welcome_days * 86400,
    ))
    db.add(WalletEntry(id="welcome:" + workspace.id, workspace_id=workspace.id,
                       kind="promotion", description="Crédito de bienvenida",
                       amount_cents=units))


def current_grant(db, workspace_id, for_update=False):
    stmt = select(WelcomeGrant).where(WelcomeGrant.workspace_id == workspace_id)
    if for_update:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    return db.scalar(stmt)


def trial_applicable(grant):
    return bool(settings().welcome_phone_enabled and grant and grant.expires > time.time()
                and not grant.released_at and (not grant.release_at or grant.release_at > time.time()))


def trial_for_number(grant, provider_cents):
    return bool(trial_applicable(grant) and not grant.phone_quote_id
                and provider_cents <= settings().welcome_max_rent_cost_cents)


def promotional_attempts(db, workspace_id):
    return db.scalar(select(func.count()).select_from(WelcomeCall)
                     .outerjoin(RelayCharge, RelayCharge.call_sid == WelcomeCall.sid)
                     .where(WelcomeCall.workspace_id == workspace_id, RelayCharge.call_sid.is_(None)))


def promotion_status(db, workspace_id):
    grant = current_grant(db, workspace_id)
    if not grant:
        return None
    service = db.get(NumberContinuity, grant.phone_sid) if grant.phone_sid else None
    active = trial_applicable(grant) and (not service or service.state in ("promotional", "retaining"))
    seconds = grant.remaining_seconds if not grant.phone_sid or promotional_attempts(db, workspace_id) < PROMO_ATTEMPTS else 0
    with_number = grant.phone_sid is not None
    reserved = bool(with_number and seconds == 0 and db.scalar(select(WelcomeCall.sid).where(
        WelcomeCall.workspace_id == workspace_id, WelcomeCall.status != "settled",
    ).limit(1)))
    remaining_units = (
        int((Decimal(seconds) / 60 * Decimal(rates()["minuteUsd"]) * 100).to_integral_value(
            rounding=ROUND_CEILING))
        if with_number else grant.credit_units
    )
    return {
        "pendingCall": reserved and active,
        "status": "converted" if service and service.state == "paid" else ("active" if with_number else "eligible") if active else
                  ("expired" if grant.expires <= time.time() or grant.released_at else "awaiting_telephony"),
        "grantedCents": customer_cents(grant.credit_units),
        "remainingCents": customer_cents(remaining_units) if active else 0,
        "remainingSeconds": seconds if active else 0,
        "expires": grant.release_at or grant.expires,
    }
