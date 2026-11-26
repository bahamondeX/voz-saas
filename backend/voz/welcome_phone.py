"""Signed inbound relay for promotional numbers and their paid continuation."""

import asyncio
import base64
import hashlib
import hmac
import re
import time
from decimal import ROUND_CEILING, Decimal

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from sqlalchemy import or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session as DB

from .config import settings
from .continuity import (
    continuity_for,
    convert_after_payment,
    lock_workspace,
    managed_number,
    open_call,
    payment_deadline,
)
from .db import (
    BillingOrder,
    Number,
    NumberContinuity,
    NumberRenewal,
    NumberTariff,
    Operation,
    RelayCharge,
    SessionLocal,
    WalletEntry,
    WelcomeCall,
    WelcomeGrant,
    Workspace,
    get_db,
)
from .metering import rates
from .providers import twilio
from .security import seal, unseal
from .welcome import PROMO_ATTEMPTS, PROMO_CALL_SECONDS, current_grant, promotional_attempts, trial_applicable

router = APIRouter(prefix="/api/v1/hooks/twilio/welcome")
PREFIX = "/api/v1/hooks/twilio/welcome/"
REJECT = '<?xml version="1.0" encoding="UTF-8"?><Response><Reject reason="busy"/></Response>'
TWILIO = "https://api.twilio.com/2010-04-01"


def welcome_urls(workspace_id):
    base = settings().api_url.rstrip("/") + PREFIX
    return {
        "VoiceMethod": "POST", "VoiceUrl": base + "inbound/" + workspace_id,
        "StatusCallbackMethod": "POST", "StatusCallback": base + "status/" + workspace_id,
    }


async def verify_relay_number(db, workspace, number):
    account, token = auth(workspace)
    data = await twilio(f"Accounts/{account}/IncomingPhoneNumbers/{number.sid}.json",
                        sid=account, token=token, timeout=6)
    expected = welcome_urls(workspace.id)
    if (data.get("sid"), data.get("account_sid"), data.get("phone_number"), data.get("voice_url"),
            data.get("status_callback"), data.get("voice_method"), data.get("status_callback_method")) != (
            number.sid, account, number.number, expected["VoiceUrl"], expected["StatusCallback"], "POST", "POST"):
        raise HTTPException(502, "Twilio aún no confirma el enrutamiento de este número.")
    w = lock_workspace(db, workspace.id)
    grant, owned = managed_number(db, w.id)
    if not owned or owned.sid != number.sid or owned.status not in ("active", "connecting"):
        raise HTTPException(409, "El número requiere conciliación.")
    row = continuity_for(db, owned, grant)
    if row.state in ("releasing", "released"):
        raise HTTPException(409, "El número está en proceso de liberación.")
    owned.status = "active"
    quote = db.get(Operation, grant.phone_quote_id) if grant.phone_quote_id else None
    lock = db.get(Operation, f"{w.id}:phone-lock")
    if quote and quote.workspace_id == w.id and quote.status == "purchased":
        quote.status = "done"
        if lock:
            db.delete(lock)
    paid = db.scalar(select(BillingOrder).where(BillingOrder.workspace_id == w.id,
                                                BillingOrder.status == "paid", BillingOrder.paid_payment_id.is_not(None),
                                                BillingOrder.created >= row.covered_from)
                     .order_by(BillingOrder.created.desc()).limit(1))
    if paid:
        convert_after_payment(db, w, paid)
    db.commit()


def agent_audio(config):
    conversation = config["conversation_config"]
    conversation["asr"] = {"user_input_audio_format": "ulaw_8000"}
    conversation["tts"]["agent_output_audio_format"] = "ulaw_8000"
    conversation["conversation"]["max_duration_seconds"] = PROMO_CALL_SECONDS
    config.setdefault("platform_settings", {}).update({
        "auth": {"enable_auth": True}, "call_limits": {"agent_concurrency_limit": 1},
    })
    config["conversation_config"]["agent"]["dynamic_variables"] = {
        "dynamic_variable_placeholders": {"voz_call_sid": "CA00000000000000000000000000000000"},
    }


def auth(workspace):
    return workspace.twilio_sid, unseal(workspace.twilio_token)["token"]


async def signed_form(db, wid, request):
    w = db.get(Workspace, wid)
    if not w or not w.twilio_sid or not w.twilio_token:
        raise HTTPException(403, "Firma de telefonía no válida.")
    form = await request.form()
    if any(not isinstance(value, str) for _, value in form.multi_items()):
        raise HTTPException(403, "Firma de telefonía no válida.")
    raw = settings().api_url.rstrip("/") + request.url.path
    for key in sorted(set(form.keys())):
        for value in sorted(set(form.getlist(key))):
            raw += key + value
    sid, token = auth(w)
    expected = base64.b64encode(hmac.new(token.encode(), raw.encode(), hashlib.sha1).digest()).decode()
    if (not hmac.compare_digest(expected, request.headers.get("x-twilio-signature", ""))
            or form.get("AccountSid") != sid or not re.fullmatch(r"CA[a-fA-F0-9]{32}", form.get("CallSid", ""))):
        raise HTTPException(403, "Firma de telefonía no válida.")
    return w, form


def number_rate(db, sid):
    tariff = db.get(NumberTariff, sid)
    return tariff.minute_usd if tariff else rates()["minuteUsd"]


def call_units(seconds, rate):
    return int((Decimal(seconds) * Decimal(rate) * 100 / 60).to_integral_value(rounding=ROUND_CEILING))


def xml_reply(content):
    return Response(content, media_type="application/xml", headers={"Cache-Control": "no-store"})


async def register_call(workspace, source, number, call_sid):
    try:
        async with httpx.AsyncClient(timeout=5, follow_redirects=False) as client:
            response = await client.post("https://api.elevenlabs.io/v1/convai/twilio/register-call", headers={
                "xi-api-key": settings().elevenlabs_api_key,
            }, json={
                "agent_id": workspace.agent_id, "from_number": source, "to_number": number,
                "direction": "inbound", "conversation_initiation_client_data": {
                    "dynamic_variables": {"voz_call_sid": call_sid},
                },
            })
        response.raise_for_status()
        twiml = response.json() if "application/json" in response.headers.get("content-type", "") else response.text
        if not isinstance(twiml, str) or len(twiml) > 20_000 or "<Response" not in twiml:
            raise ValueError("Unexpected TwiML")
        return twiml
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(502, "ElevenLabs no confirmó la conexión telefónica.") from exc


@router.post("/inbound/{wid}")
async def inbound(wid: str, request: Request, db: DB = Depends(get_db)):
    w, form = await signed_form(db, wid, request)
    w = lock_workspace(db, w.id)
    grant, number = managed_number(db, w.id)
    if not number or not w.agent_id or number.status != "active" or form.get("To") != number.number:
        return xml_reply(REJECT)
    continuity = continuity_for(db, number, grant)
    cid = form["CallSid"]
    call = db.get(WelcomeCall, cid)
    if call:
        if call.workspace_id == w.id and call.number_sid == number.sid and call.status == "ready" and call.twiml:
            return xml_reply(unseal(call.twiml)["twiml"])
        return xml_reply(REJECT)
    if open_call(db, number.sid):
        return xml_reply(REJECT)
    charge = None
    if continuity.state == "paid":
        renewal = db.get(NumberRenewal, number.sid)
        if not renewal or renewal.due <= time.time() or w.balance_cents <= 0:
            return xml_reply(REJECT)
        rate = number_rate(db, number.sid)
        seconds = min(PROMO_CALL_SECONDS, int(Decimal(w.balance_cents) * 60 / (Decimal(rate) * 100)),
                      int(renewal.due - time.time()))
        if seconds < 1:
            return xml_reply(REJECT)
        units = call_units(seconds, rate)
        w.balance_cents -= units
        charge = RelayCharge(call_sid=cid, reserved_cents=units, minute_rate=rate)
        db.add(WalletEntry(id="relay-reserve:" + cid, workspace_id=w.id, kind="usage_reserve",
                           description="Reserva de llamada pagada", amount_cents=-units))
    elif continuity.state in ("promotional", "retaining") and trial_applicable(grant):
        seconds = min(PROMO_CALL_SECONDS, grant.remaining_seconds)
        if seconds < 1 or promotional_attempts(db, w.id) >= PROMO_ATTEMPTS:
            continuity.state = "retaining"
            db.commit()
            return xml_reply(REJECT)
        grant.remaining_seconds -= seconds
    else:
        return xml_reply(REJECT)
    call = WelcomeCall(sid=cid, workspace_id=w.id, number_sid=number.sid, reserved_seconds=seconds)
    db.add(call)
    if charge:
        db.flush()
        db.add(charge)
    db.commit()
    try:
        twiml = await register_call(w, form.get("From", "anonymous"), number.number, cid)
    except HTTPException:
        # Keep the reservation until Twilio confirms the final state of this call.
        return xml_reply(REJECT)
    locked = db.scalar(select(WelcomeCall).where(WelcomeCall.sid == cid).with_for_update()
                       .execution_options(populate_existing=True))
    if locked.status != "reserved":
        return xml_reply(REJECT)
    locked.twiml, locked.status = seal({"twiml": twiml}), "ready"
    db.commit()
    return xml_reply(twiml)


async def settle_call(db, w, cid, *, terminate=False):
    known = db.get(WelcomeCall, cid)
    if not known or known.workspace_id != w.id or known.status == "settled":
        return
    number_sid, workspace_id = known.number_sid, w.id
    sid, token = auth(w)
    db.rollback()  # Never hold a connection or a lock while waiting for Twilio.
    path = f"Accounts/{sid}/Calls/{cid}.json"
    data = await twilio(path, sid=sid, token=token, timeout=5)
    if (data.get("sid") != cid or data.get("account_sid") != sid
            or data.get("phone_number_sid") not in (None, "", number_sid)):
        raise HTTPException(409, "La llamada no corresponde al número del espacio.")
    if terminate and data.get("status") == "in-progress":
        # Updating an inbound Call supports Status, but not the create-only TimeLimit.
        await twilio(path, "POST", {"Status": "completed"}, sid=sid, token=token, timeout=5)
        return  # The next GET must confirm terminal status and the actual duration.
    if data.get("status") not in ("completed", "busy", "failed", "no-answer", "canceled"):
        return
    w = lock_workspace(db, workspace_id)
    grant = current_grant(db, w.id)
    call = db.scalar(select(WelcomeCall).where(WelcomeCall.sid == cid, WelcomeCall.workspace_id == w.id)
                     .with_for_update().execution_options(populate_existing=True))
    if not call or not grant or call.status == "settled":
        return
    seconds = max(0, int(data.get("duration") or 0))
    call.status, call.twiml, call.billed_seconds = "settled", None, seconds
    charge = db.get(RelayCharge, cid)
    if charge:
        # Start-time billing regime wins, including calls that ended after a refund or conversion.
        units = call_units(seconds, charge.minute_rate)
        w.balance_cents += charge.reserved_cents - units
        db.add(WalletEntry(id="relay-release:" + cid, workspace_id=w.id, kind="usage_reserve_release",
                           description="Liquidación de reserva de llamada", amount_cents=charge.reserved_cents))
        if units:
            db.add(WalletEntry(id="relay-call:" + cid, workspace_id=w.id, kind="usage",
                               description="Conversación telefónica", amount_cents=-units,
                               seconds=seconds, rate=charge.minute_rate))
    else:
        spent_seconds = ((seconds + 59) // 60) * 60
        grant.remaining_seconds = max(0, grant.remaining_seconds + call.reserved_seconds - spent_seconds)
        if seconds:
            rate = number_rate(db, call.number_sid)
            db.add(WalletEntry(id="welcome-call:" + cid, workspace_id=w.id, kind="promotion_usage",
                               description="Llamada de bienvenida", amount_cents=-call_units(spent_seconds, rate),
                               seconds=seconds, rate=rate))
        row = db.get(NumberContinuity, call.number_sid)
        if row and row.state == "promotional" and (
            not grant.remaining_seconds or grant.expires <= time.time() or promotional_attempts(db, w.id) >= PROMO_ATTEMPTS
        ):
            row.state = "retaining"
    db.commit()


@router.post("/status/{wid}")
async def status(wid: str, request: Request, db: DB = Depends(get_db)):
    w, form = await signed_form(db, wid, request)
    await settle_call(db, w, form["CallSid"])
    return {"ok": True}


async def end_due_call(workspace_id, call_sid):
    try:
        with SessionLocal() as db:
            workspace = db.get(Workspace, workspace_id)
            if workspace and workspace.twilio_sid and workspace.twilio_token:
                await settle_call(db, workspace, call_sid, terminate=True)
    except (HTTPException, SQLAlchemyError, ValueError):
        # A lost response leaves the reservation and deadline intact for the next provider check.
        return


async def enforce_call_deadlines():
    with SessionLocal() as db:
        due = db.execute(select(WelcomeCall.workspace_id, WelcomeCall.sid).where(
            WelcomeCall.status.in_(("reserved", "ready")),
            WelcomeCall.created + WelcomeCall.reserved_seconds <= int(time.time()),
        ).order_by(WelcomeCall.created + WelcomeCall.reserved_seconds).limit(20)).all()
    await asyncio.gather(*(end_due_call(wid, cid) for wid, cid in due))


async def watch_call_deadlines():
    while True:
        try:
            await enforce_call_deadlines()
        except SQLAlchemyError:
            print("Call deadline check requires review", flush=True)
        await asyncio.sleep(1)


async def release_number(db, grant):
    w = lock_workspace(db, grant.workspace_id)
    grant, number = managed_number(db, w.id)
    if not number:
        db.rollback()
        return
    row = continuity_for(db, number, grant)
    if row.state not in ("promotional", "retaining", "releasing") or open_call(db, number.sid):
        db.rollback()
        return
    if row.state == "releasing":
        if row.release_started_at and row.release_started_at + 30 > time.time():
            db.rollback()
            return
        row.release_started_at = int(time.time())
    else:
        if grant.expires <= time.time() or grant.remaining_seconds <= 0:
            row.state = "retaining"
        if payment_deadline(db, w.id, row) > time.time():
            db.commit()
            return
        row.state, row.release_started_at = "releasing", int(time.time())
    claim = row.release_started_at
    number_sid, expected_e164 = number.sid, number.number
    db.commit()  # Once claimed, payments can credit the wallet but can no longer convert this number.
    sid, token = auth(w)
    url = f"{TWILIO}/Accounts/{sid}/IncomingPhoneNumbers/{number_sid}.json"
    try:
        async with httpx.AsyncClient(timeout=8, follow_redirects=False) as client:
            lookup = await client.get(url, auth=(sid, token))
            if not carrier_missing(lookup):
                lookup.raise_for_status()
                remote = lookup.json()
                if (remote.get("sid"), remote.get("account_sid"), remote.get("phone_number")) != (
                    number_sid, sid, expected_e164,
                ):
                    raise ValueError("Carrier ownership mismatch")
                response = await client.delete(url, auth=(sid, token))
                if response.status_code != 204 and not carrier_missing(response):
                    response.raise_for_status()
                    raise ValueError("Unexpected carrier response")
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(502, "Twilio no confirmó la liberación del número promocional.") from exc
    lock_workspace(db, w.id)
    row = db.get(NumberContinuity, number_sid, populate_existing=True)
    if row.state != "releasing" or row.release_started_at != claim:
        raise HTTPException(409, "La liberación requiere conciliación.")
    number.status, row.state = "trial-released", "released"
    grant.released_at = int(time.time())
    db.commit()


def carrier_missing(response):
    return response.status_code == 404 and response.json().get("code") == 20404


async def reconcile_welcome(db):
    for call in list(db.scalars(select(WelcomeCall).where(WelcomeCall.status != "settled")
                                .order_by(WelcomeCall.created).limit(20))):
        try:
            await settle_call(db, db.get(Workspace, call.workspace_id), call.sid)
        except (HTTPException, ValueError, SQLAlchemyError):
            db.rollback()
            print("Welcome call reconciliation requires review", flush=True)
    connecting = select(Number).join(WelcomeGrant, WelcomeGrant.phone_sid == Number.sid).where(
        Number.status == "connecting", Number.workspace_id == WelcomeGrant.workspace_id,
        WelcomeGrant.released_at.is_(None),
    ).limit(10)
    for number in list(db.scalars(connecting)):
        try:
            await verify_relay_number(db, db.get(Workspace, number.workspace_id), number)
        except (HTTPException, ValueError, SQLAlchemyError):
            db.rollback()
            print("Number routing confirmation requires review", flush=True)
    expired = select(WelcomeGrant).outerjoin(NumberContinuity, NumberContinuity.number_sid == WelcomeGrant.phone_sid).where(
        WelcomeGrant.phone_sid.is_not(None), WelcomeGrant.released_at.is_(None),
        or_(NumberContinuity.state.is_(None), NumberContinuity.state == "releasing",
            NumberContinuity.state.in_(("promotional", "retaining")) & (NumberContinuity.retain_until <= time.time())),
    ).order_by(NumberContinuity.retain_until.asc().nulls_first()).limit(20)
    for grant in list(db.scalars(expired)):
        try:
            await release_number(db, grant)
        except (HTTPException, ValueError, SQLAlchemyError):
            db.rollback()
            print("Welcome number release requires review", flush=True)
