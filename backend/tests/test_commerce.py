"""Commercial acceptance with simulated Microsoft and ElevenLabs endpoints.

Set TEST_COMMERCE_DATABASE_URL to also run the durable scenario in isolated PostgreSQL schemas.
"""
import asyncio
import json
import os
import time
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from io import BytesIO
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import httpx
import pytest
import respx
from cryptography.fernet import Fernet
from docx import Document
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from pypdf import PdfReader, PdfWriter
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from test_platform import account, activate, headers

from voz import microsoft
from voz.commerce_actions import LIMA, MARKERS
from voz.commerce_worker import poll, tick
from voz.config import settings
from voz.db import (
    Base,
    CommerceJob,
    CommercePolicy,
    CommerceUsage,
    MicrosoftAccount,
    ToolCredential,
    Workspace,
    get_db,
)
from voz.main import app
from voz.security import digest, pkce, seal, unseal

API = "/api/v1/commerce"
GRAPH = microsoft.GRAPH
TOKEN = microsoft.LOGIN + "/common/oauth2/v2.0/token"
TENANT = "f030dcb3-dece-4e95-8f5b-9d802744455e"
OID = "012813c1-1b9e-4a56-bf03-b8801bf13921"


@pytest.fixture(params=["sqlite", pytest.param("postgres", marks=pytest.mark.skipif(
    not os.getenv("TEST_COMMERCE_DATABASE_URL"), reason="TEST_COMMERCE_DATABASE_URL no configurada",
))])
def dbfx(request, monkeypatch):
    postgres = request.param == "postgres"
    schema = "commerce_test_" + uuid4().hex
    admin = None
    if postgres:
        url = os.environ["TEST_COMMERCE_DATABASE_URL"]
        admin = create_engine(url)
        with admin.begin() as conn:
            conn.execute(text(f"CREATE SCHEMA {schema}"))
        engine = create_engine(url, connect_args={"options": f"-c search_path={schema}"})
        separator = "&" if "?" in url else "?"
        pg_url = url.replace("postgresql+psycopg://", "postgresql://") + separator + "options=-csearch_path%3D" + schema
    else:
        engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        pg_url = None
    conf = settings()
    for key, value in {
        "registration_enabled": True, "encryption_key": Fernet.generate_key().decode(),
        "microsoft_commerce_enabled": True, "microsoft_commerce_pilot_only": False,
        "microsoft_client_id": "client-for-tests",
        "microsoft_client_secret": "secret-for-tests", "elevenlabs_api_key": "eleven-for-tests",
    }.items():
        monkeypatch.setattr(conf, key, value)
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)

    def dependency():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = dependency
    try:
        yield factory, pg_url
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
        if admin:
            with admin.begin() as conn:
                conn.execute(text(f"DROP SCHEMA {schema} CASCADE"))
            admin.dispose()


@asynccontextmanager
async def saver_for(dbfx):
    if dbfx[1]:
        async with AsyncPostgresSaver.from_conn_string(dbfx[1]) as saver:
            await saver.setup()
            yield saver
    else:
        yield InMemorySaver()


def template():
    document = Document()
    document.add_heading("Cotización", 0)
    for marker in MARKERS:
        document.add_paragraph("{{" + marker + "}}")
    file = BytesIO()
    document.save(file)
    return file.getvalue()


def issue_account(factory, workspace, *, expires=None, object_id=OID):
    with factory() as db:
        work = db.get(Workspace, workspace)
        conn = MicrosoftAccount(
            workspace_id=workspace, owner_id=work.owner_id, tenant_id=TENANT, object_id=object_id,
            label="comercial@example.com",
            tokens=seal({"access_token": "access-test", "refresh_token": "refresh-test"}),
            scopes="Files.ReadWrite Mail.Send Mail.Read Calendars.ReadWrite Contacts.ReadWrite",
            expires=expires or int(time.time()) + 3600,
        )
        db.add(conn)
        db.commit()
        return conn.id


def cfg(conn):
    return {
        "title": "Cotización comercial", "account_id": conn,
        "template": {"drive": "d", "item": "template"}, "folder": {"drive": "d", "item": "target"},
        "prices": {"drive": "d", "item": "prices", "table": "products", "sku": "SKU", "price": "PEN",
                   "stock": "Stock", "updated": "Fecha"},
        "leads": {"drive": "d", "item": "prospects", "table": "follow", "key": "Ref", "name": "Nombre",
                  "email": "Correo", "reason": "Motivo"},
        "agenda": {"calendar": "calendar", "min_notice_hours": 0, "weekdays": list(range(7))},
        "contacts": "write",
        "tax_bps": 1800, "tax_mode": "added",
    }


def setup(dbfx, *, expires=None):
    client = account()
    workspace = activate(dbfx[0])
    conn = issue_account(dbfx[0], workspace, expires=expires)
    response = client.post(API + "/recipes", json=cfg(conn), headers=headers(client))
    assert response.status_code == 201, response.text
    return client, workspace, response.json()["id"], conn


def submit(client, recipe, data, *, test=False, request_id=None):
    response = client.post(API + "/jobs", headers=headers(client), json={
        "recipe_id": recipe, "request_id": str(request_id or uuid4()), "action": data, "test": test,
    })
    assert response.status_code == 202, response.text
    return response.json()


def get(client, job):
    return client.get(f"{API}/jobs/{job}").json()


def decide(client, job, decision):
    data = {"decision": decision}
    if decision == "approve":
        review = client.get(f"{API}/jobs/{job}/mail-review")
        if review.is_success:
            data["mailProof"] = review.json()["proof"]
    return client.post(f"{API}/jobs/{job}/decision", json=data, headers=headers(client))


def graph_files(router):
    raw = template()
    router.get(GRAPH + "/drives/d/items/template/content").mock(return_value=httpx.Response(200, content=raw))
    router.get(GRAPH + "/drives/d/items/target").respond(json={"id": "target", "folder": {"childCount": 0}})
    prices = router.get(GRAPH + "/drives/d/items/prices/workbook/tables/products/range")
    prices.respond(json={"values": [["SKU", "PEN", "Stock", "Fecha"], ["SERV-1", "100.00", 7, "2026-11-24"]]})
    leads = router.get(GRAPH + "/drives/d/items/prospects/workbook/tables/follow/range")
    leads.respond(json={"values": [["Ref", "Nombre", "Correo", "Motivo"]]})
    router.get(GRAPH + "/me/calendars/calendar").respond(json={"id": "calendar", "canEdit": True})
    router.get(GRAPH + "/me/contacts").respond(json={"value": []})
    router.get(GRAPH + "/me/mailFolders/sentitems").respond(json={"id": "sentitems"})
    return prices, leads


QUOTE = {"kind": "quote", "name": "Cliente de prueba", "email": "test@example.com",
         "lines": [{"sku": "SERV-1", "quantity": 2}]}
def sample_pdf():
    writer = PdfWriter()
    writer.add_blank_page(595, 842)
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


PDF = sample_pdf()


def overdue(factory, job_id):
    with factory() as db:
        job = db.get(CommerceJob, job_id)
        job.next_at = 0
        job.lease_until = 0
        db.commit()


def make_published(factory, recipe, workspace, *, units=0, disabled=False):
    from voz.db import CommerceRecipe
    with factory() as db:
        row = db.get(CommerceRecipe, recipe)
        row.status = "published"
        row.template_hash = None
        db.add(CommercePolicy(workspace_id=workspace, agent_id="agent-one", published_id=recipe,
                              enabled=not disabled, premium_units=units))
        db.add(ToolCredential(workspace_id=workspace, token_hash=digest("voice-test"), token=seal({"value": "voice-test"})))
        db.commit()


def test_durable_quote_approval_isolation_and_uncertain_send(dbfx):
    factory, _ = dbfx
    client, workspace, recipe, conn = setup(dbfx)
    other = account("two@example.com")
    foreign = other.post(API + "/recipes", json=cfg(conn), headers=headers(other))
    assert foreign.status_code == 404
    with respx.mock(assert_all_called=False) as mocked:
        _, lead_read = graph_files(mocked)
        uploaded = {}
        published = str(uuid4())

        def store(request):
            ext = "pdf" if ".pdf" in request.url.path else "docx"
            uploaded[ext] = request.content
            filename = request.url.path.rsplit("/", 2)[1].removesuffix(":")
            return httpx.Response(201, json={
                "id": ext, "name": filename, "webUrl": f"https://voz.sharepoint.com/{ext}",
                "parentReference": {"id": "target", "driveId": "d"},
            })

        upload = mocked.put(url__regex=rf"{GRAPH}/drives/d/items/target:/VOZ-.*:/content").mock(side_effect=store)

        def download(request):
            if request.url.params.get("format") == "pdf":
                return httpx.Response(302, headers={"Location": "https://voz.sharepoint.com/temporary"})
            return httpx.Response(200, content=uploaded["docx"])

        mocked.get(GRAPH + "/drives/d/items/docx/content").mock(side_effect=download)
        get_pdf = mocked.get("https://voz.sharepoint.com/temporary").respond(content=PDF)
        send = mocked.post(GRAPH + "/me/sendMail").mock(side_effect=httpx.ReadTimeout("answer lost"))
        sent = mocked.get(GRAPH + "/me/mailFolders/sentitems/messages")
        sent.respond(json={"value": []})
        append = mocked.post(GRAPH + "/drives/d/items/prospects/workbook/tables/follow/rows/add")
        append.respond(201, json={"index": 0})

        async def scenario():
            async with saver_for(dbfx) as saver:
                preview = submit(client, recipe, QUOTE, test=True)
                assert await tick(saver, factory)
                result = get(client, preview["id"])
                assert result["status"] == "done", result
                assert result["has_docx"] and not result["has_pdf"]
                assert upload.call_count == 0
                assert other.get(f'{API}/jobs/{preview["id"]}/document?format=docx').status_code == 404
                raw = client.get(f'{API}/jobs/{preview["id"]}/document?format=docx').content
                doc = Document(BytesIO(raw))
                assert doc.paragraphs[0].text == "Cotización"
                assert any(p.text == "PEN 236.00" for p in doc.paragraphs)
                response = client.post(f"{API}/recipes/{recipe}/publish", json={}, headers=headers(client))
                assert response.status_code == 200, response.text
                make_published(factory, recipe, workspace, units=10)
                job_id = submit(client, recipe, QUOTE, request_id=published)["id"]
                assert submit(client, recipe, QUOTE, request_id=published)["id"] == job_id
                assert await tick(saver, factory)
                result = get(client, job_id)
                assert result["status"] == "approval", result
                assert upload.call_count == 2 and get_pdf.call_count == 1
                assert "authorization" not in get_pdf.calls.last.request.headers
                assert send.call_count == 0
                review_path = f"{API}/jobs/{job_id}/mail-review"
                assert other.get(review_path).status_code == 404
                review = client.get(review_path).json()
                assert review["recipient"] == "test@example.com" and len(review["attachments"]) == 2
                assert all(len(file["sha256"]) == 64 and file["size"] > 0 for file in review["attachments"])
                decision_path = f"{API}/jobs/{job_id}/decision"
                with factory() as db:
                    account_row = db.get(MicrosoftAccount, conn)
                    original_scopes = account_row.scopes
                    account_row.scopes = " ".join(word for word in original_scopes.split() if word != "Mail.Send")
                    db.commit()
                assert client.get(review_path).status_code == 409
                assert client.post(decision_path, json={"decision": "approve", "mailProof": review["proof"]},
                                   headers=headers(client)).status_code == 409
                assert not send.called
                with factory() as db:
                    db.get(MicrosoftAccount, conn).scopes = original_scopes
                    db.commit()
                assert client.post(decision_path, json={"decision": "approve"}, headers=headers(client)).status_code == 409
                expired = {**unseal(review["proof"]), "expires": 1}
                assert client.post(decision_path, json={"decision": "approve", "mailProof": seal(expired)},
                                   headers=headers(client)).status_code == 409
                with factory() as db:
                    from voz.db import CommerceDocument

                    file = db.get(CommerceDocument, (job_id, "pdf"))
                    old_file = file.content
                    file.content = seal({"data": "dGFtcGVyZWQ="})
                    db.commit()
                assert client.post(decision_path, json={"decision": "approve", "mailProof": review["proof"]},
                                   headers=headers(client)).status_code == 409
                assert not send.called
                with factory() as db:
                    file = db.get(CommerceDocument, (job_id, "pdf"))
                    file.content = old_file
                    db.commit()
                assert decide(other, job_id, "approve").status_code == 404
                assert decide(client, job_id, "approve").status_code == 200
                assert decide(client, job_id, "approve").status_code == 409
                # An item with the correlation tag but an extra recipient is not a receipt.
                sent.respond(json={"value": [{
                    "id": "not-the-reviewed-mail", "subject": review["subject"],
                    "internetMessageHeaders": [{"name": "X-VOZ-Action", "value": job_id}],
                    "toRecipients": [{"emailAddress": {"address": "test@example.com"}}],
                    "ccRecipients": [{"emailAddress": {"address": "unreviewed@example.com"}}],
                }]})
                # Pause admissions while the first worker owns an in-flight send.
                started, finish = asyncio.Event(), asyncio.Event()

                async def lose_reply(_request):
                    started.set()
                    await asyncio.wait_for(finish.wait(), timeout=8)
                    raise httpx.ReadTimeout("answer lost")

                cancelled = submit(client, recipe, {"kind": "contact_create", "email": "cancel@example.com", "name": "Fixture"})
                assert decide(client, cancelled["id"], "reject").is_success
                pending = submit(client, recipe, {"kind": "contact_create", "email": "pending@example.com", "name": "Fixture"})
                assert decide(client, pending["id"], "approve").is_success

                with factory() as db:
                    db.get(CommerceJob, job_id).next_at = 0
                    db.get(CommerceJob, pending["id"]).next_at = 1
                    db.commit()

                async with saver_for(dbfx) as standby:
                    send.mock(side_effect=lose_reply)
                    active = asyncio.create_task(poll(saver, factory))
                    try:
                        await asyncio.wait_for(started.wait(), timeout=8)
                        settings().microsoft_commerce_enabled = False
                        assert not await poll(standby, factory)
                        with factory() as db:
                            assert db.get(CommerceJob, job_id).status == "running"
                            assert db.get(CommerceJob, pending["id"]).status == "queued"
                            assert db.get(CommerceJob, cancelled["id"]).status == "cancelled"
                    finally:
                        finish.set()
                        try:
                            assert await active
                        finally:
                            settings().microsoft_commerce_enabled = True
                with factory() as db:
                    account_row = db.get(MicrosoftAccount, conn)
                    original_scopes = account_row.scopes
                    account_row.scopes = " ".join(word for word in original_scopes.split() if word != "Contacts.ReadWrite")
                    queued = db.get(CommerceJob, pending["id"])
                    queued.next_at = 0
                    db.commit()
                assert await poll(saver, factory)
                assert get(client, pending["id"])["status"] == "failed"
                with factory() as db:
                    db.get(MicrosoftAccount, conn).scopes = original_scopes
                    db.commit()
                assert get(client, job_id)["status"] == "retry"
                request = json.loads(send.calls.last.request.content)
                assert len(request["message"]["attachments"]) == 2
                assert request["message"]["toRecipients"][0]["emailAddress"]["address"] == "test@example.com"
                assert send.call_count == 1
                sent.respond(json={"value": [{
                    "id": "sent", "subject": request["message"]["subject"], "internetMessageHeaders": [{"name": "X-VOZ-Action", "value": job_id}],
                    "toRecipients": [{"emailAddress": {"address": "test@example.com"}}],
                }]})
                with factory() as db:
                    job = db.get(CommerceJob, job_id)
                    job.status, job.lease, job.lease_until = "running", "dead-worker", 1
                    db.commit()
                if not dbfx[1]:
                    assert await tick(saver, factory)
                else:
                    async with saver_for(dbfx) as reopened:
                        assert await tick(reopened, factory)
                result = get(client, job_id)
                assert result["status"] == "done", result
                assert result["result"]["excel"]["reference"] == job_id and send.call_count == 1
                assert append.call_count == 1 and lead_read.call_count >= 1
                downloaded = client.get(f"{API}/jobs/{job_id}/document?format=pdf").content
                assert downloaded == PDF and len(PdfReader(BytesIO(downloaded)).pages) == 1
                assert get(other, job_id)["detail"] == "Ejecución no encontrada."
                direct_mail = submit(client, recipe, {
                    "kind": "mail", "document_job": job_id, "email": "test@example.com",
                    "subject": "Seguimiento", "message": "Adjuntamos el PDF.", "formats": ["pdf"],
                })
                assert direct_mail["status"] == "approval" and send.call_count == 1
                assert decide(client, direct_mail["id"], "approve").status_code == 200
                send.respond(202)
                sent.respond(json={"value": [{
                    "id": "standalone", "subject": f"Seguimiento [VOZ-{direct_mail['id']}]","internetMessageHeaders": [{"name": "X-VOZ-Action", "value": direct_mail["id"]}],
                    "toRecipients": [{"emailAddress": {"address": "test@example.com"}}],
                }]})
                assert await tick(saver, factory)
                assert get(client, direct_mail["id"])["status"] == "done"
                assert send.call_count == 2
                outgoing = json.loads(send.calls.last.request.content)["message"]
                assert len(outgoing["attachments"]) == 1 and outgoing["attachments"][0]["name"].endswith(".pdf")
                with factory() as db:
                    assert db.get(CommerceUsage, job_id).status == "charged"
                    assert db.get(Workspace, workspace).balance_cents == 980

        asyncio.run(scenario())


def test_microsoft_pkce_state_denial_and_bound_account(dbfx, monkeypatch):
    client = account()
    path = "/api/v1/oauth/microsoft-tools"
    first = client.post(path + "/start", json={}, headers=headers(client))
    args = parse_qs(urlsplit(first.json()["url"]).query)
    assert args["code_challenge_method"] == ["S256"]
    assert set(args["scope"][0].split()) == microsoft.IDENTITY
    state = args["state"][0]
    denied = client.get(path + "/callback", params={"state": state, "error": "access_denied"}, follow_redirects=False)
    assert denied.status_code == 302 and denied.headers["location"].endswith("denegado")
    replay = client.get(path + "/callback", params={"state": state, "code": "code"}, follow_redirects=False)
    assert replay.status_code == 400

    async def oidc(token, nonce):
        assert token == "oidc" and nonce
        return TENANT, OID, "comercial@example.com"

    monkeypatch.setattr(microsoft, "identity", oidc)
    with respx.mock(assert_all_called=False) as mocked:
        token = mocked.post(TOKEN).respond(json={"access_token": "access", "refresh_token": "refresh", "id_token": "oidc", "scope": "openid Mail.Send Mail.Read"})
        start = client.post(path + "/start", json={}, headers=headers(client))
        args = parse_qs(urlsplit(start.json()["url"]).query)
        callback = client.get(path + "/callback", params={"state": args["state"][0], "code": "auth-code"}, follow_redirects=False)
        assert callback.status_code == 302 and callback.headers["location"].endswith("conectado")
        submitted = parse_qs(token.calls.last.request.content.decode())
        assert pkce(submitted["code_verifier"][0]) == args["code_challenge"][0]
        row = client.get(API).json()["accounts"][0]
        assert row["capabilities"] == []
        assert "tokens" not in row
        extra = client.post(path + "/start", json={"account_id": row["id"], "capabilities": ["files"]}, headers=headers(client))
        granted = parse_qs(urlsplit(extra.json()["url"]).query)
        assert set(granted["scope"][0].split()) == microsoft.IDENTITY | {"Files.ReadWrite"}
        other = account("two@example.com")
        assert other.post(path + "/start", json={"account_id": row["id"], "capabilities": ["files"]}, headers=headers(other)).status_code == 404


def test_429_token_recovery_and_revoke_releases_reservation(dbfx):
    factory, _ = dbfx
    client, workspace, recipe, conn = setup(dbfx, expires=1)
    make_published(factory, recipe, workspace, units=10)
    with respx.mock(assert_all_called=False) as mocked:
        refresh = mocked.post(microsoft.LOGIN + f"/{TENANT}/oauth2/v2.0/token")
        refresh.respond(400, json={"error": "invalid_grant"})
        prices, _ = graph_files(mocked)
        prices.side_effect = [httpx.Response(429, headers={"Retry-After": "1"}),
                              httpx.Response(200, json={"values": [["SKU", "PEN"], ["SERV-1", 100]]})]

        async def scenario():
            async with saver_for(dbfx) as saver:
                job = submit(client, recipe, QUOTE)
                assert await tick(saver, factory)
                assert get(client, job["id"])["status"] == "connection"
                with factory() as db:
                    row = db.get(MicrosoftAccount, conn)
                    assert not row.tokens
                    row.tokens = seal({"access_token": "reconnected", "refresh_token": "new"})
                    row.status, row.expires = "connected", int(time.time()) + 1000
                    db.commit()
                assert decide(client, job["id"], "resume").status_code == 200
                assert await tick(saver, factory)
                assert get(client, job["id"])["status"] == "retry"
                response = client.delete(f"{API}/accounts/{conn}", headers=headers(client))
                assert response.status_code == 200
                assert get(client, job["id"])["status"] == "cancelled"
                with factory() as db:
                    assert db.get(MicrosoftAccount, conn).tokens is None
                    assert db.get(Workspace, workspace).balance_cents == 1000
                    assert db.get(CommerceUsage, job["id"]).status == "released"

        asyncio.run(scenario())


def test_calendar_approval_overlap_and_call_scope(dbfx):
    factory, _ = dbfx
    client, workspace, recipe, _ = setup(dbfx)
    make_published(factory, recipe, workspace)
    comp = account("two@example.com")
    foreign = activate(factory, "two@example.com")
    with factory() as db:
        db.add(ToolCredential(workspace_id=foreign, token_hash=digest("two-key"), token=seal({"value": "two-key"})))
        db.commit()
    call = {key: value for key, value in QUOTE.items() if key != "kind"}
    call |= {"agent_id": "agent-one", "conversation_id": "conv_test_01"}
    url = f"/agent-tools/{workspace}/commercial/quote"
    assert client.post(url, json=call, headers={"X-VOZ-Tool-Key": "two-key"}).status_code == 401
    assert comp.post(url, json={**call, "agent_id": "agent-two"}, headers={"X-VOZ-Tool-Key": "voice-test"}).status_code == 403
    with factory() as db:
        work = db.get(Workspace, workspace)
        work.balance_cents = 0
        db.commit()
    assert client.post(url, json=call, headers={"X-VOZ-Tool-Key": "voice-test"}).status_code == 402

    tomorrow = (datetime.now(LIMA) + timedelta(days=1)).replace(hour=10, minute=0, second=0, microsecond=0)
    body = {"kind": "meeting_create", "email": "test@example.com", "title": "Cita de prueba",
            "start": tomorrow.isoformat(), "end": (tomorrow + timedelta(minutes=30)).isoformat()}
    with respx.mock(assert_all_called=False) as mocked:
        events = mocked.get(GRAPH + "/me/calendars/calendar/calendarView")
        add = mocked.post(GRAPH + "/me/calendars/calendar/events").respond(201, json={"id": "made"})
        events.side_effect = [httpx.Response(200, json={"value": []}),
                              httpx.Response(200, json={"value": [{"id": "made", "showAs": "busy"}]})]

        async def scenario():
            async with saver_for(dbfx) as saver:
                one = submit(client, recipe, body)
                two = submit(client, recipe, body)
                assert one["status"] == two["status"] == "approval" and add.call_count == 0
                assert decide(client, one["id"], "approve").status_code == 200
                assert decide(client, two["id"], "approve").status_code == 200
                if dbfx[1]:
                    await asyncio.gather(tick(saver, factory), tick(saver, factory))
                else:
                    await tick(saver, factory)
                    await tick(saver, factory)
                rows = [get(client, item["id"]) for item in (one, two)]
                for row in rows:
                    if row["status"] == "retry":
                        overdue(factory, row["id"])
                        await tick(saver, factory)
                rows = [get(client, item["id"]) for item in (one, two)]
                assert {row["status"] for row in rows} == {"done", "failed"}, rows
                assert add.call_count == 1
                assert next(row for row in rows if row["status"] == "failed")["error"] == "horario_ocupado"

        asyncio.run(scenario())


def test_entra_oidc_requires_signature_issuer_audience_nonce(monkeypatch):
    import jwt
    from cryptography.hazmat.primitives.asymmetric import rsa
    from fastapi import HTTPException

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    wrong_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key())) | {
        "kid": "test-key", "issuer": microsoft.LOGIN + "/{tenantid}/v2.0",
    }
    monkeypatch.setattr(settings(), "microsoft_client_id", "test-client")
    monkeypatch.setattr(jwt.PyJWKClient, "fetch_data", lambda _: {"keys": [jwk]})
    microsoft.signing_keys.cache_clear()
    try:
        stamp = int(time.time())
        claims = {
            "tid": TENANT, "oid": OID, "aud": "test-client", "sub": "sub",
            "iss": f"{microsoft.LOGIN}/{TENANT}/v2.0",
            "nonce": "expected", "exp": stamp + 60, "iat": stamp, "nbf": stamp,
        }

        def signed(changes=None, signing_key=key):
            return jwt.encode(claims | (changes or {}), signing_key, algorithm="RS256", headers={"kid": "test-key"})

        assert asyncio.run(microsoft.identity(signed(), "expected"))[:2] == (TENANT, OID)
        cases = [
            signed({"iss": "https://other.example/"}), signed({"aud": "wrong"}),
            signed({"nonce": "wrong"}), signed(signing_key=wrong_key), signed({"exp": stamp - 1}),
        ]
        for invalid in cases:
            with pytest.raises(HTTPException, match="Microsoft no confirmó"):
                asyncio.run(microsoft.identity(invalid, "expected"))
    finally:
        microsoft.signing_keys.cache_clear()


def test_voice_activation_and_scoped_retry(dbfx):
    factory, _ = dbfx
    client, workspace, recipe, _ = setup(dbfx)
    make_published(factory, recipe, workspace)
    with factory() as db:
        credential = db.get(ToolCredential, workspace)
        credential.tool_id = "legacy-tool"
        credential.secret_id = "secret-reference"
        db.commit()

    with respx.mock() as mock:
        create_tool = mock.post("https://api.elevenlabs.io/v1/convai/tools").mock(side_effect=[httpx.Response(200, json={"id": "typed-quote"}), httpx.Response(200, json={"id": "typed-status"})])
        patch = mock.patch("https://api.elevenlabs.io/v1/convai/agents/agent-one").respond(json={})
        response = client.post(f"{API}/recipes/{recipe}/activate", json={}, headers=headers(client))
        assert response.status_code == 200, response.text
        config = json.loads(create_tool.calls.last.request.content)["tool_config"]
        assert config["api_schema"]["request_headers"] == {"X-VOZ-Tool-Key": {"secret_id": "secret-reference"}}
        properties = config["api_schema"]["request_body_schema"]["properties"]
        assert properties["agent_id"]["dynamic_variable"] == "system__current_agent_id"
        assert properties["conversation_id"]["dynamic_variable"] == "system__conversation_id"
        assert json.loads(patch.calls.last.request.content)["conversation_config"]["agent"]["prompt"]["tool_ids"] == [
            "legacy-tool", "typed-quote", "typed-status",
        ]

    body = {k: v for k, v in QUOTE.items() if k != "kind"}
    body |= {"agent_id": "agent-one", "conversation_id": "conv_test_activation"}
    route = f"/agent-tools/{workspace}/commercial/quote"
    credential = {"X-VOZ-Tool-Key": "voice-test"}
    first = client.post(route, json=body, headers=credential)
    again = client.post(route, json=body, headers=credential)
    assert first.status_code == again.status_code == 202
    assert first.json()["job_id"] == again.json()["job_id"]
    with factory() as db:
        job = db.get(CommerceJob, first.json()["job_id"])
        assert job.call_id == body["conversation_id"] and job.status == "queued"


def test_postgres_reservation_contention(dbfx):
    from concurrent.futures import ThreadPoolExecutor

    factory, pg_url = dbfx
    if not pg_url:
        pytest.skip("Requiere bloqueos PostgreSQL.")
    client, workspace, recipe, _ = setup(dbfx)
    make_published(factory, recipe, workspace, units=700)

    def create():
        response = client.post(API + "/jobs", headers=headers(client), json={
            "recipe_id": recipe, "request_id": str(uuid4()), "action": QUOTE,
        })
        return response.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(lambda _: create(), range(2))) == [202, 402]
    with factory() as db:
        assert db.get(Workspace, workspace).balance_cents == 300


def test_pilot_rollout_requires_explicit_workspace_opt_in(dbfx, monkeypatch):
    factory, _ = dbfx
    client, workspace, _, _ = setup(dbfx)
    monkeypatch.setattr(settings(), "microsoft_commerce_pilot_only", True)
    assert client.get(API).json()["enabled"] is False
    denied = client.post("/api/v1/oauth/microsoft-tools/start", json={}, headers=headers(client))
    assert denied.status_code == 403
    with factory() as db:
        db.add(CommercePolicy(workspace_id=workspace, enabled=True))
        db.commit()
    assert client.get(API).json()["enabled"] is True
    assert client.post("/api/v1/oauth/microsoft-tools/start", json={}, headers=headers(client)).status_code == 200


def test_voice_actions_require_approval_and_call_scoped_status(dbfx):
    from voz.db import CommerceRecipe
    factory, _ = dbfx
    client, workspace, recipe, _ = setup(dbfx)
    make_published(factory, recipe, workspace)
    with factory() as db:
        row = db.get(CommerceRecipe, recipe)
        config = json.loads(row.config)
        config["voice_tools"] = ["quote", "mail", "meeting_create", "meeting_update", "meeting_cancel", "contact_create", "lead"]
        row.config = json.dumps(config)
        db.commit()
    identity = {"agent_id":"agent-one", "conversation_id":"conv_extended_actions"}
    credentials = {"X-VOZ-Tool-Key":"voice-test"}
    path = f"/agent-tools/{workspace}/commercial/"
    quote = client.post(path + "quote", json={**identity, **{k:v for k,v in QUOTE.items() if k != "kind"}}, headers=credentials)
    assert quote.status_code == 202
    reference = quote.json()["job_id"]
    checked = client.post(path + "status", json={**identity, "job_id":reference}, headers=credentials)
    assert checked.status_code == 200 and checked.json()["status"] == "queued"
    other = client.post(path + "status", json={**identity, "conversation_id":"conv_another_caller", "job_id":reference}, headers=credentials)
    assert other.status_code == 404
    with factory() as db:
        db.get(CommerceJob, reference).result = seal({"generated_docx":True, "generated_pdf":True})
        db.commit()
    appointment = client.post(path + "meeting_create", json={
        **identity, "title": "Consulta", "email": "test@example.com",
        "start": "2030-01-02T10:00:00-05:00", "end": "2030-01-02T10:30:00-05:00",
    }, headers=credentials)
    assert appointment.status_code == 202, appointment.text
    appointment_id = appointment.json()["job_id"]
    with factory() as db:
        source = db.get(CommerceJob, appointment_id)
        source.status = "done"
        source.result = seal({"appointment": {"id": "fixture-event"}})
        db.commit()
    actions = [
        ("contacts/contact_create", {"email":"test@example.com", "name":"Prueba"}),
        ("contacts/lead", {"email":"test@example.com", "name":"Prueba", "reason":"Visita técnica"}),
        ("meeting_cancel", {"appointment_id":appointment_id}),
        ("meeting_update", {"appointment_id":appointment_id, "start":"2030-01-02T10:00:00-05:00", "end":"2030-01-02T11:00:00-05:00"}),
        ("mail", {"document_job":reference, "email":"test@example.com", "subject":"Cotización", "message":"Documento solicitado", "formats":["pdf"]}),
    ]
    for kind, payload in actions:
        response = client.post(path + kind, json={**identity, **payload}, headers=credentials)
        assert response.status_code == 202, response.text
        assert response.json()["status"] == "approval"
        retry = client.post(path + kind, json={**identity, **payload}, headers=credentials)
        assert retry.json()["job_id"] == response.json()["job_id"]
    invalid = client.post(path + "contacts/contact_create", json={**identity, "email":"test@example.com"}, headers=credentials)
    assert invalid.status_code == 422


def test_starter_kit_is_private_and_template_is_renderable(dbfx):
    import csv
    from zipfile import ZipFile

    from voz.commerce_actions import render
    client = account()
    response = client.get(API + "/starter-kit")
    assert response.status_code == 200
    assert "no-store" in response.headers["cache-control"]
    with ZipFile(BytesIO(response.content)) as archive:
        raw = archive.read("plantilla-cotizacion.docx")
        filled = render(raw, {marker:"Prueba" for marker in MARKERS})
        assert "{{" not in " ".join(p.text for p in Document(BytesIO(filled)).paragraphs)
        rows = list(csv.DictReader(archive.read("precios-ejemplo.csv").decode().splitlines()))
        assert rows[0]["SKU"].startswith("EJEMPLO-")


def test_calendar_resource_refresh_does_not_expand_grant_and_revocation_wins(dbfx):
    factory, _ = dbfx
    client, workspace, _, conn = setup(dbfx)
    foreign = account("another-microsoft-workspace@example.com")
    url = f"{API}/accounts/{conn}/resources"
    endpoint = GRAPH + "/me/calendars"
    refresh_endpoint = microsoft.LOGIN + f"/{TENANT}/oauth2/v2.0/token"

    def expire():
        with factory() as db:
            row = db.get(MicrosoftAccount, conn)
            row.expires = 1
            row.scopes = "Calendars.ReadBasic"
            db.commit()

    expire()
    with respx.mock(assert_all_mocked=True, assert_all_called=False) as upstream:
        refresh = upstream.post(refresh_endpoint).respond(
            json={"access_token": "renewed-fixture", "scope": "Calendars.ReadBasic Calendars.ReadWrite Files.ReadWrite"}
        )
        calendars = upstream.get(endpoint).respond(
            json={"value": [{"id": "calendar-bound", "name": "Fixture", "canEdit": True, "owner": {"address": "redacted"}}]}
        )
        assert foreign.get(url, params={"kind": "calendars"}).status_code == 404
        assert not upstream.calls
        listed = client.get(url, params={"kind": "calendars"})
        assert listed.json() == {"items": [{"id": "calendar-bound", "name": "Fixture", "writable": False}]}
        request = calendars.calls.last.request
        assert request.url.params["$select"] == "id,name,canEdit"
        assert request.headers["authorization"] == "Bearer renewed-fixture"
        assert client.get(url, params={"kind": "drive"}).status_code == 409
        with factory() as db:
            row = db.get(MicrosoftAccount, conn)
            assert row.workspace_id == workspace and row.scopes.lower() == "calendars.readbasic"
            assert not microsoft.can(row, "Calendars.ReadWrite")
        assert calendars.call_count == refresh.call_count == 1

        expire()
        refresh.respond(json={"access_token": "narrowed-fixture", "scope": "User.Read"})
        assert client.get(url, params={"kind": "calendars"}).status_code == 409
        assert calendars.call_count == 1
        with factory() as db:
            assert not db.get(MicrosoftAccount, conn).scopes

        expire()

        def revoke_during_refresh(_request):
            assert client.delete(f"{API}/accounts/{conn}", headers=headers(client)).is_success
            return httpx.Response(200, json={"access_token": "racing-fixture", "scope": "Calendars.ReadBasic"})

        refresh.mock(side_effect=revoke_during_refresh)
        revoked = client.get(url, params={"kind": "calendars"})
        assert revoked.status_code >= 400
        assert client.get(url, params={"kind": "calendars"}).status_code == revoked.status_code
        with factory() as db:
            row = db.get(MicrosoftAccount, conn)
            assert row.status == "disconnected" and not row.tokens and not row.scopes
        assert calendars.call_count == 1 and refresh.call_count == 3


@pytest.mark.parametrize(
    ("params", "collection", "other_resource", "select_fields"),
    [
        ({"kind": "calendars"}, "/me/calendars", "/me/messages", "id,name,canEdit"),
        (
            {"kind": "items", "drive": "drive", "item": "chosen"},
            "/drives/drive/items/chosen/children",
            "/drives/drive/items/other/children",
            "id,name,folder,file",
        ),
        (
            {"kind": "tables", "drive": "drive", "item": "chosen"},
            "/drives/drive/items/chosen/workbook/tables",
            "/drives/drive/items/other/workbook/tables",
            None,
        ),
    ],
)
def test_settings_resource_pagination_preserves_collection(dbfx, params, collection, other_resource, select_fields):
    client, _, _, conn = setup(dbfx)
    endpoint = GRAPH + collection
    foreign_endpoint = GRAPH + other_resource
    cursor = endpoint + "?%24skiptoken=opaque%2Btoken"
    url = f"{API}/accounts/{conn}/resources"
    with respx.mock(assert_all_mocked=True, assert_all_called=False) as upstream:
        next_page = upstream.get(cursor).respond(
            json={"value": [{"id": "selected", "name": "Available", "privateField": "omitted"}]}
        )
        first = upstream.get(endpoint, params={"$select": select_fields} if select_fields else {}).respond(
            json={"value": [], "@odata.nextLink": cursor}
        )
        foreign = upstream.get(foreign_endpoint).respond(
            json={"value": [{"id": "other", "name": "Unavailable"}]}
        )
        response = client.get(url, params=params)
        assert response.status_code == 200, response.text
        assert len(response.json()["items"]) == 1
        assert response.json()["items"][0]["id"] == "selected"
        assert "privateField" not in response.json()["items"][0]
        assert next_page.call_count == 1

        first.respond(json={"value": [], "@odata.nextLink": foreign_endpoint})
        rejected = client.get(url, params=params)
        assert rejected.status_code == 409
        assert "paginaci" in rejected.json()["detail"].lower()
        assert next_page.call_count == 1 and not foreign.called

        alternate = endpoint + "?%24select=owner%2Cpermissions&%24skiptoken=opaque"
        expanded_page = upstream.get(alternate).respond(json={"value": []})
        first.respond(json={"value": [], "@odata.nextLink": alternate})
        assert client.get(url, params=params).status_code == 409
        assert not expanded_page.called and next_page.call_count == 1


@pytest.mark.parametrize("tool", ["availability", "contact_find", "price", "stock"])
def test_voice_read_from_published_recipe_with_revocation(dbfx, tool):
    from voz.db import CommerceRecipe

    factory, pg_url = dbfx
    if not pg_url:
        pytest.skip("Requires disposable PostgreSQL.")
    client, workspace, recipe, conn = setup(dbfx)
    make_published(factory, recipe, workspace)
    other = account("other-voice@example.com")
    target = activate(factory, "other-voice@example.com")
    dates = datetime.now(LIMA) + timedelta(days=1)
    if tool == "availability":
        subpath = tool
        body = {"start": dates.isoformat(), "end": (dates + timedelta(minutes=30)).isoformat()}
        endpoint = "/me/calendars/calendar/calendarView"
        payload = {"value": [{"id": "internal", "showAs": "busy", "subject": "private"}]}
        expected = {"availability": {"available": False}}
        allowed_scope = "Calendars.ReadBasic"
    elif tool in {"price", "stock"}:
        subpath = tool
        body = {"sku": "SERV-1"}
        endpoint = "/drives/d/items/prices/workbook/tables/products/range"
        payload = {"values": [["SKU", "PEN", "Stock", "Fecha", "Nota"],
                              ["SERV-1", "100.00", 9, "2026-11-24", "private fixture text"],
                              ["SERV-2", "999.00", 14, "2026-11-24", "private other product"]]}
        expected = {"catalog": {"price": "100.00", "source": "excel_en_vivo"}}
        if tool == "stock":
            expected["catalog"].update(stock=9, updated="2026-11-24")
        allowed_scope = "Files.ReadWrite"
    else:
        subpath = "contacts/" + tool
        body = {"email": "selected@example.com"}
        endpoint = "/me/contacts"
        payload = {"value": [{"id": "fixture-contact", "displayName": "Fixture",
                              "emailAddresses": [{"address": "selected@example.com"}], "notes": "private"}]}
        expected = {"contacts": [{"id": "fixture-contact", "name": "Fixture"}]}
        allowed_scope = "Contacts.Read"
    with factory() as db:
        row = db.get(CommerceRecipe, recipe)
        config = json.loads(row.config)
        config["voice_tools"] = [tool]
        row.config = json.dumps(config)
        db.get(MicrosoftAccount, conn).scopes = allowed_scope
        db.commit()
    identity = {"agent_id": "agent-one", "conversation_id": "conv_read_exact"}
    credential = {"X-VOZ-Tool-Key": "voice-test"}
    route = f"/agent-tools/{workspace}/commercial/"
    with respx.mock(assert_all_mocked=True, assert_all_called=False) as upstream:
        provider = upstream.get(GRAPH + endpoint).respond(json=payload)
        assert other.post(f"/agent-tools/{target}/commercial/{subpath}", json={**identity, **body},
                          headers=credential).status_code == 401
        assert client.post(route + subpath, json={**identity, **body, "calendar": "foreign"},
                           headers=credential).status_code == 422
        assert not upstream.calls

        async def read_then_tick(saver, conversation, *, revoked=False):
            request = asyncio.create_task(asyncio.to_thread(
                client.post, route + subpath,
                json={**identity, **body, "conversation_id": conversation}, headers=credential,
            ))
            try:
                async with asyncio.timeout(2):
                    while True:
                        with factory() as db:
                            row = db.query(CommerceJob).filter_by(call_id=conversation).one_or_none()
                        if row:
                            break
                        await asyncio.sleep(0.02)
                if revoked:
                    with factory() as db:
                        db.get(MicrosoftAccount, conn).scopes = ""
                        db.commit()
                assert await tick(saver, factory)
            finally:
                response = await request
            assert response.status_code == 200, response.text
            return response.json(), row.id

        async def scenario():
            async with saver_for(dbfx) as saver:
                result, job = await read_then_tick(saver, identity["conversation_id"])
                assert result == {"job_id": job, "status": "done", **expected}
                assert provider.call_count == 1
                if tool == "contact_find":
                    assert provider.calls.last.request.url.params["$filter"] == (
                        "emailAddresses/any(a:a/address eq 'selected@example.com')"
                    )
                wrong_call = {**identity, "conversation_id": "conv_other", "job_id": job}
                assert client.post(route + "status", json=wrong_call, headers=credential).status_code == 404
                if tool == "stock":
                    current = {**identity, "job_id": job}
                    status = client.post(route + "status", json=current, headers=credential)
                    assert status.json() == {
                        "job_id": job, "status": "done", "requires_owner_approval": False, "result": expected,
                    }

                revoked, rejected = await read_then_tick(saver, "conv_revoked_access", revoked=True)
                assert revoked == {"job_id": rejected, "status": "failed"}
                assert provider.call_count == 1

                if tool == "stock":
                    alternate = issue_account(factory, workspace, object_id=str(uuid4()))
                    with factory() as db:
                        replacement = CommerceRecipe(
                            workspace_id=workspace, account_id=alternate, status="published",
                            config=json.dumps(cfg(alternate)),
                        )
                        db.add(replacement)
                        db.flush()
                        db.get(CommercePolicy, workspace).published_id = replacement.id
                        db.commit()
                    assert client.post(route + "status", json=current, headers=credential).status_code == 404
                    assert provider.call_count == 1

        asyncio.run(scenario())


def test_settings_excel_columns_reads_exact_header_only(dbfx):
    factory, pg_url = dbfx
    if not pg_url:
        pytest.skip("Requires disposable PostgreSQL.")
    client, _, _, conn = setup(dbfx)
    outsider = account("excel-settings-outsider@example.com")
    selection = {"kind": "columns", "drive": "picked-drive", "item": "picked-book", "table": "picked-table"}
    route = f"{API}/accounts/{conn}/resources"
    endpoint = GRAPH + "/drives/picked-drive/items/picked-book/workbook/tables/picked-table"
    with respx.mock(assert_all_mocked=True, assert_all_called=False) as upstream:
        header = upstream.get(endpoint + "/headerRowRange").respond(
            json={"values": [["Referencia", "Estado"]], "address": "Inventario!A1:B1"}
        )
        full_table = upstream.get(endpoint + "/range").respond(
            json={"values": [["Referencia", "Estado"], ["private row", "pending"]]}
        )
        assert outsider.get(route, params=selection).status_code == 404
        assert client.get(route, params={**selection, "table": ""}).status_code == 422
        assert not upstream.calls
        response = client.get(route, params=selection)
        assert response.json() == {"columns": ["Referencia", "Estado"]}
        assert header.call_count == 1 and not full_table.called

        for malformed in (
            [["Referencia"], ["private row"]],
            [["Duplicado", "Duplicado"]],
            [[{}]],
            [],
            [["Columna" + str(index) for index in range(51)]],
        ):
            header.respond(json={"values": malformed})
            invalid = client.get(route, params=selection)
            assert invalid.status_code == 409 and "private row" not in invalid.text
        assert not full_table.called
        with factory() as db:
            db.get(MicrosoftAccount, conn).scopes = "Calendars.ReadBasic"
            db.commit()
        assert client.get(route, params=selection).status_code == 409
        assert header.call_count == 6 and not full_table.called


def test_settings_calendar_read_grant_does_not_publish_voice_tools(dbfx):
    from voz.db import CommerceRecipe

    factory, pg_url = dbfx
    if not pg_url:
        pytest.skip("Requires disposable PostgreSQL.")
    client, workspace, recipe, conn = setup(dbfx)
    make_published(factory, recipe, workspace)
    with factory() as db:
        row = db.get(CommerceRecipe, recipe)
        config = json.loads(row.config)
        config["voice_tools"] = []
        row.config = json.dumps(config)
        db.get(MicrosoftAccount, conn).scopes = "Calendars.ReadBasic"
        db.commit()

    settings_path = f"{API}/accounts/{conn}/resources"
    voice_path = f"/agent-tools/{workspace}/commercial/"
    credential = {"X-VOZ-Tool-Key": "voice-test"}
    starts = datetime.now(LIMA) + timedelta(days=1)
    payload = {
        "agent_id": "agent-one", "conversation_id": "conv_settings_read_only",
        "start": starts.isoformat(), "end": (starts + timedelta(minutes=30)).isoformat(),
    }
    with respx.mock(assert_all_mocked=True, assert_all_called=False) as upstream:
        calendars = upstream.get(GRAPH + "/me/calendars", params={"$select": "id,name,canEdit"}).respond(
            json={"value": [{"id": "calendar", "name": "Fixture", "canEdit": True, "owner": "private"}]}
        )
        assert client.get(settings_path, params={"kind": "calendars"}).json() == {
            "items": [{"id": "calendar", "name": "Fixture", "writable": False}],
        }
        assert client.post(voice_path + "availability", json=payload, headers=credential).status_code == 403
        assert client.post(voice_path + "meeting_create", headers=credential,
                           json={**payload, "email": "fixture@example.com", "title": "Fixture"}).status_code == 403
        assert calendars.call_count == 1 and len(upstream.calls) == 1
        with factory() as db:
            assert db.query(CommerceJob).filter_by(call_id=payload["conversation_id"]).count() == 0


@pytest.mark.parametrize("tool", ["contact_create", "lead"])
def test_voice_crm_proposals_cancel_even_after_publication_revoked(dbfx, tool):
    from voz.db import CommerceRecipe

    factory, pg_url = dbfx
    if not pg_url:
        pytest.skip("Requires disposable PostgreSQL.")
    owner, workspace, recipe, conn = setup(dbfx)
    make_published(factory, recipe, workspace)
    other = account("other-proposal-owner@example.com")

    def publish_tools(tools):
        with factory() as db:
            row = db.get(CommerceRecipe, recipe)
            config = json.loads(row.config)
            config["voice_tools"] = tools
            row.config = json.dumps(config)
            db.commit()

    publish_tools([tool])
    identity = {"agent_id": "agent-one", "conversation_id": "conv_pending_crm"}
    data = {"email": "fixture@example.com", "name": "Nombre sintético"}
    if tool == "lead":
        data["reason"] = "Revisar disponibilidad"
    route = f"/agent-tools/{workspace}/commercial/"
    credential = {"X-VOZ-Tool-Key": "voice-test"}
    with respx.mock(assert_all_mocked=True, assert_all_called=False) as upstream:
        denied = owner.post(route + "contacts/" + tool,
                            json={**identity, **data, "account_id": conn}, headers=credential)
        assert denied.status_code == 422
        sent = owner.post(route + "contacts/" + tool, json={**identity, **data}, headers=credential)
        assert sent.status_code == 202
        operation = sent.json()["job_id"]
        assert sent.json() == {"job_id": operation, "status": "approval"}
        lookup = {**identity, "job_id": operation}
        state = owner.post(route + "status", json=lookup, headers=credential)
        assert state.json() == {"job_id": operation, "status": "approval", "requires_owner_approval": True, "result": {}}
        assert owner.post(route + "status", json={**lookup, "conversation_id": "conv_other"},
                          headers=credential).status_code == 404
        assert decide(other, operation, "approve").status_code == 404

        publish_tools([])
        assert owner.post(route + "contacts/" + tool,
                          json={**identity, **data, "conversation_id": "conv_revoked"}, headers=credential).status_code == 403
        assert decide(owner, operation, "reject").json()["status"] == "cancelled"
        assert decide(owner, operation, "approve").status_code == 409
        assert get(owner, operation)["status"] == "cancelled"
        assert not upstream.calls


def test_voice_mail_requires_the_current_conversations_document_and_owner_review(dbfx):
    from voz.db import CommerceDocument, CommerceRecipe

    factory, pg_url = dbfx
    if not pg_url:
        pytest.skip("Requires disposable PostgreSQL.")
    owner, workspace, recipe, _ = setup(dbfx)
    foreign = account("outside-voice-mail@example.com")
    make_published(factory, recipe, workspace)
    with factory() as db:
        row = db.get(CommerceRecipe, recipe)
        row.config = json.dumps({**json.loads(row.config), "voice_tools": ["quote", "mail"]})
        db.commit()

    call = {"agent_id": "agent-one", "conversation_id": "conv_voice_mail"}
    credentials = {"X-VOZ-Tool-Key": "voice-test"}
    route = f"/agent-tools/{workspace}/commercial/"
    with respx.mock(assert_all_mocked=True, assert_all_called=False) as upstream:
        quote_response = owner.post(route + "quote", headers=credentials, json={
            **call, **{key: value for key, value in QUOTE.items() if key != "kind"},
        })
        assert quote_response.status_code == 202, quote_response.text
        source = quote_response.json()["job_id"]
        with factory() as db:
            quote_job = db.get(CommerceJob, source)
            quote_job.result = seal({"generated_pdf": True})
            db.add(CommerceDocument(workspace_id=workspace, job_id=source, format="pdf", content=seal({"data": "YQ=="})))
            db.commit()

        payload = {**call, "document_job": source, "email": "voice-summary@example.com", "subject": "Resumen",
                   "message": "Texto exacto para revisar", "formats": ["pdf"]}
        other_call = {**payload, "conversation_id": "conv_wrong_source"}
        assert owner.post(route + "mail", json=other_call, headers=credentials).status_code == 409
        proposed = owner.post(route + "mail", json=payload, headers=credentials)
        assert proposed.status_code == 202 and proposed.json()["status"] == "approval"
        assert owner.post(route + "mail", json=payload, headers=credentials).json() == proposed.json()
        job = proposed.json()["job_id"]
        owner_review = f"{API}/jobs/{job}/mail-review"
        approval = f"{API}/jobs/{job}/decision"
        assert foreign.get(owner_review).status_code == 404
        review = owner.get(owner_review).json()
        assert review["recipient"] == payload["email"] and review["subject"].startswith("Resumen [VOZ-")
        assert review["body"] == payload["message"] and review["attachments"][0]["name"] == f"VOZ-{source}.pdf"
        assert owner.post(approval, json={"decision": "approve"}, headers=headers(owner)).status_code == 409
        with factory() as db:
            db.get(CommerceJob, source).call_id = "conv_moved_source"
            db.commit()
        assert owner.get(owner_review).status_code == 409
        with factory() as db:
            db.get(CommerceJob, source).call_id = call["conversation_id"]
            db.commit()
        with factory() as db:
            document = db.get(CommerceDocument, (source, "pdf"))
            document.content = seal({"data": "Yg=="})
            db.commit()
        stale = owner.post(approval, json={"decision": "approve", "mailProof": review["proof"]}, headers=headers(owner))
        assert stale.status_code == 409
        fresh = owner.get(owner_review).json()
        assert fresh["attachments"][0]["sha256"] != review["attachments"][0]["sha256"]
        assert decide(owner, job, "approve").json()["status"] == "queued"
        assert decide(owner, job, "approve").status_code == 409
        assert decide(owner, job, "reject").json()["status"] == "cancelled"
        receipt = owner.post(route + "status", json={**call, "job_id": job}, headers=credentials)
        assert receipt.json() == {"job_id": job, "status": "cancelled", "requires_owner_approval": False, "result": {}}
        assert not upstream.calls


@pytest.mark.parametrize(("tool", "revoke_at_dispatch"), [
    ("meeting_update", False), ("meeting_cancel", False), ("meeting_update", True),
])
def test_voice_appointment_approves_exact_source_without_duplicate_effect(dbfx, tool, revoke_at_dispatch):
    from datetime import UTC, datetime, timedelta

    from voz.db import CommerceRecipe

    factory, pg_url = dbfx
    if not pg_url:
        pytest.skip("Requires disposable PostgreSQL.")
    owner, workspace, recipe, connection_id = setup(dbfx)
    outsider = account("outside-appointment-review@example.com")
    make_published(factory, recipe, workspace)
    with factory() as db:
        row = db.get(CommerceRecipe, recipe)
        row.config = json.dumps({**json.loads(row.config), "voice_tools": ["meeting_create", tool]})
        db.commit()
    identity = {"agent_id": "agent-one", "conversation_id": "conv_appointment_review"}
    credentials = {"X-VOZ-Tool-Key": "voice-test"}
    route = f"/agent-tools/{workspace}/commercial/"
    start = (datetime.now(UTC) + timedelta(days=2)).replace(hour=15, minute=0, second=0, microsecond=0)
    slot = {"start": start.isoformat(), "end": (start + timedelta(minutes=30)).isoformat()}
    source_event = "synthetic-appointment"
    event_path = GRAPH + f"/me/calendars/calendar/events/{source_event}"

    def ask(identity, **payload):
        return owner.post(route + tool, json={**identity, **payload}, headers=credentials)

    with respx.mock(assert_all_mocked=True, assert_all_called=False) as transport:
        source = owner.post(route + "meeting_create", headers=credentials, json={
            **identity, **slot, "title": "Cita sintética", "email": "customer@example.com",
        })
        assert source.status_code == 202, source.text
        original = source.json()["job_id"]
        with factory() as db:
            row = db.get(CommerceJob, original)
            row.status = "done"
            row.result = seal({"appointment": {"id": source_event, "status": "created"}})
            db.commit()

        payload = {"appointment_id": original, **(slot if tool == "meeting_update" else {})}
        assert ask({**identity, "conversation_id": "conv_other_appointment"}, **payload).status_code == 409
        created = ask(identity, **payload)
        assert created.status_code == 202 and created.json()["status"] == "approval"
        job = created.json()["job_id"]
        assert ask(identity, **payload).json() == created.json()
        assert get(owner, job)["action"]["appointment_id"] == original
        assert decide(outsider, job, "approve").status_code == 404
        with factory() as db:
            row = db.get(CommerceJob, original)
            current = row.result
            row.result = seal({"appointment": {"id": "unrelated-event"}})
            db.commit()
        assert decide(owner, job, "approve").status_code == 409
        with factory() as db:
            db.get(CommerceJob, original).result = current
            account_row = db.get(MicrosoftAccount, connection_id)
            scopes = account_row.scopes
            account_row.scopes = "Calendars.Read"
            db.commit()
        assert decide(owner, job, "approve").status_code == 409
        assert not transport.calls
        with factory() as db:
            db.get(MicrosoftAccount, connection_id).scopes = scopes
            db.commit()
        assert decide(owner, job, "approve").json()["status"] == "queued"
        assert decide(owner, job, "approve").status_code == 409

        if tool == "meeting_update":
            availability = transport.get(GRAPH + "/me/calendars/calendar/calendarView").respond(
                json={"value": [{"id": source_event, "showAs": "busy"}]},
            )
            if revoke_at_dispatch:
                def revoke_before_write(_request):
                    with factory() as db:
                        db.get(MicrosoftAccount, connection_id).scopes = "Calendars.Read"
                        db.commit()
                    return httpx.Response(200, json={"value": []})
                availability.mock(side_effect=revoke_before_write)
            effect = transport.patch(event_path).respond(200, json={"id": source_event})
        else:
            observation = transport.get(event_path).mock(side_effect=[
                httpx.Response(200, json={"id": source_event, "isCancelled": False}),
                httpx.Response(200, json={"id": source_event, "isCancelled": True}),
            ])
            effect = transport.post(GRAPH + f"/me/events/{source_event}/cancel").mock(
                side_effect=httpx.ReadTimeout("Fixture acknowledgement lost"),
            )

        async def execute():
            async with saver_for(dbfx) as saver:
                assert await tick(saver, factory)
                assert not await tick(saver, factory)

        asyncio.run(execute())
        result = owner.post(route + "status", json={**identity, "job_id": job}, headers=credentials).json()
        if revoke_at_dispatch:
            assert result["status"] == "failed" and not effect.called
            assert get(owner, job)["error"] == "permiso_faltante"
            return
        expected = "updated" if tool == "meeting_update" else "cancelled"
        assert result["status"] == "done", get(owner, job)
        assert result["result"]["appointment"] == {"id": source_event, "status": expected}
        assert owner.post(route + "status", json={**identity, "conversation_id": "conv_foreign_receipt", "job_id": job},
                          headers=credentials).status_code == 404
        assert effect.call_count == 1
        if tool == "meeting_update":
            assert availability.call_count == 1
            assert json.loads(effect.calls.last.request.content)["start"]["timeZone"] == "UTC"
        else:
            assert observation.call_count == 2


@pytest.mark.parametrize("correct_receipt", [False, True])
def test_excel_settings_reconciles_exact_follow_up_row_without_replaying(dbfx, correct_receipt):
    factory, pg_url = dbfx
    if not pg_url:
        pytest.skip("Requires disposable PostgreSQL.")
    owner, workspace, recipe, connection_id = setup(dbfx)
    outsider = account("outside-excel-followup@example.com")
    make_published(factory, recipe, workspace)
    payload = {"kind": "lead", "name": "Cliente sintético", "email": "reviewed@example.com",
               "reason": "=Texto literal de seguimiento"}
    table_url = GRAPH + "/drives/d/items/prospects/workbook/tables/follow"
    fields = ["Motivo", "Ref", "Correo", "Nombre"]
    with respx.mock(assert_all_mocked=True, assert_all_called=False) as upstream:
        lookup = upstream.get(table_url + "/range").respond(json={"values": [fields]})
        append = upstream.post(table_url + "/rows/add").mock(side_effect=httpx.ReadTimeout("Fixture acknowledgement lost"))
        job = submit(owner, recipe, payload)["id"]
        assert get(owner, job)["status"] == "approval"
        assert decide(outsider, job, "approve").status_code == 404 and not upstream.calls
        assert decide(owner, job, "approve").json()["status"] == "queued"

        async def scenario():
            async with saver_for(dbfx) as saver:
                assert await tick(saver, factory)
                uncertain = get(owner, job)
                assert uncertain["status"] == "uncertain" and uncertain["reconcilable"]
                assert append.call_count == 1
                row, = json.loads(append.calls.last.request.content)["values"]
                assert len(row[1]) == 32 and [row[0], *row[2:]] == [
                    "'" + payload["reason"], payload["email"], payload["name"],
                ]
                with factory() as db:
                    account_row = db.get(MicrosoftAccount, connection_id)
                    original = account_row.scopes
                    account_row.scopes = "Files.Read"
                    db.commit()
                assert decide(owner, job, "reconcile").json()["status"] == "queued"
                assert await tick(saver, factory)
                assert get(owner, job)["status"] == "uncertain" and lookup.call_count == 1
                with factory() as db:
                    db.get(MicrosoftAccount, connection_id).scopes = original
                    db.commit()
                if not correct_receipt:
                    lookup.respond(json={"values": [fields, [row[0], row[1], "wrong@example.com", row[3]]]})
                    assert decide(owner, job, "reconcile").json()["status"] == "queued"
                    assert await tick(saver, factory)
                    assert get(owner, job)["status"] == "uncertain"
                    assert append.call_count == 1
                lookup.respond(json={"values": [fields, row]})
                assert decide(owner, job, "reconcile").json()["status"] == "queued"
                assert await tick(saver, factory)
                assert get(owner, job)["result"]["excel"] == {"reference": row[1]}
                assert get(owner, job)["status"] == "done" and append.call_count == 1
                assert decide(owner, job, "reconcile").status_code == 409
                assert not await tick(saver, factory)

        asyncio.run(scenario())


def test_word_and_onedrive_settings_recover_only_exact_document_bytes_and_parent(dbfx):
    from hashlib import sha256

    from voz.db import CommerceRecipe

    factory, pg_url = dbfx
    if not pg_url:
        pytest.skip("Requires disposable PostgreSQL.")
    owner, workspace, recipe, _ = setup(dbfx)
    outsider = account("outside-word-approval@example.com")
    make_published(factory, recipe, workspace)
    raw_template = template()
    with factory() as db:
        db.get(CommerceRecipe, recipe).template_hash = sha256(raw_template).hexdigest()
        db.commit()
    root = GRAPH + "/drives/d/items/target"
    with respx.mock(assert_all_mocked=True, assert_all_called=False) as upstream:
        _, _ = graph_files(upstream)
        upstream.get(GRAPH + "/drives/d/items/template/content").respond(content=raw_template)
        job = submit(owner, recipe, QUOTE)["id"]
        word_name, pdf_name = f"VOZ-{job}.docx", f"VOZ-{job}.pdf"
        word_url, pdf_url = f"{root}:/{word_name}:", f"{root}:/{pdf_name}:"
        word = upstream.put(word_url + "/content").mock(side_effect=httpx.ReadTimeout("Fixture upload reply lost"))
        docx_ref = {"id": "verified-docx", "name": word_name, "parentReference": {"driveId": "d", "id": "target"}}
        pdf = upstream.put(pdf_url + "/content").respond(201, json={
            "id": "verified-pdf", "name": pdf_name, "parentReference": {"driveId": "d", "id": "target"},
        })
        metadata = upstream.get(word_url).respond(json={
            **docx_ref, "parentReference": {"driveId": "another-drive", "id": "target"},
        })
        download = upstream.get(GRAPH + "/drives/d/items/verified-docx/content").respond(content=b"wrong bytes")

        async def scenario():
            async with saver_for(dbfx) as saver:
                assert await tick(saver, factory)
                status = get(owner, job)
                assert status["status"] == "uncertain" and status["has_docx"] and status["reconcilable"]
                word_bytes = word.calls.last.request.content
                assert word.calls.last.request.url.params["@microsoft.graph.conflictBehavior"] == "fail"
                rendered = Document(BytesIO(word_bytes))
                assert any("Cliente de prueba" in paragraph.text for paragraph in rendered.paragraphs)
                assert get(outsider, job)["detail"] == "Ejecución no encontrada."
                assert decide(outsider, job, "reconcile").status_code == 404
                assert decide(owner, job, "reconcile").json()["status"] == "queued"
                assert await tick(saver, factory)
                assert get(owner, job)["status"] == "uncertain" and not download.called
                metadata.respond(json=docx_ref)
                assert decide(owner, job, "reconcile").json()["status"] == "queued"
                assert await tick(saver, factory)
                assert get(owner, job)["status"] == "uncertain" and download.call_count == 1

                def content(request):
                    return httpx.Response(200, content=PDF if request.url.params.get("format") == "pdf" else word_bytes)

                download.mock(side_effect=content)
                assert decide(owner, job, "reconcile").json()["status"] == "queued"
                assert await tick(saver, factory)
                result = get(owner, job)
                assert result["status"] == "approval" and result["has_pdf"]
                assert result["result"]["docx"]["item"] == "verified-docx"
                assert result["result"]["pdf"]["item"] == "verified-pdf"
                assert word.call_count == pdf.call_count == 1
                assert decide(owner, job, "reject").json()["status"] == "cancelled"
                assert not await tick(saver, factory)

        asyncio.run(scenario())


@pytest.mark.parametrize("outcome", ["private", "invited", "uncertain", "different-readback", "revoked", "cancelled"])
def test_voice_booking_requires_exact_owner_review_with_separate_invitation(dbfx, outcome):
    from datetime import UTC, datetime, timedelta

    from voz.db import CommerceRecipe

    factory, pg_url = dbfx
    if not pg_url:
        pytest.skip("Requires disposable PostgreSQL.")
    owner, workspace, recipe, connection = setup(dbfx)
    outsider = account("outside-voice-booking@example.com")
    make_published(factory, recipe, workspace)
    recipient = "attendee@example.com"
    with factory() as db:
        row = db.get(CommerceRecipe, recipe)
        config = json.loads(row.config)
        config["voice_tools"] = ["meeting_create"]
        config["agenda"]["preauthorized"] = [recipient]
        row.config = json.dumps(config)
        db.commit()

    call = {"agent_id": "agent-one", "conversation_id": "conv_owner_reviewed_booking"}
    route = f"/agent-tools/{workspace}/commercial/"
    credential = {"X-VOZ-Tool-Key": "voice-test"}
    start = (datetime.now(UTC) + timedelta(days=2)).replace(hour=15, minute=0, second=0, microsecond=0)
    payload = {**call, "title": "Revisión de mantenimiento", "email": recipient,
               "start": start.isoformat(), "end": (start + timedelta(minutes=30)).isoformat()}

    with respx.mock(assert_all_mocked=True, assert_all_called=False) as upstream:
        availability = upstream.get(GRAPH + "/me/calendars/calendar/calendarView").respond(json={"value": []})
        endpoint = GRAPH + "/me/calendars/calendar/events"
        create = upstream.post(endpoint).respond(json={"id": "reviewed-event"})
        if outcome == "uncertain":
            create.mock(side_effect=httpx.ReadTimeout("Synthetic booking acknowledgement lost"))

        def revoke_scope(_request):
            with factory() as db:
                db.get(MicrosoftAccount, connection).scopes = "Calendars.ReadBasic"
                db.commit()
            return httpx.Response(200, json={"value": []})

        if outcome == "revoked":
            availability.mock(side_effect=revoke_scope)

        def confirm_event(_request):
            body = json.loads(create.calls.last.request.content)
            if outcome == "different-readback":
                body["subject"] = "Unrelated event"
            return httpx.Response(200, json={**body, "id": "reviewed-event", "isCancelled": False})

        observed = upstream.get(endpoint + "/reviewed-event").mock(side_effect=confirm_event)
        assert owner.post(route + "meeting_create", headers=credential,
                          json={**payload, "email": "not-an-address"}).status_code == 422
        proposal = owner.post(route + "meeting_create", headers=credential, json=payload)
        assert proposal.status_code == 202 and proposal.json()["status"] == "approval"
        job = proposal.json()["job_id"]
        assert owner.post(route + "meeting_create", headers=credential, json=payload).json() == proposal.json()
        assert owner.post(route + "meeting_create", headers=credential,
                          json={**payload, "email": "changed@example.com"}).status_code == 409
        review_path = f"{API}/jobs/{job}/meeting-review"
        decision = f"{API}/jobs/{job}/decision"
        assert outsider.get(review_path).status_code == 404
        assert owner.post(decision, headers=headers(owner), json={"decision": "approve"}).status_code == 409
        preview = owner.get(review_path).json()
        assert preview["recipient"] == recipient and preview["calendar"] == "calendar" and preview["title"] == payload["title"]
        assert preview["start"] == payload["start"] and preview["end"] == payload["end"]
        selected = {"decision": "approve", "meetingProof": preview["bookProof" if outcome == "private" else "inviteProof"]}
        with factory() as db:
            row = db.get(MicrosoftAccount, connection)
            original = row.tokens
            row.tokens = seal({"access_token": "unreviewed-fixture"})
            db.commit()
        assert owner.post(decision, headers=headers(owner), json=selected).status_code == 409
        with factory() as db:
            row = db.get(MicrosoftAccount, connection)
            row.tokens = original
            tenant = row.tenant_id
            row.tenant_id = str(uuid4())
            db.commit()
        assert owner.post(decision, headers=headers(owner), json=selected).status_code == 409
        with factory() as db:
            db.get(MicrosoftAccount, connection).tenant_id = tenant
            db.commit()
        assert not upstream.calls
        if outcome == "cancelled":
            assert decide(owner, job, "reject").json()["status"] == "cancelled"
            assert owner.post(decision, headers=headers(owner), json=selected).status_code == 409
            assert not upstream.calls
            return
        assert owner.post(decision, headers=headers(owner), json=selected).json()["status"] == "queued"
        assert owner.post(decision, headers=headers(owner), json=selected).status_code == 409

        async def run_worker():
            async with saver_for(dbfx) as saver:
                assert await tick(saver, factory)
                assert not await tick(saver, factory)

        asyncio.run(run_worker())
        if outcome == "revoked":
            assert not create.called and get(owner, job)["error"] == "permiso_faltante"
            return
        wire = json.loads(create.calls.last.request.content)
        assert availability.call_count == create.call_count == 1
        assert wire["transactionId"] == job
        assert wire["start"] == {"dateTime": start.replace(tzinfo=None).isoformat(), "timeZone": "UTC"}
        invited = [{"emailAddress": {"address": recipient}, "type": "required"}] if outcome != "private" else []
        assert wire.get("attendees", []) == invited
        status = owner.post(route + "status", headers=credential, json={**call, "job_id": job}).json()
        assert owner.post(route + "status", headers=credential,
                          json={**call, "conversation_id": "conv_another_receipt", "job_id": job}).status_code == 404
        if outcome in {"uncertain", "different-readback"}:
            assert status["status"] == "uncertain"
            assert observed.call_count == int(outcome == "different-readback")
            assert decide(owner, job, "reconcile").status_code == 409
        else:
            assert status["status"] == "done" and observed.call_count == 1
            assert status["result"]["appointment"] == {"id": "reviewed-event", "status": "created"}


def test_voice_quote_reviews_exact_documents_before_owner_cancels_without_mail(dbfx):
    factory, pg_url = dbfx
    if not pg_url:
        pytest.skip("Requires disposable PostgreSQL.")
    owner, workspace, recipe, _ = setup(dbfx)
    outsider = account("outside-voice-quotation@example.com")
    make_published(factory, recipe, workspace)
    identity = {"agent_id": "agent-one", "conversation_id": "conv_owner_quote_review"}
    credential = {"X-VOZ-Tool-Key": "voice-test"}
    base = f"/agent-tools/{workspace}/commercial/"
    payload = {**identity, **{key: value for key, value in QUOTE.items() if key != "kind"}}

    with respx.mock(assert_all_mocked=True, assert_all_called=False) as upstream:
        prices, _ = graph_files(upstream)
        uploaded = {}

        def persist(request):
            filename = request.url.path.rsplit("/", 2)[1].removesuffix(":")
            ext = filename.rsplit(".", 1)[1]
            uploaded[ext] = request.content
            return httpx.Response(201, json={"id": "fixture-" + ext, "name": filename,
                                            "parentReference": {"id": "target", "driveId": "d"}})

        files = upstream.put(url__regex=rf"{GRAPH}/drives/d/items/target:/VOZ-.*:/content").mock(side_effect=persist)

        def readback(request):
            return httpx.Response(200, content=PDF if request.url.params.get("format") == "pdf" else uploaded["docx"])

        upstream.get(GRAPH + "/drives/d/items/fixture-docx/content").mock(side_effect=readback)
        mail = upstream.post(GRAPH + "/me/sendMail")
        proposed = owner.post(base + "quote", headers=credential, json=payload)
        assert proposed.status_code == 202
        job = proposed.json()["job_id"]
        assert owner.post(base + "quote", headers=credential, json=payload).json() == proposed.json()
        assert owner.post(base + "quote", headers=credential,
                          json={**payload, "email": "different-quote@example.com"}).status_code == 409

        async def scenario():
            async with saver_for(dbfx) as saver:
                assert await tick(saver, factory)
                assert get(owner, job)["status"] == "approval"
                assert prices.call_count == 1 and files.call_count == 2 and not mail.called
                status_url = base + "status"
                status = owner.post(status_url, headers=credential, json={**identity, "job_id": job}).json()
                assert status["status"] == "approval" and status["requires_owner_approval"] is True
                assert status["result"]["quote"]["rows"][0]["sku"] == QUOTE["lines"][0]["sku"]
                assert owner.post(status_url, headers=credential, json={
                    **identity, "conversation_id": "conv_other_quote", "job_id": job,
                }).status_code == 404
                approval = f"{API}/jobs/{job}/mail-review"
                assert outsider.get(approval).status_code == 404
                reviewed = owner.get(approval).json()
                assert reviewed["recipient"] == QUOTE["email"]
                assert {file["name"] for file in reviewed["attachments"]} == {f"VOZ-{job}.docx", f"VOZ-{job}.pdf"}
                assert owner.post(f"{API}/jobs/{job}/decision", headers=headers(owner),
                                  json={"decision": "approve"}).status_code == 409
                assert decide(owner, job, "reject").json()["status"] == "cancelled"
                assert not await tick(saver, factory)
                assert not mail.called

        asyncio.run(scenario())
