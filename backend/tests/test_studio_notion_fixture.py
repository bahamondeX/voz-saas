# ruff: noqa: F811
import json
from dataclasses import replace

import respx
from test_platform import account, env, headers  # noqa: F401

from voz import studio_notion_fixture as notion
from voz.config import settings

QUERY = "Busca la guía del taller"


def post(client, endpoint, **data):
    return client.post(notion.PREFIX + endpoint, headers=headers(client), json=data)


def grant(client, pages):
    return client.get("/api/v1/state").json()["workspaceId"], pages


def policy(monkeypatch, *grants):
    monkeypatch.setattr(settings(), "studio_notion_fixture_grants", json.dumps(dict(grants)))


def permissions(read=True, **extra):
    return {"revision": "v1", "read": read, **extra}


def test_authorization_precedes_ranking_and_page_choice(env, monkeypatch):
    a, b = account(), account("elsewhere@example.com")
    assert post(a, "/search", query=QUERY).status_code == 404
    monkeypatch.setattr(settings(), "studio_notion_fixture", True)
    monkeypatch.setattr(settings(), "acceptance_environment", True)
    assert post(a, "/search", query=QUERY).status_code == 404
    monkeypatch.setattr(settings(), "acceptance_environment", False)
    assert post(a, "/search", query=QUERY).json() == {"results": [], "cursor": None}
    owner = grant(a, {
        "norte": permissions(), "sur": permissions(children=["turnos", "oculta"]),
        "archivo": permissions(read=False), "sala": permissions(),
    })
    foreign = grant(b, {"ajena": permissions(), "oculta": permissions()})
    policy(monkeypatch, owner, foreign)
    original = notion.rank_pages

    def tracked(allowed, query):
        assert set(allowed) == {"norte", "sur", "archivo", "sala"}
        return original(allowed, query)

    monkeypatch.setattr(notion, "rank_pages", tracked)
    with respx.mock(assert_all_called=False) as upstream:
        network = upstream.route().respond(500)
        first = post(a, "/search", query=QUERY).json()
        assert len(first["results"]) == 3 and first["cursor"]
        assert all(set(item) == {"id", "title", "context", "canRead", "ticket"} for item in first["results"])
        assert "Otro espacio" not in str(first) and "Subpágina privada" not in str(first)
        second = post(a, "/search", query=QUERY, cursor=first["cursor"]).json()
        assert len(second["results"]) == 1 and second["cursor"] is None
        assert post(a, "/search", query="centro aeronáutico").json()["results"] == []
        assert post(a, "/search", query="centro aeronáutico", cursor=first["cursor"]).status_code == 409
        candidates = {row["id"]: row for row in (*first["results"], *second["results"])}
        assert post(a, "/choose", ticket=candidates["archivo"]["ticket"]).status_code == 403
        assert post(a, "/read", ticket=candidates["sur"]["ticket"]).status_code == 409
        assert post(a, "/choose", ticket="https://notion.example.test/arbitrary").status_code == 409
        assert post(b, "/choose", ticket=candidates["sur"]["ticket"]).status_code == 409
        picked = post(a, "/choose", ticket=candidates["sur"]["ticket"]).json()
        assert set(picked) == {"page", "ticket"}
        assert post(b, "/read", ticket=picked["ticket"]).status_code == 409
        excerpt = post(a, "/read", ticket=picked["ticket"]).json()
        assert excerpt["revision"] == "s2" and excerpt["fragments"][1]["blockId"] == "sur-2"
        assert excerpt["fragments"][1]["text"].startswith("<script>")
        assert post(a, "/children", ticket=picked["ticket"]).json()["results"] == []
        policy(monkeypatch, foreign)
        assert post(a, "/read", ticket=picked["ticket"]).status_code == 409
        assert post(a, "/search", query=QUERY, cursor=first["cursor"]).status_code == 409
        assert not network.called


def test_child_pagination_checks_parent_child_grant_and_revisions(env, monkeypatch):
    a, b = account(), account("elsewhere@example.com")
    monkeypatch.setattr(settings(), "studio_notion_fixture", True)
    children = ["turnos", "prueba-a", "prueba-b", "prueba-c"]
    for key in children[1:]:
        monkeypatch.setitem(notion.PAGES, key, notion.Page("Contexto ficticio", "r1", (), "sur", key))
    owner = grant(a, {
        "sur": permissions(children=children + ["oculta"]),
        "norte": permissions(children=children),
        **{key: permissions() for key in children},
    })
    policy(monkeypatch, owner, grant(b, {"oculta": permissions()}))

    def select_parent(key):
        found = post(a, "/search", query=QUERY).json()["results"]
        option = next(item for item in found if item["id"] == key)
        return post(a, "/choose", ticket=option["ticket"]).json()["ticket"]

    sur, norte = select_parent("sur"), select_parent("norte")
    first = post(a, "/children", ticket=sur).json()
    assert len(first["results"]) == 3 and first["cursor"]
    assert post(a, "/children", ticket=norte, cursor=first["cursor"]).status_code == 409
    assert post(a, "/children", ticket=norte).json()["results"] == []
    assert post(b, "/children", ticket=sur, cursor=first["cursor"]).status_code == 409
    second = post(a, "/children", ticket=sur, cursor=first["cursor"]).json()
    assert [item["id"] for item in second["results"]] == ["turnos"]
    child = post(a, "/choose", ticket=second["results"][0]["ticket"]).json()["ticket"]
    assert post(a, "/read", ticket=child).is_success
    monkeypatch.setitem(notion.PAGES, "turnos", replace(notion.PAGES["turnos"], revision="r9"))
    assert post(a, "/read", ticket=child).status_code == 409
    assert post(a, "/children", ticket=sur, cursor=first["cursor"]).status_code == 409
    fresh = post(a, "/children", ticket=sur).json()["results"][0]
    monkeypatch.setitem(notion.PAGES, "sur", replace(notion.PAGES["sur"], revision="s9"))
    assert post(a, "/choose", ticket=fresh["ticket"]).status_code == 409


def test_notion_search_timeout_has_no_partial_response(env, monkeypatch):
    a = account()
    monkeypatch.setattr(settings(), "studio_notion_fixture", True)
    policy(monkeypatch, grant(a, {"sur": permissions()}))

    def slow(*_args):
        raise TimeoutError()

    monkeypatch.setattr(notion, "rank_pages", slow)
    failure = post(a, "/search", query=QUERY)
    assert failure.status_code == 504 and set(failure.json()) == {"detail"}


def test_child_proposal_requires_independent_permission_and_exact_parent(env, monkeypatch):
    a, b = account(), account("elsewhere@example.com")
    monkeypatch.setattr(settings(), "studio_notion_fixture", True)
    foreign = grant(b, {"sur": permissions(draftChild=True)})

    def configure(draft):
        policy(monkeypatch, foreign, grant(a, {
            "sur": permissions(draftChild=draft),
            "norte": permissions(),
        }))

    def opened(key):
        options = post(a, "/search", query=QUERY).json()["results"]
        option = next(item for item in options if item["id"] == key)
        return post(a, "/choose", ticket=option["ticket"]).json()["ticket"]

    configure(False)
    obsolete = opened("sur")
    data = {"title": "Turnos para revisión", "content": "<b>Registro ficticio</b>"}
    assert post(a, "/child-proposal", ticket=obsolete, **data).status_code == 403
    configure(True)
    assert post(a, "/child-proposal", ticket=obsolete, **data).status_code == 409
    ticket = opened("sur")
    assert post(a, "/read", ticket=ticket).json()["canDraftChild"] is True
    assert post(a, "/child-proposal", ticket=opened("norte"), **data).status_code == 403
    assert post(b, "/child-proposal", ticket=ticket, **data).status_code == 409
    assert post(a, "/child-proposal", ticket=ticket, parent="norte", **data).status_code == 422
    draft = post(a, "/child-proposal", ticket=ticket, **data).json()
    assert draft["parent"]["id"] == "sur" and draft["parent"]["revision"] == "s2"
    assert draft["content"] == data["content"] and draft["applyAvailable"] is False
    assert post(a, "/child-proposal", ticket=ticket, **data).json()["digest"] == draft["digest"]
    assert post(a, "/child-proposal/apply", digest=draft["digest"]).status_code == 404
    assert post(a, "/children", ticket=ticket).json()["results"] == []
    monkeypatch.setitem(notion.PAGES, "sur", replace(notion.PAGES["sur"], revision="s3"))
    assert post(a, "/child-proposal", ticket=ticket, **data).status_code == 409
