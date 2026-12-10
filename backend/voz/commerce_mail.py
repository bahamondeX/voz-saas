"""Exact, expiring owner review of a commercial mail payload."""

import base64
import json
from hashlib import sha256

from cryptography.fernet import InvalidToken

from . import commerce_actions as action
from .commerce_models import RecipeConfig
from .commerce_queue import ACTIONS, now
from .db import CommerceDocument, CommerceJob, MicrosoftAccount, Operation
from .microsoft import GraphError, can
from .security import digest, seal, unseal

KIND = "commerce-mail-approval"


def reviewed_mail(db, job, recipe):
    account = db.get(MicrosoftAccount, recipe.account_id, populate_existing=True)
    if not account or account.workspace_id != job.workspace_id or not account.tokens or account.status != "connected":
        raise GraphError("reconectar")
    payload = unseal(job.input)
    body = ACTIONS.validate_python(payload["action"])
    if payload["test"] or body.kind not in ("mail", "quote"):
        raise GraphError("aprobacion_requerida")
    cfg = RecipeConfig.model_validate_json(recipe.config)
    standalone = body.kind == "mail"
    source = str(body.document_job) if standalone else job.id
    if standalone and job.agent_id:
        original = db.get(CommerceJob, source, populate_existing=True)
        if not original or (original.workspace_id, original.agent_id, original.call_id) != (
            job.workspace_id, job.agent_id, job.call_id
        ):
            raise GraphError("adjuntos_no_autorizados")
    formats = body.formats if standalone else {"docx", "pdf"}
    subject = body.subject if standalone else cfg.mail_subject
    message = {
        "subject": f"{subject} [VOZ-{job.id}]",
        "body": {"contentType": "Text", "content": body.message if standalone else cfg.mail_body},
        "toRecipients": [{"emailAddress": {"address": str(body.email)}}],
        "internetMessageHeaders": [{"name": "x-voz-action", "value": job.id}],
        "attachments": [],
    }
    attachments = []
    for ext in sorted(formats):
        document = db.get(CommerceDocument, (source, ext), populate_existing=True)
        if not document or document.workspace_id != job.workspace_id:
            raise GraphError("documento_no_autorizado")
        encoded = unseal(document.content)["data"]
        raw = base64.b64decode(encoded, validate=True)
        name, mime = f"VOZ-{source}.{ext}", {"docx": action.DOCX, "pdf": action.PDF}[ext]
        attachments.append({"name": name, "mime": mime, "size": len(raw), "sha256": sha256(raw).hexdigest()})
        message["attachments"].append({
            "@odata.type": "#microsoft.graph.fileAttachment",
            "name": name, "contentType": mime, "contentBytes": encoded,
        })
    visible = {"recipient": str(body.email), "subject": message["subject"],
               "body": message["body"]["content"], "attachments": attachments}
    revision = digest(json.dumps({
        "work": job.workspace_id, "job": job.id, "recipe": recipe.id, "recipeRevision": digest(recipe.config),
        "installation": account.id, "tenant": account.tenant_id, "subject": account.object_id,
        "owner": account.owner_id, "source": source, "mail": visible,
    }, sort_keys=True))
    return account, visible, revision, message


def review_ticket(db, job, recipe, actor):
    account, visible, revision, _ = reviewed_mail(db, job, recipe)
    if account.owner_id != actor or not can(account, "Mail.Send", "Mail.Read"):
        raise GraphError("permiso_faltante")
    expires = min(job.expires, now() + 180)
    return {**visible, "proof": seal({"job": job.id, "actor": actor, "revision": revision, "expires": expires})}


def authorize_mail(db, job, recipe, actor, proof):
    account, _, revision, _ = reviewed_mail(db, job, recipe)
    if account.owner_id != actor or not can(account, "Mail.Send", "Mail.Read"):
        raise GraphError("permiso_faltante")
    try:
        plan = unseal(proof) if proof else {}
        expires = plan["expires"]
        if plan["job"] == job.id and plan["actor"] == actor and plan["revision"] == revision and expires > now():
            db.add(Operation(id=approval_key(job), workspace_id=job.workspace_id, kind=KIND,
                             status="approved", expires=expires, data=json.dumps({"actor": actor, "revision": revision})))
            return
    except (InvalidToken, AttributeError, KeyError, TypeError, ValueError):
        pass
    raise GraphError("aprobacion_requerida")


def approval_key(job):
    return "commerce-mail-approval:" + job.id


def approved_message(db, job, recipe):
    row = db.get(Operation, approval_key(job), populate_existing=True)
    account, _, revision, message = reviewed_mail(db, job, recipe)
    binding = {"actor": job.approved_by, "revision": revision}
    if not can(account, *(("Mail.Read",) if job.effect else ("Mail.Send", "Mail.Read"))):
        raise GraphError("permiso_faltante")
    if (not row or row.kind != KIND or row.workspace_id != job.workspace_id
            or json.loads(row.data) != binding or account.owner_id != job.approved_by
            or (not job.effect and row.expires <= now())):
        raise GraphError("aprobacion_requerida")
    return message
