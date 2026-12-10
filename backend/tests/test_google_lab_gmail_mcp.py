# ruff: noqa: F811
import json

import httpx
import pytest
import respx
from sqlalchemy import select
from test_google_lab import BASE, lab, review, run  # noqa: F401
from test_google_lab_gmail import ANCHOR, CASE, SUBJECT, THREAD, mail_lab, thread_payload  # noqa: F401
from test_platform import account, env, headers  # noqa: F401

from voz.auth import oauth_config, workspace_lab_scopes
from voz.config import settings
from voz.db import Connection, Operation
from voz.google_lab_gmail import GMAIL
from voz.google_lab_gmail_mcp import DRAFT_SCOPE, MCP, READ_SCOPE, VERSION

OPAQUE = "provider-only-challenge-with-private-binding"
PRESERVED_DRAFT = "private-verified-draft"
EMAIL = "receipt@example.com"


@pytest.fixture
def lab_mcp(mail_lab, env):
    c, state = mail_lab
    s = settings()
    s.acceptance_gmail_mcp_draft = True
    with env() as db:
        r = db.scalar(select(Connection).where(Connection.provider == "calendar"))
        r.scopes = " ".join(workspace_lab_scopes(s))
        db.commit()
    return c, state


def decision(c, proposal, choice):
    return c.post(
        BASE + "/" + proposal["id"] + "/execute",
        headers=headers(c),
        json={"confirm": True, "googleDecision": choice},
    )


def assertion_payload(request, expected_tool):
    assert request.url == httpx.URL(MCP)
    assert request.headers["MCP-Protocol-Version"] == VERSION
    assert request.headers["Mcp-Method"] == "tools/call"
    assert request.headers["Mcp-Name"] == expected_tool
    assert request.headers["Authorization"].startswith("Bearer ")
    payload = json.loads(request.content)
    assert payload["method"] == "tools/call"
    assert payload["params"]["name"] == expected_tool
    assert payload["params"]["_meta"]["io.modelcontextprotocol/clientCapabilities"] == {
        "elicitation": {"form": {}}
    }
    return payload


def result(req, fields, *, sse=False):
    body = {"jsonrpc": "2.0", "id": req["id"], "result": fields}
    if sse:
        return httpx.Response(
            200,
            headers={"Content-Type": "text/event-stream"},
            text="event: message\ndata: " + json.dumps(body) + "\n\n",
        )
    return httpx.Response(200, json=body)


def challenge(req, *, options=None):
    return result(
        req,
        {
            "resultType": "input_required",
            "requestState": OPAQUE,
            "inputRequests": {
                "approval_choice": {
                    "method": "elicitation/create",
                    "params": {
                        "mode": "form",
                        "message": "**Gmail pide autorización** para guardar el borrador.",
                        "requestedSchema": {
                            "type": "object",
                            "required": ["approval_choice"],
                            "properties": {
                                "approval_choice": {
                                    "type": "string",
                                    "enum": options or ["ALLOW_ONCE", "ALLOW_TOOL_ALWAYS", "DENY_ONCE"],
                                },
                            },
                        },
                    },
                },
            },
        },
        sse=True,
    )


def completed(req, **kwargs):
    return result(
        req,
        {
            "resultType": "complete",
            "structuredContent": {
                "id": PRESERVED_DRAFT,
                "threadId": THREAD,
                "toRecipients": [EMAIL],
                "labelIds": ["DRAFT"],
                **kwargs,
            },
        },
    )


def test_mcp_create_confirm_and_verify_from_authenticated_studio(lab_mcp, env):
    c, state = lab_mcp
    captured = []

    def rpc(request):
        expected = "get_draft" if len(captured) == 2 else "create_draft"
        req = assertion_payload(request, expected)
        params = req["params"]
        captured.append(params)
        if len(captured) == 1:
            assert "requestState" not in params and "inputResponses" not in params
            args = params["arguments"]
            assert set(args) == {"to", "subject", "body", "replyToMessageId", "includeSignature"}
            assert args["to"] == [EMAIL] and args["subject"] == SUBJECT and CASE in args["body"]
            assert args["replyToMessageId"] == ANCHOR and args["includeSignature"] is False
            return challenge(req)
        if len(captured) == 2:
            assert params["arguments"] == captured[0]["arguments"]
            assert params["requestState"] == OPAQUE
            assert params["inputResponses"] == {
                "approval_choice": {"action": "accept", "content": {"approval_choice": "ALLOW_ONCE"}},
            }
            return completed(req)
        assert params["arguments"] == {"draftId": PRESERVED_DRAFT, "messageFormat": "METADATA_ONLY"}
        return completed(req)

    with respx.mock(assert_all_called=False) as mock:
        anchor = mock.get(GMAIL + "/threads/" + THREAD).respond(200, json=thread_payload())
        mcp = mock.post(MCP).mock(side_effect=rpc)
        rest = mock.post(GMAIL + "/drafts").respond(500)
        prepared = review(c, state, "mail_reply").json()
        assert prepared["deliveryStatus"] == "pending_approval" and not prepared["sent"]
        assert decision(c, prepared, "allow_once").status_code == 409
        assert not mcp.called
        waiting = run(c, prepared)
        assert waiting.status_code == 200, waiting.text
        assert waiting.json()["status"] == "provider_confirmation" and OPAQUE not in waiting.text
        assert OPAQUE not in c.get(BASE).text
        with env() as db:
            q = select(Operation).where(Operation.kind == "google-lab-mcp-state")
            secret = db.scalar(q)
            assert secret and OPAQUE not in secret.data and PRESERVED_DRAFT not in secret.data
        assert run(c, prepared).status_code == 409
        outsider = account("not-owner@example.com")
        assert decision(outsider, prepared, "allow_once").status_code == 404
        assert mcp.call_count == 1 and anchor.call_count == 1
        confirmed = decision(c, prepared, "allow_once")
        assert confirmed.status_code == 200, confirmed.text
        receipt = confirmed.json()
        assert receipt["status"] == "done" and not receipt["sent"] and receipt["draftReference"]
        assert "googleConfirmation" not in receipt and PRESERVED_DRAFT not in confirmed.text
        assert receipt["deliveryStatus"] == "pending_approval"
        assert run(c, prepared).json() == receipt
        assert not rest.called and mcp.call_count == 3
        with env() as db:
            assert db.scalar(q) is None


@pytest.mark.parametrize("labels", [["SENT"], ["DRAFT", "SENT"], []])
def test_unverified_draft_is_review_only_no_retry(lab_mcp, labels):
    c, state = lab_mcp
    names = []

    def rpc(request):
        expected = "create_draft" if not names else "get_draft"
        req = assertion_payload(request, expected)
        names.append(expected)
        return completed(req, labelIds=labels if expected == "get_draft" else ["DRAFT"])

    with respx.mock(assert_all_called=False) as mock:
        mock.get(GMAIL + "/threads/" + THREAD).respond(200, json=thread_payload())
        mock.post(MCP).mock(side_effect=rpc)
        p = review(c, state, "mail_reply").json()
        assert run(c, p).status_code == 409
        assert review(c, state, "mail_reply").json()["status"] == "review"
        assert run(c, p).status_code == 409
        assert names == ["create_draft", "get_draft"]


def test_mcp_only_accepts_one_time_grant_and_honors_decline(lab_mcp):
    c, state = lab_mcp
    count = 0

    def rpc(request):
        nonlocal count
        req = assertion_payload(request, "create_draft")
        count += 1
        if count == 1:
            return challenge(req)
        assert req["params"]["inputResponses"] == {"approval_choice": {"action": "decline"}}
        return result(req, {"resultType": "complete", "isError": True})

    with respx.mock(assert_all_called=False) as mock:
        mock.get(GMAIL + "/threads/" + THREAD).respond(200, json=thread_payload())
        mock.post(MCP).mock(side_effect=rpc)
        p = review(c, state, "mail_reply").json()
        assert run(c, p).json()["status"] == "provider_confirmation"
        assert decision(c, p, "allow_always").status_code == 422
        out = decision(c, p, "deny").json()
        assert out["status"] == "denied" and out["sent"] is False
        assert run(c, p).status_code == 409
        assert review(c, state, "mail_reply").json()["status"] == "denied"
        assert count == 2


@pytest.mark.parametrize(
    "permission",
    [
        "https://www.googleapis.com/auth/gmail.compose",
        "https://www.googleapis.com/auth/gmail.modify",
        "https://mail.google.com/",
    ],
)
def test_scope_is_exact_and_no_broader_fallback(lab_mcp, env, permission):
    c, state = lab_mcp
    expected = workspace_lab_scopes(settings())
    assert {DRAFT_SCOPE, READ_SCOPE} <= expected and permission not in expected
    assert expected < set(oauth_config("calendar")["scope"].split())
    with env() as db:
        r = db.scalar(select(Connection).where(Connection.provider == "calendar"))
        r.scopes += " " + permission
        db.commit()
    with respx.mock(assert_all_called=False) as mock:
        assert review(c, state, "mail_reply").status_code == 403
        assert review(c, state, "draft").status_code == 403
        assert review(c, state, "mail_thread").status_code == 403
        assert not mock.calls


def test_unknown_form_does_not_offer_autogenerated_or_persistent_approval(lab_mcp):
    c, state = lab_mcp

    def rpc(request):
        return challenge(assertion_payload(request, "create_draft"), options=["ALLOW_TOOL_ALWAYS"])

    with respx.mock(assert_all_called=False) as mock:
        mock.get(GMAIL + "/threads/" + THREAD).respond(200, json=thread_payload())
        route = mock.post(MCP).mock(side_effect=rpc)
        p = review(c, state, "mail_reply").json()
        assert run(c, p).status_code == 409
        assert decision(c, p, "allow_once").status_code == 409
        assert route.call_count == 1


def test_open_challenge_requires_current_workspace_revision(lab_mcp):
    c, state = lab_mcp

    def rpc(request):
        return challenge(assertion_payload(request, "create_draft"))

    with respx.mock(assert_all_called=False) as mock:
        mock.get(GMAIL + "/threads/" + THREAD).respond(200, json=thread_payload())
        route = mock.post(MCP).mock(side_effect=rpc)
        p = review(c, state, "mail_reply").json()
        assert run(c, p).json()["status"] == "provider_confirmation"
        saved = c.put(BASE, headers=headers(c), json={**state["draft"], "revision": state["revision"]})
        assert saved.status_code == 200 and saved.json()["revision"] != state["revision"]
        assert decision(c, p, "allow_once").status_code == 409
        assert route.call_count == 1


def test_mcp_rejects_effectively_broader_cached_token(lab_mcp, env):
    from voz.security import seal

    c, state = lab_mcp
    with env() as db:
        r = db.scalar(select(Connection).where(Connection.provider == "calendar"))
        r.tokens = seal(
            {
                "access_token": "fixture",
                "scope": r.scopes + " https://www.googleapis.com/auth/gmail.compose",
            }
        )
        db.commit()
    with respx.mock(assert_all_called=False) as mock:
        p = review(c, state, "mail_reply").json()
        assert run(c, p).status_code == 403
        assert not mock.calls


@pytest.mark.parametrize("routed,existing,expected", [(True, False, 409), (False, True, 409), (False, False, 200)])
def test_legacy_reconciliation_is_read_only_and_never_reopens_a_routed_write(lab_mcp, env, routed, existing, expected):
    c, state = lab_mcp
    proposal = review(c, state, "mail_reply").json()
    with env() as db:
        row = db.get(Operation, proposal["id"])
        row.status = "review"
        data = json.loads(row.data)
        if routed:
            data["mcpRoutingHeaders"] = True
        row.data = json.dumps(data)
        db.commit()
    endpoint = BASE + "/" + proposal["id"] + "/reconcile-gmail"
    with respx.mock(assert_all_called=False) as mock:
        def thread_info(req):
            if req.url.params["format"] == "metadata":
                return httpx.Response(200, json=thread_payload())
            return httpx.Response(200, json={"id": THREAD,"messages":[{"id": ANCHOR,"threadId":THREAD,"labelIds":["INBOX"]}]})
        mock.get(GMAIL + "/threads/" + THREAD).mock(side_effect=thread_info)
        mock.get(GMAIL + "/drafts").respond(200, json={"drafts":[{"id":"prior"}]} if existing else {})
        response = c.post(endpoint, headers=headers(c))
        assert response.status_code == expected
        assert all(x.request.method == "GET" for x in mock.calls)
        if routed:
            assert not mock.calls
        elif not existing:
            assert response.json()["legacyReconciled"] and response.json()["status"] == "pending"
            assert c.post(endpoint, headers=headers(c)).status_code == 409


@pytest.mark.parametrize(("field", "value"), [
    ("body", "Texto reemplazado"), ("to", ["another@example.com"]), ("attachments", ["injected"]),
])
def test_mcp_continuation_rejects_changed_arguments_before_post(lab_mcp, env, field, value):
    from voz.security import seal, unseal

    client, state = lab_mcp

    def rpc(request):
        return challenge(assertion_payload(request, "create_draft"))

    with respx.mock(assert_all_called=False) as mock:
        mock.get(GMAIL + "/threads/" + THREAD).respond(json=thread_payload())
        draft = mock.post(MCP).mock(side_effect=rpc)
        plan = review(client, state, "mail_reply").json()
        assert run(client, plan).json()["status"] == "provider_confirmation"
        with env() as db:
            row = db.scalar(select(Operation).where(Operation.kind == "google-lab-mcp-state"))
            pending = unseal(row.data)
            pending["args"][field] = value
            row.data = seal(pending)
            db.commit()
        assert decision(client, plan, "allow_once").status_code == 409
        assert draft.call_count == 1
