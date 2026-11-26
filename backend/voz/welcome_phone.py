"""Trial-only incoming call routing. Existing numbers keep their current integration."""

import base64
import hashlib
import hmac
import re
import time
from decimal import ROUND_CEILING, Decimal

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session as DB

from .config import settings
from .db import Number, NumberTariff, WalletEntry, WelcomeCall, WelcomeGrant, Workspace, get_db
from .metering import rates
from .providers import twilio
from .security import seal, unseal
from .welcome import current_grant, trial_applicable

router = APIRouter(prefix="/api/v1/hooks/twilio/welcome")
PREFIX = "/api/v1/hooks/twilio/welcome/"
REJECT = '<?xml version="1.0" encoding="UTF-8"?><Response><Reject reason="busy"/></Response>'
TWILIO = "https://api.twilio.com/2010-04-01"
MAX_CALL_SECONDS = 180


def welcome_urls(workspace_id):
    base = settings().api_url.rstrip("/") + PREFIX
    return {
        "VoiceMethod": "POST", "VoiceUrl": base + "inbound/" + workspace_id,
        "StatusCallbackMethod": "POST", "StatusCallback": base + "status/" + workspace_id,
    }


def agent_audio(config):
    conversation = config["conversation_config"]
    conversation["asr"] = {"user_input_audio_format": "ulaw_8000"}
    conversation["tts"]["agent_output_audio_format"] = "ulaw_8000"
    conversation["conversation"]["max_duration_seconds"] = MAX_CALL_SECONDS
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
    grant = current_grant(db, w.id, for_update=True)
    if not trial_applicable(grant) or not grant.phone_sid or not w.agent_id:
        return xml_reply(REJECT)
    number = db.get(Number, grant.phone_sid)
    if not number or number.workspace_id != w.id or number.status != "active" or form.get("To") != number.number:
        return xml_reply(REJECT)
    cid = form["CallSid"]
    call = db.get(WelcomeCall, cid)
    if call:
        if call.workspace_id == w.id and call.status == "ready" and call.twiml:
            return xml_reply(unseal(call.twiml)["twiml"])
        return xml_reply(REJECT)
    seconds = min(MAX_CALL_SECONDS, grant.remaining_seconds)
    if seconds < 1:
        return xml_reply(REJECT)
    grant.remaining_seconds -= seconds
    call = WelcomeCall(sid=cid, workspace_id=w.id, number_sid=number.sid, reserved_seconds=seconds)
    db.add(call)
    db.commit()
    sid, token = auth(w)
    try:
        await twilio(f"Accounts/{sid}/Calls/{cid}.json", "POST", {"TimeLimit": seconds},
                     sid=sid, token=token, timeout=5)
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


async def settle_call(db, w, cid):
    known = db.get(WelcomeCall, cid)
    if not known or known.workspace_id != w.id or known.status == "settled":
        return
    sid, token = auth(w)
    data = await twilio(f"Accounts/{sid}/Calls/{cid}.json", sid=sid, token=token, timeout=5)
    if (data.get("sid") != cid or data.get("account_sid") != sid
            or data.get("status") not in ("completed", "busy", "failed", "no-answer", "canceled")):
        return
    grant = current_grant(db, w.id, for_update=True)
    call = db.scalar(select(WelcomeCall).where(WelcomeCall.sid == cid, WelcomeCall.workspace_id == w.id)
                     .with_for_update().execution_options(populate_existing=True))
    if not call or not grant or call.status == "settled":
        return
    if data.get("phone_number_sid") not in (None, "", call.number_sid):
        raise HTTPException(409, "La llamada no corresponde al número de bienvenida.")
    seconds = max(0, int(data.get("duration") or 0))
    call.status, call.twiml, call.billed_seconds = "settled", None, seconds
    grant.remaining_seconds += max(0, call.reserved_seconds - seconds)
    if seconds:
        tariff = db.get(NumberTariff, call.number_sid)
        rate = tariff.minute_usd if tariff else rates()["minuteUsd"]
        units = int((Decimal(seconds) / 60 * Decimal(rate) * 100).to_integral_value(rounding=ROUND_CEILING))
        db.add(WalletEntry(id="welcome-call:" + cid, workspace_id=w.id, kind="promotion_usage",
                           description="Llamada de bienvenida", amount_cents=-units, seconds=seconds, rate=rate))
    db.commit()


@router.post("/status/{wid}")
async def status(wid: str, request: Request, db: DB = Depends(get_db)):
    w, form = await signed_form(db, wid, request)
    await settle_call(db, w, form["CallSid"])
    return {"ok": True}


async def release_number(db, grant):
    number = db.get(Number, grant.phone_sid)
    if number is None or number.workspace_id != grant.workspace_id or number.eleven_id:
        raise HTTPException(409, "El número de bienvenida requiere revisión.")
    w = db.get(Workspace, grant.workspace_id)
    sid, token = auth(w)
    try:
        async with httpx.AsyncClient(timeout=8, follow_redirects=False) as client:
            response = await client.delete(f"{TWILIO}/Accounts/{sid}/IncomingPhoneNumbers/{number.sid}.json",
                                           auth=(sid, token))
        if response.status_code not in (204, 404):
            response.raise_for_status()
            raise ValueError("Unexpected carrier response")
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(502, "Twilio no confirmó la liberación del número promocional.") from exc
    number.status = "trial-released"
    grant.released_at = int(time.time())
    db.commit()


async def reconcile_welcome(db):
    for call in list(db.scalars(select(WelcomeCall).where(WelcomeCall.status != "settled")
                                .order_by(WelcomeCall.created).limit(20))):
        try:
            await settle_call(db, db.get(Workspace, call.workspace_id), call.sid)
        except (HTTPException, ValueError, SQLAlchemyError):
            db.rollback()
            print("Welcome call reconciliation requires review", flush=True)
    for grant in list(db.scalars(select(WelcomeGrant).where(
        WelcomeGrant.phone_sid.is_not(None), WelcomeGrant.released_at.is_(None),
        WelcomeGrant.release_at <= time.time(),
    ).limit(20))):
        try:
            await release_number(db, grant)
        except (HTTPException, ValueError, SQLAlchemyError):
            db.rollback()
            print("Welcome number release requires review", flush=True)
