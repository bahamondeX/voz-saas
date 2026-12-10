"""Durable job state shared by the API and worker."""

import hashlib
import json
import time
from datetime import datetime, timedelta
from uuid import uuid4

from fastapi import HTTPException
from pydantic import TypeAdapter
from sqlalchemy import func, or_, select, update

from .commerce_actions import LIMA
from .commerce_models import Action, RecipeConfig
from .db import (
    CommerceAudit,
    CommerceJob,
    CommercePolicy,
    CommerceRecipe,
    CommerceUsage,
    MicrosoftAccount,
    Workspace,
)
from .microsoft import GraphError, workspace_enabled
from .security import seal, unseal

ACTIONS = TypeAdapter(Action)
ACTIVE = ("queued", "running", "approval", "retry", "connection")
READS = {"price", "stock", "availability", "contact_find"}
RECONCILABLE = {"enviar_correo", "registrar_excel", "meeting_cancel", "guardar_docx", "guardar_pdf"}


def now():
    return int(time.time())


def audit(db, job, event):
    db.add(CommerceAudit(workspace_id=job.workspace_id, job_id=job.id, event=event))


def status(db, job, value, error=None):
    job.status, job.error, job.updated = value, error, now()
    job.lease, job.lease_until = None, 0
    if value not in ACTIVE:
        job.finished = now()
    if value not in ACTIVE and value != "uncertain":
        usage = db.get(CommerceUsage, job.id)
        if usage and usage.status == "reserved":
            if value == "done":
                usage.status = "charged"
            else:
                usage.status = "released"
                db.execute(
                    update(Workspace)
                    .where(Workspace.id == job.workspace_id)
                    .values(balance_cents=Workspace.balance_cents + usage.units)
                )
    audit(db, job, error or value)


def locked_workspace(db, workspace_id):
    return db.scalar(
        select(Workspace)
        .where(Workspace.id == workspace_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


def policy_for(db, workspace_id):
    return db.get(CommercePolicy, workspace_id, populate_existing=True)


def recipe_for(db, workspace_id, recipe_id):
    recipe = db.scalar(
        select(CommerceRecipe).where(
            CommerceRecipe.id == str(recipe_id),
            CommerceRecipe.workspace_id == workspace_id,
        )
    )
    if not recipe:
        raise HTTPException(404, "Versión de receta no encontrada.")
    return recipe


def require_context(db, workspace_id, recipe, agent=None):
    work = db.get(Workspace, workspace_id, populate_existing=True)
    policy = policy_for(db, workspace_id)
    account = db.get(MicrosoftAccount, recipe.account_id, populate_existing=True)
    if not workspace_enabled(policy):
        raise GraphError("conector_desactivado")
    if not work or not account or account.workspace_id != work.id or account.owner_id != work.owner_id:
        raise GraphError("recurso_no_autorizado")
    if account.status != "connected" or not account.tokens:
        raise GraphError("reconectar")
    if agent and (
        not policy or not work.purchase_enabled or agent != work.agent_id or policy.agent_id != agent
    ):
        raise GraphError("agente_no_autorizado")
    return work, policy


def appointment_target(db, workspace_id, recipe, cfg, appointment_id, *, voice=None):
    original = db.scalar(select(CommerceJob).where(
        CommerceJob.id == str(appointment_id), CommerceJob.workspace_id == workspace_id,
    ).execution_options(populate_existing=True))
    if (not original or original.kind != "meeting_create" or original.status != "done"
            or (voice is not None and (original.agent_id, original.call_id) != voice)):
        raise GraphError("cita_no_autorizada")
    previous = recipe_for(db, workspace_id, original.recipe_id)
    previous_agenda = RecipeConfig.model_validate_json(previous.config).agenda
    appointment = unseal(original.result).get("appointment", {}).get("id")
    if (not appointment or not cfg.agenda or not previous_agenda or previous.account_id != recipe.account_id
            or previous_agenda.calendar != cfg.agenda.calendar):
        raise GraphError("cita_no_autorizada")
    return appointment


def reviewed_voice_appointment(db, job, recipe, cfg, action, payload, *, policy):
    if not policy or policy.published_id != recipe.id or action.kind not in cfg.voice_tools:
        raise GraphError("receta_no_publicada")
    target = appointment_target(db, job.workspace_id, recipe, cfg, action.appointment_id,
                                voice=(job.agent_id, job.call_id))
    if target != payload.get("appointmentTarget"):
        raise GraphError("cita_no_autorizada")
    return target


def enqueue(db, workspace_id, recipe, action, key, *, test=False, agent=None, call=None):
    work = locked_workspace(db, workspace_id)
    work, policy = require_context(db, workspace_id, recipe, agent)
    payload = {"action": action.model_dump(mode="json"), "test": test}
    if action.kind == "mail":
        payload["action"]["formats"] = sorted(action.formats)
    hashed = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    existing = db.scalar(
        select(CommerceJob).where(
            CommerceJob.workspace_id == workspace_id,
            CommerceJob.request_key == key,
        )
    )
    if existing:
        if existing.input_hash != hashed or existing.recipe_id != recipe.id:
            raise HTTPException(409, "Esta solicitud ya tiene otros datos. Revisa la ejecución existente.")
        return existing
    if agent and policy.published_id != recipe.id:
        raise GraphError("receta_no_publicada")
    if not test and recipe.status != "published":
        raise GraphError("receta_no_publicada")
    day = int(datetime.now(LIMA).replace(hour=0, minute=0, second=0, microsecond=0).timestamp())
    count = db.scalar(
        select(func.count())
        .select_from(CommerceJob)
        .where(
            CommerceJob.workspace_id == workspace_id,
            CommerceJob.created >= day,
        )
    )
    if count >= (policy.daily_limit if policy else 40):
        raise HTTPException(429, "Tu espacio alcanzó su límite diario de ejecuciones.")
    if agent and work.balance_cents <= 0:
        raise HTTPException(402, "Saldo agotado. El asistente puede tomar un mensaje.")
    cfg = RecipeConfig.model_validate_json(recipe.config)
    if action.kind == "mail":
        original = by_job(db, workspace_id, str(action.document_job))
        source = recipe_for(db, workspace_id, original.recipe_id)
        documents = unseal(original.result)
        if (
            source.account_id != recipe.account_id
            or (agent and (original.agent_id, original.call_id) != (agent, call))
            or original.kind != "quote"
            or unseal(original.input)["test"]
            or any(not documents.get("generated_" + ext) for ext in action.formats)
        ):
            raise GraphError("adjuntos_no_autorizados")
    if agent and action.kind in {"meeting_update", "meeting_cancel"}:
        payload["appointmentTarget"] = appointment_target(
            db, workspace_id, recipe, cfg, action.appointment_id, voice=(agent, call),
        )
    auto = not agent and can_book_automatically(cfg, action)
    needs_approval = action.kind not in READS | {"quote"} and not test and not auto
    job = CommerceJob(
        id=str(uuid4()),
        workspace_id=workspace_id,
        recipe_id=recipe.id,
        request_key=key,
        input_hash=hashed,
        kind=action.kind,
        input=seal(payload),
        result=seal({}),
        status="approval" if needs_approval else "queued",
        agent_id=agent,
        call_id=call,
        expires=now() + int(timedelta(days=2).total_seconds()),
    )
    db.add(job)
    db.flush()
    if policy and policy.premium_units and not test and action.kind not in READS:
        if work.balance_cents < policy.premium_units:
            raise HTTPException(402, "Saldo insuficiente para preparar esta acción.")
        work.balance_cents -= policy.premium_units
        db.add(
            CommerceUsage(workspace_id=workspace_id, job_id=job.id, call_id=call, units=policy.premium_units)
        )
        audit(db, job, "saldo_reservado")
    audit(db, job, job.status)
    db.commit()
    return job


def can_book_automatically(cfg, action):
    return (
        action.kind == "meeting_create"
        and cfg.agenda
        and str(action.email).lower() in {str(email).lower() for email in cfg.agenda.preauthorized}
    )


def claim(db):
    stamp = now()
    q = (
        select(CommerceJob)
        .where(
            or_(
                (CommerceJob.status.in_(("queued", "retry")) & (CommerceJob.next_at <= stamp)),
                ((CommerceJob.status == "running") & (CommerceJob.lease_until <= stamp)),
                (CommerceJob.status.in_(("approval", "connection")) & (CommerceJob.expires <= stamp)),
            )
        )
        .order_by(CommerceJob.next_at, CommerceJob.created)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    job = db.scalar(q)
    if not job:
        db.rollback()
        return None
    if job.expires <= stamp:
        work = db.scalar(
            select(Workspace.id).where(Workspace.id == job.workspace_id).with_for_update(skip_locked=True)
        )
        if not work:
            db.rollback()
            return None
        status(db, job, "uncertain" if job.effect else "expired", "plazo_vencido")
        db.commit()
        return None
    job.status, job.lease, job.lease_until = "running", str(uuid4()), stamp + 180
    job.updated = stamp
    db.commit()
    return job.id, job.lease, job.workspace_id


def by_job(db, workspace_id, job_id, *, lock=False):
    q = select(CommerceJob).where(CommerceJob.id == job_id, CommerceJob.workspace_id == workspace_id)
    if lock:
        q = q.with_for_update().execution_options(populate_existing=True)
    job = db.scalar(q)
    if not job:
        raise HTTPException(404, "Ejecución no encontrada.")
    return job


def public_job(job):
    result = unseal(job.result)
    payload = unseal(job.input)
    return {
        "id": job.id,
        "recipe_id": job.recipe_id,
        "kind": job.kind,
        "status": job.status,
        "error": job.error,
        "created": job.created,
        "duration": (job.finished or now()) - job.created,
        "test": payload["test"],
        "action": payload["action"],
        **({"meetingReviewRequired": True} if job.agent_id and job.kind == "meeting_create" else {}),
        "result": result,
        "has_docx": bool(result.get("generated_docx")),
        "has_pdf": bool(result.get("generated_pdf")),
        "reconcilable": job.effect in RECONCILABLE and job.expires > now(),
    }
