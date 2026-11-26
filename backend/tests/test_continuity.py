# The imported fixture's name is also its pytest injection parameter.
# ruff: noqa: F811

import time
from uuid import uuid4

from test_platform import account, activate, env, mp_payment, payment_settings  # noqa: F401

from voz.billing import apply_payment
from voz.config import settings
from voz.db import BillingOrder, BillingPayment, Number, NumberRenewal, WelcomeGrant, Workspace
from voz.welcome import grant_welcome


def retained_number(db, wid, *, seconds=0):
    now = int(time.time())
    settings().welcome_phone_enabled = True
    settings().welcome_campaign_id = "continuity-test"
    settings().welcome_budget_cost_cents = 2000
    workspace = db.get(Workspace, wid)
    workspace.balance_cents = 0
    workspace.purchase_enabled = False
    grant_welcome(db, workspace, settings().ob_auth_domain, wid)
    number = Number(sid="PNtrial", number="+14155550123", workspace_id=wid, monthly_cents=165, status="active")
    db.add(number)
    db.flush()
    grant = db.get(WelcomeGrant, wid)
    grant.phone_sid = number.sid
    grant.phone_quote_id = str(uuid4())
    grant.release_at = now + 86400
    grant.remaining_seconds = seconds
    db.commit()
    return number


def order_for(db, wid):
    order = BillingOrder(id=str(uuid4()), workspace_id=wid, sku="test", title="Continuar VOZ",
                         price_cents=4000, credit_cents=1000, status="ready", expires=int(time.time()) + 86400)
    db.add(order)
    db.commit()
    return order


def test_approved_topup_keeps_the_sid_and_schedules_its_paid_renewal(env):
    account()
    wid = activate(env)
    payment_settings()
    with env() as db:
        number = retained_number(db, wid)
        order = order_for(db, wid)
        for _ in range(2):
            apply_payment(db, mp_payment(order.id), "9001")
        assert db.get(Workspace, wid).balance_cents == 1000
        assert db.get(Number, number.sid).number == "+14155550123"
        assert db.get(NumberRenewal, number.sid) is not None


def expire_retention(db, number_sid, *, lease=None):
    from voz.db import NumberContinuity

    row = db.get(NumberContinuity, number_sid)
    row.retain_until = int(time.time()) - 1
    if lease is not None:
        row.release_started_at = lease
    db.commit()


def test_concurrent_approvals_and_stale_release_keep_the_number(env):
    import asyncio
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from voz.db import NumberContinuity, WalletEntry
    from voz.welcome_phone import release_number

    if env.kw["bind"].dialect.name != "postgresql":
        import pytest
        pytest.skip("Uses PostgreSQL row locks")
    account()
    wid = activate(env)
    payment_settings()
    with env() as db:
        number = retained_number(db, wid)
        order_id = order_for(db, wid).id
        sid = number.sid
    barrier = Barrier(2)

    def apply():
        with env() as db:
            barrier.wait()
            apply_payment(db, mp_payment(order_id), "9001")

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(apply) for _ in range(2)]
        for future in futures:
            future.result(timeout=5)
    with env() as db:
        row = db.get(NumberContinuity, sid)
        assert row.state == "paid" and row.conversion_order_id == order_id
        assert db.get(WalletEntry, "continuation:" + sid)
        assert db.get(NumberRenewal, sid).due == row.covered_until
        assert db.get(Workspace, wid).balance_cents == 1000
        expire_retention(db, sid)
        asyncio.run(release_number(db, db.get(WelcomeGrant, wid)))
        assert db.get(NumberContinuity, sid).state == "paid"


def test_open_checkout_protects_number_then_refund_keeps_ownership(env):
    import asyncio

    from voz.db import NumberContinuity
    from voz.welcome_phone import release_number

    account()
    wid = activate(env)
    payment_settings()
    with env() as db:
        number = retained_number(db, wid)
        order = order_for(db, wid)
        payment = mp_payment(order.id)
        for status in ("pending", "rejected", "pending"):
            apply_payment(db, {**payment, "status": status}, "9001")
        assert db.get(BillingOrder, order.id).status == "rejected"
        for status in ("charged_back", "pending", "approved"):
            apply_payment(db, {**payment, "status": status}, "9001")
            assert db.get(BillingOrder, order.id).status == "reversed"
        assert db.get(BillingPayment, "9001").status == "charged_back"
        assert db.get(Workspace, wid).balance_cents == 0
        pending = order_for(db, wid)
        row = db.get(NumberContinuity, number.sid, populate_existing=True)
        if not row:
            from voz.continuity import continuity_for
            row = continuity_for(db, number, db.get(WelcomeGrant, wid))
        row.retain_until = pending.created
        db.commit()
        asyncio.run(release_number(db, db.get(WelcomeGrant, wid)))
        assert db.get(NumberContinuity, number.sid).state == "retaining"
        for status in ("approved", "approved", "refunded", "pending", "approved"):
            apply_payment(db, {**mp_payment(pending.id), "status": status, "id": 9002}, "9002")
        renewed = db.get(NumberRenewal, number.sid)
        assert renewed.due == row.covered_until
        assert db.get(Workspace, wid).balance_cents == 0
        assert db.get(NumberContinuity, number.sid).state == "paid"
        assert db.get(BillingOrder, pending.id).status == "reversed"
        assert db.get(Number, number.sid).status == "active"


def test_release_timeout_followed_by_payment_and_provider_absence(env, monkeypatch):
    import asyncio

    import httpx
    import respx
    from fastapi import HTTPException

    from voz import welcome_phone
    from voz.continuity import continuity_for
    from voz.db import NumberContinuity

    account()
    wid = activate(env)
    payment_settings()
    with env() as db:
        number = retained_number(db, wid)
        row = continuity_for(db, number, db.get(WelcomeGrant, wid))
        row.retain_until = int(time.time()) - 1
        db.commit()
        monkeypatch.setattr(welcome_phone, "auth", lambda _: ("ACsub", "fixture"))
        url = "https://api.twilio.com/2010-04-01/Accounts/ACsub/IncomingPhoneNumbers/PNtrial.json"
        with respx.mock as mock:
            mock.get(url).respond(200, json={"sid": number.sid, "account_sid": "ACsub", "phone_number": number.number})
            mock.delete(url).mock(side_effect=httpx.ReadTimeout("response lost"))
            try:
                asyncio.run(welcome_phone.release_number(db, db.get(WelcomeGrant, wid)))
            except HTTPException as exc:
                assert exc.status_code == 502
            else:
                raise AssertionError("timeout should require reconciliation")
        assert db.get(NumberContinuity, number.sid).state == "releasing"
        order = order_for(db, wid)
        apply_payment(db, mp_payment(order.id), "9001")
        assert db.get(Workspace, wid).balance_cents == 1000
        assert db.get(NumberRenewal, number.sid) is None
        expire_retention(db, number.sid, lease=int(time.time()) - 40)
        with respx.mock as mock:
            mock.get(url).respond(404, json={"code": 20404})
            asyncio.run(welcome_phone.release_number(db, db.get(WelcomeGrant, wid)))
        assert db.get(NumberContinuity, number.sid).state == "released"
        assert db.get(Number, number.sid).status == "trial-released"


def test_promo_in_flight_settles_separately_from_paid_calls_and_renewal(env, monkeypatch):
    import asyncio
    from unittest.mock import AsyncMock

    from voz import welcome_phone
    from voz.db import NumberContinuity, RelayCharge, WalletEntry, WelcomeCall
    from voz.metering import renew_numbers

    client = account()
    wid = activate(env)
    payment_settings()
    cid = "CA" + "1" * 32
    paid_cid = "CA" + "2" * 32
    with env() as db:
        number = retained_number(db, wid)
        order = order_for(db, wid)
        db.add(WelcomeCall(sid=cid, workspace_id=wid, number_sid=number.sid, reserved_seconds=180))
        db.commit()
        apply_payment(db, mp_payment(order.id), "9001")
        assert client.get("/api/v1/state").json()["numbers"][0]["service"]["mode"] == "paid"
        assert db.get(NumberRenewal, number.sid).due == db.get(NumberContinuity, number.sid).covered_until

        monkeypatch.setattr(welcome_phone, "auth", lambda _: ("ACsub", "fixture"))
        async def status(path, method="GET", *args, **kwargs):
            if method == "POST":
                return {"ok": True}
            return {"sid": path.rsplit("/", 1)[1][:-5], "account_sid": "ACsub",
                    "status": "completed", "duration": "30", "phone_number_sid": number.sid}
        monkeypatch.setattr(welcome_phone, "twilio", status)
        w = db.get(Workspace, wid)
        asyncio.run(welcome_phone.settle_call(db, w, cid))
        assert db.get(WalletEntry, "welcome-call:" + cid).kind == "promotion_usage"
        assert db.get(Workspace, wid).balance_cents == 1000

        async def authenticated(db, wid, request):
            return db.get(Workspace, wid), {"CallSid": paid_cid, "To": number.number}
        monkeypatch.setattr(welcome_phone, "signed_form", authenticated)
        register = AsyncMock(return_value="<Response><Connect/></Response>")
        monkeypatch.setattr(welcome_phone, "register_call", register)
        response = client.post("/api/v1/hooks/twilio/welcome/inbound/" + wid)
        assert "<Connect" in response.text
        assert register.await_count == 1
        assert register.call_args.args[2] == number.number
        assert db.get(RelayCharge, paid_cid).reserved_cents > 0
        for _ in range(2):
            asyncio.run(welcome_phone.settle_call(db, w, paid_cid))
        assert db.get(WalletEntry, "relay-call:" + paid_cid).kind == "usage"
        assert db.get(WalletEntry, "welcome-call:" + paid_cid) is None

        before = db.get(Workspace, wid, populate_existing=True).balance_cents
        renewal = db.get(NumberRenewal, number.sid)
        due = renewal.due
        renew_numbers(db, now=due)
        renew_numbers(db, now=due)
        assert db.get(Workspace, wid).balance_cents == before - number.monthly_cents


def test_overdue_call_is_terminated_and_settled_after_a_lost_response(env, monkeypatch):
    import asyncio

    from fastapi import HTTPException

    from voz import welcome_phone
    from voz.db import WalletEntry, WelcomeCall
    from voz.security import seal

    account()
    wid = activate(env)
    cid = "CA" + "e" * 32
    monkeypatch.setattr(welcome_phone, "SessionLocal", env)
    with env() as db:
        number = retained_number(db, wid)
        workspace = db.get(Workspace, wid)
        workspace.twilio_sid, workspace.twilio_token = "ACsub", seal({"token": "fixture"})
        db.add(WelcomeCall(sid=cid, workspace_id=wid, number_sid=number.sid, status="ready", reserved_seconds=60))
        db.commit()

    stopped = False
    requests = []

    async def carrier(path, method="GET", payload=None, **kwargs):
        nonlocal stopped
        requests.append((method, payload))
        assert path == f"Accounts/ACsub/Calls/{cid}.json" and kwargs["sid"] == "ACsub"
        if method == "POST":
            stopped = True
            raise HTTPException(502, "Response lost")
        return {"sid": cid, "account_sid": "ACsub", "phone_number_sid": "PNtrial",
                "status": "completed" if stopped else "in-progress", "duration": "62" if stopped else None}

    monkeypatch.setattr(welcome_phone, "twilio", carrier)
    asyncio.run(welcome_phone.enforce_call_deadlines())
    assert requests == []
    with env.begin() as db:
        db.get(WelcomeCall, cid).created -= 61
    asyncio.run(welcome_phone.enforce_call_deadlines())
    with env() as db:
        assert db.get(WelcomeCall, cid).status == "ready"
    asyncio.run(welcome_phone.enforce_call_deadlines())
    asyncio.run(welcome_phone.enforce_call_deadlines())
    assert requests == [("GET", None), ("POST", {"Status": "completed"}), ("GET", None)]
    with env() as db:
        assert db.get(WelcomeCall, cid).billed_seconds == 62
        assert db.get(WelcomeGrant, wid).remaining_seconds == 0
        assert db.get(WalletEntry, "welcome-call:" + cid).seconds == 62
