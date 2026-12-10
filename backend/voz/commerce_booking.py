"""Owner approval of a voice booking and its optional Outlook invitation."""

import json

from cryptography.fernet import InvalidToken

from .commerce_actions import check_booking, times
from .commerce_models import RecipeConfig
from .commerce_queue import ACTIONS, now, require_context
from .db import Operation
from .microsoft import GraphError, current_tokens, get_account
from .security import digest, seal, unseal

KIND = "commerce-voice-booking-approval"


def binding(db, job, recipe, actor):
    work, policy = require_context(db, job.workspace_id, recipe, job.agent_id)
    cfg = RecipeConfig.model_validate_json(recipe.config)
    account = get_account(db, work.id, recipe.account_id, lock=True)
    current_tokens(account, ("Calendars.ReadWrite",))
    if (job.kind != "meeting_create" or not job.agent_id or not job.call_id or work.owner_id != actor
            or not policy or policy.published_id != recipe.id or "meeting_create" not in cfg.voice_tools or not cfg.agenda):
        raise GraphError("aprobacion_requerida")
    payload = unseal(job.input)
    if payload["test"]:
        raise GraphError("aprobacion_requerida")
    action = ACTIONS.validate_python(payload["action"])
    if action.kind != "meeting_create":
        raise GraphError("aprobacion_requerida")
    check_booking(cfg.agenda, action.start, action.end)
    proof = {"kind": KIND, "job": job.id, "actor": actor, "workspace": work.id, "agent": job.agent_id,
             "call": job.call_id, "account": account.id, "tenant": account.tenant_id, "object": account.object_id,
             "action": digest(job.input), "recipe": digest(recipe.config), "credential": digest(account.tokens)}
    return proof, action, cfg.agenda.calendar


def review_booking(db, job, recipe, actor):
    base, action, calendar = binding(db, job, recipe, actor)
    expires = min(job.expires, now() + 180)
    return {"title": action.title, "recipient": str(action.email), "start": action.start.isoformat(),
            "end": action.end.isoformat(), "calendar": calendar,
            "bookProof": seal({**base, "expires": expires, "invite": False}),
            "inviteProof": seal({**base, "expires": expires, "invite": True})}


def authorize_booking(db, job, recipe, actor, proof):
    expected, _, _ = binding(db, job, recipe, actor)
    try:
        plan = unseal(proof) if proof else {}
        expires, invite = plan.pop("expires"), plan.pop("invite")
        if plan == expected and type(invite) is bool and now() < expires <= job.expires:
            db.add(Operation(id=f"{KIND}:{job.id}", workspace_id=job.workspace_id, kind=KIND,
                             status="approved", expires=expires, data=json.dumps({"binding": expected, "invite": invite})))
            return
    except (InvalidToken, AttributeError, TypeError, ValueError, KeyError):
        pass
    raise GraphError("aprobacion_requerida")


def approved_booking(db, job, recipe):
    expected, action, _ = binding(db, job, recipe, job.approved_by)
    row = db.get(Operation, f"{KIND}:{job.id}", populate_existing=True)
    if not row or row.kind != KIND or row.workspace_id != job.workspace_id or row.expires <= now():
        raise GraphError("aprobacion_requerida")
    approval = json.loads(row.data)
    if approval["binding"] != expected:
        raise GraphError("aprobacion_requerida")
    return {
        **times(action.start, action.end),
        "subject": action.title,
        "transactionId": job.id,
        **({"attendees": [{"emailAddress": {"address": str(action.email)}, "type": "required"}]}
           if approval["invite"] else {}),
    }
