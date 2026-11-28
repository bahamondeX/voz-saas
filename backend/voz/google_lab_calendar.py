"""Reviewed mutations of events created by this exact private Voz Lab case."""

import hashlib
import json
from datetime import datetime, timedelta
from urllib.parse import quote

from fastapi import HTTPException
from sqlalchemy import select

from .actions import Action, availability
from .db import MeetingClaim, Operation, Workspace
from .providers import remote

MAINTENANCE = frozenset({"reschedule", "cleanup"})
MARKER = "vozLabBooking"


def source(db, wid, data, prefix):
    """Resolve only our own confirmed receipt, never a fresh caller-provided event ID."""
    target = data["target"]
    candidates = {}
    for tool in ("book", "reschedule", "cleanup"):
        rows = db.scalars(
            select(Operation).where(
                Operation.workspace_id == wid,
                Operation.kind == "google-lab-run",
                Operation.id.startswith(prefix(wid, data["draft"], tool)),
                Operation.status.in_(("done", "executing", "review")),
            )
        )
        for row in rows:
            payload = json.loads(row.data)
            if payload["target"] != target:
                continue
            if row.status != "done":
                raise HTTPException(409, "Verifica en Google el cambio anterior antes de continuar.")
            candidates[tool] = (row.id, payload)
    if "book" not in candidates or "cleanup" in candidates:
        raise HTTPException(409, "No hay una reserva activa de este caso para cambiar.")
    book_key, book = candidates["book"]
    event_id = hashlib.sha256((book_key + ":book").encode()).hexdigest()
    if book.get("calendarEventId") != event_id:
        raise HTTPException(409, "La reserva no tiene un recibo verificable de este laboratorio.")
    current_key, current = candidates.get("reschedule", (book_key + ":book", book))
    return {
        "eventId": event_id,
        "claim": current_key,
        "start": current["draft"]["start"],
        "summary": book["case"] + " · " + book["draft"]["service"],
    }


def same_slot(event, start):
    try:
        return datetime.fromisoformat(event["start"]["dateTime"]) == start and datetime.fromisoformat(
            event["end"]["dateTime"]
        ) == start + timedelta(minutes=15)
    except (KeyError, TypeError, ValueError):
        return False


def verified(event, receipt, start):
    return (
        event.get("id") == receipt["eventId"]
        and event.get("summary") == receipt["summary"]
        and event.get("status") == "confirmed"
        and event.get("visibility") == "private"
        and not event.get("attendees")
        and not event.get("recurrence")
        and not event.get("recurringEventId")
        and event.get("reminders", {}).get("useDefault") is False
        and not event["reminders"].get("overrides")
        and event.get("extendedProperties", {}).get("private", {}).get(MARKER) == receipt["eventId"]
        and same_slot(event, start)
    )


async def maintenance(db, wid, data, key, headers):
    mode = data["tool"]
    # The reviewed operation was claimed before this first Google request.
    receipt = data["calendarSource"]
    start = datetime.fromisoformat(receipt["start"])
    target = data["target"]
    url = (
        "https://www.googleapis.com/calendar/v3/calendars/"
        + quote(target, safe="")
        + "/events/"
        + quote(receipt["eventId"], safe="")
    )
    event = await remote("GET", url, headers=headers)
    etag = event.get("etag") if isinstance(event, dict) else None
    if not isinstance(etag, str) or not etag or not verified(event, receipt, start):
        raise HTTPException(409, "Cambió el evento aprobado o dejó de ser privado; no se modificó.")
    conditional = {**headers, "If-Match": etag}
    prior = db.get(MeetingClaim, receipt["claim"])
    if mode == "cleanup":
        await remote("DELETE", url + "?sendUpdates=none", headers=conditional)
        if prior:
            db.delete(prior)
        return "Evento de prueba eliminado"
    new = datetime.fromisoformat(data["draft"]["start"])
    if abs((new - start).total_seconds()) < 900:
        raise HTTPException(409, "Elige un intervalo distinto, sin superponer la cita anterior.")
    end = new + timedelta(minutes=15)
    a = Action(action="availability", provider="calendar", start=new, end=end, calendarId=target)
    if not (await availability(db, db.get(Workspace, wid), a))["available"]:
        raise HTTPException(409, "El horario nuevo ya está ocupado.")
    db.scalar(select(Workspace.id).where(Workspace.id == wid).with_for_update())
    starts, ends = int(new.timestamp()), int(end.timestamp())
    clash = db.scalar(
        select(MeetingClaim.action_id)
        .where(
            MeetingClaim.workspace_id == wid,
            MeetingClaim.provider == "calendar",
            MeetingClaim.starts < ends,
            MeetingClaim.ends > starts,
        )
        .limit(1)
    )
    if clash:
        raise HTTPException(409, "Ya hay una reserva confirmada o en revisión para ese horario.")
    db.add(MeetingClaim(action_id=key, workspace_id=wid, provider="calendar", starts=starts, ends=ends))
    db.commit()
    updated = await remote(
        "PATCH",
        url + "?sendUpdates=none",
        headers=conditional,
        payload={"start": {"dateTime": new.isoformat()}, "end": {"dateTime": end.isoformat()}},
    )
    if not isinstance(updated, dict) or not verified(updated, receipt, new):
        raise ValueError("Calendar no confirmó el mismo evento privado en el horario nuevo.")
    if prior:
        db.delete(prior)
    return "Evento de prueba reprogramado · " + receipt["eventId"]
