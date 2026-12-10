# ruff: noqa: F811
"""Transport tests for the real Notion client using a disposable database and fake HTTP."""

import hashlib
import json
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from threading import Barrier, Event
from uuid import uuid4

import httpx
import pytest
import respx
from fastapi.testclient import TestClient
from sqlalchemy import event, func, inspect, select
from sqlalchemy.schema import ExecutableDDLElement
from test_platform import ORIGIN, PASSWORD, account, env, headers  # noqa: F401

from voz import notion
from voz.config import settings
from voz.db import AppResource, Base, Connection, Operation
from voz.main import app

API = "/api/v1/apps/notion"
PIN = "2026-03-11"


@pytest.fixture
def installation(env, monkeypatch):
    with env() as db:
        if db.get_bind().dialect.name != "postgresql":
            pytest.skip("Run the Notion contract against disposable PostgreSQL.")
    client = account()
    workspace = client.get("/api/v1/state").json()["workspaceId"]
    monkeypatch.setattr(settings(), "notion_client_id", "fixture-notion-client")
    monkeypatch.setattr(settings(), "notion_client_secret", "fixture-notion-secret")
    with env() as db:
        connection = Connection(workspace_id=workspace, provider="notion")
        notion.write_tokens(connection, {"bot_id": "fixture-install", "workspace_id": "fixture-team",
                                         "access_token": "fixture-access"})
        db.add(connection)
        db.commit()
    return client, workspace


def upstream(request):
    assert request.headers["Notion-Version"] == PIN
    assert request.headers["Authorization"] == "Bearer fixture-access"


def page(page_id, label, *, trashed=False):
    return {"object": "page", "id": page_id, "in_trash": trashed,
            "last_edited_time": "2026-12-10T00:00:00.000Z",
            "properties": {"label": {"type": "title", "title": [{"type": "text", "plain_text": label}]}}}


def response(results, next_cursor=None):
    return httpx.Response(200, json={"object": "list", "results": results, "has_more": next_cursor is not None,
                                     "next_cursor": next_cursor})


def get(client, path, **params):
    return client.get(API + path, params=params)


def select_page(client, page_id):
    return client.put(f"{API}/pages/{page_id}", headers=headers(client))


def test_search_short_pages_with_exact_pinned_cursor_and_in_trash(installation, env, monkeypatch):
    client, _ = installation
    foreign = account("foreign@example.com")
    with env() as db:
        row = Connection(workspace_id=foreign.get("/api/v1/state").json()["workspaceId"], provider="notion")
        notion.write_tokens(row, {"bot_id": "fixture-install", "workspace_id": "fixture-team",
                                  "access_token": "fixture-access"})
        db.add(row)
        db.commit()
    cursors = ("search:/+?=a", "search:/+?=b")
    page_a, page_b, trashed = (str(uuid4()) for _ in range(3))
    filters = {"filter": {"property": "object", "value": "page"}, "page_size": 20}

    def search(request):
        upstream(request)
        body = json.loads(request.content)
        cursor = body.get("start_cursor")
        if cursor == cursors[0]:
            assert body == {**filters, "query": "Taller", "start_cursor": cursors[0]}
            return response([], cursors[1])
        if cursor == cursors[1]:
            assert body == {**filters, "query": "Taller", "start_cursor": cursors[1]}
            return response([page(page_b, "Taller B")])
        if "query" not in body:
            assert body == filters
            return response([])
        assert body == {**filters, "query": "Taller"}
        return response([page(page_a, "Taller A"), page(trashed, "Oculta", trashed=True),
                         {"object": "data_source", "id": str(uuid4())}], cursors[0])

    with respx.mock(base_url=notion.ORIGIN, assert_all_mocked=True) as mocked:
        search_route = mocked.post("search").mock(side_effect=search)
        first = get(client, "/pages", q="Taller").json()
        assert first["pages"] == [{"id": page_a, "title": "Taller A"}] and first["selected"] == []
        assert first["nextCursor"] and first["nextCursor"] != cursors[0]
        assert get(client, "/pages", q="Otro", cursor=first["nextCursor"]).status_code == 409
        assert get(foreign, "/pages", q="Taller", cursor=first["nextCursor"]).status_code == 409
        with monkeypatch.context() as changed:
            changed.setattr(notion, "VERSION", "2026-12-01")
            assert get(client, "/pages", q="Taller", cursor=first["nextCursor"]).status_code == 409
        empty = get(client, "/pages", q="Taller", cursor=first["nextCursor"]).json()
        assert empty["pages"] == [] and empty["nextCursor"] and empty["nextCursor"] != cursors[1]
        last = get(client, "/pages", q="Taller", cursor=empty["nextCursor"]).json()
        assert last == {"pages": [{"id": page_b, "title": "Taller B"}], "selected": [], "nextCursor": None}
        assert get(client, "/pages").json() == {"pages": [], "selected": [], "nextCursor": None}
        assert search_route.call_count == 4
        with env() as db:
            stored = notion.connection(db, installation[1])
            notion.write_tokens(stored, {"bot_id": "fixture-install", "workspace_id": "fixture-team",
                                         "access_token": "changed-fixture-token"})
            db.commit()
        assert get(client, "/pages", q="Taller", cursor=first["nextCursor"]).status_code == 409
        assert search_route.call_count == 4


def test_selected_page_direct_children_short_pages_and_nested_boundary(installation):
    client, _ = installation
    parent, trashed, nested, sibling, paragraph = (str(uuid4()) for _ in range(5))
    cursor = "children:/+?=a"
    path = f"/pages/{parent}/content"

    revision = "2026-12-10T00:00:00.000Z"

    def pull_page(request):
        upstream(request)
        page_id = request.url.path.rsplit("/", 1)[-1]
        return httpx.Response(200, json={
            **page(page_id, "Guía ficticia", trashed=page_id == trashed), "last_edited_time": revision,
        })

    def children(request):
        upstream(request)
        params = dict(request.url.params)
        if params.get("start_cursor"):
            assert params == {"page_size": "25", "start_cursor": cursor}
            return response([{"object": "block", "id": paragraph, "type": "paragraph", "has_children": False,
                              "in_trash": False, "paragraph": {"rich_text": [{"plain_text": "<b>literal</b>"}]}}])
        assert params == {"page_size": "25"}
        return response([
            {"object": "block", "id": nested, "type": "child_page", "has_children": True,
             "in_trash": False, "child_page": {"title": "Hijo por seleccionar"}},
            {"object": "block", "id": sibling, "type": "paragraph", "has_children": False,
             "in_trash": True, "paragraph": {"rich_text": [{"plain_text": "Texto retirado"}]}},
        ], cursor)

    with respx.mock(base_url=notion.ORIGIN, assert_all_mocked=True) as mocked:
        for page_id in (parent, trashed):
            mocked.get(f"pages/{page_id}").mock(side_effect=pull_page)
        read_route = mocked.get(f"blocks/{parent}/children").mock(side_effect=children)
        assert get(client, path).status_code == 404
        assert select_page(client, trashed).status_code == 403
        assert select_page(client, parent).json() == {"id": parent, "title": "Guía ficticia"}
        first = get(client, path).json()
        assert first["blocks"] == [] and first["nextCursor"] and first["nextCursor"] != cursor
        assert get(client, f"/pages/{nested}/content").status_code == 404
        assert get(client, path, cursor=first["nextCursor"]).json() == {
            "blocks": [{"id": paragraph, "text": "<b>literal</b>"}], "nextCursor": None,
        }
        revision = "2026-12-10T01:00:00.000Z"
        assert get(client, path, cursor=first["nextCursor"]).status_code == 409
        assert read_route.call_count == 2
        assert read_route.calls[0].request.url.path.endswith(f"/{parent}/children")


def test_broken_more_cursor_is_not_reported_as_end_of_results(installation):
    client, _ = installation
    with respx.mock(base_url=notion.ORIGIN, assert_all_mocked=True) as mocked:
        mocked.post("search").respond(200, json={"object": "list", "results": [], "has_more": True,
                                                 "next_cursor": None})
        assert get(client, "/pages", q="Taller").status_code == 502


def test_existing_append_claim_serializes_two_connections(installation, env, monkeypatch):
    first, workspace = installation
    second = TestClient(app)
    assert second.post("/api/v1/auth/login", headers={"Origin": ORIGIN},
                       json={"email": "one@example.com", "password": PASSWORD}).is_success
    page_id, operation = (str(uuid4()) for _ in range(2))
    path = f"{API}/pages/{page_id}"
    payload = {"text": "Nota ficticia", "confirm": True, "requestId": operation}
    rendezvous = Barrier(2)
    pids = []
    original_own_page = notion.own_page
    proceed = Event()
    claimed = Event()

    def own_page(db, workspace_id, resource_id):
        pids.append(db.scalar(select(func.pg_backend_pid())))
        rendezvous.wait(timeout=8)
        return original_own_page(db, workspace_id, resource_id)

    def append(request):
        upstream(request)
        assert json.loads(request.content) == {"children": [{
            "type": "paragraph", "paragraph": {"rich_text": [{"type": "text", "text": {"content": payload["text"]}}]},
        }]}
        claimed.set()
        assert proceed.wait(8)
        return response([])

    with respx.mock(base_url=notion.ORIGIN, assert_all_mocked=True) as mocked:
        mocked.get(f"pages/{page_id}").respond(200, json=page(page_id, "Guía ficticia"))
        append_route = mocked.patch(f"blocks/{page_id}/children").mock(side_effect=append)
        assert select_page(first, page_id).is_success
        with monkeypatch.context() as concurrent, ThreadPoolExecutor(max_workers=2) as pool:
            concurrent.setattr(notion, "own_page", own_page)
            jobs = [pool.submit(c.post, path + "/notes", headers=headers(c), json=payload) for c in (first, second)]
            try:
                assert claimed.wait(10)
                done, waiting = wait(jobs, timeout=8, return_when=FIRST_COMPLETED)
                assert len(done) == len(waiting) == 1
                assert done.pop().result().status_code == 409
            finally:
                proceed.set()
        assert len(pids) == 2 and len(set(pids)) == 2
        assert sorted(job.result().status_code for job in jobs) == [200, 409]
        acknowledgement = second.post(path + "/notes", headers=headers(second), json=payload)
        assert acknowledgement.json() == {"ok": True} and append_route.call_count == 1
    with env() as db:
        stored = list(db.scalars(select(Operation).where(Operation.workspace_id == workspace,
                                                        Operation.kind == "notion-note")))
        assert len(stored) == 1 and stored[0].status == "done"



def test_existing_schema_and_legacy_notion_rows_survive_idempotent_initialization(installation, env):
    client, workspace = installation
    page_id, request_id = (str(uuid4()) for _ in range(2))
    operation_id = f"{workspace}:notion:{request_id}"
    note = "Nota de la versión anterior"
    with env() as db:
        db.add(AppResource(workspace_id=workspace, app="notion", resource_id=page_id, label="Página seleccionada"))
        db.add(Operation(id=operation_id, workspace_id=workspace, kind="notion-note", status="done",
                         data=json.dumps({"page": page_id, "digest": hashlib.sha256(note.encode()).hexdigest()})))
        db.commit()
        engine = db.get_bind()

    def shape():
        schema = inspect(engine)
        return {table: [(column["name"], str(column["type"]), column["nullable"])
                        for column in schema.get_columns(table)]
                for table in ("operations", "app_resources", "connections")}

    before = shape()
    ddl = []

    def record_ddl(_conn, clause, *_args):
        if isinstance(clause, ExecutableDDLElement):
            ddl.append(str(clause))

    event.listen(engine, "before_execute", record_ddl)
    try:
        Base.metadata.create_all(engine)
    finally:
        event.remove(engine, "before_execute", record_ddl)
    assert ddl == [] and shape() == before
    def read(request):
        upstream(request)
        return response([])

    with respx.mock(base_url=notion.ORIGIN, assert_all_mocked=True) as mocked:
        mocked.get(f"pages/{page_id}").respond(200, json=page(page_id, "Página seleccionada"))
        blocks = mocked.get(f"blocks/{page_id}/children").mock(side_effect=read)
        assert get(client, f"/pages/{page_id}/content").json() == {"blocks": [], "nextCursor": None}
        assert client.post(f"{API}/pages/{page_id}/notes", headers=headers(client),
                           json={"text": note, "confirm": True, "requestId": request_id}).json() == {"ok": True}
        assert blocks.call_count == 1


@pytest.mark.parametrize("changed", ["page", "grant"])
def test_append_note_rechecks_selection_and_connection_before_claim(installation, env, monkeypatch, changed):
    owner, workspace = installation
    foreign = account("other-notion-space@example.com")
    page_id, operation = (str(uuid4()) for _ in range(2))
    path = f"{API}/pages/{page_id}/notes"
    payload = {"text": "Nota ficticia de revisión", "confirm": True, "requestId": operation}
    with respx.mock(base_url=notion.ORIGIN, assert_all_mocked=True, assert_all_called=False) as mocked:
        mocked.get(f"pages/{page_id}").respond(json=page(page_id, "Caso de prueba"))
        assert owner.post(path, headers=headers(owner), json=payload).status_code == 404
        assert select_page(owner, page_id).is_success
        assert foreign.post(path, headers=headers(foreign), json=payload).status_code == 404
        assert owner.post(path, headers=headers(owner), json={**payload, "confirm": "true"}).status_code == 422
        read = notion.active_tokens

        async def grant_has_changed(db, workspace_id):
            tokens = await read(db, workspace_id)
            with env() as concurrent:
                if changed == "page":
                    concurrent.delete(concurrent.get(AppResource, (workspace, "notion", page_id)))
                else:
                    connection = notion.connection(concurrent, workspace)
                    notion.write_tokens(connection, {"access_token": "replaced-fixture"})
                concurrent.commit()
            return tokens

        monkeypatch.setattr(notion, "active_tokens", grant_has_changed)
        assert owner.post(path, headers=headers(owner), json=payload).status_code == 409
        assert [call.request.method for call in mocked.calls] == ["GET"]
        with env() as db:
            assert db.get(Operation, f"{workspace}:notion:{operation}") is None
