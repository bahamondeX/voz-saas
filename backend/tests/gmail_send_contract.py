"""Executable Gmail wire contract. Excluded from the API image and application router."""

import base64
import json
import time
from dataclasses import dataclass
from email.message import EmailMessage
from email.policy import SMTP
from hashlib import sha256
from uuid import UUID

import httpx
from fastapi import HTTPException
from sqlalchemy import select

from voz import studio_gmail_draft_fixture as gmail
from voz.db import Connection, Operation, Workspace
from voz.security import digest, seal, unseal

URL = "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"
SCOPE = "https://www.googleapis.com/auth/gmail.send"
TOKEN = "intercepted-test-token"
SENDER = "sender@fixture.invalid"
KIND = "gmail-intercepted-contract"


@dataclass(frozen=True)
class FixtureGrant:
    workspace: str
    actor: str
    agent: str
    recipient: str


class InterceptedGmail:
    """Only MockTransport is constructible here; the observation inbox is a fixture."""

    def __init__(self, *, lose_reply=False):
        self.requests = []
        self.observed = {}
        self.lose_reply = lose_reply

    def handle(self, request):
        assert request.method == "POST" and str(request.url) == URL
        assert request.headers["Authorization"] == f"Bearer {TOKEN}"
        self.requests.append(request)
        raw = base64.urlsafe_b64decode(json.loads(request.content)["raw"])
        receipt = "fixture-" + sha256(raw).hexdigest()[:24]
        self.observed[sha256(raw).hexdigest()] = receipt
        if self.lose_reply:
            raise httpx.ReadTimeout("Fixture acknowledgement lost")
        return httpx.Response(200, json={"id": receipt})

    def send(self, raw):
        with httpx.Client(transport=httpx.MockTransport(self.handle), trust_env=False, follow_redirects=False) as client:
            reply = client.post(URL, headers={"Authorization": f"Bearer {TOKEN}"},
                                json={"raw": base64.urlsafe_b64encode(raw).decode("ascii")})
            reply.raise_for_status()
            try:
                receipt = reply.json()["id"]
            except (KeyError, TypeError, ValueError):
                raise httpx.HTTPError("Fixture acknowledgement unavailable") from None
            if not isinstance(receipt, str) or not receipt:
                raise httpx.HTTPError("Fixture acknowledgement unavailable")
            return receipt


class GmailContract:
    def __init__(self, transport: InterceptedGmail, grant: FixtureGrant, *, enabled=False):
        self.enabled = enabled
        self.transport = transport
        self.grant = grant

    def context(self, db, user, agent):
        if not self.enabled or not gmail.enabled(db):
            raise HTTPException(404, "Fixture unavailable")
        grant, wid, actor = gmail.scope(db, user, lock=True)
        workspace = db.get(Workspace, wid, populate_existing=True)
        if (wid, actor, agent) != (self.grant.workspace, self.grant.actor, self.grant.agent) or workspace.agent_id != agent:
            raise HTTPException(404, "Fixture unavailable")
        return grant, wid, actor

    def current(self, db, user, agent, draft_id):
        grant, wid, actor = self.context(db, user, agent)
        draft = db.get(Operation, f"gmail-draft:{draft_id}", populate_existing=True)
        active = db.get(Operation, gmail.active_key(wid, actor), populate_existing=True)
        if not draft or (draft.kind, draft.status, draft.workspace_id) != (gmail.COPY, "done", wid):
            raise HTTPException(404, "Draft unavailable")
        saved = unseal(draft.data)
        if saved.pop("actor") != actor or saved["to"] != self.grant.recipient:
            raise HTTPException(404, "Draft unavailable")
        if not active or active.data != str(draft_id):
            raise HTTPException(409, "Draft changed")
        message = gmail.Draft.model_validate({k: v for k, v in saved.items() if k not in {"attachment", "contentType"}})
        if not grant or not gmail.can_save(grant, message.to) or gmail.reviewed_draft(message, grant, actor) != saved:
            raise HTTPException(403, "Draft grant changed")
        connection = db.scalar(select(Connection).where(Connection.workspace_id == wid, Connection.provider == "gmail")
                               .with_for_update().execution_options(populate_existing=True))
        if not connection or connection.expires <= time.time() or SCOPE not in connection.scopes.split():
            raise HTTPException(403, "Fixture send scope required")
        if unseal(connection.tokens) != {"access_token": TOKEN, "scope": SCOPE}:
            raise HTTPException(403, "Only a synthetic send grant is permitted")
        return {"actor": actor, "workspace": wid, "agent": agent, "draft": str(draft_id), "preview": saved,
                "draftGrant": digest(grant.model_dump_json()), "installation": connection.id}

    def operation(self, db, user, agent, draft_id):
        _, wid, _ = self.context(db, user, agent)
        key = f"gmail-intercepted:{digest(f'{wid}/{draft_id}')}"
        row = db.get(Operation, key, populate_existing=True)
        if row and (row.kind, row.workspace_id) != (KIND, wid):
            raise HTTPException(404, "Review unavailable")
        return key, wid, row

    def prepare(self, db, user, agent, draft_id: UUID):
        key, wid, existing = self.operation(db, user, agent, draft_id)
        if existing:
            raise HTTPException(409, "Consult existing review")
        plan = self.current(db, user, agent, draft_id)
        expires = int(time.time()) + 120
        proof = digest(json.dumps({**plan, "id": key, "expires": expires}, sort_keys=True))
        db.add(Operation(id=key, workspace_id=wid, kind=KIND, status="pending", expires=expires,
                         data=seal({"plan": plan, "proof": proof})))
        db.commit()
        return proof

    def cancel(self, db, user, agent, draft_id):
        _, _, row = self.operation(db, user, agent, draft_id)
        if not row or row.status != "pending":
            raise HTTPException(409, "Consult existing review")
        row.status, row.data = "cancelled", "{}"
        db.commit()

    def confirm(self, db, user, agent, draft_id, approval: gmail.Confirm):
        key, _, row = self.operation(db, user, agent, draft_id)
        if not row or row.status != "pending" or row.expires <= time.time() or not approval.confirm:
            raise HTTPException(409, "Consult existing review")
        plan = self.current(db, user, agent, draft_id)
        if unseal(row.data) != {"plan": plan, "proof": approval.digest}:
            raise HTTPException(409, "Review changed")

        message = EmailMessage()
        preview = plan["preview"]
        message["From"], message["To"], message["Subject"] = SENDER, preview["to"], preview["subject"]
        message["Message-ID"] = f"<{key.split(':')[-1]}@fixture.invalid>"
        message.set_content(preview["body"], cte="quoted-printable")
        if "attachment" in preview:
            name, mime, contents = gmail.FILES[preview["attachmentId"]]
            message.add_attachment(contents, *mime.split("/", 1), filename=name)
        raw = message.as_bytes(policy=SMTP)
        fingerprint = sha256(raw).hexdigest()
        # Hold the PostgreSQL workspace lock across revalidation and reserve
        # before transport. A crash leaves a durable uncertain attempt.
        row.status, row.data = "uncertain", json.dumps({"fingerprint": fingerprint})
        db.commit()
        try:
            receipt = self.transport.send(raw)
        except httpx.HTTPError:
            return "uncertain"
        row.status, row.data = "accepted", json.dumps({"receipt": receipt})
        db.commit()
        return "accepted"

    def reconcile(self, db, user, agent, draft_id):
        _, _, row = self.operation(db, user, agent, draft_id)
        if not row:
            raise HTTPException(404, "Review unavailable")
        if row.status == "uncertain":
            receipt = self.transport.observed.get(json.loads(row.data)["fingerprint"])
            if receipt:
                row.status, row.data = "accepted", json.dumps({"receipt": receipt})
                db.commit()
        return row.status
