# ruff: noqa: F811
import json
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from test_platform import account, env  # noqa: F401
from test_studio_drive_fixture import QUERY, pick, post

from voz import studio_google_write_wire as wire
from voz.config import settings
from voz.main import app


@pytest.fixture
def pilot(env, monkeypatch):
    with env() as db:
        if db.get_bind().dialect.name != "postgresql":
            pytest.skip("Requires disposable PostgreSQL.")
    client = account()
    workspace = client.get("/api/v1/state").json()["workspaceId"]
    monkeypatch.setattr(settings(), "studio_drive_fixture", True)
    post(client, "/connect")
    assert pick(client, "Taller norte").is_success
    file = post(client, "/search", query=QUERY).json()["results"][0]
    ticket = post(client, "/choose", ticket=file["ticket"]).json()["ticket"]
    monkeypatch.setattr(settings(), "studio_drive_fixture_file_write", True)
    calls = []

    def fake(request):
        calls.append(request)
        return wire.fixture_response(request)

    monkeypatch.setitem(app.dependency_overrides, wire.fixture_transport, lambda: httpx.MockTransport(fake))
    return client, workspace, file["id"], ticket, calls


def confirm(client, review):
    return post(client, "/file-writes/confirm", confirmation=review["confirmation"], digest=review["digest"], confirm=True)


def test_docs_required_revision_and_drive_name_only_with_distinct_rights(pilot, monkeypatch):
    client, workspace, file, ticket, calls = pilot
    grants = json.dumps({workspace: [file]})
    monkeypatch.setattr(settings(), "studio_drive_fixture_draft_grants", grants)
    assert post(client, "/file-writes/reviews", operation="rename", ticket=ticket, name="Ficha local").status_code == 403
    assert not post(client, "/read", ticket=ticket).json()["canRenameFixture"]
    docs = post(client, "/file-writes/reviews", operation="replace-line", ticket=ticket, line=2,
                replacement="Texto nuevo literal").json()
    stale = post(client, "/file-writes/reviews", operation="replace-line", ticket=ticket, line=2,
                 replacement="Texto obsoleto").json()
    outsider = account("outsider@example.com")
    assert confirm(outsider, docs).status_code == 404
    assert not calls
    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(pool.map(lambda _: confirm(client, docs).status_code, range(2)))
    assert sorted(statuses) == [200, 409]
    assert confirm(client, stale).status_code == 409
    docs_request, = calls
    payload = json.loads(docs_request.content)
    assert docs_request.url.path == f"/v1/documents/{file}:batchUpdate"
    assert docs_request.headers["X-VOZ-Fixture-Scope"] == wire.DRIVE_FILE
    assert "authorization" not in docs_request.headers
    assert payload["writeControl"] == {"requiredRevisionId": "r1"}
    assert payload["requests"][1]["insertText"]["text"] == "Texto nuevo literal"
    assert post(client, "/read", ticket=ticket).json()["fragments"][1]["text"] == "Texto nuevo literal"
    assert client.get("/api/v1/studio/fixtures/drive/file-writes/reviews/" + docs["operationId"]).json()["status"] == "confirmed"

    monkeypatch.setattr(settings(), "studio_drive_fixture_rename_grants", grants)
    assert post(client, "/file-writes/reviews", operation="rename", ticket=ticket, name="Ficha local",
                share=True).status_code == 422
    rename = post(client, "/file-writes/reviews", operation="rename", ticket=ticket, name="Ficha local").json()
    same = post(client, "/file-writes/reviews", operation="rename", ticket=ticket, name="Ficha local").json()
    assert rename["change"]["file"]["id"] == file
    assert confirm(client, rename).is_success
    assert confirm(client, rename).status_code == 409
    assert confirm(client, same).status_code == 409
    assert len(calls) == 2
    call = calls[1]
    assert call.method == "PATCH" and call.url.path == f"/drive/v3/files/{file}"
    assert json.loads(call.content) == {"name": "Ficha local"} and not call.url.query
    renamed = post(client, "/read", ticket=ticket).json()
    assert renamed["file"]["title"] == "Ficha local" and renamed["canRenameFixture"]
    monkeypatch.setattr(settings(), "studio_drive_fixture_file_write", False)
    assert not post(client, "/read", ticket=ticket).json()["canRenameFixture"]
    assert confirm(client, rename).status_code == 404


def test_revoked_and_timeout_do_not_repeat_mock_write(pilot, monkeypatch):
    client, workspace, file, ticket, calls = pilot
    grants = json.dumps({workspace: [file]})
    monkeypatch.setattr(settings(), "studio_drive_fixture_rename_grants", grants)
    pending = post(client, "/file-writes/reviews", operation="rename", ticket=ticket, name="Ficha local").json()
    monkeypatch.setattr(settings(), "studio_drive_fixture_rename_grants", "{}")
    assert confirm(client, pending).status_code == 403 and not calls
    monkeypatch.setattr(settings(), "studio_drive_fixture_rename_grants", grants)

    def timeout(request):
        calls.append(request)
        raise httpx.ReadTimeout("fixture")

    monkeypatch.setitem(app.dependency_overrides, wire.fixture_transport, lambda: httpx.MockTransport(timeout))
    assert confirm(client, pending).status_code == 502
    assert confirm(client, pending).status_code == 409 and len(calls) == 1
    assert client.get("/api/v1/studio/fixtures/drive/file-writes/reviews/" + pending["operationId"]).json()["status"] == "uncertain"


def test_sheets_request_is_raw_exact_cells_and_transport_is_required():
    calls = []

    def fake(request):
        calls.append(request)
        return httpx.Response(200, json={"fixture": True})

    change = {"sheet": "Taller's", "changes": [{"cell": "A1", "after": {"value": "=LITERAL"}},
                                               {"cell": "B2", "after": {"value": "Terminada"}}]}
    wire.request("sheets", "fixture-sheet", change, httpx.MockTransport(fake))
    call, = calls
    assert call.url.path == "/v4/spreadsheets/fixture-sheet/values:batchUpdate"
    assert call.headers["X-VOZ-Fixture-Scope"] == wire.DRIVE_FILE
    assert json.loads(call.content) == {"valueInputOption": "RAW", "data": [
        {"range": "'Taller''s'!A1", "values": [["=LITERAL"]]},
        {"range": "'Taller''s'!B2", "values": [["Terminada"]]},
    ]}
    with pytest.raises(TypeError, match="MockTransport"):
        wire.request("sheets", "fixture-sheet", change, httpx.HTTPTransport())


@pytest.mark.parametrize(("outcome", "status", "receipt_status"), [
    ("provider-400", 400, "stale"),
    ("provider-403", 403, "rejected"),
    ("provider-409", 409, "stale"),
    ("provider-429", 429, "rejected"),
    ("provider-503", 502, "uncertain"),
    ("lost-after-acceptance", 502, "uncertain"),
    ("wrong-document", 502, "uncertain"),
    ("incomplete-replies", 502, "uncertain"),
])
def test_docs_exact_write_and_provider_outcomes(pilot, monkeypatch, outcome, status, receipt_status):
    client, workspace, file, ticket, calls = pilot
    from fastapi.testclient import TestClient
    from test_platform import ORIGIN, PASSWORD

    from voz.studio_drive_fixture import PREFIX

    another_session = TestClient(app)
    assert another_session.post("/api/v1/auth/login", headers={"Origin": ORIGIN},
                                json={"email": "one@example.com", "password": PASSWORD}).is_success
    grant = json.dumps({workspace: [file]})
    monkeypatch.setattr(settings(), "studio_drive_fixture_draft_grants", grant)
    replacement = "<b>Texto literal 🛠</b>"
    prepared = {"operation": "replace-line", "ticket": ticket, "line": 2, "replacement": replacement}
    for text in ("A\nB", "A\u0000B", "A\u2028B", "A\ue000B"):
        assert post(client, "/file-writes/reviews", **{**prepared, "replacement": text}).status_code == 422
    prior = post(client, "/read", ticket=ticket).json()
    review = post(client, "/file-writes/reviews", **prepared).json()
    stale_sibling = post(client, "/file-writes/reviews", **prepared).json()
    path = PREFIX + "/file-writes/reviews/" + review["operationId"]
    with monkeypatch.context() as restricted:
        restricted.setattr(settings(), "studio_drive_fixture_draft_grants", "{}")
        assert confirm(another_session, review).status_code == 403 and not calls
        restricted.setattr(settings(), "studio_drive_fixture_file_write", False)
        assert confirm(another_session, review).status_code == 404 and not calls

    applied = []

    def fake(request):
        calls.append(request)
        expected_start = 1 + len((prior["fragments"][0]["text"] + "\n").encode("utf-16-le")) // 2
        expected_end = expected_start + len(prior["fragments"][1]["text"].encode("utf-16-le")) // 2
        assert request.method == "POST"
        assert str(request.url) == f"https://docs.googleapis.com/v1/documents/{file}:batchUpdate"
        assert request.headers["X-VOZ-Fixture-Scope"] == wire.DRIVE_FILE
        assert "authorization" not in request.headers
        assert json.loads(request.content) == {
            "writeControl": {"requiredRevisionId": prior["revision"]},
            "requests": [
                {"deleteContentRange": {"range": {"startIndex": expected_start, "endIndex": expected_end}}},
                {"insertText": {"location": {"index": expected_start}, "text": replacement}},
            ],
        }
        if outcome.startswith("provider-"):
            return httpx.Response(int(outcome.rsplit("-", 1)[1]), json={"error": {"message": "fixture secret"}})
        if outcome == "lost-after-acceptance":
            applied.append(file)
            raise httpx.ReadTimeout("fixture")
        if outcome == "wrong-document":
            return httpx.Response(200, json={"fixture": True, "documentId": "another", "replies": [{}, {}]})
        return httpx.Response(200, json={"fixture": True, "documentId": file, "replies": [{}]})

    monkeypatch.setitem(app.dependency_overrides, wire.fixture_transport, lambda: httpx.MockTransport(fake))
    with ThreadPoolExecutor(max_workers=2) as pool:
        attempts = [pool.submit(confirm, session, review) for session in (client, another_session)]
        responses = [attempt.result() for attempt in attempts]
    assert sorted(item.status_code for item in responses) == sorted([status, 409])
    assert all("fixture secret" not in item.text for item in responses)
    assert len(calls) == 1
    assert another_session.get(path).json() == {
        "fixture": True, "operationId": review["operationId"], "status": receipt_status,
    }
    current = post(client, "/read", ticket=ticket).json()
    assert current["fragments"] == prior["fragments"] and current["revision"] == prior["revision"]
    if receipt_status == "uncertain":
        assert not current["canWriteFixture"]
        assert confirm(another_session, stale_sibling).status_code == 409
        assert post(client, "/file-writes/reviews", **prepared).status_code == 409
    else:
        assert current["canWriteFixture"]
    assert len(calls) == 1
    assert applied == ([file] if outcome == "lost-after-acceptance" else [])


@pytest.mark.parametrize("interruption", ["reserved", "reserved-expired", "claimed-before-call", "provider-accepted"])
def test_docs_durable_admission_survives_interrupted_request(pilot, env, monkeypatch, interruption):
    from fastapi.testclient import TestClient
    from test_platform import ORIGIN, PASSWORD

    from voz import studio_file_write_fixture as edits
    from voz.db import Operation
    from voz.security import unseal
    from voz.studio_drive_fixture import PREFIX

    client, workspace, file, ticket, calls = pilot
    grant = json.dumps({workspace: [file]})
    monkeypatch.setattr(settings(), "studio_drive_fixture_draft_grants", grant)
    args = {"operation": "replace-line", "ticket": ticket, "line": 2, "replacement": "Texto de prueba"}
    review = post(client, "/file-writes/reviews", **args).json()
    second_review = post(client, "/file-writes/reviews", **args).json()
    operation = review["operationId"]
    receipt = PREFIX + "/file-writes/reviews/" + operation
    copy_key = edits.copy_key(workspace, file, "replace-line")
    another_session = TestClient(app)
    assert another_session.post("/api/v1/auth/login", headers={"Origin": ORIGIN},
                                json={"email": "one@example.com", "password": PASSWORD}).is_success

    def stop_after_reservation(*_args):
        with env() as db:
            assert db.get(Operation, "file-review:" + operation).status == "reserved"
            assert db.get(Operation, copy_key) is None
        raise RuntimeError("Synthetic interruption")

    def stop_after_admission(*_args):
        with env() as db:
            row = db.get(Operation, "file-review:" + operation)
            plan = unseal(row.data)
            copy = unseal(db.get(Operation, copy_key).data)
            assert row.status == "dispatching" and row.workspace_id == workspace
            assert plan["digest"] == review["digest"] and plan["change"]["file"]["id"] == file
            assert plan["expiresAt"] == row.expires and copy["attempt"] == operation
        raise RuntimeError("Synthetic interruption")

    def simulated_acceptance(request):
        calls.append(request)
        stop_after_admission()

    with monkeypatch.context() as scoped:
        if interruption.startswith("reserved"):
            scoped.setattr(edits, "admit_docs_attempt", stop_after_reservation)
        elif interruption == "claimed-before-call":
            scoped.setattr(wire, "request", stop_after_admission)
        else:
            scoped.setitem(app.dependency_overrides, wire.fixture_transport,
                           lambda: httpx.MockTransport(simulated_acceptance))
        with pytest.raises(RuntimeError, match="Synthetic interruption"):
            confirm(client, review)

    assert len(calls) == int(interruption == "provider-accepted")
    assert another_session.get(receipt).json()["status"] == ("reserved" if interruption.startswith("reserved") else "uncertain")
    if interruption == "reserved-expired":
        with env() as db:
            db.get(Operation, "file-review:" + operation).expires = 1
            db.commit()
        assert confirm(another_session, review).status_code == 409
        assert not calls
        assert confirm(another_session, second_review).status_code == 200
        assert len(calls) == 1
    elif interruption == "reserved":
        with monkeypatch.context() as revoked:
            revoked.setattr(settings(), "studio_drive_fixture_draft_grants", "{}")
            assert confirm(another_session, review).status_code == 403
            assert not calls
        assert confirm(another_session, review).status_code == 200
        recorded = client.get(receipt).json()
        assert recorded == another_session.get(receipt).json()
        assert recorded["status"] == "confirmed" and recorded["digest"] == review["digest"]
        assert confirm(client, review).status_code == 409
        assert len(calls) == 1
    else:
        assert confirm(another_session, review).status_code == 409
        assert confirm(another_session, second_review).status_code == 409
        assert post(client, "/file-writes/reviews", **args).status_code == 409
        assert len(calls) == int(interruption == "provider-accepted")
