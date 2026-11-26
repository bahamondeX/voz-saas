"""Allocate a welcome benefit without adding it to the paid wallet."""

import hashlib
import time
from decimal import ROUND_CEILING, Decimal

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from .config import settings
from .db import WalletEntry, WelcomeCall, WelcomeCampaign, WelcomeGrant
from .metering import rates
from .retail import customer_cents


def grant_welcome(db, workspace, issuer, subject):
    s = settings()
    if not s.welcome_campaign_id or s.welcome_budget_cost_cents <= 0:
        return
    cost = s.welcome_cost_per_grant_cents
    base_cost = campaign_base_cost("1.15", "0.0085", "0.08", 3, "1.5")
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


def promotion_status(db, workspace_id):
    grant = current_grant(db, workspace_id)
    if not grant:
        return None
    active = trial_applicable(grant)
    seconds = grant.remaining_seconds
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
        "pendingCall": reserved,
        "status": ("active" if with_number else "eligible") if active else
                  ("expired" if grant.expires <= time.time() or grant.released_at else "awaiting_telephony"),
        "grantedCents": customer_cents(grant.credit_units),
        "remainingCents": customer_cents(remaining_units) if active else 0,
        "remainingSeconds": seconds if active else 0,
        "expires": grant.release_at or grant.expires,
    }


def campaign_base_cost(rent_usd, telephony_usd, conversation_usd, phone_minutes, web_minutes):
    """Provider cost in USD cents before tax, LLM and burst surcharges."""
    subtotal = Decimal(rent_usd) + (Decimal(telephony_usd) + Decimal(conversation_usd)) * phone_minutes
    subtotal += Decimal(conversation_usd) * Decimal(web_minutes)
    return int((subtotal * 100).to_integral_value(rounding=ROUND_CEILING))
