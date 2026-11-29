"""Pinned Gmail fixture operations for the private Workspace acceptance copy."""

import base64
import hashlib
import json
import re
from email.message import EmailMessage
from email.utils import getaddresses
from urllib.parse import urlencode

from fastapi import HTTPException

from .providers import remote

GMAIL = "https://gmail.googleapis.com/gmail/v1/users/me"
MAIL_TOOLS = {"mail_thread", "mail_reply"}
ID = re.compile(r"[a-zA-Z0-9_-]{1,128}")
CASE = re.compile(r"LAB-[a-zA-Z0-9-]{3,45}")
BODY_LIMIT = 16 * 1024
MESSAGE_LIMIT = 64 * 1024
ADDRESS = re.compile(r"[A-Za-z0-9.!_+%-]+@[A-Za-z0-9.-]+")
MESSAGE_ID = re.compile(r"<[A-Za-z0-9.!+_%=-]{1,192}@[A-Za-z0-9.-]{1,100}>")


def fixture(settings):
    thread, message, case = (
        settings.acceptance_gmail_thread,
        settings.acceptance_gmail_anchor,
        settings.acceptance_gmail_case,
    )
    recipient = settings.acceptance_gmail_recipient
    subject = settings.acceptance_gmail_subject
    if not (
        settings.acceptance_gmail_thread_consent
        and ID.fullmatch(thread)
        and ID.fullmatch(message)
        and CASE.fullmatch(case)
        and ADDRESS.fullmatch(recipient)
        and 1 <= len(subject) <= 240
        and not any(ord(char) < 32 for char in subject)
        and contains_case(subject, case)
    ):
        raise HTTPException(409, "Falta fijar el hilo, mensaje y referencia privada de Gmail.")
    return thread, message, case, recipient, subject


def fixture_signature(settings, case):
    pins = fixture(settings)
    if case != pins[2]:
        raise HTTPException(403, "La referencia no corresponde al caso de Gmail autorizado.")
    return hashlib.sha256(json.dumps(pins).encode()).hexdigest()


def contains_case(text, case):
    return bool(re.search(r"(?<![A-Za-z0-9-])" + re.escape(case) + r"(?![A-Za-z0-9-])", text))


def fixed_headers(values):
    if not isinstance(values, list) or len(values) > 12:
        raise ValueError("Metadatos de Gmail no válidos.")
    result = {}
    for row in values:
        if not (isinstance(row, dict) and isinstance(row.get("name"), str)):
            raise ValueError("Metadatos de Gmail no válidos.")  # noqa: TRY004
        name = row["name"].lower()
        if name not in {"from", "subject", "message-id"}:
            continue
        value = row["value"]
        if name in result or not isinstance(value, str) or len(value) > 320 or "\r" in value or "\n" in value:
            raise ValueError("Metadatos de Gmail no válidos.")
        result[name] = value
    return result


async def verify_body(thread, anchor, case, headers):
    # Fetch the body of the single verified synthetic anchor, never the whole thread.
    fields = "id,threadId,payload(mimeType,body(data,size,attachmentId),parts(mimeType,filename,body(data,size,attachmentId)))"
    query = urlencode({"format": "full", "fields": fields})
    result = await remote("GET", GMAIL + "/messages/" + anchor + "?" + query, headers=headers)
    if not isinstance(result, dict) or result.get("id") != anchor or result.get("threadId") != thread:
        raise ValueError("Gmail no identificó el mensaje autorizado.")
    mime = result.get("payload")
    if not isinstance(mime, dict) or not mime.get("mimeType"):
        raise ValueError("Formato de correo no válido.")
    parts = mime.get("parts", []) if mime["mimeType"] == "multipart/alternative" else [mime]
    if not isinstance(parts, list) or len(parts) > 8:
        raise ValueError("Formato de correo no válido.")
    candidates = [
        part.get("body")
        for part in parts
        if isinstance(part, dict) and part.get("mimeType") == "text/plain" and not part.get("filename")
    ]
    body = candidates[0] if len(candidates) == 1 else None
    data = body.get("data") if isinstance(body, dict) else None
    size = body.get("size") if isinstance(body, dict) else None
    if (
        not isinstance(data, str)
        or len(data) > (BODY_LIMIT + 2) // 3 * 4
        or type(size) is not int
        or not 0 < size <= BODY_LIMIT
        or body.get("attachmentId")
        or not re.fullmatch(r"[A-Za-z0-9_-]+={0,2}", data)
    ):
        raise ValueError("El mensaje no contiene texto de prueba válido.")
    decoded = base64.b64decode(data + "=" * (-len(data) % 4), altchars=b"-_", validate=True)
    if len(decoded) != size or not contains_case(decoded.decode(), case):
        raise ValueError("La referencia no coincide con el mensaje de prueba.")


async def pinned_anchor(settings, data, headers):
    thread, anchor, case, recipient, expected_subject = fixture(settings)
    if data["mailFixture"] != fixture_signature(settings, data["case"]):
        raise HTTPException(409, "Cambió el hilo de Gmail aprobado.")
    # Start with bounded metadata for the one pinned thread; request no snippets.
    selection = urlencode(
        {
            "format": "metadata",
            "metadataHeaders": ["From", "Subject", "Message-ID"],
            "fields": "id,messages(id,threadId,sizeEstimate,payload(headers(name,value)))",
        },
        doseq=True,
    )
    payload = await remote("GET", GMAIL + "/threads/" + thread + "?" + selection, headers=headers)
    messages = payload.get("messages") if isinstance(payload, dict) else None
    if not isinstance(messages, list) or payload.get("id") != thread or not 0 < len(messages) <= 20:
        raise ValueError("Gmail no identificó el hilo autorizado.")
    selected = [
        row
        for row in messages
        if isinstance(row, dict) and row.get("id") == anchor and row.get("threadId") == thread
    ]
    if len(selected) != 1:
        raise ValueError("Gmail no identificó el mensaje de referencia.")
    metadata = selected[0].get("payload")
    fields = fixed_headers(metadata.get("headers") if isinstance(metadata, dict) else None)
    subject, message_id = fields["subject"], fields["message-id"]
    if (
        subject != expected_subject
        or not MESSAGE_ID.fullmatch(message_id)
        or [address.casefold() for _, address in getaddresses([fields["from"]])] != [recipient.casefold()]
    ):
        raise HTTPException(403, "El asunto o remitente no corresponde al mensaje de laboratorio.")
    return thread, anchor, case, recipient, subject, message_id, selected[0].get("sizeEstimate")


async def run_pinned(settings, tool, data, headers):
    thread, anchor, case, recipient, subject, message_id, size = await pinned_anchor(settings, data, headers)
    if tool == "mail_thread":
        # Search by exact Message-ID. Drop all other IDs and never fetch their contents.
        query = urlencode(
            {
                "q": "rfc822msgid:" + message_id[1:-1],
                "maxResults": 2,
                "includeSpamTrash": "false",
                "fields": "threads(id),nextPageToken",
            }
        )
        matches = await remote("GET", GMAIL + "/threads?" + query, headers=headers)
        if (
            not isinstance(matches, dict)
            or matches.get("nextPageToken")
            or matches.get("threads") != [{"id": thread}]
        ):
            raise ValueError("La búsqueda no identificó un único hilo autorizado.")
        if type(size) is not int or not 0 < size <= MESSAGE_LIMIT:
            raise ValueError("El mensaje de prueba excede el tamaño permitido.")
        await verify_body(thread, anchor, case, headers)
        return "Hilo de prueba encontrado · referencia verificada en el mensaje"

    if tool != "mail_reply":
        raise HTTPException(403, "Operación de Gmail no habilitada.")
    message = EmailMessage()
    message["To"], message["Subject"] = recipient, subject
    message["In-Reply-To"] = message["References"] = message_id
    message.set_content(data["change"].split("\n\n", 1)[1])
    receipt = await remote(
        "POST",
        GMAIL + "/drafts?fields=id,message(threadId)",
        headers=headers,
        payload={
            "message": {"threadId": thread, "raw": base64.urlsafe_b64encode(message.as_bytes()).decode()}
        },
    )
    draft_id = receipt.get("id") if isinstance(receipt, dict) else None
    draft_message = receipt.get("message") if isinstance(receipt, dict) else None
    if (
        not isinstance(draft_id, str)
        or not ID.fullmatch(draft_id)
        or not isinstance(draft_message, dict)
        or draft_message.get("threadId") != thread
    ):
        raise ValueError("Gmail no confirmó el borrador en el hilo aprobado.")
    data["draftReference"] = hashlib.sha256(draft_id.encode()).hexdigest()
    return "Respuesta guardada como borrador · no enviada"
