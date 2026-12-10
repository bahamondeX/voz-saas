# ruff: noqa: F811
from dataclasses import replace

import respx
from test_platform import account, env, headers  # noqa: F401

from voz import studio_drive_fixture as fixture
from voz.config import settings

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
