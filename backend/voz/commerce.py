"""Owner controls for Microsoft tools, recipe versions and executions."""

import base64
import json
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session as DB

from . import commerce_actions as service
from .commerce_booking import authorize_booking, review_booking
from .commerce_mail import authorize_mail, review_ticket
from .commerce_models import JobRequest, RecipeConfig, ResourceId
from .commerce_queue import (
    ACTIONS,
    ACTIVE,
    RECONCILABLE,
    audit,
    by_job,
    enqueue,
    locked_workspace,
    now,
    policy_for,
    public_job,
    recipe_for,
    require_context,
    reviewed_voice_appointment,
    status,
)
from .db import CommerceAudit, CommerceDocument, CommerceJob, CommerceRecipe, MicrosoftAccount, get_db
from .microsoft import (
    CAPABILITIES,
    PERSONAL,
    Graph,
    GraphError,
    access_token,
    can,
    enabled,
    get_account,
    item_path,
    workspace_enabled,
)
from .security import current_user, throttle, unseal, workspace_for

router = APIRouter(prefix="/api/v1/commerce")


def failure(exc):
    message = {
        "reconectar": "Conecta de nuevo la cuenta Microsoft.",
        "permiso_faltante": "Autoriza el permiso requerido en la cuenta Microsoft.",
        "conector_desactivado": "Las herramientas comerciales están desactivadas en este espacio.",
        "graph_permiso": "Microsoft no permitió el acceso. Revisa los permisos, el recurso y la licencia.",
        "personal_excel": "Excel en vivo requiere una cuenta de trabajo o escuela. Importa precios con fecha.",
    }.get(exc.code, exc.code.replace("_", " ").capitalize() + ".")
    return HTTPException(429 if exc.retry else 409, message)


def public_account(row):
    return {
        "id": row.id,
        "label": row.label,
        "tenant_id": row.tenant_id,
        "status": row.status,
        "personal": row.tenant_id == PERSONAL,
        "capabilities": [key for key, scopes in CAPABILITIES.items() if can(row, *scopes)],
    }


@router.get("")
def overview(user=Depends(current_user), db: DB = Depends(get_db)):
    workspace = workspace_for(db, user)
    policy = policy_for(db, workspace.id)
    accounts = db.scalars(select(MicrosoftAccount).where(MicrosoftAccount.workspace_id == workspace.id))
    recipes = db.scalars(
        select(CommerceRecipe)
        .where(CommerceRecipe.workspace_id == workspace.id)
        .order_by(CommerceRecipe.created.desc(), CommerceRecipe.id.desc())
        .limit(50)
    )
    return {
        "enabled": workspace_enabled(policy),
        "blocked_reason": "platform_configuration" if not enabled() else (None if workspace_enabled(policy) else "pilot_disabled"),
        "accounts": [public_account(row) for row in accounts],
        "recipes": [
            {
                "id": row.id,
                "account_id": row.account_id,
                "created": row.created,
                "status": row.status,
                "config": RecipeConfig.model_validate_json(row.config),
            }
            for row in recipes
        ],
        "active_recipe": policy.published_id if policy and policy.agent_id == workspace.agent_id else None,
        "agent_ready": bool(workspace.agent_id and workspace.purchase_enabled),
    }


@router.get("/starter-kit")
def starter_kit(user=Depends(current_user)):
    from .commerce_starter import starter_kit as build

    return Response(build(), media_type="application/zip", headers={
        "Content-Disposition": 'attachment; filename="VOZ-ejemplos-comerciales.zip"',
        "Cache-Control": "private, no-store",
    })


@router.delete("/accounts/{account_id}")
def revoke(account_id: UUID, user=Depends(current_user), db: DB = Depends(get_db)):
    workspace = locked_workspace(db, workspace_for(db, user).id)
    account = get_account(db, workspace.id, str(account_id), lock=True)
    account.tokens, account.status, account.scopes = None, "disconnected", ""
    jobs = db.scalars(
        select(CommerceJob)
        .join(CommerceRecipe, CommerceRecipe.id == CommerceJob.recipe_id)
        .where(
            CommerceJob.workspace_id == workspace.id,
            CommerceRecipe.account_id == account.id,
            CommerceJob.status.in_(ACTIVE),
            CommerceJob.status != "running",
        )
        .with_for_update(of=CommerceJob)
    )
    for job in jobs:
        status(db, job, "uncertain" if job.effect else "cancelled", "cuenta_desconectada")
    db.commit()
    return {"ok": True}


@router.get("/accounts/{account_id}/resources")
async def resources(
    account_id: UUID,
    kind: Literal["calendars", "drive", "items", "tables", "columns"],
    drive: ResourceId | None = None,
    item: ResourceId | None = None,
    table: ResourceId | None = None,
    user=Depends(current_user),
    db: DB = Depends(get_db),
):
    workspace = workspace_for(db, user)
    policy = policy_for(db, workspace.id)
    if not workspace_enabled(policy):
        raise HTTPException(403, "Herramientas comerciales desactivadas.")
    throttle(db, "commerce-resources:" + workspace.id, 120, 3600)
    account = get_account(db, workspace.id, str(account_id))
    try:
        permission = "Calendars.ReadBasic" if kind == "calendars" else "Files.ReadWrite"
        graph = Graph(await access_token(db, workspace.id, account.id, permission))
        if kind == "calendars":
            rows = await graph.collection("/me/calendars", {"$select": "id,name,canEdit"}, pin_resource=True)
            writable = can(account, "Calendars.ReadWrite")
            return {"items": [{"id": r["id"], "name": r["name"],
                               "writable": writable and r.get("canEdit") is True} for r in rows]}
        if kind == "drive":
            row = await graph.request("GET", "/me/drive", params={"$select": "id,name,driveType"})
            return {"drive": row["id"], "name": row.get("name"), "type": row.get("driveType")}
        if not drive:
            raise HTTPException(422, "Selecciona una unidad.")
        if kind == "items":
            from .microsoft import segment

            path = item_path(drive, item) if item else f"/drives/{segment(drive)}/root"
            rows = await graph.collection(
                path + "/children", {"$select": "id,name,folder,file"}, max_items=250, pin_resource=True
            )
            return {"items": [{"id": r["id"], "name": r["name"], "folder": "folder" in r} for r in rows]}
        if account.tenant_id == PERSONAL:
            raise GraphError("personal_excel")
        if not item:
            raise HTTPException(422, "Selecciona un libro.")
        if kind == "tables":
            rows = await graph.collection(item_path(drive, item) + "/workbook/tables", pin_resource=True)
            return {"items": [{"id": r["id"], "name": r["name"]} for r in rows]}
        if not table:
            raise HTTPException(422, "Selecciona una tabla.")
        from types import SimpleNamespace

        resource = SimpleNamespace(drive=drive, item=item, table=table)
        header = await graph.request("GET", service.table(resource) + "/headerRowRange", limit=64_000)
        values = header.get("values") if isinstance(header, dict) else None
        if not isinstance(values, list) or len(values) != 1 or not isinstance(values[0], list):
            raise GraphError("columnas_invalidas")
        labels = values[0]
        if (not 1 <= len(labels) <= 50 or any(not isinstance(label, str) or not label.strip() for label in labels)
                or len(set(labels)) != len(labels)):
            raise GraphError("columnas_invalidas")
        return {"columns": labels}
    except GraphError as exc:
        raise failure(exc) from exc


@router.post("/recipes", status_code=201)
def save_recipe(cfg: RecipeConfig, user=Depends(current_user), db: DB = Depends(get_db)):
    workspace = workspace_for(db, user)
    get_account(db, workspace.id, str(cfg.account_id))
    policy = policy_for(db, workspace.id)
    if not workspace_enabled(policy):
        raise HTTPException(403, "Las herramientas comerciales están desactivadas.")
    throttle(db, "commerce-recipes:" + workspace.id, 40, 3600)
    row = CommerceRecipe(
        workspace_id=workspace.id, account_id=str(cfg.account_id), config=cfg.model_dump_json()
    )
    db.add(row)
    db.commit()
    return {"id": row.id}


async def validate_recipe(db, workspace, row):
    cfg = RecipeConfig.model_validate_json(row.config)
    account = get_account(db, workspace.id, row.account_id)
    if (cfg.prices or cfg.leads) and account.tenant_id == PERSONAL:
        raise GraphError("personal_excel")
    graph = Graph(
        await access_token(db, workspace.id, row.account_id, "Files.ReadWrite", "Mail.Send", "Mail.Read")
    )
    await graph.request("GET", "/me/mailFolders/sentitems", params={"$select": "id"})
    folder = await graph.request("GET", service.item(cfg.folder), params={"$select": "id,folder"})
    if "folder" not in folder:
        raise GraphError("carpeta_no_valida")
    template, proof = await service.template_for(graph, cfg, row.template_hash)
    service.render(template, dict.fromkeys(service.MARKERS, "Prueba VOZ"))
    if cfg.prices:
        await service.excel(
            graph,
            cfg.prices,
            [c for c in (cfg.prices.sku, cfg.prices.price, cfg.prices.stock, cfg.prices.updated) if c],
        )
    if cfg.leads:
        await service.excel(
            graph, cfg.leads, [cfg.leads.key, cfg.leads.name, cfg.leads.email, cfg.leads.reason]
        )
    if cfg.agenda:
        from .microsoft import segment

        calendar_access = (
            "Calendars.ReadWrite"
            if cfg.agenda.preauthorized or bool(cfg.voice_tools & {"meeting_create", "meeting_update", "meeting_cancel"})
            else "Calendars.ReadBasic"
        )
        graph = Graph(await access_token(db, workspace.id, row.account_id, calendar_access))
        data = await graph.request("GET", "/me/calendars/" + segment(cfg.agenda.calendar))
        if calendar_access == "Calendars.ReadWrite" and data.get("canEdit") is not True:
            raise GraphError("calendario_solo_lectura")
    if cfg.contacts != "off":
        contacts_access = "Contacts.ReadWrite" if cfg.contacts == "write" else "Contacts.Read"
        graph = Graph(await access_token(db, workspace.id, row.account_id, contacts_access))
        await graph.request("GET", "/me/contacts", params={"$top": 1, "$select": "id"})
    return proof


@router.post("/recipes/{recipe_id}/publish")
async def publish_recipe(recipe_id: UUID, user=Depends(current_user), db: DB = Depends(get_db)):
    workspace = workspace_for(db, user)
    row = recipe_for(db, workspace.id, recipe_id)
    test = db.scalar(
        select(CommerceJob.result)
        .where(
            CommerceJob.workspace_id == workspace.id,
            CommerceJob.recipe_id == row.id,
            CommerceJob.kind == "quote",
            CommerceJob.status == "done",
        )
        .limit(1)
    )
    if row.status == "draft" and not test:
        raise HTTPException(409, "Completa una prueba de cotización con esta versión antes de publicar.")
    throttle(db, "commerce-publish:" + workspace.id, 20, 3600)
    try:
        require_context(db, workspace.id, row)
        proof = await validate_recipe(db, workspace, row)
        if row.status == "draft" and unseal(test).get("template_fingerprint") != proof:
            raise GraphError("plantilla_modificada")
    except GraphError as exc:
        raise failure(exc) from exc
    workspace = locked_workspace(db, workspace.id)
    try:
        require_context(db, workspace.id, row)
    except GraphError as exc:
        raise failure(exc) from exc
    row.template_hash, row.status = proof, "published"
    db.commit()
    return {"status": row.status}


@router.post("/jobs", status_code=202)
def request_job(body: JobRequest, user=Depends(current_user), db: DB = Depends(get_db)):
    workspace = workspace_for(db, user)
    row = recipe_for(db, workspace.id, body.recipe_id)
    cfg = RecipeConfig.model_validate_json(row.config)
    account = get_account(db, workspace.id, row.account_id)
    try:
        if account.tenant_id == PERSONAL and (cfg.prices or cfg.leads):
            raise GraphError("personal_excel")
        job = enqueue(db, workspace.id, row, body.action, "owner:" + str(body.request_id), test=body.test)
        return public_job(job)
    except GraphError as exc:
        raise failure(exc) from exc


@router.get("/jobs")
def jobs(user=Depends(current_user), db: DB = Depends(get_db)):
    workspace = workspace_for(db, user)
    rows = db.scalars(
        select(CommerceJob)
        .where(CommerceJob.workspace_id == workspace.id)
        .order_by(CommerceJob.created.desc(), CommerceJob.id.desc())
        .limit(30)
    )
    return {"jobs": [public_job(row) for row in rows]}


@router.get("/jobs/{job_id}")
def get_job(job_id: UUID, user=Depends(current_user), db: DB = Depends(get_db)):
    workspace = workspace_for(db, user)
    row = by_job(db, workspace.id, str(job_id))
    history = db.scalars(
        select(CommerceAudit)
        .where(
            CommerceAudit.job_id == row.id,
            CommerceAudit.workspace_id == workspace.id,
        )
        .order_by(CommerceAudit.time)
        .limit(100)
    )
    return {**public_job(row), "history": [{"time": e.time, "event": e.event} for e in history]}


class Decision(BaseModel):
    decision: Literal["approve", "reject", "resume", "reconcile"]
    mailProof: str | None = Field(default=None, max_length=2500)
    meetingProof: str | None = Field(default=None, max_length=3500)


@router.get("/jobs/{job_id}/mail-review")
def review_mail(job_id: UUID, user=Depends(current_user), db: DB = Depends(get_db)):
    workspace = workspace_for(db, user)
    job = by_job(db, workspace.id, str(job_id))
    recipe = recipe_for(db, workspace.id, job.recipe_id)
    if job.status != "approval" or job.kind not in ("quote", "mail") or job.expires <= now():
        raise HTTPException(409, "El correo ya no admite revisión.")
    try:
        require_context(db, workspace.id, recipe, job.agent_id)
        return review_ticket(db, job, recipe, user.id)
    except GraphError as exc:
        raise failure(exc) from exc


@router.get("/jobs/{job_id}/meeting-review")
def review_meeting(job_id: UUID, user=Depends(current_user), db: DB = Depends(get_db)):
    workspace = workspace_for(db, user)
    job = by_job(db, workspace.id, str(job_id))
    recipe = recipe_for(db, workspace.id, job.recipe_id)
    if job.status != "approval" or job.expires <= now():
        raise HTTPException(409, "La cita ya no admite revisión.")
    try:
        return review_booking(db, job, recipe, user.id)
    except GraphError as exc:
        raise failure(exc) from exc


@router.post("/jobs/{job_id}/decision")
def decision(job_id: UUID, body: Decision, user=Depends(current_user), db: DB = Depends(get_db)):
    workspace = locked_workspace(db, workspace_for(db, user).id)
    job = by_job(db, workspace.id, str(job_id), lock=True)
    recipe = recipe_for(db, workspace.id, job.recipe_id)
    if job.expires <= now():
        raise HTTPException(409, "La ejecución venció.")
    if body.decision == "reject" and job.status in ("approval", "connection", "queued"):
        if job.effect:
            raise HTTPException(409, "Revisa el efecto externo antes de cerrar esta ejecución.")
        status(db, job, "cancelled")
    else:
        try:
            _, policy = require_context(db, workspace.id, recipe, job.agent_id)
        except GraphError as exc:
            raise failure(exc) from exc
        if body.decision == "approve" and job.status == "approval" and not job.approved_by:
            if job.kind in ("quote", "mail"):
                try:
                    authorize_mail(db, job, recipe, user.id, body.mailProof)
                except GraphError as exc:
                    raise failure(exc) from exc
            if job.agent_id and job.kind == "meeting_create":
                try:
                    authorize_booking(db, job, recipe, user.id, body.meetingProof)
                except GraphError as exc:
                    raise failure(exc) from exc
            if job.agent_id and job.kind in {"meeting_update", "meeting_cancel"}:
                try:
                    account = db.get(MicrosoftAccount, recipe.account_id, populate_existing=True)
                    if not can(account, "Calendars.ReadWrite"):
                        raise GraphError("permiso_faltante")
                    payload = unseal(job.input)
                    reviewed_voice_appointment(db, job, recipe, RecipeConfig.model_validate_json(recipe.config),
                                               ACTIONS.validate_python(payload["action"]), payload, policy=policy)
                except GraphError as exc:
                    raise failure(exc) from exc
            job.approved_by = user.id
            audit(db, job, "aprobada_por_propietario")
        elif body.decision == "resume" and job.status == "connection" and not job.effect:
            pass
        elif body.decision == "reconcile" and job.status == "uncertain" and job.effect in RECONCILABLE:
            job.finished = None
        else:
            raise HTTPException(409, "Esta ejecución no admite esa decisión.")
        job.next_at, job.attempts = 0, 0
        status(db, job, "queued")
    db.commit()
    return public_job(job)


@router.get("/jobs/{job_id}/document")
def document(
    job_id: UUID,
    format: Literal["docx", "pdf"] = Query(),
    user=Depends(current_user),
    db: DB = Depends(get_db),
):
    workspace = workspace_for(db, user)
    job = by_job(db, workspace.id, str(job_id))
    row = db.get(CommerceDocument, (job.id, format))
    if not row or row.workspace_id != workspace.id:
        raise HTTPException(404, "Documento no encontrado.")
    return Response(
        base64.b64decode(unseal(row.content)["data"]),
        media_type=service.DOCX if format == "docx" else service.PDF,
        headers={"Content-Disposition": f'attachment; filename="VOZ-{job.id}.{format}"'},
    )


def pinned_tool(db, workspace):
    if not enabled():
        return []
    policy = policy_for(db, workspace.id)
    if (
        policy
        and policy.enabled
        and enabled()
        and policy.agent_id == workspace.agent_id
        and policy.published_id
    ):
        recipe = recipe_for(db, workspace.id, policy.published_id)
        names = RecipeConfig.model_validate_json(recipe.config).voice_tools | {"status"}
        return [v for k, v in json.loads(policy.tool_ids or "{}").items() if k in names]
    return []


@router.post("/recipes/{recipe_id}/activate")
async def activate(recipe_id: UUID, user=Depends(current_user), db: DB = Depends(get_db)):
    from .commerce_voice import activate_agent

    workspace = workspace_for(db, user)
    recipe = recipe_for(db, workspace.id, recipe_id)
    if not workspace.agent_id or not workspace.purchase_enabled or recipe.status != "published":
        raise HTTPException(409, "Publica la receta y el asistente antes de activarla.")
    try:
        require_context(db, workspace.id, recipe)
    except GraphError as exc:
        raise failure(exc) from exc
    throttle(db, "commerce-activate:" + workspace.id, 10)
    await activate_agent(db, workspace, recipe)
    return {"active_recipe": recipe.id}


@router.delete("/activation")
def deactivate(user=Depends(current_user), db: DB = Depends(get_db)):
    workspace = locked_workspace(db, workspace_for(db, user).id)
    policy = policy_for(db, workspace.id)
    if policy:
        policy.published_id = None
        policy.agent_id = None
        db.commit()
    return {"ok": True}
