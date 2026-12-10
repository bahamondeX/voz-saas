"""Owner-reviewed Google Workspace exercises. Every receipt is scoped to a workspace."""

import base64
import hashlib
import json
import re
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from typing import Literal
from urllib.parse import quote, urlencode
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from .actions import (
    GOOGLE_CALENDAR_WRITE,
    Action,
    Approval,
    availability,
    execute_reviewed_action,
    google_calendar_id,
)
from .auth import GOOGLE_IDENTITY_SCOPES, connection_token, workspace_lab_consent, workspace_lab_scopes
from .config import settings
from .db import Connection, Operation, User, Workspace, get_db
from .google_lab_calendar import MAINTENANCE, maintenance
from .google_lab_calendar import source as calendar_source
from .google_lab_gmail import GMAIL, MAIL_TOOLS, fixture_signature, pinned_anchor, run_pinned
from .google_lab_gmail import fixture as mail_fixture
from .google_lab_gmail_mcp import DRAFT_SCOPE, Challenge
from .google_lab_gmail_mcp import draft as mcp_draft
from .google_lab_reads import doc_case, sheet_case
from .providers import remote
from .security import current_user, digest, seal, unseal
from .workspaces import lock_draft, simulated_providers

router = APIRouter(prefix="/api/v1/studio/google-lab")
# The application never requests these scopes here. Inspect the grant at execution.
TOOLS = {
    "availability": ("Calendar", "Consultar horario", "calendar", "calendar.freebusy"),
    "book": ("Calendar", "Reservar sin invitados", "calendar", "calendar.events"),
    "reschedule": ("Calendar", "Reprogramar reserva de prueba", "calendar", "calendar.events"),
    "cleanup": ("Calendar", "Eliminar reserva de prueba", "calendar", "calendar.events"),
    "row": ("Sheets", "Anexar fila", "sheet", "drive.file"),
    "note": ("Docs", "Editar resumen", "doc", "drive.file"),
    "read-doc": ("Docs", "Verificar referencia del documento", "doc", "drive.file"),
    "read-row": ("Sheets", "Verificar fila de recepción", "sheet", "drive.file"),
    "draft": ("Gmail", "Preparar borrador", "recipient", "gmail.compose"),
    "followup": ("Gmail", "Consultar seguimiento", "recipient", "gmail.compose"),
    "mail_thread": ("Gmail", "Buscar y leer hilo de prueba", "recipient", "gmail.readonly"),
    "mail_reply": ("Gmail", "Preparar respuesta sin enviar", "recipient", "gmail.compose"),
    "create": ("Drive", "Crear ficha", "folder", "drive.file"),
    "find": ("Drive", "Buscar fichas", "folder", "drive.file"),
    "tasks-read": ("Tasks", "Consultar lista de tareas", "tasks", "tasks.readonly"),
    "meet-create": ("Meet", "Crear espacio de prueba", "meet", "meetings.space.created"),
    "slide": ("Slides", "Generar diapositiva", "slides", "drive.file"),
}
READS = {"availability", "find", "followup", "read-doc", "read-row", "mail_thread", "tasks-read"}
PREFIX = "https://www.googleapis.com/auth/"
DRIVE = "https://www.googleapis.com/drive/v3/files"
MIME = {"folder": "folder", "doc": "document", "sheet": "spreadsheet", "slides": "presentation"}


class Draft(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    case: str = Field(pattern=r"^LAB-[A-Za-z0-9-]{3,45}$")
    name: str = Field(min_length=1, max_length=80, pattern=r"^[^\r\n]+$")
    service: str = Field(min_length=1, max_length=126, pattern=r"^[^\r\n]+$")
    start: AwareDatetime
    availabilityMinutes: Literal[5, 15] = 15
    mode: Literal["simulation", "real"] = "simulation"
    tools: list[str] = Field(min_length=1, max_length=len(TOOLS))

    @field_validator("start")
    @classmethod
    def future_slot(cls, start):
        now = datetime.now(UTC)
        if start < now or start + timedelta(minutes=15) > now + timedelta(days=90):
            raise ValueError("Elige un horario en los próximos 90 días.")
        return start

    @field_validator("tools")
    @classmethod
    def known_tools(cls, values):
        if len(set(values)) != len(values) or set(values) - TOOLS.keys():
            raise ValueError("Selecciona herramientas del catálogo.")
        return values


class Save(Draft):
    revision: int = Field(ge=0)


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int = Field(ge=1)
    tool: str
    target: str = Field(min_length=1, max_length=512)


class Confirm(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirm: Literal[True]
    googleDecision: Literal["allow_once", "deny"] | None = None


def lab_workspace(db, user, fixture):
    if not (fixture or settings().acceptance_environment or settings().studio_workspace_lab):
        raise HTTPException(404, "Laboratorio no disponible.")
    return lock_draft(db, user)


def config(db, wid):
    row = db.get(Operation, wid + ":google-lab")
    if row:
        return json.loads(row.data)
    start = (datetime.now(UTC) + timedelta(days=1)).replace(minute=0, second=0, microsecond=0)
    draft = Draft(
        case="LAB-" + uuid4().hex[:10],
        name="Elena Prado",
        service="Revisión de bicicleta",
        start=start,
        tools=[tool for tool in TOOLS if tool not in MAINTENANCE],
    )
    return {"revision": 0, "draft": draft.model_dump(mode="json")}


def targets(wid, mode):
    s = settings()
    if mode == "simulation":
        return {key: f"sim-{wid}-{key}" for key in ("calendar", *MIME)} | {
            "recipient": "recepcion@example.test",
            **({"tasks": f"sim-{wid}-tasks"} if s.acceptance_google_tasks_list else {}),
            **({"meet": f"sim-{wid}-meet"} if s.acceptance_google_meet else {}),
        }
    if not s.acceptance_environment or wid != s.acceptance_google_workspace:
        return {}
    return {
        "calendar": s.acceptance_calendar_id,
        "recipient": s.acceptance_gmail_recipient,
        "folder": s.acceptance_google_folder,
        "doc": s.acceptance_google_doc,
        "sheet": s.acceptance_google_sheet,
        "tab": s.acceptance_google_sheet_tab,
        "slides": s.acceptance_google_slides,
        **({"tasks": s.acceptance_google_tasks_list} if s.acceptance_google_tasks_list else {}),
        **({"meet": "account-default"} if s.acceptance_google_meet else {}),
    }


def tool_scope(tool):
    if tool == "mail_reply" and settings().acceptance_gmail_mcp_draft:
        return DRAFT_SCOPE.removeprefix(PREFIX)
    return TOOLS[tool][3]


def grant(db, wid, tool):
    required = PREFIX + tool_scope(tool)
    accepted = {required}
    if (
        settings().acceptance_gmail_readonly or settings().acceptance_gmail_mcp_draft
    ) and required == PREFIX + "gmail.compose":
        raise HTTPException(403, "Gmail está limitado a leer el hilo de prueba.")
    if tool in MAIL_TOOLS:
        if not workspace_lab_consent(settings()) or not settings().acceptance_gmail_thread_consent:
            raise HTTPException(403, "El acceso al hilo no está habilitado en esta copia privada.")
        row = db.scalar(
            select(Connection).where(Connection.workspace_id == wid, Connection.provider == "calendar")
        )
        required_scopes = {PREFIX + "gmail.readonly", required}
        scopes = set(row.scopes.split()) if row else set()
        if not required_scopes <= scopes:
            raise HTTPException(403, "Falta consentimiento específico para el Gmail de laboratorio.")
        if settings().acceptance_gmail_mcp_draft and scopes - GOOGLE_IDENTITY_SCOPES != workspace_lab_scopes(
            settings()
        ):
            raise HTTPException(403, "Falta consentimiento específico para el Gmail de laboratorio.")
        return "calendar"
    if tool in {"book", "availability", *MAINTENANCE}:
        accepted.add(PREFIX + "calendar")
    if tool == "availability":
        accepted.update(PREFIX + s for s in ("calendar.readonly", "calendar.events.freebusy"))
    providers = (
        ("calendar",)
        if tool in {"book", "availability", *MAINTENANCE}
        else (("gmail",) if tool in ("draft", "followup") else ("calendar", "gmail", "google-workspace"))
    )
    if (
        tool in ("draft", "followup")
        and workspace_lab_consent(settings())
        and wid == settings().acceptance_google_workspace
    ):
        providers += ("calendar",)
    for row in db.scalars(
        select(Connection).where(Connection.workspace_id == wid, Connection.provider.in_(providers))
    ):
        if accepted.intersection(row.scopes.split()):
            return row.provider
    raise HTTPException(403, "Falta consentimiento existente para " + TOOLS[tool][3])


def destination(db, wid, mode, tool, *, preview=False):
    if tool not in TOOLS:
        raise HTTPException(422, "Herramienta desconocida.")
    pins = targets(wid, mode)
    key = TOOLS[tool][2]
    if not pins.get(key):
        raise HTTPException(409, "Falta un destino autorizado en este espacio.")
    if mode == "real":
        if settings().acceptance_availability_only and tool != "availability":
            raise HTTPException(403, "Esta copia solo permite consultar disponibilidad.")
        if key == "tasks" and not re.fullmatch(r"[A-Za-z0-9_-]+", pins[key]):
            raise HTTPException(409, "La lista de tareas autorizada es inválida.")
        if key == "calendar":
            google_calendar_id(pins[key])
            if tool in ("book", "reschedule"):
                grant(db, wid, "availability")
            if tool == "book" and not pins.get("recipient"):
                raise HTTPException(409, "Falta el correo de referencia del laboratorio.")
        if key in MIME and (
            not pins["folder"] or not all(re.fullmatch(r"[\w-]+", pins[k]) for k in (key, "folder"))
        ):
            raise HTTPException(409, "La carpeta o el archivo de laboratorio no están fijados.")
        if tool in MAIL_TOOLS:
            fixture_signature(settings(), config(db, wid)["draft"]["case"])
        if tool in ("row", "read-row") and (pins["tab"] is None or pins["tab"] < 0):
            raise HTTPException(409, "Falta identificar la pestaña de registro.")
        preview_only = tool == "mail_reply" and settings().acceptance_gmail_readonly and preview
        grant(db, wid, "mail_thread" if preview_only else tool)
    return pins[key]


def snapshot(db, wid):
    data = config(db, wid)
    mode = data["draft"]["mode"]
    pins = targets(wid, mode)
    cards = []
    for tool, (service, label, key, _) in TOOLS.items():
        try:
            destination(db, wid, mode, tool, preview=True)
            reason = ""
        except HTTPException as exc:
            reason = exc.detail
        cards.append(
            {
                "id": tool,
                "service": service,
                "label": label,
                "target": pins.get(key, ""),
                "scope": tool_scope(tool),
                "blocked": reason,
                "writes": tool not in READS,
            }
        )
    recent = db.scalars(
        select(Operation)
        .where(Operation.workspace_id == wid, Operation.kind == "google-lab-run")
        .order_by(Operation.expires.desc(), Operation.id.desc())
        .limit(40)
    )
    return {
        **data,
        "workspaceId": wid,
        "bound": bool(settings().acceptance_environment and wid == settings().acceptance_google_workspace),
        "cards": cards,
        "history": [
            dict(id=r.id, status=r.status, **json.loads(r.data))
            for r in recent
            if json.loads(r.data)["case"] == data["draft"]["case"]
        ],
    }


@router.get("")
def state(user=Depends(current_user), db: Session = Depends(get_db), fixture=Depends(simulated_providers)):
    return snapshot(db, lab_workspace(db, user, fixture).id)


@router.put("")
def save(
    body: Save,
    user=Depends(current_user),
    db: Session = Depends(get_db),
    fixture=Depends(simulated_providers),
):
    wid = lab_workspace(db, user, fixture).id
    if body.revision != config(db, wid)["revision"]:
        raise HTTPException(409, "El borrador cambió. Carga la versión guardada.")
    key = wid + ":google-lab"
    row = db.get(Operation, key) or Operation(id=key, workspace_id=wid, kind="google-lab-config")
    row.data = json.dumps(
        {"revision": body.revision + 1, "draft": body.model_dump(mode="json", exclude={"revision"})}
    )
    db.add(row)
    db.commit()
    return snapshot(db, wid)


def slot_duration(tool, draft):
    return timedelta(minutes=draft.get("availabilityMinutes", 15) if tool == "availability" else 15)


def describe(tool, draft):
    case, service, name = draft["case"], draft["service"], draft["name"]
    window = datetime.fromisoformat(draft["start"])
    span = f"{window.isoformat()} – {(window + slot_duration(tool, draft)).isoformat()}"
    title = f"{case} · {service}"
    summary = f"{name} solicitó {service}. Referencia {case}."
    return {
        "followup": f"Consultar el borrador de seguimiento · {case}",
        "mail_thread": f"Buscar y verificar el mensaje del hilo autorizado · {case}",
        "mail_reply": f"Guardar una respuesta en el hilo autorizado · {case} · no se envía\n\n{summary}",
        "availability": f"Consultar disponibilidad · {span}",
        "book": f"Reservar {title} · {span} · sin invitados ni notificaciones",
        "reschedule": f"Reprogramar la reserva de {case} a {span} · sin notificaciones",
        "cleanup": f"Eliminar exclusivamente la reserva de prueba de {case} · sin notificaciones",
        "row": f"Anexar fila · {case} | {name} | {service}",
        "read-doc": f"Verificar referencia del documento · {case}",
        "read-row": f"Verificar referencia de la fila · {case}",
        "note": f"Añadir párrafo · {summary}",
        "create": f"Crear documento · {title}",
        "find": f"Buscar por referencia · {case}",
        "tasks-read": f"Consultar lista de tareas autorizada · {case}",
        "meet-create": f"Crear espacio de prueba sin invitados · {case}",
        "slide": f"Añadir diapositiva · {title}\n{summary}",
        "draft": f"Asunto · {title}\n\nHola, {name}. Hemos registrado tu solicitud de {service}. Referencia {case}.",
    }[tool]


def write_prefix(wid, draft, tool):
    token = hashlib.sha256(json.dumps([draft["case"], draft["mode"], tool]).encode()).hexdigest()[:32]
    return wid + ":gl:" + token + ":"


@router.post("/prepare")
def prepare(
    body: Request,
    user=Depends(current_user),
    db: Session = Depends(get_db),
    fixture=Depends(simulated_providers),
):
    wid = lab_workspace(db, user, fixture).id
    cfg = config(db, wid)
    draft = cfg["draft"]
    if body.revision != cfg["revision"] or body.tool not in draft["tools"]:
        raise HTTPException(409, "Revisa la configuración guardada.")
    target = destination(db, wid, draft["mode"], body.tool, preview=True)
    if target != body.target:
        raise HTTPException(403, "Destino ajeno al laboratorio.")
    data = {
        "case": draft["case"],
        "mode": draft["mode"],
        "revision": body.revision,
        "tool": body.tool,
        "target": target,
        "pins": targets(wid, draft["mode"]),
        "change": describe(body.tool, draft),
        "draft": draft,
    }
    if body.tool == "mail_reply":
        data.update(sent=False, deliveryStatus="pending_approval")
        if draft["mode"] == "real" and settings().acceptance_gmail_readonly:
            data["localPreviewOnly"] = True
    if body.tool in MAIL_TOOLS and draft["mode"] == "real":
        if body.tool == "mail_reply" and settings().acceptance_gmail_mcp_draft:
            data["mailTransport"] = "gmail_mcp_draft"
        data["mailFixture"] = fixture_signature(settings(), draft["case"])
        if body.tool == "mail_reply":
            data["change"] = "Asunto · " + settings().acceptance_gmail_subject + "\n" + data["change"]
    if fixture and draft["mode"] == "real":
        data["providerFixture"] = True
    if body.tool in ("row", "read-row") and draft["mode"] == "real":
        data["change"] += f" · pestaña {data['pins']['tab']}"
    # One mutation per case and tool, including retries from another tab.
    prefix = wid + ":gl:" + uuid4().hex + ":" if body.tool in READS else write_prefix(wid, draft, body.tool)
    key = prefix + str(body.revision)
    earlier = db.scalar(
        select(Operation).where(
            Operation.workspace_id == wid,
            Operation.kind == "google-lab-run",
            Operation.id.startswith(prefix),
            Operation.status.in_(("executing", "review", "done", "provider_confirmation", "denied")),
        )
    )
    if earlier:
        prior = json.loads(earlier.data)
        prior_change = (
            prior["change"].split(" · cita original: ", 1)[0] if body.tool in MAINTENANCE else prior["change"]
        )
        if prior_change != data["change"] or prior["pins"] != data["pins"]:
            raise HTTPException(409, "El caso ya tiene una ejecución distinta. Usa otra referencia.")
        return {"id": earlier.id, "status": earlier.status, **prior}
    row = db.get(Operation, key)
    if draft["mode"] == "real" and body.tool in MAINTENANCE:
        data["calendarSource"] = calendar_source(db, wid, data, write_prefix)
        data["change"] += " · cita original: " + data["calendarSource"]["start"]
    if row and row.status != "blocked" and json.loads(row.data) != data:
        raise HTTPException(409, "La propuesta ha cambiado. Guarda una nueva revisión.")
    if not row:
        row = Operation(id=key, workspace_id=wid, kind="google-lab-run")
    row.status = "pending"
    row.data = json.dumps(data)
    row.expires = int(datetime.now(UTC).timestamp()) + 86400
    db.add(row)
    db.commit()
    return {"id": key, "status": "pending", **data}


def simulated(db, wid, data, key):
    tool, case = data["tool"], data["case"]
    rows = db.scalars(
        select(Operation).where(
            Operation.workspace_id == wid, Operation.kind == "google-lab-run", Operation.status == "done"
        )
    )
    previous = [d for row in rows if (d := json.loads(row.data))["mode"] == "simulation"]
    if tool in {"availability", "book", *MAINTENANCE}:
        start = datetime.fromisoformat(data["draft"]["start"])
        booked = {
            d["case"]: datetime.fromisoformat(d["draft"]["start"]) for d in previous if d["tool"] == "book"
        }
        for d in previous:
            if d["tool"] == "reschedule" and d["case"] in booked:
                booked[d["case"]] = datetime.fromisoformat(d["draft"]["start"])
        for d in previous:
            if d["tool"] == "cleanup":
                booked.pop(d["case"], None)
        occupied = any(abs((other - start).total_seconds()) < 900 for other in booked.values())
        if tool == "availability":
            return "Horario ocupado" if occupied else "Horario disponible"
        if tool in MAINTENANCE and case not in booked:
            raise HTTPException(409, "No hay una reserva simulada activa de este caso para cambiar.")
        if tool != "cleanup" and occupied:
            raise HTTPException(409, "El horario ya está ocupado.")
    if tool == "tasks-read":
        return "Lista simulada consultada"
    if tool in MAIL_TOOLS:
        return "Hilo simulado" if tool == "mail_thread" else "Respuesta simulada · no enviada"
    if tool == "followup":
        return (
            "Borrador sin enviar"
            if any(d["case"] == case and d["tool"] == "draft" for d in previous)
            else "Sin borrador confirmado para este caso"
        )
    if tool in ("read-doc", "read-row"):
        source = "note" if tool == "read-doc" else "row"
        exists = any(d["tool"] == source and d["case"] == case for d in previous)
        return ("Referencia verificada" if exists else "Referencia ausente") + " · " + case
    if tool == "find":
        files = [
            d["result"]
            for d in previous
            if d["tool"] == "create" and d["case"] == case and d["target"] == data["target"]
        ]
        return " · ".join(files) or "Sin fichas para esta referencia"
    return (
        {
            "book": "Reserva confirmada",
            "reschedule": "Reprogramación simulada",
            "cleanup": "Limpieza simulada",
            "row": "Fila anexada",
            "note": "Resumen editado",
            "create": "Ficha creada",
            "slide": "Diapositiva creada",
            "meet-create": "Espacio simulado creado",
            "draft": "Borrador sin enviar",
        }[tool]
        + " · "
        + case
        + " · sim-"
        + key[-8:]
    )


async def check_file(file_id, kind, folder, headers):
    meta = await remote(
        "GET",
        DRIVE + "/" + quote(file_id, safe="") + "?fields=id,parents,shared,mimeType,trashed",
        headers=headers,
    )
    if (
        meta.get("id") != file_id
        or meta.get("shared") is not False
        or meta.get("trashed") is not False
        or meta.get("mimeType") != "application/vnd.google-apps." + MIME[kind]
        or (kind != "folder" and meta.get("parents") != [folder])
    ):
        raise HTTPException(403, "Cambió la carpeta, el tipo o la privacidad del recurso.")


def slide_objects(key):
    suffix = hashlib.sha256(key.encode()).hexdigest()[:32]
    return "slide_" + suffix, "text_" + suffix


def slide_content(data):
    return data["case"] + " · " + data["draft"]["service"] + "\n" + data["change"].split("\n", 1)[1]


async def verify_slide(data, key, headers):
    slide_id, box_id = slide_objects(key)
    target = data["target"]
    page = await remote("GET", f"https://slides.googleapis.com/v1/presentations/{target}/pages/{slide_id}",
                        headers=headers)
    elements = [item for item in page.get("pageElements", []) if item.get("objectId") == box_id]
    if page.get("objectId") != slide_id or len(elements) != 1:
        raise ValueError("La relectura no identificó la diapositiva y el cuadro exactos")
    runs = elements[0].get("shape", {}).get("text", {}).get("textElements", [])
    text = "".join(run.get("textRun", {}).get("content", "") for run in runs)
    expected = slide_content(data)
    if text not in (expected, expected + "\n"):
        raise ValueError("La relectura no confirmó el texto de la diapositiva")
    return slide_id


async def real(db, wid, data, key):
    tool, pins, draft = data["tool"], data["pins"], data["draft"]
    target = data["target"]
    title = draft["case"] + " · " + draft["service"]
    if tool in ("availability", "book"):
        start = datetime.fromisoformat(draft["start"])
        a = Action(
            action="availability" if tool in READS else "meeting",
            provider="calendar",
            start=start,
            end=start + slot_duration(tool, draft),
            title=title,
            email=pins["recipient"] if tool == "book" else None,
            calendarId=target,
        )
        if tool == "availability":
            return (
                "Horario disponible"
                if (await availability(db, db.get(Workspace, wid), a))["available"]
                else "Horario ocupado"
            )
        # Use the existing claim and deterministic Calendar event ID.
        action_id = key + ":book"
        db.add(
            Operation(
                id=action_id,
                workspace_id=wid,
                kind="google-lab-booking",
                status="approval",
                expires=int(datetime.now(UTC).timestamp()) + 600,
                data=a.model_dump_json(),
            )
        )
        db.commit()
        confirmation = await execute_reviewed_action(
            action_id,
            Approval(confirm=True, calendarInvite=False),
            db.get(User, db.get(Workspace, wid).owner_id),
            db,
            kind="google-lab-booking",
        )
        data["calendarEventId"] = confirmation["eventId"]
        return "Evento · " + confirmation["eventId"]
    exact_scopes = (
        workspace_lab_scopes(settings())
        if tool in MAIL_TOOLS and settings().acceptance_gmail_mcp_draft
        else None
    )
    required_scope = GOOGLE_CALENDAR_WRITE if tool in MAINTENANCE | {"book"} else {
        "mail_thread": {PREFIX + "gmail.readonly"},
        "mail_reply": {PREFIX + tool_scope(tool)},
        "slide": {PREFIX + "drive.file"},
        "create": {PREFIX + "drive.file"},
        "meet-create": {PREFIX + "meetings.space.created"},
        "draft": {PREFIX + "gmail.compose"},
        "followup": {PREFIX + "gmail.compose"},
    }.get(tool)
    provider = grant(db, wid, tool)
    token = await connection_token(
        db, wid, provider, exact_scopes=exact_scopes, any_scope=required_scope,
    )
    headers = {"Authorization": "Bearer " + token}
    if tool in {"draft", "followup"}:
        connection = db.scalar(select(Connection).where(Connection.workspace_id == wid, Connection.provider == provider))
        mailbox_revision = digest(f"{connection.id}/{connection.tokens}")
    if tool == "tasks-read":
        result = await remote(
            "GET",
            f"https://tasks.googleapis.com/tasks/v1/lists/{target}/tasks?maxResults=100",
            headers=headers,
        )
        items = result.get("items", [])
        if not items or not items[0].get("id"):
            raise ValueError("Falta una tarea de prueba en la lista autorizada")
        return "Tarea de la lista verificada · " + items[0]["id"]
    if tool == "meet-create":
        endpoint = "https://meet.googleapis.com/v2/spaces"
        # Personal accounts can create spaces but cannot override their access policy.
        space = await remote("POST", endpoint, headers=headers, payload={})
        name, link = space.get("name", ""), space.get("meetingUri", "")
        if not re.fullmatch(r"spaces/[A-Za-z0-9_-]+", name) or not re.fullmatch(
            r"https://meet\.google\.com/[a-z]{3}-[a-z]{4}-[a-z]{3}", link
        ):
            raise ValueError("Falta el enlace del espacio de Meet")
        confirmed = await remote("GET", f"{endpoint}/{name.removeprefix('spaces/')}", headers=headers)
        if confirmed.get("name") != name or confirmed.get("meetingUri") != link:
            raise ValueError("La relectura no confirmó el enlace de Meet")
        return "Espacio y enlace verificados · " + link
    if tool in MAINTENANCE:
        return await maintenance(db, wid, data, key, headers)
    if tool in MAIL_TOOLS:
        return await run_pinned(settings(), tool, data, headers)
    if tool == "draft":
        msg = EmailMessage()
        msg["To"], msg["Subject"] = target, title
        msg.set_content(data["change"].split("\n\n", 1)[1])
        receipt = await remote(
            "POST",
            "https://gmail.googleapis.com/gmail/v1/users/me/drafts",
            headers=headers,
            payload={"message": {"raw": base64.urlsafe_b64encode(msg.as_bytes()).decode()}},
        )
        if not isinstance(receipt.get("id"), str) or not receipt["id"]:
            raise ValueError("Gmail no confirmó el borrador")
        data["draftId"] = receipt["id"]
        db.add(Operation(id=key + ":mailbox", workspace_id=wid, kind="google-lab-mailbox",
                         status="done", data=mailbox_revision))
        return "Borrador sin enviar · " + data["draftId"]
    if tool == "followup":
        prefix = write_prefix(wid, draft, "draft")
        row = db.scalar(
            select(Operation).where(
                Operation.workspace_id == wid,
                Operation.kind == "google-lab-run",
                Operation.id.startswith(prefix),
                Operation.status.in_(("done", "executing", "review")),
            )
        )
        if not row:
            return "Sin borrador confirmado para este caso"
        prior = json.loads(row.data)
        if row.status != "done" or not prior.get("draftId") or prior["target"] != target:
            return "Creación sin verificar. Revisa el seguimiento en Gmail."
        bound = db.get(Operation, row.id + ":mailbox")
        if not bound or (bound.workspace_id, bound.kind, bound.data) != (wid, "google-lab-mailbox", mailbox_revision):
            raise HTTPException(409, "La conexión del borrador cambió. Revisa el borrador en la cuenta de origen.")
        draft_id = prior["draftId"]
        receipt = await remote(
            "GET",
            "https://gmail.googleapis.com/gmail/v1/users/me/drafts/"
            + quote(draft_id, safe="")
            + "?format=minimal&fields=id",
            headers=headers,
        )
        if receipt.get("id") != draft_id:
            raise ValueError("Gmail no identificó el borrador")
        return "Borrador sin enviar · " + draft_id

    await check_file(pins["folder"], "folder", pins["folder"], headers)
    if tool == "create":
        file = await remote(
            "POST",
            DRIVE,
            headers=headers,
            payload={
                "parents": [target],
                "name": title,
                "mimeType": "application/vnd.google-apps.document",
                "appProperties": {"vozOperation": data["driveOperation"]},
            },
        )
        if not file.get("id"):
            raise ValueError("Falta el ID del documento")
        data["fileId"] = file["id"]
        return "Ficha creada · " + file["id"]
    if tool == "find":
        query = f"'{target}' in parents and trashed = false and name contains '{draft['case']}'"
        files = await remote(
            "GET",
            DRIVE
            + "?"
            + urlencode({"q": query, "fields": "files(id,name,shared),nextPageToken", "pageSize": 25}),
            headers=headers,
        )
        return (
            " · ".join(f["name"] + " · " + f["id"] for f in files["files"] if f.get("shared") is False)
            or "Sin fichas para esta referencia"
        )
    await check_file(target, TOOLS[tool][2], pins["folder"], headers)
    if tool == "read-doc":
        return await doc_case(target, draft["case"], headers)
    if tool == "read-row":
        return await sheet_case(target, pins["tab"], draft["case"], headers)
    if tool == "note":
        requests = [
            {"insertText": {"endOfSegmentLocation": {}, "text": "\n" + data["change"].split(" · ", 1)[1]}}
        ]
        endpoint = "https://docs.googleapis.com/v1/documents/" + target + ":batchUpdate"
    elif tool == "row":
        # Restrict the tab by its server-configured numeric sheet ID too.
        requests = [
            {
                "appendCells": {
                    "sheetId": pins["tab"],
                    "fields": "userEnteredValue",
                    "rows": [
                        {
                            "values": [
                                {"userEnteredValue": {"stringValue": draft[k]}}
                                for k in ("case", "name", "service")
                            ]
                        }
                    ],
                }
            }
        ]
        endpoint = "https://sheets.googleapis.com/v4/spreadsheets/" + target + ":batchUpdate"
    else:
        slide_id, box_id = slide_objects(key)
        requests = [
            {"createSlide": {"objectId": slide_id}},
            {
                "createShape": {
                    "objectId": box_id,
                    "shapeType": "TEXT_BOX",
                    "elementProperties": {
                        "pageObjectId": slide_id,
                        "size": {
                            "width": {"magnitude": 530, "unit": "PT"},
                            "height": {"magnitude": 200, "unit": "PT"},
                        },
                        "transform": {
                            "scaleX": 1,
                            "scaleY": 1,
                            "translateX": 30,
                            "translateY": 50,
                            "unit": "PT",
                        },
                    },
                }
            },
            {"insertText": {"objectId": box_id, "text": slide_content(data)}},
        ]
        presentation = "https://slides.googleapis.com/v1/presentations/" + target
        endpoint = presentation + ":batchUpdate"
    receipt = await remote("POST", endpoint, headers=headers, payload={"requests": requests})
    if len(receipt.get("replies", [])) != len(requests):
        raise ValueError("Acuse incompleto")
    if tool == "slide":
        return "Diapositiva y texto verificados · " + await verify_slide(data, key, headers)
    return data["change"] + " · " + target


def mcp_state_key(key):
    return "gmail-mcp:" + hashlib.sha256(key.encode()).hexdigest()


def draft_arguments(data):
    current = settings()
    if fixture_signature(current, data["case"]) != data["mailFixture"]:
        raise HTTPException(409, "Cambió el hilo de Gmail aprobado.")
    thread, anchor, _, recipient, subject = mail_fixture(current)
    args = {"to": [recipient], "subject": subject, "body": data["change"].split("\n\n", 1)[1],
            "replyToMessageId": anchor, "includeSignature": False}
    return args, thread


async def provider_draft(db, wid, data, *, pending, decision):
    token = await connection_token(
        db, wid, grant(db, wid, "mail_reply"), exact_scopes=workspace_lab_scopes(settings())
    )
    args, thread = draft_arguments(data)
    if pending is None:
        verified_thread, anchor, _, recipient, subject, _, _ = await pinned_anchor(
            settings(), data, {"Authorization": "Bearer " + token},
        )
        if (verified_thread, anchor, recipient, subject) != (thread, args["replyToMessageId"], args["to"][0], args["subject"]):
            raise HTTPException(409, "Cambió el destino revisado.")
        return await mcp_draft(args, token, thread), args, thread
    if pending.get("args") != args or pending.get("thread") != thread:
        raise HTTPException(409, "Cambió el contenido revisado. Prepara otro borrador.")
    return (
        await mcp_draft(
            pending["args"], token, pending["thread"], request_state=pending["state"], decision=decision
        ),
        pending["args"],
        pending["thread"],
    )


@router.post("/{key}/execute")
async def execute(
    key: str,
    body: Confirm,
    user=Depends(current_user),
    db: Session = Depends(get_db),
    fixture=Depends(simulated_providers),
):
    wid = lab_workspace(db, user, fixture).id
    row = db.get(Operation, key)
    if not row or row.workspace_id != wid or row.kind != "google-lab-run":
        raise HTTPException(404, "Propuesta desconocida.")
    reviewed_payload = row.data
    data = json.loads(reviewed_payload)
    if row.status == "done":
        return {"id": key, "status": row.status, **data}
    if data.get("localPreviewOnly"):
        raise HTTPException(403, "Esta respuesta solo se ha preparado en Studio.")
    continuing = row.status == "provider_confirmation"
    mcp = data.get("mailTransport") == "gmail_mcp_draft"
    if (
        data["mode"] == "real"
        and data["tool"] == "mail_reply"
        and mcp != settings().acceptance_gmail_mcp_draft
    ):
        raise HTTPException(409, "Cambió el transporte aprobado de Gmail.")
    if bool(body.googleDecision) != continuing or (continuing and not mcp):
        raise HTTPException(409, "La aprobación explícita de Google corresponde solo a su propia tarjeta.")
    if row.status not in {"pending", "provider_confirmation"}:
        raise HTTPException(409, "Resultado incierto. Revisa el proveedor antes de repetir.")
    if (
        row.expires <= datetime.now(UTC).timestamp()
        or config(db, wid)["revision"] != data["revision"]
        or targets(wid, data["mode"]) != data["pins"]
        or destination(db, wid, data["mode"], data["tool"]) != data["target"]
    ):
        raise HTTPException(409, "Cambió el destino o el borrador. Prepara otra revisión.")
    if (
        data["mode"] == "real"
        and data["tool"] in MAINTENANCE
        and data["calendarSource"] != calendar_source(db, wid, data, write_prefix)
    ):
        raise HTTPException(409, "La reserva cambió. Prepara otra revisión.")
    pending = None
    secret = None
    if continuing:
        secret = db.get(Operation, mcp_state_key(key))
        if (
            not secret
            or secret.workspace_id != wid
            or secret.kind != "google-lab-mcp-state"
            or secret.expires <= datetime.now(UTC).timestamp()
            or fixture_signature(settings(), data["case"]) != data["mailFixture"]
        ):
            raise HTTPException(409, "La aprobación del proveedor venció o cambió de contexto.")
        pending = unseal(secret.data)
    if data["tool"] == "mail_reply":
        current = config(db, wid)["draft"]
        expected = describe("mail_reply", current)
        if data["mode"] == "real":
            expected = "Asunto · " + settings().acceptance_gmail_subject + "\n" + expected
        if (data["draft"] != current or data["case"] != current["case"] or data["change"] != expected
                or data.get("sent") is not False or {"attachment", "attachments", "attachmentId"} & data.keys()):
            raise HTTPException(409, "Cambió el contenido revisado. Prepara otro borrador.")
    if pending is not None:
        args, thread = draft_arguments(data)
        if pending.get("args") != args or pending.get("thread") != thread:
            raise HTTPException(409, "Cambió el contenido revisado. Prepara otro borrador.")
    if data["mode"] == "simulation":
        result = simulated(db, wid, data, key)
    else:
        # Persist claim before the external effect. Uncertain writes cannot be replayed.
        if mcp:
            data["mcpRoutingHeaders"] = True
        if data["tool"] == "create":
            data["driveOperation"] = hashlib.sha256(key.encode()).hexdigest()
        elif data["tool"] == "slide":
            data["slideOperation"] = slide_objects(key)[0]
        claimed = db.execute(
            update(Operation)
            .where(
                Operation.id == key,
                Operation.data == reviewed_payload,
                Operation.status == ("provider_confirmation" if continuing else "pending"),
            )
            .values(status="executing", data=json.dumps(data))
        ).rowcount
        if not claimed:
            raise HTTPException(409, "La operación ya está en curso.")
        if secret is not None:
            db.delete(secret)
        db.commit()
        try:
            if mcp:
                result, args, thread = await provider_draft(
                    db, wid, data, pending=pending, decision=body.googleDecision
                )
                if isinstance(result, Challenge):
                    row.status = "provider_confirmation"
                    row.expires = min(row.expires, int(datetime.now(UTC).timestamp()) + 300)
                    data["googleConfirmation"] = result.message
                    row.data = json.dumps(data)
                    db.add(
                        Operation(
                            id=mcp_state_key(key),
                            workspace_id=wid,
                            kind="google-lab-mcp-state",
                            status="pending",
                            expires=row.expires,
                            data=seal({"state": result.state, "args": args, "thread": thread}),
                        )
                    )
                    db.commit()
                    return {"id": key, "status": row.status, **data}
                data.pop("googleConfirmation", None)
                if result is None:
                    row.status = "denied"
                    data["result"] = "Guardado rechazado · no enviado"
                    row.data = json.dumps(data)
                    db.commit()
                    return {"id": key, "status": row.status, **data}
                data["draftReference"] = result
                result = "Borrador verificado en el hilo autorizado · no enviado"
            else:
                result = await real(db, wid, data, key)
        except (HTTPException, KeyError, ValueError) as exc:
            if isinstance(exc, HTTPException) and exc.status_code in (403, 409):
                row.status = "blocked"
                data["result"] = exc.detail
                data.pop("googleConfirmation", None)
                row.data = json.dumps(data)
                db.commit()
                raise
            row.status = "review"
            data.pop("googleConfirmation", None)
            row.data = json.dumps(data)
            db.commit()
            raise HTTPException(409, "Requiere revisión. Comprueba el resultado en Google.") from exc
    row.status = "done"
    data["result"] = result
    row.data = json.dumps(data)
    db.commit()
    return {"id": key, "status": row.status, **data}


@router.post("/{key}/reconcile-gmail")
async def reconcile_legacy_gmail(key: str, user=Depends(current_user), db: Session = Depends(get_db),
                                 fixture=Depends(simulated_providers)):
    """Review a pre-routing-header attempt. Never retry a routed call or submit a Google decision."""
    wid = lab_workspace(db, user, fixture).id
    row = db.get(Operation, key)
    if not row or row.workspace_id != wid or row.kind != "google-lab-run":
        raise HTTPException(404, "Propuesta desconocida.")
    data = json.loads(row.data)
    cfg = config(db, wid)
    if (
        fixture or not settings().acceptance_gmail_mcp_draft or row.status != "review"
        or data.get("mailTransport") != "gmail_mcp_draft" or data["tool"] != "mail_reply"
        or data["mode"] != "real" or data.get("sent") is not False
        or any(k in data for k in ("mcpRoutingHeaders", "legacyReconciled", "draftReference", "googleConfirmation"))
        or row.expires <= datetime.now(UTC).timestamp() or cfg["revision"] != data["revision"]
        or targets(wid, "real") != data["pins"] or destination(db, wid, "real", "mail_reply") != data["target"]
        or fixture_signature(settings(), data["case"]) != data["mailFixture"]
    ):
        raise HTTPException(409, "Esta operación no admite la recuperación del transporte anterior.")
    token = await connection_token(db, wid, grant(db, wid, "mail_reply"), exact_scopes=workspace_lab_scopes(settings()))
    auth = {"Authorization": "Bearer " + token}
    thread, anchor, case, recipient, _, _, _ = await pinned_anchor(settings(), data, auth)
    metadata = await remote("GET", GMAIL + "/threads/" + thread + "?" + urlencode({
        "format": "minimal", "fields": "id,messages(id,threadId,labelIds)",
    }), headers=auth)
    messages = metadata.get("messages")
    if metadata.get("id") != thread or not isinstance(messages, list) or len(messages) != 1:
        raise HTTPException(409, "El hilo no contiene únicamente el ancla; conserva el intento en revisión.")
    msg = messages[0]
    if msg.get("threadId") != thread or msg.get("id") != anchor or "DRAFT" in msg.get("labelIds", []):
        raise HTTPException(409, "No se pudo descartar un borrador previo.")
    drafts = await remote("GET", GMAIL + "/drafts?" + urlencode({
        "q": f'in:drafts to:{recipient} subject:"{case}"', "maxResults": 2,
        "fields": "nextPageToken,drafts(id,message(threadId))",
    }), headers=auth)
    if not isinstance(drafts, dict) or drafts.get("nextPageToken") or drafts.get("drafts", []) != []:
        raise HTTPException(409, "La búsqueda no descarta un borrador anterior.")
    data["legacyReconciled"] = True
    changed = db.execute(update(Operation).where(
        Operation.id == key, Operation.workspace_id == wid, Operation.status == "review",
        Operation.data == row.data,
    ).values(status="pending", data=json.dumps(data))).rowcount
    if changed != 1:
        raise HTTPException(409, "El recibo cambió durante la comprobación.")
    db.commit()
    return {"id": key, "status": "pending", **data}


@router.post("/{key}/reconcile")
async def reconcile_document(
    key: str, user=Depends(current_user), db: Session = Depends(get_db), fixture=Depends(simulated_providers)
):
    """Recover an existing Drive file or Slides page by exact readback."""
    wid = lab_workspace(db, user, fixture).id
    row = db.get(Operation, key)
    if not row or row.workspace_id != wid or row.kind != "google-lab-run":
        raise HTTPException(404, "Propuesta desconocida.")
    data = json.loads(row.data)
    tool = data["tool"]
    if tool not in {"create", "slide"} or data["mode"] != "real":
        raise HTTPException(409, "La conciliación requiere una creación de Drive o Slides.")
    target = destination(db, wid, "real", tool)
    if target != data["target"] or targets(wid, "real") != data["pins"]:
        raise HTTPException(409, "Cambió el destino aprobado.")
    if row.status == "done":
        return {"id": key, "status": "done", **data}
    if not (
        row.status == "review" or (row.status == "executing" and row.expires <= datetime.now(UTC).timestamp())
    ):
        raise HTTPException(409, "La operación todavía no está disponible para conciliación.")
    if tool == "slide":
        if data.get("slideOperation") != slide_objects(key)[0]:
            raise HTTPException(409, "El intento no tiene una diapositiva verificable.")
        token = await connection_token(db, wid, grant(db, wid, tool), any_scope={PREFIX + "drive.file"})
        headers = {"Authorization": "Bearer " + token}
        folder = data["pins"]["folder"]
        await check_file(folder, "folder", folder, headers)
        await check_file(target, "slides", folder, headers)
        try:
            page_id = await verify_slide(data, key, headers)
        except (HTTPException, TypeError, ValueError) as exc:
            raise HTTPException(409, "La diapositiva sigue en revisión. No se volvió a escribir.") from exc
        data.update(reconciled=True, result="Diapositiva y texto verificados · " + page_id)
        row.status = "done"
        row.data = json.dumps(data)
        db.commit()
        return {"id": key, "status": "done", **data}

    folder = target
    marker = hashlib.sha256(key.encode()).hexdigest()
    if data.get("driveOperation") != marker:
        raise HTTPException(409, "El intento anterior carece de identificador verificable en Drive.")
    token = await connection_token(db, wid, grant(db, wid, "create"), any_scope={PREFIX + "drive.file"})
    headers = {"Authorization": "Bearer " + token}
    await check_file(folder, "folder", folder, headers)
    title = data["case"] + " · " + data["draft"]["service"]
    literal = title.replace("\\", "\\\\").replace("'", "\\'")
    mime = "application/vnd.google-apps.document"
    query = (
        f"'{folder}' in parents and trashed = false and name = '{literal}' and mimeType = '{mime}' "
        + "and appProperties has { key='vozOperation' and value='"
        + marker
        + "' }"
    )
    params = {
        "q": query,
        "pageSize": 2,
        "spaces": "drive",
        "fields": "incompleteSearch,nextPageToken,files(id,name,mimeType,parents,appProperties,shared,trashed)",
    }
    listing = await remote("GET", DRIVE + "?" + urlencode(params), headers=headers)
    files = listing.get("files", [])
    if listing.get("incompleteSearch") or listing.get("nextPageToken") or len(files) != 1:
        raise HTTPException(
            409, "La búsqueda no identifica un único documento. La creación sigue en revisión."
        )
    file = files[0]
    if (
        file.get("name") != title
        or file.get("mimeType") != mime
        or file.get("parents") != [folder]
        or file.get("shared") is not False
        or file.get("trashed") is not False
        or (file.get("appProperties") or {}).get("vozOperation") != marker
        or not file.get("id")
    ):
        raise HTTPException(409, "El documento no coincide con la operación aprobada.")
    data.update(fileId=file["id"], reconciled=True, result="Documento localizado · " + file["id"])
    row.status = "done"
    row.data = json.dumps(data)
    db.commit()
    return {"id": key, "status": "done", **data}
