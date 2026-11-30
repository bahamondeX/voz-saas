# The imported fixture's name is also its pytest injection parameter.
# ruff: noqa: F811
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from threading import Event

import httpx
import pytest
import respx
from sqlalchemy import func, select
from test_platform import PRICE, account, activate, env, headers  # noqa: F401

from voz import voice_catalog
from voz.db import Number, PreviewSession, WalletEntry, WelcomeCall, Workspace

VOICE_LIST = "https://api.elevenlabs.io/v2/voices"
US_LOCAL = "https://api.twilio.com/2010-04-01/Accounts/ACmain/AvailablePhoneNumbers/US/Local.json"
US_PRICE = "https://pricing.twilio.com/v1/PhoneNumbers/Countries/US"


def fixture_voice(index):
    return {
        "voice_id": f"voice-{index:02d}", "name": f"Original Voice {index:02d}", "description": "A clear voice.",
        "preview_url": "https://storage.googleapis.com/example/preview.mp3", "labels": {"language": "en"},
        "verified_languages": [{"language": "fr", "locale": "fr-FR", "accent": "standard"}] * 2,
    }


def assert_no_usage(db, workspace_id, balance=1000):
    assert db.get(Workspace, workspace_id).balance_cents == balance
    for table in (Number, PreviewSession, WalletEntry, WelcomeCall):
        assert db.scalar(select(func.count()).select_from(table)) == 0


@respx.mock
def test_full_catalog_paginates_filters_secondary_languages_and_preserves_original_names(env, monkeypatch):
    client = account()
    wid = activate(env)
    choices = [fixture_voice(i) for i in range(22)]
    choices[20]["verified_languages"].append({
        "language": "es", "locale": "es-ES", "preview_url": "https://storage.googleapis.com/example/spanish.mp3",
    })
    exclusion = {"voice_id": "someone-elses-voice", "name": "Excluded"}
    revision = sha256(choices[20]["description"].encode()).hexdigest()
    monkeypatch.setattr(voice_catalog, "TRANSLATIONS", {"voice-20": {revision: "Voz clara."}})

    def provider(request):
        cursor = request.url.params.get("next_page_token")
        assert "language" not in request.url.params
        if not cursor:
            return httpx.Response(200, json={"voices": [exclusion], "has_more": True, "next_page_token": "empty"})
        if cursor == "empty":
            return httpx.Response(200, json={"voices": [], "has_more": True, "next_page_token": "available"})
        return httpx.Response(200, json={"voices": choices, "has_more": False})

    source = respx.get(VOICE_LIST).mock(side_effect=provider)
    first = client.get("/api/v1/voices", params={"language": "fr"}).json()
    assert first["languages"] == ["en", "es", "fr"] and len(first["voices"]) == 20
    second = client.get("/api/v1/voices", params={"language": "fr", "cursor": first["nextCursor"]}).json()
    assert second["nextCursor"] is None and [v["id"] for v in second["voices"]] == ["voice-20", "voice-21"]
    choice = second["voices"][0]
    assert choice["name"] == choices[20]["name"]
    assert choice["description"] == "A clear voice." and choice["descriptionEs"] == "Voz clara."
    assert [(e["language"], e["locale"]) for e in choice["languages"]] == [("en", ""), ("fr", "fr-fr"), ("es", "es-es")]
    assert choice["languages"][2]["previewUrl"] == "https://storage.googleapis.com/example/spanish.mp3"
    assert client.get("/api/v1/voices", params={"language": "es", "cursor": first["nextCursor"]}).status_code == 400
    assert client.get("/api/v1/voices", params={"search": "original voice 20"}).json()["voices"] == [choice]
    assert source.call_count == 3
    with env() as db:
        assert_no_usage(db, wid)
    respx.get("https://api.elevenlabs.io/v1/voices/voice-20").respond(200, json=choices[20])
    assert client.put("/api/v1/profile", json={"voiceId": "voice-20"}, headers=headers(client)).status_code == 200
    assert client.get("/api/v1/voices/voice-20").json() == choice
    assert client.get("/api/v1/state").json()["profile"]["voiceId"] == "voice-20"
    assert client.get("/api/v1/voices/someone-elses-voice").status_code == 400
    assert voice_catalog.voice_card({**choices[20], "description": "A new description."})["descriptionEs"] is None


def stock(total):
    return [{"phone_number": f"+1415555{i:04d}", "capabilities": {"voice": True}, "locality": "Laboratorio"}
            for i in range(100, 100 + total)]


@respx.mock
def test_number_quote_displays_terms_and_stale_stock_never_charges(env):
    client = account()
    wid = activate(env)
    respx.get(US_PRICE).respond(200, json=PRICE)

    def inventory(request):
        items = [] if "Contains" in request.url.params else stock(25)
        return httpx.Response(200, json={"available_phone_numbers": items})

    respx.get(US_LOCAL).mock(side_effect=inventory)
    first = client.get("/api/v1/numbers/search").json()
    assert len(first["numbers"]) == 20
    second = client.get("/api/v1/numbers/search", params={"cursor": first["nextCursor"]}).json()
    assert len(second["numbers"]) == 5 and second["nextCursor"] is None
    quote = second["numbers"][0]
    assert quote["chargeTodayCents"] == quote["monthlyCents"]
    assert quote["estimatedRenewAt"] > quote["expires"] and quote["currency"] == "PEN"
    assert client.post("/api/v1/numbers/buy", json={"quote": quote["quote"], "confirm": True},
                       headers=headers(client)).status_code == 409
    assert all(call.request.method == "GET" for call in respx.calls)
    with env() as db:
        assert_no_usage(db, wid)


@respx.mock
def test_overlapping_confirmations_only_acquire_once(env):
    if env.kw["bind"].dialect.name != "postgresql":
        pytest.skip("Requires independent PostgreSQL transactions")
    client = account()
    activate(env)
    respx.get(US_PRICE).respond(200, json=PRICE)
    respx.get(US_LOCAL).respond(200, json={"available_phone_numbers": stock(1)})
    respx.post("https://api.twilio.com/2010-04-01/Accounts.json").respond(200, json={"sid": "ACsub", "auth_token": "fixture"})
    start, release = Event(), Event()

    def purchase(_request):
        start.set()
        assert release.wait(10)
        return httpx.Response(200, json={"sid": "PNfixture", "phone_number": stock(1)[0]["phone_number"]})

    carrier = respx.post("https://api.twilio.com/2010-04-01/Accounts/ACsub/IncomingPhoneNumbers.json").mock(side_effect=purchase)
    respx.post("https://api.elevenlabs.io/v1/convai/phone-numbers").respond(200, json={"phone_number_id": "fixture"})
    respx.patch("https://api.elevenlabs.io/v1/convai/phone-numbers/fixture").respond(200, json={})
    quote = client.get("/api/v1/numbers/search").json()["numbers"][0]
    payload = {"quote": quote["quote"], "confirm": True}
    signed_headers = headers(client)

    def confirm():
        return client.post("/api/v1/numbers/buy", json=payload, headers=signed_headers).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(confirm)
        try:
            assert start.wait(10)
            assert pool.submit(confirm).result(timeout=10) == 409
        finally:
            release.set()
        assert first.result(timeout=10) == 200
    assert carrier.call_count == 1
    assert client.get("/api/v1/state").json()["numbers"][0]["number"] == quote["number"]
