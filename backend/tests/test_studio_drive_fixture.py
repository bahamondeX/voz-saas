# ruff: noqa: F811
from dataclasses import replace

import respx
from test_platform import account, env, headers  # noqa: F401

from voz import studio_drive_fixture as fixture
from voz.config import settings
from voz.db import Operation, Workspace

PATH = fixture.PREFIX
QUERY = "Encuentra la guía de mantenimiento"


def post(client, path, **body):
    return client.post(PATH + path, headers=headers(client), json=body)


def pick(client, *folders):
    data = client.get(PATH + "/picker").json()
    ids = [file["id"] for file in data["options"] if file["folder"] in folders]
    return select(client, data["revision"], ids)


def select(client, revision, ids):
    return client.put(PATH + "/selection", headers=headers(client), json={"revision": revision, "files": ids})


def test_authorization_precedes_ranking_and_exact_read(env, monkeypatch):
    a, b = account(), account("other@example.com")
    assert a.get(PATH + "/state").status_code == 404
    monkeypatch.setattr(settings(), "studio_drive_fixture", True)
    monkeypatch.setattr(settings(), "acceptance_environment", True)
    assert a.get(PATH + "/state").status_code == 404
    monkeypatch.setattr(settings(), "acceptance_environment", False)
    assert post(a, "/search", query=QUERY).status_code == 403
    assert post(a, "/connect").json()["files"] == []
    b_state = post(b, "/connect").json()
    assert post(a, "/search", query=QUERY).json() == {"results": [], "cursor": None}
    picker = a.get(PATH + "/picker").json()
    assert "Carpeta no autorizada" not in str(picker)
    a_id = picker["options"][0]["id"]
    assert select(b, b_state["revision"], [a_id]).status_code == 404
    assert select(a, picker["revision"], ["https://example.test/arbitrary"]).status_code == 404
    assert pick(a, "Taller sur", "Taller norte", "Operaciones").is_success
    assert select(a, picker["revision"], []).status_code == 409
    assert pick(b, "Taller sur").is_success
    original_rank = fixture.rank_candidates

    def rank(files, query):
        assert {item.folder for item in files.values()} == {"Taller sur", "Taller norte", "Operaciones"}
        return original_rank(files, query)

    monkeypatch.setattr(fixture, "rank_candidates", rank)
    with respx.mock(assert_all_called=False) as upstream:
        network = upstream.route().respond(500)
        results = post(a, "/search", query=QUERY).json()
        assert len(results["results"]) == 3 and results["cursor"] is None
        assert all(set(item) == {"id", "title", "folder", "type", "ticket", "canRead"} for item in results["results"])
        assert "Capacitación" not in str(results) and "repuestos" not in str(results)
        assert post(a, "/search", query="contrato aéreo").json()["results"] == []
        allowed = next(item for item in results["results"] if item["folder"] == "Taller sur")
        metadata_only = next(item for item in results["results"] if item["folder"] == "Operaciones")
        assert post(a, "/read", ticket=allowed["ticket"]).status_code == 409
        assert post(b, "/choose", ticket=allowed["ticket"]).status_code == 409
        assert post(a, "/choose", ticket=metadata_only["ticket"]).status_code == 403
        chosen = post(a, "/choose", ticket=allowed["ticket"]).json()
        assert not set(chosen) & {"fragments", "text"}
        assert post(b, "/read", ticket=chosen["ticket"]).status_code == 409
        excerpt = post(a, "/read", ticket=chosen["ticket"]).json()
        assert excerpt["file"]["id"] == allowed["id"] and excerpt["revision"] == "r2"
        assert excerpt["fragments"][1]["line"] == 2
        assert "repuestos" in excerpt["fragments"][1]["text"]
        assert not network.called


def test_cursor_revocation_revision_timeout_and_untrusted_text(env, monkeypatch):
    a, b = account(), account("other@example.com")
    monkeypatch.setattr(settings(), "studio_drive_fixture", True)
    for client in (a, b):
        post(client, "/connect")
        assert pick(client, "Taller norte", "Taller sur", "Operaciones", "Capacitación", "Pruebas").is_success
    first = post(a, "/search", query=QUERY).json()
    assert len(first["results"]) == 3 and first["cursor"]
    assert post(a, "/search", query="otra búsqueda", cursor=first["cursor"]).status_code == 409
    assert post(b, "/search", query=QUERY, cursor=first["cursor"]).status_code == 409
    second = post(a, "/search", query=QUERY, cursor=first["cursor"]).json()
    assert len(second["results"]) == 2 and second["cursor"] is None
    assert {x["id"] for x in first["results"]}.isdisjoint(x["id"] for x in second["results"])
    hostile = next(item for item in (*first["results"], *second["results"]) if item["folder"] == "Pruebas")
    ticket = post(a, "/choose", ticket=hostile["ticket"]).json()["ticket"]
    excerpt = post(a, "/read", ticket=ticket).json()
    assert excerpt["fragments"][0]["text"].startswith("<script>")
    assert pick(a, "Taller norte").is_success
    assert post(a, "/read", ticket=ticket).status_code == 409
    assert post(a, "/choose", ticket=hostile["ticket"]).status_code == 409
    assert post(a, "/search", query=QUERY, cursor=first["cursor"]).status_code == 409

    latest = post(a, "/search", query=QUERY).json()["results"][0]
    read_ticket = post(a, "/choose", ticket=latest["ticket"]).json()["ticket"]
    monkeypatch.setattr(fixture, "FILES", tuple(replace(doc, revision="r9") for doc in fixture.FILES))
    assert post(a, "/read", ticket=read_ticket).status_code == 409
    original_rank = fixture.rank_candidates

    def timeout(*_args):
        raise TimeoutError()

    monkeypatch.setattr(fixture, "rank_candidates", timeout)
    failed = post(a, "/search", query=QUERY)
    assert failed.status_code == 504 and "results" not in failed.json()
    monkeypatch.setattr(fixture, "rank_candidates", original_rank)
    assert len(post(a, "/search", query=QUERY).json()["results"]) == 1


def test_document_diff_is_separately_granted_local_and_never_applied(env, monkeypatch):
    import json

    client = account()
    monkeypatch.setattr(settings(), "studio_drive_fixture", True)
    workspace = client.get("/api/v1/state").json()["workspaceId"]
    post(client, "/connect")
    assert pick(client, "Taller norte", "Taller sur").is_success
    results = post(client, "/search", query=QUERY).json()["results"]
    south = next(item for item in results if item["folder"] == "Taller sur")
    north = next(item for item in results if item["folder"] == "Taller norte")
    selected = post(client, "/choose", ticket=south["ticket"]).json()["ticket"]
    other = post(client, "/choose", ticket=north["ticket"]).json()["ticket"]
    original = post(client, "/read", ticket=selected).json()
    edit = {"ticket": selected, "line": 2, "replacement": "Usa la lista ficticia de repuestos."}
    assert original["canDraft"] is False
    assert post(client, "/diffs", **edit).status_code == 403
    monkeypatch.setattr(settings(), "studio_drive_fixture_draft_grants", json.dumps({workspace: [south["id"]]}))
    assert post(client, "/read", ticket=selected).json()["canDraft"] is True
    assert post(client, "/diffs", **{**edit, "ticket": other}).status_code == 403
    assert post(client, "/diffs", **{**edit, "replacement": "una\ndos"}).status_code == 422
    assert post(client, "/diffs", **{**edit, "replacement": original["fragments"][1]["text"]}).status_code == 422
    diff = post(client, "/diffs", **edit).json()
    assert diff["before"] == original["fragments"][1]["text"]
    assert diff["after"] == edit["replacement"] and diff["applyAvailable"] is False
    assert diff["digest"] == post(client, "/diffs", **edit).json()["digest"]
    assert diff["digest"] != post(client, "/diffs", **{**edit, "replacement": "Otra revisión"}).json()["digest"]
    assert post(client, "/diffs/apply", digest=diff["digest"]).status_code == 404
    assert post(client, "/read", ticket=selected).json()["fragments"] == original["fragments"]

    monkeypatch.setattr(settings(), "studio_drive_fixture_draft_grants", "{}")
    assert post(client, "/diffs", **edit).status_code == 403
    assert pick(client, "Taller norte").is_success
    assert post(client, "/diffs", **edit).status_code == 409


def test_sheet_selects_exact_authorized_range_and_prepares_only_local_diff(env, monkeypatch):
    import json

    a, b = account(), account("other@example.com")
    monkeypatch.setattr(settings(), "studio_drive_fixture", True)
    for client in (a, b):
        post(client, "/connect")
        assert pick(client, "Taller sur").is_success
    workspace = a.get("/api/v1/state").json()["workspaceId"]
    book = post(a, "/search", query="inventario").json()["results"][0]
    doc = post(a, "/search", query="guía mantenimiento").json()["results"][0]
    assert (book["type"], doc["type"]) == ("sheet", "doc")
    ticket = post(a, "/choose", ticket=book["ticket"]).json()["ticket"]
    doc_ticket = post(a, "/choose", ticket=doc["ticket"]).json()["ticket"]
    assert post(a, "/read", ticket=ticket).status_code == 422
    assert post(a, "/sheets", ticket=doc_ticket).status_code == 422
    assert post(a, "/sheets", ticket=ticket).json() == {"sheets": []}

    def grants(read, draft):
        monkeypatch.setattr(settings(), "studio_drive_fixture_sheet_grants", json.dumps({
            workspace: {book["id"]: {
                "repuestos": {"read": read, "draft": draft},
                "turnos": {"draft": ["A1"]},
                "oculta": {"read": ["A1"]},
            }},
        }))

    def open_range(area, sheet="repuestos"):
        return post(a, "/sheets/preview", ticket=ticket, sheet=sheet, range=area)

    grants(["A1:B3", "C1:C3"], ["B2"])
    assert post(a, "/sheets", ticket=ticket).json() == {
        "sheets": [{"id": "repuestos", "name": "Repuestos", "ranges": ["A1:B3", "C1:C3"]}],
    }
    assert post(b, "/sheets", ticket=ticket).status_code == 409
    for area in ("A:A", "1:3", "A1:Z99", "A1:A5", "A1,B2", "repuestos!A1", "B2:A1"):
        assert open_range(area).status_code == 422
    assert open_range("A1:C3").status_code == 403
    assert open_range("A1", "oculta").status_code == 403
    assert open_range("A1", "turnos").status_code == 403
    formula = open_range("C2").json()["cells"][0]
    assert formula == {"address": "C2", "kind": "formula", "value": "=SUM(B2:B3)", "canDraft": False}

    view = open_range(" a1:b3 ").json()
    assert len(view["cells"]) == 6 and view["range"] == "A1:B3"
    assert [cell["address"] for cell in view["cells"] if cell["canDraft"]] == ["B2"]
    edit = {"ticket": view["ticket"], "cell": "B2", "replacement": "=1+2"}
    assert post(a, "/sheets/diffs", **{**edit, "cell": "C2"}).status_code == 422
    assert post(a, "/sheets/diffs", **{**edit, "cell": "B3"}).status_code == 403
    assert post(b, "/sheets/diffs", **edit).status_code == 409
    diff = post(a, "/sheets/diffs", **edit).json()
    assert diff["before"]["kind"] == "number" and diff["before"]["value"] == 3
    assert diff["after"] == {"kind": "text", "value": "=1+2"}
    assert diff["operation"] == "replace_with_literal_text" and not diff["applyAvailable"]
    assert post(a, "/sheets/diffs", **edit).json()["digest"] == diff["digest"]
    narrower = open_range("B2").json()
    assert post(a, "/sheets/diffs", **{**edit, "ticket": narrower["ticket"]}).json()["digest"] != diff["digest"]
    assert post(a, "/sheets/diffs", **edit).status_code == 409
    assert post(a, "/sheets/diffs/apply", digest=diff["digest"]).status_code == 404
    assert open_range("A1:B3").json()["cells"] == view["cells"]

    live = open_range("A1:B3").json()["ticket"]
    grants(["A1:B3"], [])
    assert "permiso del rango" in post(a, "/sheets/diffs", **{**edit, "ticket": live}).json()["detail"]
    grants(["A1:B3", "C1:C3"], ["B2"])
    monkeypatch.setitem(fixture.SHEETS, "repuestos", replace(fixture.SHEETS["repuestos"], revision="s2"))
    assert "revisión" in post(a, "/sheets/diffs", **{**edit, "ticket": live}).json()["detail"]
    expiring = open_range("A1:B3").json()["ticket"]
    with env() as db:
        owner = db.get(Workspace, workspace)
        db.get(Operation, fixture.sheet_view_key(owner)).expires = 0
        db.commit()
    assert post(a, "/sheets/diffs", **{**edit, "ticket": expiring}).status_code == 409
    active = open_range("A1:B3").json()["ticket"]
    post(a, "/choose", ticket=doc["ticket"])
    assert post(a, "/sheets/diffs", **{**edit, "ticket": active}).status_code == 409
    new_token = open_range("A1:B3").json()["ticket"]
    assert pick(a, "Taller norte").is_success
    assert post(a, "/sheets/diffs", **{**edit, "ticket": new_token}).status_code == 409


def batch_fixture(monkeypatch):
    import json

    a, b = account(), account("batch-other@example.com")
    monkeypatch.setattr(settings(), "studio_drive_fixture", True)
    for client in (a, b):
        post(client, "/connect")
        assert pick(client, "Taller sur").is_success
    workspace = a.get("/api/v1/state").json()["workspaceId"]
    book = post(a, "/search", query="inventario").json()["results"][0]
    selection = post(a, "/choose", ticket=book["ticket"]).json()["ticket"]

    def grant(cells):
        monkeypatch.setattr(settings(), "studio_drive_fixture_sheet_grants", json.dumps({
            workspace: {book["id"]: {
                "repuestos": {"read": ["A1:C3"], "draft": cells},
                "turnos": {"read": ["A1:B2"]},
            }},
        }))

    grant(["B2:C2"])

    def preview(sheet="repuestos", area="A1:C3"):
        return post(a, "/sheets/preview", ticket=selection, sheet=sheet, range=area).json()

    return a, b, grant, preview


def test_sheet_batch_is_canonical_and_refuses_whole_unauthorized_proposals(env, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor

    from voz.studio_sheet_fixture import Sheet

    a, b, grant, preview = batch_fixture(monkeypatch)
    opened = preview()
    ticket = opened["ticket"]
    changes = [{"cell": "C2", "replacement": "=1+2"}, {"cell": "B2", "replacement": "<b>sin ejecutar</b>"}]

    def review(edits, client=a, active=ticket):
        return post(client, "/sheets/diffs", ticket=active, edits=edits)

    calls = []
    original = Sheet.cell

    def tracked(sheet, col, row):
        calls.append((col, row))
        return original(sheet, col, row)

    monkeypatch.setattr(Sheet, "cell", tracked)
    for edits, status in [
        ([changes[0], {"cell": "c2", "replacement": "Duplicado"}], 422),
        ([changes[0], {"cell": "A2", "replacement": "No permitido"}], 403),
        ([changes[0], {"cell": "B4", "replacement": "Fuera del rango"}], 422),
        ([changes[0], {"cell": "B2", "replacement": 4}], 422),
        ([changes[0], {"cell": "B2", "replacement": "línea 1\nlínea 2"}], 422),
        ([changes[0]], 422),
        (changes * 3, 422),
    ]:
        response = review(edits)
        assert response.status_code == status
        assert set(response.json()) == {"detail"}
    assert review(changes, b).status_code == 409
    assert calls == []

    if env.kw["bind"].dialect.name == "postgresql":
        with ThreadPoolExecutor(2) as pool:
            first, second = list(pool.map(review, [changes, list(reversed(changes))]))
    else:
        first, second = review(changes), review(list(reversed(changes)))
    assert first.is_success and second.is_success
    result = first.json()
    assert result == second.json()
    assert [change["cell"] for change in result["changes"]] == ["B2", "C2"]
    assert result["changes"][0]["after"]["value"] == "<b>sin ejecutar</b>"
    assert result["changes"][1]["before"]["kind"] == "formula"
    assert result["changes"][1]["after"] == {"kind": "text", "value": "=1+2"}
    assert result["applyAvailable"] is False
    assert post(a, "/sheets/diffs/apply", digest=result["digest"]).status_code == 404

    grant(["B2"])
    assert review(changes).status_code == 409
    grant(["B2:C2"])
    newer = preview()
    assert newer["cells"] == opened["cells"]
    assert "ticket" in preview("turnos", "A1:B2")
    assert review(changes, active=newer["ticket"]).status_code == 409
