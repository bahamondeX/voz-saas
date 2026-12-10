"""PostgreSQL queue consumer. Run separately from the API."""

import asyncio
import base64
import hashlib
import logging
from contextlib import asynccontextmanager
from datetime import datetime
from decimal import Decimal
from types import SimpleNamespace

from fastapi import HTTPException
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from langsmith import tracing_context
from sqlalchemy import text

from . import commerce_actions as action
from .commerce_booking import approved_booking
from .commerce_mail import approved_message
from .commerce_models import RecipeConfig
from .commerce_queue import (
    ACTIONS,
    RECONCILABLE,
    appointment_target,
    audit,
    by_job,
    can_book_automatically,
    claim,
    locked_workspace,
    now,
    policy_for,
    recipe_for,
    require_context,
    reviewed_voice_appointment,
    status,
)
from .config import settings
from .db import CommerceDocument, Lead, MicrosoftAccount, SessionLocal, engine
from .microsoft import Graph, GraphError, access_token, current_tokens, get_account, segment
from .security import seal, unseal

LOG = logging.getLogger("voz.commerce")
MAX_ATTEMPTS = 5


class LeaseLost(Exception):
    pass


class Runner:
    def __init__(self, db, workspace, job_id, lease):
        self.db, self.workspace, self.id, self.lease = db, workspace, job_id, lease
        job = self.job()
        self.recipe = recipe_for(db, workspace, job.recipe_id)
        self.cfg = RecipeConfig.model_validate_json(self.recipe.config)
        payload = unseal(job.input)
        self.body = ACTIONS.validate_python(payload["action"])
        self.test = payload["test"]
        self.result = unseal(job.result)
        self.db.commit()

    def job(self):
        locked_workspace(self.db, self.workspace)
        job = by_job(self.db, self.workspace, self.id, lock=True)
        if job.lease != self.lease or job.lease_until <= now():
            raise LeaseLost
        return job

    async def graph(self, *permissions):
        job = self.job()
        require_context(self.db, self.workspace, self.recipe, job.agent_id)
        self.db.commit()
        return Graph(await access_token(self.db, self.workspace, self.recipe.account_id, *permissions))

    def save(self, *, clear_effect=False, **results):
        self.result.update(results)
        job = self.job()
        job.result = seal(self.result)
        if clear_effect:
            job.effect = None
        job.attempts = 0
        job.updated = now()
        self.db.commit()

    def save_document(self, extension, raw, **metadata):
        job = self.job()
        self.db.add(
            CommerceDocument(
                workspace_id=self.workspace,
                job_id=self.id,
                format=extension,
                content=seal({"data": base64.b64encode(raw).decode()}),
            )
        )
        self.result.update(metadata)
        self.result["generated_" + extension] = True
        job.result = seal(self.result)
        self.db.commit()

    def document_bytes(self, extension, job_id=None):
        document = self.db.get(CommerceDocument, (job_id or self.id, extension))
        if not document or document.workspace_id != self.workspace:
            raise GraphError("documento_no_autorizado")
        encoded = unseal(document.content)["data"]
        self.db.commit()
        return encoded

    def mark_effect(self, name, *, graph=None):
        job = self.job()
        _, policy = require_context(self.db, self.workspace, self.recipe, job.agent_id)
        reviewed = None
        if job.agent_id and name in {"meeting_create", "meeting_update", "meeting_cancel"}:
            if name == "meeting_create":
                reviewed = approved_booking(self.db, job, self.recipe)
            else:
                reviewed_voice_appointment(
                    self.db, job, self.recipe, self.cfg, self.body, unseal(job.input), policy=policy,
                )
            account = get_account(self.db, self.workspace, self.recipe.account_id, lock=True)
            token = current_tokens(account, ("Calendars.ReadWrite",))["access_token"]
            if graph.headers["Authorization"] != "Bearer " + token:
                raise GraphError("reconectar")
        if job.effect:
            raise GraphError("efecto_incierto", uncertain=True)
        job.effect = name
        audit(self.db, job, name + "_inicio")
        self.db.commit()
        return reviewed

    async def pricing(self, _state):
        if "quote" not in self.result:
            graph = await self.graph("Files.ReadWrite") if self.cfg.prices else None
            prices = await action.catalog(graph, self.cfg, [line.sku for line in self.body.lines])
            quote = action.calculate(self.body.lines, prices, self.cfg)
            if self.cfg.max_quote_total is not None and Decimal(quote["total"]) > self.cfg.max_quote_total:
                raise GraphError("importe_supera_limite_de_receta")
            self.save(quote=quote)
        return {}

    async def store_document(self, graph, extension, content_type):
        cfg = self.cfg
        filename = f"VOZ-{self.id}.{extension}"
        payload = base64.b64decode(self.document_bytes(extension))
        effect = "guardar_" + extension
        pending = self.job().effect
        self.db.commit()
        if pending == effect:
            path = action.item(cfg.folder) + f":/{segment(filename)}:"
            try:
                metadata = await graph.request("GET", path)
            except GraphError as exc:
                if exc.status == 404:
                    raise GraphError("archivo_pendiente_verificacion", retry=15) from exc
                raise
            record = action.file_record(metadata, cfg.folder, filename)
            path = action.item(SimpleNamespace(**record))
            stored = await graph.request("GET", path + "/content", download=True, limit=1_300_000)
            if stored != payload:
                raise GraphError("archivo_no_coincide", uncertain=True)
        else:
            self.mark_effect(effect)
            uploaded = await action.upload(graph, cfg.folder, filename, payload, content_type)
            record = action.file_record(uploaded, cfg.folder, filename)
        self.save(clear_effect=True, **{extension: record})

    async def document(self, _state):
        cfg = self.cfg
        graph = await self.graph("Files.ReadWrite")
        if "generated_docx" not in self.result:
            quote = self.result["quote"]
            template, fingerprint = await action.template_for(graph, cfg, self.recipe.template_hash)
            fields = {
                "cliente": self.body.name,
                "fecha": datetime.fromtimestamp(self.job().created, action.LIMA).date().isoformat(),
                "referencia": f"VOZ-{self.id}",
                "subtotal": f"PEN {quote['subtotal']}",
                "impuesto": f"PEN {quote['tax']}",
                "total": f"PEN {quote['total']}",
                "detalle": "\n".join(
                    f"{row['sku']} × {row['quantity']} | PEN {row['line']}" for row in quote["rows"]
                ),
            }
            self.db.commit()
            docx = action.render(template, fields)
            self.save_document("docx", docx, template_fingerprint=fingerprint)
        if self.test:
            return {}
        if "docx" not in self.result:
            await self.store_document(graph, "docx", action.DOCX)
        if "generated_pdf" not in self.result:
            file = SimpleNamespace(**self.result["docx"])
            raw_docx = await graph.request(
                "GET", action.item(file) + "/content", download=True, limit=1_300_000
            )
            if raw_docx != base64.b64decode(self.document_bytes("docx")):
                raise GraphError("documento_modificado")
            pdf = await action.pdf_for(graph, file)
            self.save_document("pdf", pdf)
        if "pdf" not in self.result:
            await self.store_document(graph, "pdf", action.PDF)
        return {}

    async def approval(self, _state):
        approved = self.job().approved_by
        self.db.commit()
        if not approved:
            interrupt({"type": "owner_approval"})
        return {}

    async def reconcile_mail(self, graph, message):
        rows = await graph.collection(
            "/me/mailFolders/sentitems/messages",
            {
                "$filter": f"subject eq '{action.literal(message['subject'])}'",
                "$select": "id,internetMessageHeaders,toRecipients,ccRecipients,bccRecipients,subject",
                "$top": 10,
            },
        )
        expected = [item["emailAddress"]["address"].casefold() for item in message["toRecipients"]]
        for row in rows:
            headers = {h["name"].lower(): h["value"] for h in row.get("internetMessageHeaders", [])}
            recipients = [r["emailAddress"]["address"].casefold() for r in row.get("toRecipients", [])]
            if (headers.get("x-voz-action") == self.id and recipients == expected
                    and row.get("subject") == message["subject"]
                    and not row.get("ccRecipients") and not row.get("bccRecipients")):
                self.save(clear_effect=True, mail={"status": "confirmed", "reference": self.id})
                return
        raise GraphError("envio_pendiente_verificacion", retry=15)

    async def send(self, _state):
        if "mail" in self.result:
            return {}
        job = self.job()
        pending = job.effect
        approved_message(self.db, job, self.recipe)
        self.db.commit()
        graph = await self.graph(*(("Mail.Read",) if pending else ("Mail.Send", "Mail.Read")))
        job = self.job()
        message = approved_message(self.db, job, self.recipe)
        self.db.commit()
        if not pending:
            self.mark_effect("enviar_correo")
            try:
                await graph.request("POST", "/me/sendMail", payload={"message": message}, write=True)
            except GraphError as exc:
                if not exc.uncertain:
                    raise
        elif pending != "enviar_correo":
            raise GraphError("efecto_incierto", uncertain=True)
        await self.reconcile_mail(graph, message)
        return {}

    async def append_lead(self, name, email, reason, *, key=None):
        if not self.cfg.leads:
            raise GraphError("tabla_de_seguimiento_no_configurada")
        graph = await self.graph("Files.ReadWrite")
        key = key or self.id
        values = await action.lead_row(graph, self.cfg.leads, key, name, email, reason)
        if values is not None:
            self.mark_effect("registrar_excel")
            rows = await graph.request(
                "POST", action.table(self.cfg.leads) + "/rows/add", payload={"values": [values]}, write=True
            )
            if not rows.get("index") and rows.get("index") != 0:
                raise GraphError("registro_no_confirmado", uncertain=True)
        self.save(clear_effect=True, excel={"reference": key})

    async def follow_up(self, _state):
        if self.cfg.leads and "excel" not in self.result:
            await self.append_lead(
                self.body.name, str(self.body.email), self.body.notes or "Cotización enviada"
            )
        job = self.job()
        if "follow_up" not in self.result:
            lead = Lead(
                id=self.id,
                workspace_id=self.workspace,
                name=self.body.name,
                contact=str(self.body.email),
                reason=self.body.notes or "Cotización enviada desde VOZ",
            )
            self.db.add(lead)
            self.result["follow_up"] = {"id": lead.id}
            job.result = seal(self.result)
            self.db.commit()
        return {}

    async def simple(self):
        body, cfg = self.body, self.cfg
        pending = self.job().effect
        self.db.commit()
        if pending and pending not in {"registrar_excel", "meeting_cancel", "enviar_correo"}:
            raise GraphError("efecto_incierto", uncertain=True)
        match body.kind:
            case "mail":
                if self.test:
                    for ext in body.formats:
                        self.document_bytes(ext, str(body.document_job))
                    self.save(preview="Correo y adjuntos listos para revisar")
                else:
                    await self.send({})
            case "price" | "stock":
                graph = await self.graph("Files.ReadWrite") if cfg.prices else None
                found = await action.catalog(graph, cfg, [body.sku], stock=body.kind == "stock")
                self.save(catalog=found[body.sku])
            case "availability" | "meeting_create" | "meeting_update" | "meeting_cancel":
                await self.calendar()
            case "contact_find" | "contact_create":
                await self.contact()
            case "lead":
                if self.test:
                    self.save(preview="Registro de seguimiento pendiente de activación")
                    return
                key = hashlib.sha256(
                    f"{self.workspace}:{str(body.email).lower()}:{body.reason.strip().casefold()}".encode()
                ).hexdigest()[:32]
                await self.append_lead(body.name, str(body.email), body.reason, key=key)

    async def calendar(self):
        body, agenda = self.body, self.cfg.agenda
        if not agenda:
            raise GraphError("agenda_no_configurada")
        writing = body.kind != "availability" and not self.test
        path = f"/me/calendars/{segment(agenda.calendar)}/events"
        appointment = None
        if getattr(body, "appointment_id", None):
            job = self.job()
            if job.agent_id:
                appointment = reviewed_voice_appointment(
                    self.db, job, self.recipe, self.cfg, body, unseal(job.input),
                    policy=policy_for(self.db, self.workspace),
                )
            else:
                appointment = appointment_target(self.db, self.workspace, self.recipe, self.cfg, body.appointment_id)
        if writing and body.kind == "meeting_create":
            job = self.job()
            if job.agent_id:
                approved_booking(self.db, job, self.recipe)
        self.db.commit()
        graph = await self.graph("Calendars.ReadWrite" if writing else "Calendars.ReadBasic")
        if body.kind != "meeting_cancel":
            if body.kind != "availability":
                action.check_booking(agenda, body.start, body.end)
            is_free = await action.free(graph, agenda, body.start, body.end, ignore=appointment)
            if not writing:
                self.save(availability={"available": is_free})
                return
            if not is_free:
                raise GraphError("horario_ocupado")
        if not writing:
            self.save(preview="Cancelación lista para revisar")
            return
        job = self.job()
        voice_creation = bool(job.agent_id and body.kind == "meeting_create")
        if not job.approved_by and (voice_creation or not can_book_automatically(self.cfg, body)):
            raise GraphError("aprobacion_requerida")
        self.db.commit()
        reviewed = self.mark_effect(body.kind, graph=graph) if body.kind != "meeting_cancel" else None
        if body.kind == "meeting_create":
            result = await graph.request(
                "POST",
                path,
                payload=reviewed if reviewed is not None else {
                    **action.times(body.start, body.end),
                    "subject": body.title,
                    "transactionId": self.id,
                    "attendees": [{"emailAddress": {"address": str(body.email)}, "type": "required"}],
                },
                write=True,
            )
            event_id = result.get("id")
            if not isinstance(event_id, str) or not event_id:
                raise GraphError("cita_no_confirmada", uncertain=True)
            if reviewed is not None:
                event = await graph.request(
                    "GET", path + "/" + segment(event_id),
                    params={"$select": "id,subject,start,end,attendees,transactionId,isCancelled"},
                    headers={"Prefer": 'outlook.timezone="UTC"'},
                )
                actual = [entry.get("emailAddress", {}).get("address", "").lower() for entry in event.get("attendees", [])]
                expected = [entry["emailAddress"]["address"].lower() for entry in reviewed.get("attendees", [])]
                if (event.get("id") != event_id or event.get("isCancelled") is not False or actual != expected
                        or event.get("transactionId") != reviewed["transactionId"] or event.get("subject") != reviewed["subject"]
                        or not action.same_utc_time(event.get("start"), reviewed["start"])
                        or not action.same_utc_time(event.get("end"), reviewed["end"])):
                    raise GraphError("cita_no_confirmada", uncertain=True)
            self.save(clear_effect=True, appointment={"id": event_id, "status": "created"})
        elif body.kind == "meeting_update":
            result = await graph.request(
                "PATCH",
                path + "/" + segment(appointment),
                payload=action.times(body.start, body.end),
                write=True,
            )
            if result.get("id") != appointment:
                raise GraphError("cita_no_confirmada", uncertain=True)
            self.save(clear_effect=True, appointment={"id": appointment, "status": "updated"})
        else:
            event_path = path + "/" + segment(appointment)
            pending = self.job().effect
            self.db.commit()
            if not pending:
                await graph.request("GET", event_path)
                self.mark_effect(body.kind, graph=graph)
                try:
                    await graph.request(
                        "POST",
                        "/me/events/" + segment(appointment) + "/cancel",
                        payload={"comment": "Cita cancelada."},
                        write=True,
                    )
                except GraphError as exc:
                    if not exc.uncertain:
                        raise
            try:
                current = await graph.request("GET", event_path)
            except GraphError as exc:
                if exc.status != 404:
                    raise
            else:
                if not current.get("isCancelled"):
                    raise GraphError("cancelacion_pendiente_verificacion", retry=15)
            self.save(clear_effect=True, appointment={"id": appointment, "status": "cancelled"})

    async def contact(self):
        if self.cfg.contacts == "off":
            raise GraphError("contactos_no_configurados")
        body = self.body
        writing = body.kind == "contact_create" and not self.test
        if writing and (self.cfg.contacts != "write" or not self.job().approved_by):
            raise GraphError("aprobacion_requerida")
        graph = await self.graph("Contacts.ReadWrite" if writing else "Contacts.Read")
        rows = await action.contacts(graph, body.email)
        if rows or not writing:
            self.save(contacts=[{"id": row["id"], "name": row["displayName"]} for row in rows])
            return
        self.mark_effect("crear_contacto")
        result = await graph.request(
            "POST",
            "/me/contacts",
            payload={
                "givenName": body.name,
                "emailAddresses": [{"address": str(body.email), "name": body.name}],
            },
            write=True,
        )
        if not result.get("id"):
            raise GraphError("contacto_no_confirmado", uncertain=True)
        self.save(clear_effect=True, contacts=[{"id": result["id"], "name": body.name}])


def workflow(runner, saver):
    graph = StateGraph(dict)
    for name in ("pricing", "document", "approval", "send", "follow_up"):
        graph.add_node(name, getattr(runner, name))
    graph.add_edge(START, "pricing")
    graph.add_edge("pricing", "document")
    graph.add_conditional_edges("document", lambda _: END if runner.test else "approval", [END, "approval"])
    graph.add_edge("approval", "send")
    graph.add_edge("send", "follow_up")
    graph.add_edge("follow_up", END)
    return graph.compile(checkpointer=saver)


def failed(db, runner, exc):
    db.rollback()
    job = runner.job()
    job.attempts += 1
    pending = job.effect
    if exc.status == 401:
        account = db.get(MicrosoftAccount, runner.recipe.account_id, with_for_update=True)
        if account and account.status == "connected":
            account.status = "reauthorize"
            account.tokens = None
    if pending and exc.definitive_write_rejection:
        job.effect = None
        pending = None
    if exc.code == "reconectar" and not pending:
        status(db, job, "connection", exc.code)
    elif (
        exc.retry
        and job.attempts < MAX_ATTEMPTS
        and (not pending or exc.code == "graph_429" or pending in RECONCILABLE)
    ):
        retry_at = now() + min(300, exc.retry * 2 ** (job.attempts - 1))
        status(db, job, "retry", exc.code)
        job.next_at = retry_at
    elif exc.uncertain or pending:
        status(db, job, "uncertain", exc.code)
    else:
        status(db, job, "failed", exc.code)
    db.commit()


async def process(db, job_id, lease, workspace, saver):
    runner = Runner(db, workspace, job_id, lease)
    try:
        async with asyncio.timeout(105):
            if runner.body.kind == "quote":
                graph = workflow(runner, saver)
                config = {"configurable": {"thread_id": f"{workspace}:{job_id}"}}
                with tracing_context(enabled=False):
                    state = await graph.aget_state(config)
                    data = (
                        Command(resume=True)
                        if state.interrupts and runner.job().approved_by
                        else None
                        if state.next or state.values
                        else {"version": 1}
                    )
                    db.commit()
                    result = await graph.ainvoke(data, config, durability="sync")
                job = runner.job()
                status(db, job, "approval" if result.get("__interrupt__") else "done")
            else:
                # A restart after the committed result may occur before finalizing the job.
                if not runner.result:
                    await runner.simple()
                status(db, runner.job(), "done")
            db.commit()
    except HTTPException:
        failed(db, runner, GraphError("recurso_no_autorizado"))
    except GraphError as exc:
        failed(db, runner, exc)
    except TimeoutError:
        failed(db, runner, GraphError("tiempo_agotado", retry=10))
    except LeaseLost:
        db.rollback()
    except Exception as exc:  # noqa: BLE001
        # Log only the exception class. SQL/Graph errors can include customer data.
        LOG.error("Error del worker: %s", type(exc).__name__)
        failed(db, runner, GraphError("error_interno", retry=10))


def checkpointer_url():
    return settings().database_url.replace("postgresql+psycopg://", "postgresql://", 1)


@asynccontextmanager
async def checkpointer():
    if engine.dialect.name != "postgresql":
        raise RuntimeError("El worker de VOZ requiere PostgreSQL.")
    async with AsyncPostgresSaver.from_conn_string(checkpointer_url()) as saver:
        yield saver


async def tick(saver, factory=SessionLocal):
    with factory() as db:
        picked = claim(db)
    if not picked:
        return False
    job, lease, workspace = picked
    with factory() as db:
        if db.bind.dialect.name == "postgresql":
            locked = db.scalar(
                text("SELECT pg_try_advisory_xact_lock(hashtextextended(:workspace, 0))"),
                {"workspace": workspace},
            )
            if not locked:
                row = by_job(db, workspace, job, lock=True)
                if row.lease == lease:
                    status(db, row, "retry")
                    row.next_at = now() + 2
                    db.commit()
                return True
        # Separate session keeps the advisory lock across per-step commits.
        with factory() as work:
            await process(work, job, lease, workspace, saver)
    return True


async def poll(saver, factory=SessionLocal):
    from .microsoft import enabled

    return enabled() and await tick(saver, factory)


async def main():
    async with checkpointer() as saver:
        while True:
            try:
                if await poll(saver):
                    continue
            except Exception as exc:  # noqa: BLE001
                LOG.error("Cola no disponible: %s", type(exc).__name__)
            await asyncio.sleep(2)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(main())
