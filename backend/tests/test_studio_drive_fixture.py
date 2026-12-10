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


def test_sheet_fixture_confirmation_is_explicit_versioned_and_idempotent(env, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor

    from sqlalchemy import select as select_rows

    from voz.security import seal, unseal

    a, b, grant, preview = batch_fixture(monkeypatch)
    edits = [{"cell": "B2", "replacement": "4 unidades"}, {"cell": "C2", "replacement": "=1+2"}]
    opened = preview()
    plan = post(a, "/sheets/diffs", ticket=opened["ticket"], edits=edits).json()
    assert "confirmation" not in plan and not plan["applyAvailable"]
    assert post(a, "/sheets/fixture-confirm", confirmation="opaque", digest=plan["digest"], confirm=True).status_code == 404
    monkeypatch.setattr(settings(), "studio_drive_fixture_sheet_confirm", True)

    def prepare(ticket, changes=edits):
        response = post(a, "/sheets/diffs", ticket=ticket, edits=changes)
        assert response.is_success
        return response.json()

    def confirm(plan, client=a, **overrides):
        return post(client, "/sheets/fixture-confirm", **{
            "confirmation": plan["confirmation"], "digest": plan["digest"], "confirm": True, **overrides,
        })

    first = prepare(opened["ticket"])
    assert first["applyAvailable"] is False
    assert confirm(first, confirm=False).status_code == 422
    assert confirm(first, confirm=1).status_code == 422
    assert confirm(first, digest="0" * 64).status_code == 409
    assert confirm(first, b).status_code == 409
    assert confirm(first, confirmation="malformed").status_code == 409
    expired = unseal(first["confirmation"])
    expired["expires"] = 0
    assert confirm(first, confirmation=seal(expired)).status_code == 409
    grant(["B2"])
    assert confirm(first).status_code == 409
    with env() as db:
        assert db.scalars(select_rows(Operation).where(Operation.kind == "sheet-fixture-copy")).all() == []

    grant(["B2:C2"])
    active = preview()
    approved = prepare(active["ticket"])
    stale = prepare(active["ticket"], [edits[0], {"cell": "C2", "replacement": "Otra revisión"}])
    if env.kw["bind"].dialect.name == "postgresql":
        with ThreadPoolExecutor(2) as pool:
            left, right = list(pool.map(confirm, [approved, approved]))
    else:
        left, right = confirm(approved), confirm(approved)
    assert left.is_success and right.json() == left.json()
    receipt = left.json()
    assert receipt["status"] == "confirmed" and receipt["digest"] == approved["digest"]
    assert receipt["cells"] == ["B2", "C2"] and receipt["revision"] != active["revision"]
    assert confirm(stale).status_code == 409
    with env() as db:
        assert len(db.scalars(select_rows(Operation).where(Operation.kind == "sheet-fixture-copy")).all()) == 1
        assert len(db.scalars(select_rows(Operation).where(Operation.kind == "sheet-fixture-receipt")).all()) == 1
    reread = preview()
    assert reread["revision"] == receipt["revision"]
    changed = {item["address"]: (item["kind"], item["value"]) for item in reread["cells"]}
    assert changed["B2"] == ("text", "4 unidades") and changed["C2"] == ("text", "=1+2")
    assert fixture.SHEETS["repuestos"].cell(1, 2)["value"] == 3
    assert fixture.SHEETS["repuestos"].cell(2, 2)["kind"] == "formula"
    monkeypatch.setattr(settings(), "studio_drive_fixture_sheet_confirm", False)
    assert confirm(approved).status_code == 404
    assert preview()["cells"] == opened["cells"]


def test_confirmation_blocks_transport_and_copy_when_receipt_collides(env, monkeypatch):
    from sqlalchemy import select as select_rows

    from voz.studio_sheet_store import receipt_key

    a, b, _, preview = batch_fixture(monkeypatch)
    monkeypatch.setattr(settings(), "studio_drive_fixture_sheet_confirm", True)
    original = preview()
    plan = post(a, "/sheets/diffs", ticket=original["ticket"], edits=[
        {"cell": "B2", "replacement": "Otro stock"}, {"cell": "C2", "replacement": "Otra nota"},
    ]).json()
    wb = b.get("/api/v1/state").json()["workspaceId"]
    with env() as db:
        db.add(Operation(id=receipt_key(plan["operationId"]), workspace_id=wb, kind="receipt-fixture-collision"))
        db.commit()
    def unexpected_transport(*_args):
        raise AssertionError("Receipt collision must fail before transport")

    monkeypatch.setattr(fixture.wire, "request", unexpected_transport)
    response = post(a, "/sheets/fixture-confirm", confirmation=plan["confirmation"],
                    digest=plan["digest"], confirm=True)
    assert response.status_code == 409
    with env() as db:
        assert db.scalars(select_rows(Operation).where(Operation.kind == "sheet-fixture-copy")).all() == []
    assert preview()["cells"] == original["cells"]


def test_confirmation_flag_does_not_accept_a_persistent_sqlite_store(env, monkeypatch):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    from voz.studio_sheet_store import confirmation_enabled

    monkeypatch.setattr(settings(), "studio_drive_fixture", True)
    monkeypatch.setattr(settings(), "studio_drive_fixture_sheet_confirm", True)
    engine = create_engine("sqlite:///fixture-persistent.sqlite")
    try:
        with Session(engine) as db:
            assert not confirmation_enabled(db)
    finally:
        engine.dispose()


def test_sheet_receipt_recovers_lost_ack_in_new_owner_session(env, monkeypatch):
    import json
    from uuid import uuid4

    from fastapi import HTTPException
    from sqlalchemy.exc import SQLAlchemyError
    from test_platform import ORIGIN, PASSWORD

    from voz.studio_sheet_store import receipt_key

    a, b, _, preview = batch_fixture(monkeypatch)
    monkeypatch.setattr(settings(), "studio_drive_fixture_sheet_confirm", True)
    plan = post(a, "/sheets/diffs", ticket=preview()["ticket"], edits=[
        {"cell": "B2", "replacement": "Dato privado ficticio"}, {"cell": "C2", "replacement": "=1+2"},
    ]).json()
    operation, fingerprint = plan["operationId"], plan["digest"]
    url = PATH + "/sheets/fixture-receipts/" + operation
    expected_missing = {"detail": "Recibo ficticio no disponible."}
    missing = a.get(url, params={"digest": fingerprint})
    assert missing.status_code == 404 and missing.json() == expected_missing
    calls = []
    commit = fixture.apply_fixture_copy

    def lose_ack(*args):
        calls.append(1)
        commit(*args)
        raise HTTPException(503, "Respuesta ficticia perdida")

    monkeypatch.setattr(fixture, "apply_fixture_copy", lose_ack)
    assert post(a, "/sheets/fixture-confirm", confirmation=plan["confirmation"],
                digest=fingerprint, confirm=True).status_code == 503

    # Advance beyond the original signed confirmation without sending another POST.
    from voz.security import unseal

    proof = unseal(plan["confirmation"])
    current_time = fixture.time.time
    monkeypatch.setattr(fixture.time, "time", lambda: current_time() + fixture.TTL + 1)
    assert fixture.time.time() > proof["expires"]
    assert pick(a).is_success
    monkeypatch.setattr(settings(), "studio_drive_fixture_sheet_grants", "{}")
    second = type(a)(a.app)
    assert second.post("/api/v1/auth/login", headers={"Origin": ORIGIN}, json={
        "email": "one@example.com", "password": PASSWORD,
    }).is_success
    assert second.cookies["voz_session"] != a.cookies["voz_session"]
    read = second.get(url, params={"digest": fingerprint})
    assert read.is_success
    summary = read.json()
    assert set(summary) == {"fixture", "status", "operationId", "digest", "recordedAt"}
    assert summary["operationId"] == operation and summary["digest"] == fingerprint
    assert summary["status"] == "confirmed"
    for client, path, digest in [
        (b, url, fingerprint),
        (second, url, "0" * 64),
        (second, PATH + f"/sheets/fixture-receipts/{uuid4()}", fingerprint),
        (second, PATH + "/sheets/fixture-receipts/invalid", fingerprint),
    ]:
        denied = client.get(path, params={"digest": digest})
        assert denied.status_code == 404 and denied.json() == expected_missing

    with env() as db:
        row = db.get(Operation, receipt_key(operation))
        original = row.data
        row.data = json.dumps({**json.loads(original), "actor": "other-actor"})
        db.commit()
    assert second.get(url, params={"digest": fingerprint}).json() == expected_missing
    with env() as db:
        db.get(Operation, receipt_key(operation)).data = original
        db.commit()

    lookup = fixture.recorded_receipt

    def storage_failure(*_args):
        raise SQLAlchemyError("synthetic storage outage")

    monkeypatch.setattr(fixture, "recorded_receipt", storage_failure)
    unavailable = second.get(url, params={"digest": fingerprint})
    assert unavailable.status_code == 503 and "synthetic" not in unavailable.text
    monkeypatch.setattr(fixture, "recorded_receipt", lookup)
    assert second.get(url, params={"digest": fingerprint}).json() == summary
    assert calls == [1]
    monkeypatch.setattr(settings(), "studio_drive_fixture_sheet_confirm", False)
    assert second.get(url, params={"digest": fingerprint}).json() == expected_missing


def test_sheet_wire_timeout_keeps_actor_bound_uncertain_receipt(env, monkeypatch):
    import httpx

    a, b, _, preview = batch_fixture(monkeypatch)
    monkeypatch.setattr(settings(), "studio_drive_fixture_sheet_confirm", True)
    before = preview()
    edits = [{"cell": "B2", "replacement": "Stock pendiente"}, {"cell": "C2", "replacement": "=1+2"}]
    hidden = post(a, "/sheets/diffs", ticket=before["ticket"], edits=edits).json()
    assert not hidden["canSaveFixture"] and not hidden["applyAvailable"]
    monkeypatch.setattr(settings(), "studio_drive_fixture_sheet_ui_save", True)
    plan = post(a, "/sheets/diffs", ticket=before["ticket"], edits=edits).json()
    assert plan["canSaveFixture"] and not plan["applyAvailable"]
    calls = []

    def timeout(service, resource, payload, transport):
        calls.append((service, resource))
        raise httpx.ReadTimeout("fixture")

    monkeypatch.setattr(fixture.wire, "request", timeout)
    payload = {"confirmation": plan["confirmation"], "digest": plan["digest"], "confirm": True}
    assert post(a, "/sheets/fixture-confirm", **payload).status_code == 502
    assert post(a, "/sheets/fixture-confirm", **payload).status_code == 502
    assert len(calls) == 1
    url = PATH + "/sheets/fixture-receipts/" + plan["operationId"]
    pending = a.get(url, params={"digest": plan["digest"]})
    assert pending.status_code == 409
    assert pending.json() == {"detail": "El lote sigue pendiente de conciliación."}
    assert b.get(url, params={"digest": plan["digest"]}).status_code == 404
    assert a.get(url, params={"digest": "0" * 64}).status_code == 404
    assert preview()["cells"] == before["cells"]
