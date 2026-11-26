"""Same-SID continuation. All number decisions acquire the workspace lock first."""

import time

from fastapi import HTTPException
from sqlalchemy import select

from .config import settings
from .db import (
    BillingOrder,
    Number,
    NumberContinuity,
    NumberRenewal,
    NumberRentalPeriod,
    WalletEntry,
    WelcomeCall,
    WelcomeGrant,
    Workspace,
)


def lock_workspace(db, workspace_id):
    return db.scalar(select(Workspace).where(Workspace.id == workspace_id)
                     .with_for_update().execution_options(populate_existing=True))


def managed_number(db, workspace_id):
    grant = db.get(WelcomeGrant, workspace_id, populate_existing=True)
    number = db.get(Number, grant.phone_sid, populate_existing=True) if grant and grant.phone_sid else None
    if number and number.workspace_id == workspace_id and not number.eleven_id:
        return grant, number
    return None, None


def add_continuity(db, number, grant, purchased_at, *, legacy=False):
    from .metering import next_month

    covered_until = next_month(purchased_at)
    buffer_until = covered_until - 86400
    retention = min(14, max(1, settings().welcome_number_grace_days)) * 86400
    retain_until = min(buffer_until, grant.expires + retention)
    if legacy and grant.release_at is not None:
        # Preserve an existing offer while anchoring the financial period to the original purchase.
        retain_until = min(buffer_until, max(retain_until, grant.release_at))
    row = NumberContinuity(number_sid=number.sid, covered_from=purchased_at,
                           covered_until=covered_until, retain_until=retain_until,
                           state="released" if grant.released_at or number.status == "trial-released" else "promotional")
    db.add(row)
    db.add(NumberRentalPeriod(number_sid=number.sid, starts=purchased_at, ends=covered_until,
                              amount_cents=number.monthly_cents, funding="promotion"))
    return row


def continuity_for(db, number, grant):
    """Initialize legacy promotional rows under the owning workspace lock."""
    row = db.get(NumberContinuity, number.sid, populate_existing=True)
    if row is None:
        purchase = db.get(WalletEntry, "purchase:" + number.sid)
        row = add_continuity(db, number, grant, purchase.created if purchase else grant.created, legacy=True)
        db.flush()
    return row


def open_call(db, number_sid):
    return db.scalar(select(WelcomeCall.sid).where(WelcomeCall.number_sid == number_sid,
                                                   WelcomeCall.status != "settled").limit(1))


def payment_deadline(db, workspace_id, row):
    """Allow an existing order time to settle, with a fixed cutoff before the next carrier period."""
    expiry = db.scalar(
        select(BillingOrder.expires).where(
            BillingOrder.workspace_id == workspace_id, BillingOrder.created >= row.covered_from,
            BillingOrder.created <= row.retain_until,
            BillingOrder.status.in_(("creating", "ready", "pending", "review")),
        ).order_by(BillingOrder.expires.desc()).limit(1)
    )
    return min(row.covered_until - 43200, max(row.retain_until, (expiry + 3600) if expiry else 0))


def convert_after_payment(db, workspace, order):
    grant, number = managed_number(db, workspace.id)
    if not number or number.status != "active" or grant.released_at:
        return False
    row = continuity_for(db, number, grant)
    if row.state not in ("promotional", "retaining") or workspace.balance_cents <= 0:
        return False
    # Approval is a database-only switch. Keep the validated signed relay, resource and agent.
    if time.time() >= row.covered_until:
        return False
    row.state, row.converted_at, row.conversion_order_id = "paid", int(time.time()), order.id
    grant.release_at = None  # Historical grant and calls remain available for audit.
    if not db.get(NumberRenewal, number.sid):
        db.add(NumberRenewal(number_sid=number.sid, due=row.covered_until))
    db.add(WalletEntry(id="continuation:" + number.sid, workspace_id=workspace.id, kind="number_continued",
                       description="Número conservado. Primer período ya cubierto.", amount_cents=0))
    return True


def checkout_protection(db, workspace):
    """Called with workspace locked before admitting a new checkout."""
    grant, number = managed_number(db, workspace.id)
    if not number:
        return
    row = continuity_for(db, number, grant)
    if row.state == "releasing":
        raise HTTPException(409, "Twilio está confirmando la liberación. Consulta el estado del número.")
    if row.state in ("promotional", "retaining") and time.time() >= row.retain_until:
        raise HTTPException(409, "Venció el plazo para conservar el número. Revisa tus órdenes anteriores.")


def number_service(db, number, workspace):
    row = db.get(NumberContinuity, number.sid)
    renewal = db.get(NumberRenewal, number.sid)
    if row is None:
        return {"mode": "paid" if renewal else None, "state": number.status,
                "retainUntil": None, "renewAt": renewal.due if renewal else None}
    state = row.state
    if state == "paid":
        state = "active" if workspace.balance_cents > 0 and renewal and renewal.due > time.time() else "suspended"
    if state == "promotional":
        grant = db.get(WelcomeGrant, workspace.id)
        if grant.expires <= time.time() or (grant.remaining_seconds <= 0 and not open_call(db, number.sid)):
            state = "retaining"
    return {"mode": "paid" if row.state == "paid" else "promotion", "state": state,
            "retainUntil": payment_deadline(db, workspace.id, row) if row.state in ("promotional", "retaining") else None,
            "renewAt": renewal.due if renewal else None,
            "coveredUntil": row.covered_until if not renewal else renewal.due}
