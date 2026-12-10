# ruff: noqa: F811
import json
from datetime import datetime, timedelta

import httpx
import pytest
import respx
from sqlalchemy import select
from test_google_lab import BASE, lab, review, run  # noqa: F401
from test_platform import account, env, headers  # noqa: F401

from voz.config import settings
from voz.db import Connection, MeetingClaim, Operation
from voz.security import seal


def create_booking(mock, c, state):
    target = settings().acceptance_calendar_id
    freebusy = mock.post("https://www.googleapis.com/calendar/v3/freeBusy").respond(
        200, json={"calendars": {target: {"busy": []}}}
    )
    root = f"https://www.googleapis.com/calendar/v3/calendars/{target}/events"

    def created(request):
        payload = json.loads(request.content)
        import httpx

        return httpx.Response(200, json=payload | {"status": "confirmed", "etag": '"before"'})

    insert = mock.post(root).mock(side_effect=created)
    p = review(c, state, "book").json()
    data = run(c, p).json()
    assert data["status"] == "done"
    event = json.loads(insert.calls.last.request.content) | {"status": "confirmed", "etag": '"before"'}
    assert event["extendedProperties"]["private"]["vozLabBooking"] == data["calendarEventId"]
    start = datetime.fromisoformat(state["draft"]["start"]) + timedelta(hours=1)
    response = c.put(
        BASE,
        headers=headers(c),
        json={
            **state["draft"],
            "revision": state["revision"],
            "start": start.isoformat(),
            "tools": [*state["draft"]["tools"], "reschedule", "cleanup"],
        },
    )
    assert response.is_success, response.text
    return response.json(), event, root + "/" + data["calendarEventId"], freebusy


def test_reviewed_calendar_lifecycle(lab, env):
    c, state = lab
    other = account("other-calendar@example.com")
    with respx.mock(assert_all_called=False) as mock:
        state, event, endpoint, freebusy = create_booking(mock, c, state)
        p = review(c, state, "reschedule").json()
        read = mock.get(endpoint).respond(200, json=event)
        start = datetime.fromisoformat(state["draft"]["start"])
        moved = event | {
            "start": {"dateTime": start.isoformat()},
            "end": {"dateTime": (start + timedelta(minutes=15)).isoformat()},
            "etag": '"after"',
        }
        patch = mock.patch(endpoint).respond(200, json=moved)
        assert run(other, p).status_code == 404
        assert not read.called and not patch.called
        response = run(c, p)
        assert response.is_success, response.text
        assert run(c, p).json() == response.json()
        assert review(c, state, "reschedule").json()["id"] == p["id"]
        request = patch.calls.last.request
        assert patch.call_count == 1 and freebusy.call_count == 2
        assert request.headers["If-Match"] == '"before"'
        assert request.url.params["sendUpdates"] == "none"
        assert set(json.loads(request.content)) == {"start", "end"}
        read.respond(200, json=moved)
        remove = mock.delete(endpoint).respond(204)
        cleanup = review(c, state, "cleanup").json()
        assert not remove.called
        assert run(other, cleanup).status_code == 404
        deleted = run(c, cleanup)
        assert deleted.is_success, deleted.text
        assert run(c, cleanup).json() == deleted.json()
        assert remove.call_count == 1
        assert remove.calls.last.request.headers["If-Match"] == '"after"'
        assert remove.calls.last.request.url.params["sendUpdates"] == "none"
        with env() as db:
            assert list(db.scalars(select(MeetingClaim))) == []


def test_changed_event_and_uncertain_mutation_fail_closed(lab, env):
    c, state = lab
    with respx.mock(assert_all_called=False) as mock:
        state, event, endpoint, _ = create_booking(mock, c, state)
        read = mock.get(endpoint).respond(
            200, json=event | {"attendees": [{"email": "unrelated@example.net"}]}
        )
        patch = mock.patch(endpoint).respond(502)
        p = review(c, state, "reschedule").json()
        assert run(c, p).status_code == 409 and not patch.called
        read.respond(200, json=event)
        p = review(c, state, "reschedule").json()
        assert run(c, p).status_code == 409
        assert run(c, p).status_code == 409
        assert patch.call_count == 1
        assert review(c, state, "cleanup").status_code == 409
        with env() as db:
            assert db.get(Operation, p["id"]).status == "review"
            assert len(list(db.scalars(select(MeetingClaim)))) == 2


def test_reschedule_precondition_conflict_disallows_second_patch(lab):
    c, state = lab
    with respx.mock(assert_all_called=False) as mock:
        state, event, endpoint, _ = create_booking(mock, c, state)
        mock.get(endpoint).respond(200, json=event)
        patch = mock.patch(endpoint).respond(412)
        proposal = review(c, state, "reschedule").json()
        assert not patch.called
        assert run(c, proposal).status_code == 409
        assert run(c, proposal).status_code == 409
        assert patch.call_count == 1
        assert patch.calls.last.request.headers["If-Match"] == '"before"'
        assert patch.calls.last.request.url.params["sendUpdates"] == "none"


@pytest.mark.parametrize("lose_acknowledgement", [False, True])
def test_reviewed_private_booking_cleanup_keeps_claim_until_confirmed(lab, env, lose_acknowledgement):
    c, state = lab
    with respx.mock(assert_all_mocked=True, assert_all_called=False) as upstream:
        state, event, target, _ = create_booking(upstream, c, state)
        read = upstream.get(target).respond(json=event)
        delete = upstream.delete(target).respond(204)
        if lose_acknowledgement:
            delete.side_effect = httpx.ReadTimeout("Fixture deletion acknowledgement lost")
        insertion = next(call.request for call in upstream.calls if call.request.url.path.endswith("/events"))
        booked = json.loads(insertion.content)
        assert insertion.url.params["sendUpdates"] == "none"
        assert booked["visibility"] == "private" and "attendees" not in booked
        assert booked["id"] == booked["extendedProperties"]["private"]["vozLabBooking"]
        pending = review(c, state, "cleanup").json()
        assert pending["calendarSource"]["eventId"] == booked["id"]
        assert c.post(f"{BASE}/{pending['id']}/execute", headers=headers(c), json={"confirm": False}).status_code == 422
        with env() as db:
            connection = db.scalar(select(Connection).where(Connection.provider == "calendar"))
            original = connection.tokens
            connection.tokens = seal({"access_token": "fixture", "scope": "https://www.googleapis.com/auth/calendar.readonly"})
            db.commit()
        assert run(c, pending).status_code == 403 and not read.called and not delete.called
        with env() as db:
            db.scalar(select(Connection).where(Connection.provider == "calendar")).tokens = original
            db.commit()
        pending = review(c, state, "cleanup").json()
        first = run(c, pending)
        retry = run(c, pending)
        if lose_acknowledgement:
            assert first.status_code == retry.status_code == 409
            assert review(c, state, "cleanup").json()["status"] == "review"
        else:
            assert first.json()["status"] == "done" and retry.json() == first.json()
        assert read.call_count == delete.call_count == 1
        assert delete.calls.last.request.headers["If-Match"] == event["etag"]
        assert delete.calls.last.request.url.params["sendUpdates"] == "none"
        with env() as db:
            assert len(list(db.scalars(select(MeetingClaim)))) == (1 if lose_acknowledgement else 0)
