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
        return httpx.Response(200, json={"fixture": True})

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
