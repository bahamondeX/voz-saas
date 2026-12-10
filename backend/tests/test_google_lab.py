# ruff: noqa: F811
import json
import re
import time

import httpx
import pytest
import respx
from sqlalchemy import select
from test_platform import account, env, headers  # noqa: F401

from voz.config import settings
from voz.db import Connection, Operation
from voz.google_lab import DRIVE, PREFIX
from voz.security import seal

BASE = "/api/v1/studio/google-lab"


def save(c, mode):
    state = c.get(BASE).json()
    return c.put(
        BASE, headers=headers(c), json={**state["draft"], "mode": mode, "revision": state["revision"]}
    ).json()


def review(c, state, tool, **extra):
    card = next(item for item in state["cards"] if item["id"] == tool)
    return c.post(
        BASE + "/prepare",
        headers=headers(c),
        json={"tool": tool, "target": card["target"], "revision": state["revision"], **extra},
    )


def run(c, proposal):
    return c.post(BASE + "/" + proposal["id"] + "/execute", headers=headers(c), json={"confirm": True})


def test_scope_and_revision(env):
    a, b = account(), account("two@example.com")
    settings().studio_workspace_lab = True
    state = save(a, "simulation")
    assert review(a, state, "book", target="primary").status_code == 403
    old = review(a, state, "book").json()
    assert run(b, old).status_code == 404
    state = save(a, "simulation")
    new = review(a, state, "book").json()
    assert old["id"] != new["id"]
    assert run(a, old).status_code == 409
    assert run(a, new).json()["result"] == run(a, new).json()["result"]
    assert run(a, review(a, state, "availability").json()).json()["result"] == "Horario ocupado"
    assert a.post("/api/v1/agent/preview", headers=headers(a), json={}).status_code == 409
    other = save(b, "simulation")
    assert run(b, review(b, other, "find").json()).json()["result"].startswith("Sin fichas")


@pytest.fixture
def lab(env):
    a = account()
    wid = a.get("/api/v1/state").json()["workspaceId"]
    s = settings()
    s.acceptance_environment = True
    s.acceptance_google_workspace = wid
    s.acceptance_calendar_id = "fixture@group.calendar.google.com"
    s.acceptance_gmail_recipient = "receipt@example.com"
    s.acceptance_google_folder = "folder"
    s.acceptance_google_doc = "doc"
    s.acceptance_google_sheet = "sheet"
    s.acceptance_google_sheet_tab = 123
    s.acceptance_google_slides = "slides"
    with env() as db:
        for provider, scopes in (
            ("calendar", ["calendar.freebusy", "calendar.events", "drive.file"]),
            ("gmail", ["gmail.compose"]),
        ):
            db.add(
                Connection(
                    workspace_id=wid,
                    provider=provider,
                    expires=int(time.time()) + 2000,
                    tokens=seal({"access_token": "test"}),
                    scopes=" ".join(PREFIX + v for v in scopes),
                )
            )
        db.commit()
    return a, save(a, "real")


def files(mock, parent="folder"):
    for key, mime in (
        ("folder", "folder"),
        ("doc", "document"),
        ("sheet", "spreadsheet"),
        ("slides", "presentation"),
    ):
        mock.get(DRIVE + "/" + key).respond(
            200,
            json={
                "mimeType": "application/vnd.google-apps." + mime,
                "id": key,
                "parents": [parent],
                "shared": False,
                "trashed": False,
            },
        )


def test_google_requests_and_receipts(lab):
    c, state = lab
    with respx.mock(assert_all_called=False) as mock:
        files(mock)
        creations = mock.post(DRIVE).respond(200, json={"id": "test-file"})
        search = mock.get(DRIVE).respond(
            200, json={"files": [{"id": "test-file", "name": "Ficha encontrada", "shared": False}]}
        )
        edits = {}
        for tool, url, count in (
            ("row", "https://sheets.googleapis.com/v4/spreadsheets/sheet", 1),
            ("note", "https://docs.googleapis.com/v1/documents/doc", 1),
            ("slide", "https://slides.googleapis.com/v1/presentations/slides", 3),
        ):
            edits[tool] = mock.post(url + ":batchUpdate").respond(200, json={"replies": [{}] * count})
        def read_slide(request):
            changes = json.loads(edits["slide"].calls.last.request.content)["requests"]
            slide_id = changes[0]["createSlide"]["objectId"]
            text = changes[-1]["insertText"]
            assert request.url.path.endswith("/" + slide_id)
            return httpx.Response(
                200,
                json={"objectId": slide_id, "pageElements": [{
                    "objectId": text["objectId"],
                    "shape": {"text": {"textElements": [{"textRun": {"content": text["text"] + "\n"}}]}},
                }]},
            )

        reread = mock.get(url__regex=re.compile(r"https://slides.googleapis.com/v1/presentations/slides/pages/"))
        reread.side_effect = read_slide
        for tool in ("create", "find", "row", "note", "slide"):
            p = review(c, state, tool).json()
            if tool == "create":
                assert not creations.called
            response = run(c, p)
            assert response.is_success, response.text
            assert run(c, p).json() == response.json()
        assert creations.call_count == 1 and json.loads(creations.calls.last.request.content)["parents"] == [
            "folder"
        ]
        assert "'folder' in parents" in search.calls.last.request.url.params["q"]
        assert reread.call_count == 1
        for route in edits.values():
            assert route.call_count == 1
        assert (
            json.loads(edits["row"].calls.last.request.content)["requests"][0]["appendCells"]["sheetId"]
            == 123
        )


def test_recheck_grant_and_pinned_destination(lab, env):
    c, state = lab
    p = review(c, state, "note").json()
    settings().acceptance_google_doc = "another"
    assert run(c, p).status_code == 409
    settings().acceptance_google_doc = "doc"
    with env() as db:
        grant = db.scalar(select(Connection).where(Connection.provider == "calendar"))
        grant.scopes = PREFIX + "calendar.freebusy"
        db.commit()
    assert run(c, p).status_code == 403
    with env() as db:
        assert db.get(Operation, p["id"]).status == "pending"


def test_moved_file_never_written(lab):
    c, state = lab
    with respx.mock(assert_all_called=False) as mock:
        files(mock, parent="elsewhere")
        write = mock.post("https://docs.googleapis.com/v1/documents/doc:batchUpdate").respond(200, json={})
        response = run(c, review(c, state, "note").json())
        assert response.status_code in (403, 409) and not write.called


def test_uncertain_draft_preserves_calendar(lab, env):
    c, state = lab
    target = settings().acceptance_calendar_id
    with respx.mock as mock:
        query = mock.post("https://www.googleapis.com/calendar/v3/freeBusy").respond(
            200, json={"calendars": {target: {"busy": []}}}
        )
        event = mock.post(url__startswith="https://www.googleapis.com/calendar/v3/calendars/").respond(
            200, json={"id": "fixture-event"}
        )
        p = review(c, state, "book").json()
        r = run(c, p)
        assert r.is_success, r.text
        assert r.json()["result"] == "Evento · fixture-event"
        assert run(c, p).is_success and event.call_count == 1 and query.call_count == 1
        assert event.calls.last.request.url.path == f"/calendar/v3/calendars/{target}/events"
        assert c.get("/api/v1/actions").json()["actions"] == []
        assert event.calls.last.request.url.params["sendUpdates"] == "none"
        payload = json.loads(event.calls.last.request.content)
        assert "attendees" not in payload
        assert payload["reminders"] == {"useDefault": False, "overrides": []}
        assert payload["visibility"] == "private"
        message = mock.post("https://gmail.googleapis.com/gmail/v1/users/me/drafts").respond(503)
        mail = review(c, state, "draft").json()
        assert run(c, mail).status_code == 409 and run(c, mail).status_code == 409 and message.call_count == 1
        with env() as db:
            assert db.get(Operation, p["id"]).status == "done"
            assert db.get(Operation, mail["id"]).status == "review"


def test_only_read_created_gmail_draft(lab):
    import base64
    from email import policy
    from email.parser import BytesParser

    c, state = lab
    with respx.mock as mock:
        draft_endpoint = "https://gmail.googleapis.com/gmail/v1/users/me/drafts"
        assert run(c, review(c, state, "followup").json()).json()["result"].startswith("Sin borrador")
        create = mock.post(draft_endpoint).respond(200, json={"id": "r-case"})
        read = mock.get(draft_endpoint + "/r-case").respond(200, json={"id": "r-case"})
        proposal = review(c, state, "draft").json()
        assert run(c, proposal).json()["draftId"] == "r-case"
        assert run(c, proposal).is_success and create.call_count == 1
        msg = BytesParser(policy=policy.default).parsebytes(
            base64.urlsafe_b64decode(json.loads(create.calls.last.request.content)["message"]["raw"])
        )
        assert msg["To"] == settings().acceptance_gmail_recipient
        assert msg["Subject"] == proposal["change"].split("\n")[0].split(" · ", 1)[1]
        assert msg.get_content().strip() == proposal["change"].split("\n\n", 1)[1]
        assert run(c, review(c, state, "followup").json()).json()["result"] == "Borrador sin enviar · r-case"
        assert read.calls.last.request.url.params["fields"] == "id"


def test_calendar_target_and_owner_allowlist(lab):
    c, state = lab
    settings().acceptance_calendar_id = "primary"
    assert review(c, state, "availability", target="primary").status_code == 503
    settings().acceptance_calendar_id = "fixture@group.calendar.google.com"
    assert review(c, state, "availability", target="unknown@group.calendar.google.com").status_code == 403
    settings().acceptance_google_workspace = "another-workspace"
    assert review(c, state, "book").status_code == 409


def test_concurrent_draft_has_one_provider_write(lab, env):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    import httpx

    if env.kw["bind"].dialect.name != "postgresql":
        pytest.skip("Requires PostgreSQL row locks")
    c, state = lab
    first = review(c, state, "draft").json()
    second = review(c, state, "draft").json()
    assert first["id"] == second["id"]
    entered, release = Event(), Event()

    async def provider(request):
        import asyncio

        entered.set()
        assert await asyncio.to_thread(release.wait, 6)
        return httpx.Response(200, json={"id": "r-only"})

    with respx.mock as mock, ThreadPoolExecutor(max_workers=2) as pool:
        write = mock.post("https://gmail.googleapis.com/gmail/v1/users/me/drafts").mock(side_effect=provider)
        future = pool.submit(run, c, first)
        try:
            assert entered.wait(6)
            assert run(c, second).status_code == 409
        finally:
            release.set()
        assert future.result().is_success
        assert run(c, second).is_success and write.call_count == 1


@pytest.mark.parametrize(
    "outcome",
    [
        "unique",
        "none",
        "multiple",
        "wrong-marker",
        "wrong-title",
        "wrong-type",
        "wrong-parent",
        "shared",
        "trashed",
        "partial",
        "paged",
    ],
)
def test_reconcile_lost_native_document(lab, outcome):
    c, state = lab
    saved = c.put(
        BASE,
        headers=headers(c),
        json={**state["draft"], "revision": state["revision"], "service": "Revisión d'abril"},
    ).json()
    p = review(c, saved, "create").json()
    url = BASE + "/" + p["id"] + "/reconcile"

    def reconcile():
        return c.post(url, headers=headers(c), json={})

    with respx.mock(assert_all_called=False) as mock:
        files(mock)
        write = mock.post(DRIVE).respond(503)
        assert run(c, p).status_code == 409
        payload = json.loads(write.calls.last.request.content)
        candidate = {**payload, "id": "file-one", "trashed": False, "shared": False}
        candidates = [candidate]
        listing = {"files": candidates}
        if outcome == "none":
            candidates.clear()
        elif outcome == "multiple":
            candidates.append({**candidate, "id": "file-two"})
        elif outcome == "wrong-marker":
            candidate["appProperties"] = {"vozOperation": "unrelated"}
        elif outcome == "wrong-title":
            candidate["name"] = "Otro caso"
        elif outcome == "wrong-type":
            candidate["mimeType"] = "application/pdf"
        elif outcome == "wrong-parent":
            candidate["parents"] = ["elsewhere"]
        elif outcome in ("shared", "trashed"):
            candidate[outcome] = True
        elif outcome == "partial":
            listing["incompleteSearch"] = True
        elif outcome == "paged":
            listing["nextPageToken"] = "more"
        lookup = mock.get(DRIVE).respond(200, json=listing)
        other = account("another@example.com")
        assert other.post(url, headers=headers(other), json={}).status_code == 404
        settings().acceptance_google_folder = "other"
        assert reconcile().status_code == 409
        settings().acceptance_google_folder = "folder"
        assert not lookup.called
        response = reconcile()
        params = lookup.calls.last.request.url.params
        assert "'folder' in parents" in params["q"] and "trashed = false" in params["q"]
        assert payload["appProperties"]["vozOperation"] in params["q"]
        assert "application/vnd.google-apps.document" in params["q"] and "d\\'abril" in params["q"]
        if outcome == "unique":
            assert response.json()["fileId"] == "file-one" and response.json()["reconciled"]
            assert run(c, p).json() == response.json() == reconcile().json()
            assert lookup.call_count == 1
        else:
            assert response.status_code == 409 and run(c, p).status_code == 409
            assert review(c, saved, "create").json()["status"] == "review"
        assert write.call_count == 1


def test_busy_calendar_read_through_session(lab):
    c, state = lab
    p = review(c, state, "availability").json()
    target = settings().acceptance_calendar_id
    with respx.mock as mock:
        route = mock.post("https://www.googleapis.com/calendar/v3/freeBusy").respond(
            200,
            json={
                "calendars": {
                    target: {"busy": [{"start": state["draft"]["start"], "end": state["draft"]["start"]}]}
                }
            },
        )
        assert run(c, p).json()["result"] == "Horario ocupado"
        body = json.loads(route.calls.last.request.content)
        assert body["items"] == [{"id": target}] and body["timeMin"] == state["draft"]["start"].replace(
            "Z", "+00:00"
        )


def test_changed_calendar_after_approval_never_contacts_google(lab):
    c, state = lab
    pending = review(c, state, "availability").json()
    settings().acceptance_calendar_id = "other@group.calendar.google.com"
    with respx.mock as routes:
        assert run(c, pending).status_code == 409
        assert not routes.calls


def test_owner_readonly_lab_requests_freebusy_and_blocks_real_writes(lab):
    from voz.auth import oauth_config

    client, state = lab
    settings().acceptance_availability_only = True
    scopes = set(oauth_config("calendar")["scope"].split())
    assert scopes == {"openid", "email", PREFIX + "calendar.freebusy"}
    assert review(client, state, "availability").is_success
    for write in ("book", "create", "draft"):
        assert review(client, state, write).status_code == 403


@pytest.mark.parametrize(
    "email,extra,full,missing,expected",
    [
        ("one@example.com", "", False, "", 302),
        ("other@example.com", "", False, "", 403),
        ("one@example.com", " " + PREFIX + "calendar.events", False, "", 403),
        ("one@example.com", "", True, "", 302),
        ("one@example.com", "", True, " " + PREFIX + "drive.file", 403),
        ("one@example.com", " " + PREFIX + "drive", True, "", 403),
        ("other@example.com", "", True, "", 403),
    ],
)
def test_lab_google_verifies_account_and_exact_grant(env, monkeypatch, email, extra, full, missing, expected):
    from types import SimpleNamespace
    from urllib.parse import parse_qs, urlsplit

    import jwt
    from cryptography.hazmat.primitives.asymmetric import rsa

    from voz.db import Workspace

    c = account()
    settings().acceptance_environment = True
    settings().acceptance_availability_only = not full
    settings().acceptance_workspace_consent = full
    if full:
        with env() as db:
            settings().acceptance_google_workspace = db.scalar(select(Workspace.id))
    start = c.get("/api/v1/oauth/calendar/start", follow_redirects=False)
    request = parse_qs(urlsplit(start.headers["location"]).query)
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    monkeypatch.setattr(
        jwt.PyJWKClient, "get_signing_key_from_jwt", lambda *_: SimpleNamespace(key=key.public_key())
    )
    now = int(time.time())
    claims = {
        "aud": request["client_id"][0],
        "iss": "https://accounts.google.com",
        "sub": "fixture-user",
        "exp": now + 300,
        "iat": now,
        "nonce": request["nonce"][0],
        "email_verified": True,
        "email": email,
    }
    with respx.mock as mock:
        mock.post("https://oauth2.googleapis.com/token").respond(
            200,
            json={
                "access_token": "fixture",
                "scope": request["scope"][0].replace(missing, "", 1) + extra,
                "id_token": jwt.encode(claims, key, algorithm="RS256"),
            },
        )
        response = c.get(
            "/api/v1/oauth/calendar/callback",
            params={"code": "test", "state": request["state"][0]},
            follow_redirects=False,
        )
        assert response.status_code == expected
    with env() as db:
        assert (db.scalar(select(Connection).where(Connection.provider == "calendar")) is not None) == (
            expected == 302
        )


@pytest.mark.parametrize("minutes", [5, 15])
def test_availability_window_sent_to_calendar(lab, minutes):
    from datetime import datetime, timedelta

    client, state = lab
    draft = {**state["draft"], "availabilityMinutes": minutes}
    state = client.put(BASE, headers=headers(client), json={**draft, "revision": state["revision"]}).json()
    proposal = review(client, state, "availability").json()
    expected_end = datetime.fromisoformat(draft["start"]) + timedelta(minutes=minutes)
    assert expected_end.isoformat() in proposal["change"]
    calendar = settings().acceptance_calendar_id
    with respx.mock() as mock:
        req = mock.post("https://www.googleapis.com/calendar/v3/freeBusy").respond(
            200, json={"calendars": {calendar: {"busy": []}}}
        )
        assert run(client, proposal).json()["result"] == "Horario disponible"
        payload = json.loads(req.calls.last.request.content)
        assert payload["items"] == [{"id": calendar}]
        assert datetime.fromisoformat(payload["timeMax"]) == expected_end


def test_workspace_grant_is_explicit_owner_only_and_nonproduction(lab):
    from urllib.parse import parse_qs, urlsplit

    from voz.auth import GOOGLE_LAB_WORKSPACE_SCOPES, oauth_config

    c, _state = lab
    s = settings()
    s.acceptance_workspace_consent = True
    expected = GOOGLE_LAB_WORKSPACE_SCOPES | {"openid", "email"}
    assert set(oauth_config("calendar")["scope"].split()) == expected
    response = c.get("/api/v1/oauth/calendar/start", follow_redirects=False)
    assert response.status_code == 302
    query = parse_qs(urlsplit(response.headers["location"]).query)
    assert set(query["scope"][0].split()) == expected
    assert query["redirect_uri"][0].endswith("/api/v1/oauth/calendar/callback")
    s.acceptance_google_workspace = "different-workspace"
    assert c.get("/api/v1/oauth/calendar/start", follow_redirects=False).status_code == 403
    s.acceptance_availability_only = True
    assert set(oauth_config("calendar")["scope"].split()) == {"openid", "email", PREFIX + "calendar.freebusy"}
    s.acceptance_availability_only = False
    s.environment = "production"
    assert PREFIX + "gmail.compose" not in oauth_config("calendar")["scope"]


def test_authorized_document_and_sheet_reads_return_only_case_status(lab):
    c, state = lab
    case = state["draft"]["case"]
    other = account("other-reads@example.com")
    with respx.mock(assert_all_called=False) as mock:
        files(mock)
        doc = mock.get("https://docs.googleapis.com/v1/documents/doc").respond(
            200,
            json={
                "documentId": "doc",
                "body": {
                    "content": [
                        {
                            "paragraph": {
                                "elements": [
                                    {"textRun": {"content": "contenido privado: " + case[:4]}},
                                    {"textRun": {"content": case[4:] + "\n"}},
                                ]
                            }
                        },
                    ]
                },
            },
        )
        grid = {
            "sheetId": 123,
            "startRowIndex": 0,
            "endRowIndex": 200,
            "startColumnIndex": 0,
            "endColumnIndex": 1,
        }
        sheet = mock.post(
            "https://sheets.googleapis.com/v4/spreadsheets/sheet/values:batchGetByDataFilter"
        ).respond(
            200,
            json={
                "spreadsheetId": "sheet",
                "valueRanges": [
                    {
                        "dataFilters": [{"gridRange": grid}],
                        "valueRange": {
                            "majorDimension": "ROWS",
                            "values": [["=secret()"], [case]],
                        },
                    },
                ],
            },
        )
        for tool, expected in (
            ("read-doc", "Referencia verificada en el documento"),
            ("read-row", "Referencia verificada en fila 2"),
        ):
            p = review(c, state, tool).json()
            assert run(other, p).status_code == 404
            response = run(c, p)
            assert response.is_success, response.text
            assert response.json()["result"] == f"{expected} · {case}"
            assert "contenido privado" not in response.text
            assert "=secret()" not in response.text
        assert doc.call_count == sheet.call_count == 1
        assert json.loads(sheet.calls.last.request.content) == {
            "dataFilters": [{"gridRange": grid}],
            "majorDimension": "ROWS",
            "valueRenderOption": "FORMULA",
        }


def test_doc_and_sheet_read_denies_altered_drive_parent_before_content_read(lab):
    c, state = lab
    with respx.mock(assert_all_called=False) as mock:
        files(mock, parent="other-folder")
        for tool in ("read-doc", "read-row"):
            p = review(c, state, tool).json()
            assert run(c, p).status_code == 403
        assert all(call.request.url.host == "www.googleapis.com" for call in mock.calls)


def test_document_read_refuses_oversized_provider_reply(lab):
    c, state = lab
    with respx.mock(assert_all_called=False) as mock:
        files(mock)
        mock.get("https://docs.googleapis.com/v1/documents/doc").respond(200, content=b"x" * (256 * 1024 + 1))
        response = run(c, review(c, state, "read-doc").json())
        assert response.status_code == 409
        assert "xxxx" not in response.text


def test_sheet_read_fails_closed_if_provider_does_not_confirm_numeric_tab(lab):
    c, state = lab
    with respx.mock(assert_all_called=False) as mock:
        files(mock)
        mock.post("https://sheets.googleapis.com/v4/spreadsheets/sheet/values:batchGetByDataFilter").respond(
            200,
            json={
                "spreadsheetId": "sheet",
                "valueRanges": [
                    {
                        "dataFilters": [{"gridRange": {"sheetId": 42}}],
                        "valueRange": {"values": [[state["draft"]["case"]]]},
                    }
                ],
            },
        )
        assert run(c, review(c, state, "read-row").json()).status_code == 409


@pytest.mark.parametrize("range_title,accepted", [("'Voz Lab'", True), ("Other", False)])
def test_sheet_default_id_checks_a1_against_pinned_metadata(lab, range_title, accepted):
    c, state = lab
    settings().acceptance_google_sheet_tab = 0
    grid = {"startRowIndex": 0, "endRowIndex": 200, "startColumnIndex": 0, "endColumnIndex": 1}
    with respx.mock(assert_all_called=False) as mock:
        files(mock)
        url = "https://sheets.googleapis.com/v4/spreadsheets/sheet"
        mock.post(url + "/values:batchGetByDataFilter").respond(200, json={
            "spreadsheetId": "sheet", "valueRanges": [{"dataFilters": [{"gridRange": grid}],
            "valueRange": {"range": range_title + "!A1:A200", "majorDimension": "ROWS"}}],
        })
        mock.post(url + ":getByDataFilter").respond(200, json={
            "spreadsheetId": "sheet", "sheets": [{"properties": {"sheetId": 0, "title": "Voz Lab"}}],
        })
        response = run(c, review(c, state, "read-row").json())
        assert response.status_code == (200 if accepted else 409)

def test_tasks_and_meet_use_pinned_workspace_and_scopes(lab, env):
    owner, state = lab
    outsider = account("other@example.com")
    settings().acceptance_google_tasks_list = "pinned-list"
    settings().acceptance_google_meet = True
    with env() as db:
        grant = db.scalar(select(Connection).where(Connection.provider == "calendar"))
        grant.scopes += " " + PREFIX + "tasks.readonly " + PREFIX + "meetings.space.created"
        db.commit()
    state = save(owner, "real")
    other = save(outsider, "real")
    with respx.mock() as mock:
        tasks = mock.get("https://tasks.googleapis.com/tasks/v1/lists/pinned-list/tasks?maxResults=100")
        tasks.respond(200, json={"items": [{"id": "test-task"}]})
        space_result = {"name": "spaces/test", "meetingUri": "https://meet.google.com/abc-defg-hij"}
        meet = mock.post("https://meet.googleapis.com/v2/spaces").respond(200, json=space_result)
        reread = mock.get("https://meet.googleapis.com/v2/spaces/test").respond(200, json=space_result)
        for tool in ("tasks-read", "meet-create"):
            assert review(outsider, other, tool, target="pinned-list").status_code == 409
        assert review(owner, state, "tasks-read", target="some-other-list").status_code == 403
        assert not mock.calls
        assert "test-task" in run(owner, review(owner, state, "tasks-read").json()).json()["result"]
        space = review(owner, state, "meet-create").json()
        first = run(owner, space).json()
        assert "https://meet.google.com/abc-defg-hij" in first["result"]
        assert run(owner, space).json() == first
        assert tasks.call_count == meet.call_count == reread.call_count == 1
        assert json.loads(meet.calls.last.request.content) == {}


@pytest.mark.parametrize(("tool", "pin_field", "other_target"), [
    ("read-doc", "acceptance_google_doc", "different-doc"),
    ("read-row", "acceptance_google_sheet", "different-sheet"),
    ("find", "acceptance_google_folder", "different-folder"),
])
def test_settings_google_selected_read_requires_current_pin_and_grant(lab, env, monkeypatch, tool, pin_field, other_target):
    client, state = lab
    with env() as db:
        if db.get_bind().dialect.name != "postgresql":
            pytest.skip("Requires disposable PostgreSQL.")
    other = account("outside-google-settings@example.com")
    case = state["draft"]["case"]
    grid = {"sheetId": 123, "startRowIndex": 0, "endRowIndex": 200, "startColumnIndex": 0, "endColumnIndex": 1}

    with respx.mock(assert_all_mocked=True, assert_all_called=False) as upstream:
        files(upstream)
        if tool == "read-doc":
            provider = upstream.get("https://docs.googleapis.com/v1/documents/doc").respond(json={
                "documentId": "doc",
                "body": {"content": [{"paragraph": {"elements": [
                    {"textRun": {"content": "private fixture text: "}},
                    {"textRun": {"content": case + "\n"}},
                ]}}]},
            })
            expected = f"Referencia verificada en el documento · {case}"
        elif tool == "read-row":
            provider = upstream.post("https://sheets.googleapis.com/v4/spreadsheets/sheet/values:batchGetByDataFilter").respond(
                json={"spreadsheetId": "sheet", "valueRanges": [{
                    "dataFilters": [{"gridRange": grid}],
                    "valueRange": {"majorDimension": "ROWS", "values": [["private fixture text"], [case]]},
                }]},
            )
            expected = f"Referencia verificada en fila 2 · {case}"
        else:
            provider = upstream.get(DRIVE).respond(json={"files": [
                {"id": "chosen-doc", "name": "Ficha encontrada", "shared": False},
                {"id": "shared-doc", "name": "private fixture text", "shared": True},
            ]})
            expected = "Ficha encontrada · chosen-doc"

        proposal = review(client, state, tool).json()
        assert run(other, proposal).status_code == 404 and not upstream.calls
        with monkeypatch.context() as changed:
            changed.setattr(settings(), pin_field, other_target)
            assert run(client, proposal).status_code == 409 and not upstream.calls
        with env() as db:
            grant = db.scalar(select(Connection).where(Connection.provider == "calendar"))
            grant.scopes = PREFIX + "calendar.freebusy"
            db.commit()
        denied = run(client, proposal)
        assert denied.status_code == 403 and not upstream.calls
        with env() as db:
            grant = db.scalar(select(Connection).where(Connection.provider == "calendar"))
            grant.scopes = PREFIX + "drive.file"
            db.commit()

        response = run(client, proposal)
        assert response.is_success, response.text
        assert response.json()["result"] == expected
        assert "private fixture text" not in response.text and "shared-doc" not in response.text
        assert provider.call_count == 1
        if tool == "find":
            params = provider.calls.last.request.url.params
            assert params["q"] == f"'folder' in parents and trashed = false and name contains '{case}'"
            assert params["fields"] == "files(id,name,shared),nextPageToken"
        if tool == "read-row":
            assert json.loads(provider.calls.last.request.content)["dataFilters"] == [{"gridRange": grid}]
        assert run(client, proposal).json() == response.json()
        assert provider.call_count == 1


@pytest.mark.parametrize(("minutes", "busy"), [(5, False), (15, True)])
def test_calendar_settings_reviews_exact_window_without_publishing(lab, env, monkeypatch, minutes, busy):
    from datetime import datetime, timedelta

    owner, state = lab
    foreign = account("different-calendar-settings@example.com")
    payload = {**state["draft"], "availabilityMinutes": minutes, "revision": state["revision"]}
    changed = owner.put(BASE, headers=headers(owner), json=payload).json()
    calendar = settings().acceptance_calendar_id
    start = datetime.fromisoformat(changed["draft"]["start"])
    end = start + timedelta(minutes=minutes)
    with respx.mock(assert_all_mocked=True, assert_all_called=False) as upstream:
        free_busy = upstream.post("https://www.googleapis.com/calendar/v3/freeBusy").respond(json={
            "calendars": {
                calendar: {"busy": [{"start": start.isoformat(), "end": end.isoformat()}] if busy else []},
                "unrelated-calendar": {"busy": [{"start": start.isoformat(), "end": end.isoformat()}]},
            },
        })
        assert review(owner, changed, "availability", target="different-calendar").status_code == 403
        pending = review(owner, changed, "availability").json()
        assert end.isoformat() in pending["change"]
        assert run(foreign, pending).status_code == 404 and not upstream.calls
        with monkeypatch.context() as switched:
            switched.setattr(settings(), "acceptance_calendar_id", "other@group.calendar.google.com")
            assert run(owner, pending).status_code == 409
            assert not upstream.calls
        with env() as db:
            grant = db.scalar(select(Connection).where(Connection.provider == "calendar"))
            grant.scopes = PREFIX + "drive.file"
            db.commit()
        assert run(owner, pending).status_code == 403 and not upstream.calls
        with env() as db:
            grant = db.scalar(select(Connection).where(Connection.provider == "calendar"))
            grant.scopes = PREFIX + "calendar.freebusy"
            db.commit()
        response = run(owner, pending)
        assert response.json()["result"] == ("Horario ocupado" if busy else "Horario disponible")
        request = json.loads(free_busy.calls.last.request.content)
        assert request["items"] == [{"id": calendar}]
        assert datetime.fromisoformat(request["timeMin"]) == start
        assert datetime.fromisoformat(request["timeMax"]) == end
        assert "unrelated-calendar" not in response.text
        assert run(owner, pending).json() == response.json()
        assert free_busy.call_count == 1
        with env() as db:
            assert not db.scalars(select(Operation).where(
                Operation.kind.in_(("google-lab-booking", "published-tools"))
            )).all()


@pytest.mark.parametrize("changed", ["scope", "list"])
def test_settings_tasks_uses_exact_list_and_minimal_result(lab, env, monkeypatch, changed):
    owner, _ = lab
    monkeypatch.setattr(settings(), "acceptance_google_tasks_list", "lista-fijada")
    with env() as db:
        grant = db.scalar(select(Connection).where(Connection.provider == "calendar"))
        grant.scopes = PREFIX + "tasks.readonly"
        db.commit()
    state = save(owner, "real")
    with respx.mock(assert_all_mocked=True, assert_all_called=False) as upstream:
        tasks = upstream.get("https://tasks.googleapis.com/tasks/v1/lists/lista-fijada/tasks",
                             params={"maxResults": 100}).respond(json={
            "items": [{"id": "tarea-fixture", "title": "private task", "notes": "private notes"},
                      {"id": "otra-tarea", "title": "another task"}],
        })
        assert review(owner, state, "tasks-read", target="lista-distinta").status_code == 403
        proposal = review(owner, state, "tasks-read").json()
        if changed == "scope":
            with env() as db:
                db.scalar(select(Connection).where(Connection.provider == "calendar")).scopes = PREFIX + "drive.file"
                db.commit()
            assert run(owner, proposal).status_code == 403
            with env() as db:
                db.scalar(select(Connection).where(Connection.provider == "calendar")).scopes = PREFIX + "tasks.readonly"
                db.commit()
        else:
            with monkeypatch.context() as move:
                move.setattr(settings(), "acceptance_google_tasks_list", "lista-distinta")
                assert run(owner, proposal).status_code == 409
        assert not upstream.calls
        response = run(owner, proposal)
        assert response.json()["result"] == "Tarea de la lista verificada · tarea-fixture"
        assert all(value not in response.text for value in ("private task", "private notes", "otra-tarea"))
        assert run(owner, proposal).json() == response.json()
        assert tasks.call_count == 1 and tasks.calls.last.request.method == "GET"


@pytest.mark.parametrize("tool", ["note", "row"])
@pytest.mark.parametrize("receipt_reply", ["complete", "ambiguous"])
def test_settings_google_append_requires_exact_review_and_never_replays(lab, env, monkeypatch, tool, receipt_reply):
    client, state = lab
    other = account("outside-append@example.com")
    draft = state["draft"]
    if tool == "note":
        target, pin, replacement = "doc", "acceptance_google_doc", "another-doc"
        endpoint = "https://docs.googleapis.com/v1/documents/doc:batchUpdate"
        expected = {"insertText": {"endOfSegmentLocation": {}, "text": (
            f"\n{draft['name']} solicitó {draft['service']}. Referencia {draft['case']}."
        )}}
    else:
        target, pin, replacement = "sheet", "acceptance_google_sheet_tab", 124
        endpoint = "https://sheets.googleapis.com/v4/spreadsheets/sheet:batchUpdate"
        expected = {"appendCells": {"sheetId": 123, "fields": "userEnteredValue", "rows": [
            {"values": [{"userEnteredValue": {"stringValue": draft[key]}} for key in ("case", "name", "service")]}
        ]}}

    with respx.mock(assert_all_mocked=True, assert_all_called=False) as upstream:
        files(upstream)
        write = upstream.post(endpoint).respond(json={"replies": [{}] if receipt_reply == "complete" else []})
        assert review(client, state, tool, target="another-file").status_code == 403
        proposal = review(client, state, tool).json()
        assert proposal["target"] == target and proposal["status"] == "pending"
        assert run(other, proposal).status_code == 404
        execute = BASE + "/" + proposal["id"] + "/execute"
        assert client.post(execute, headers=headers(client), json={"confirm": False}).status_code == 422
        with monkeypatch.context() as changed:
            changed.setattr(settings(), pin, replacement)
            assert run(client, proposal).status_code == 409
        with env() as db:
            grant = db.scalar(select(Connection).where(Connection.provider == "calendar"))
            original_scopes = grant.scopes
            grant.scopes = PREFIX + "calendar.freebusy"
            db.commit()
        assert run(client, proposal).status_code == 403
        assert not upstream.calls
        with env() as db:
            db.scalar(select(Connection).where(Connection.provider == "calendar")).scopes = original_scopes
            row = db.get(Operation, proposal["id"])
            expires = row.expires
            row.expires = 1
            db.commit()
        assert run(client, proposal).status_code == 409 and not upstream.calls
        with env() as db:
            db.get(Operation, proposal["id"]).expires = expires
            db.commit()

        confirmed = run(client, proposal)
        assert json.loads(write.calls.last.request.content) == {"requests": [expected]}
        if receipt_reply == "complete":
            assert confirmed.json()["result"] == proposal["change"] + " · " + target
            assert run(client, proposal).json() == confirmed.json()
        else:
            assert confirmed.status_code == run(client, proposal).status_code == 409
            assert review(client, state, tool).json()["status"] == "review"
        assert write.call_count == 1


@pytest.mark.parametrize("observation", ["exact", "wrong-page", "wrong-text", "unknown"])
def test_slides_settings_reconciles_exact_page_after_ambiguous_edit(lab, env, monkeypatch, observation):
    owner, state = lab
    foreign = account("outside-slides-reconciliation@example.com")
    with respx.mock(assert_all_mocked=True, assert_all_called=False) as upstream:
        files(upstream)
        root = "https://slides.googleapis.com/v1/presentations/slides"
        write = upstream.post(root + ":batchUpdate").mock(side_effect=httpx.ReadTimeout("Fixture acknowledgement lost"))
        assert review(owner, state, "slide", target="other").status_code == 403
        pending = review(owner, state, "slide").json()
        execute = BASE + "/" + pending["id"] + "/execute"
        status = BASE + "/" + pending["id"] + "/reconcile"
        assert owner.post(execute, headers=headers(owner), json={"confirm": False}).status_code == 422
        assert owner.post(status, headers=headers(owner), json={}).status_code == 409
        assert not upstream.calls
        assert run(owner, pending).status_code == 409
        batch = json.loads(write.calls.last.request.content)["requests"]
        page_id = batch[0]["createSlide"]["objectId"]
        box_id = batch[1]["createShape"]["objectId"]
        text = batch[2]["insertText"]["text"]
        assert batch[1]["createShape"]["elementProperties"]["pageObjectId"] == page_id
        assert batch[2]["insertText"]["objectId"] == box_id and state["draft"]["case"] in text
        page = upstream.get(root + "/pages/" + page_id).respond(
            404 if observation == "unknown" else 200,
            json={"objectId": "another" if observation == "wrong-page" else page_id, "pageElements": [{
                "objectId": box_id, "shape": {"text": {"textElements": [{
                    "textRun": {"content": text + ("\nExtra" if observation == "wrong-text" else "\n")},
                }]}},
            }]},
        )
        assert foreign.post(status, headers=headers(foreign), json={}).status_code == 404
        with monkeypatch.context() as change:
            change.setattr(settings(), "acceptance_google_slides", "other")
            assert owner.post(status, headers=headers(owner), json={}).status_code == 409
        with env() as db:
            grant = db.scalar(select(Connection).where(Connection.provider == "calendar"))
            old_token = grant.tokens
            grant.tokens = seal({"access_token": "fixture", "scope": PREFIX + "calendar.freebusy"})
            db.commit()
        assert owner.post(status, headers=headers(owner), json={}).status_code == 403
        assert not page.called
        with env() as db:
            db.scalar(select(Connection).where(Connection.provider == "calendar")).tokens = old_token
            db.commit()
        result = owner.post(status, headers=headers(owner), json={})
        if observation == "exact":
            assert result.json()["status"] == "done" and result.json()["reconciled"]
            assert result.json()["result"].endswith(page_id)
            assert owner.post(status, headers=headers(owner), json={}).json() == result.json()
            assert run(owner, pending).json() == result.json()
        else:
            assert result.status_code == 409 and run(owner, pending).status_code == 409
            assert review(owner, state, "slide").json()["status"] == "review"
        assert page.call_count == write.call_count == 1


def test_drive_create_and_reconcile_use_effective_file_grant(lab, env):
    owner, state = lab
    proposal = review(owner, state, "create").json()
    reconcile = BASE + "/" + proposal["id"] + "/reconcile"

    def replace_token(scope):
        with env() as db:
            row = db.scalar(select(Connection).where(Connection.provider == "calendar"))
            row.tokens = seal({"access_token": "synthetic-drive", "scope": PREFIX + scope})
            db.commit()

    with respx.mock(assert_all_mocked=True, assert_all_called=False) as upstream:
        files(upstream)
        create = upstream.post(DRIVE).mock(side_effect=httpx.ReadTimeout("Fixture acknowledgement lost"))
        replace_token("calendar.freebusy")
        assert run(owner, proposal).status_code == 403 and not upstream.calls
        replace_token("drive.file")
        pending = review(owner, state, "create").json()
        assert run(owner, pending).status_code == 409 and create.call_count == 1
        wire = json.loads(create.calls.last.request.content)
        lookup = upstream.get(DRIVE).respond(json={"files": [
            {**wire, "id": "verified-document", "trashed": False, "shared": False},
        ]})
        replace_token("calendar.freebusy")
        assert owner.post(reconcile, headers=headers(owner), json={}).status_code == 403 and not lookup.called
        replace_token("drive.file")
        receipt = owner.post(reconcile, headers=headers(owner), json={}).json()
        assert receipt["status"] == "done" and receipt["fileId"] == "verified-document" and receipt["reconciled"]
        assert run(owner, pending).json() == receipt
        assert create.call_count == lookup.call_count == 1


@pytest.mark.parametrize("readback", ["exact", "different"])
def test_meet_settings_requires_effective_grant_and_confirms_only_issued_space(lab, env, readback):
    owner, state = lab
    settings().acceptance_google_meet = True
    effective = PREFIX + "meetings.space.created"
    endpoint = "https://meet.googleapis.com/v2/spaces"

    def scope(value):
        with env() as db:
            grant = db.scalar(select(Connection).where(Connection.provider == "calendar"))
            grant.scopes = effective
            grant.tokens = seal({"access_token": "synthetic-meet", "scope": value})
            db.commit()

    scope(effective)
    state = save(owner, "real")
    proposal = review(owner, state, "meet-create").json()
    assert proposal["target"] == "account-default" and proposal["status"] == "pending"
    with respx.mock(assert_all_mocked=True, assert_all_called=False) as upstream:
        space = {"name": "spaces/fixture-space", "meetingUri": "https://meet.google.com/abc-defg-hij"}
        create = upstream.post(endpoint).respond(json=space)
        verify = upstream.get(endpoint + "/fixture-space").respond(json=(
            space if readback == "exact" else {**space, "meetingUri": "https://meet.google.com/zzz-yyyy-xxx"}
        ))
        scope(PREFIX + "calendar.readonly")
        assert run(owner, proposal).status_code == 403 and not upstream.calls
        scope(effective)
        proposal = review(owner, state, "meet-create").json()
        first = run(owner, proposal)
        if readback == "exact":
            assert first.json()["result"].endswith(space["meetingUri"])
            assert run(owner, proposal).json() == first.json()
        else:
            assert first.status_code == run(owner, proposal).status_code == 409
            assert review(owner, state, "meet-create").json()["status"] == "review"
        assert json.loads(create.calls.last.request.content) == {}
        assert create.call_count == verify.call_count == 1


def test_gmail_settings_draft_and_readback_share_exact_effective_mailbox(lab, env):
    owner, state = lab
    foreign = account("outside-gmail-draft-review@example.com")
    endpoint = "https://gmail.googleapis.com/gmail/v1/users/me/drafts"

    def install(token):
        with env() as db:
            row = db.scalar(select(Connection).where(Connection.provider == "gmail"))
            row.tokens = token
            db.commit()

    with env() as db:
        grant = db.scalar(select(Connection).where(Connection.provider == "gmail"))
        initial = grant.tokens
    revoked = seal({"access_token": "fixture", "scope": PREFIX + "gmail.readonly"})
    different = seal({"access_token": "different-fixture", "scope": PREFIX + "gmail.compose"})
    with respx.mock(assert_all_mocked=True, assert_all_called=False) as upstream:
        created = upstream.post(endpoint).respond(json={"id": "synthetic-draft"})
        obtained = upstream.get(endpoint + "/synthetic-draft").respond(json={"id": "synthetic-draft"})
        proposal = review(owner, state, "draft").json()
        assert run(foreign, proposal).status_code == 404
        install(revoked)
        assert run(owner, proposal).status_code == 403 and not upstream.calls
        install(initial)
        proposal = review(owner, state, "draft").json()
        receipt = run(owner, proposal).json()
        assert receipt["result"] == "Borrador sin enviar · synthetic-draft" and created.call_count == 1
        install(different)
        lookup = review(owner, state, "followup").json()
        assert run(owner, lookup).status_code == 409 and not obtained.called
        install(initial)
        lookup = review(owner, state, "followup").json()
        assert run(owner, lookup).json()["result"] == receipt["result"]
        assert obtained.calls.last.request.url.params["fields"] == "id"
        assert run(owner, proposal).json() == receipt and created.call_count == obtained.call_count == 1
