"""Allowlisted Gmail draft tools, using Google's stateless MCP form approvals."""

import hashlib
import json
from dataclasses import dataclass
from uuid import uuid4

import httpx

from .google_lab_gmail import ID

MCP = "https://gmailmcp.googleapis.com/mcp/v1"
VERSION = "2026-07-28"
DRAFT_SCOPE = "https://www.googleapis.com/auth/gmail.drafts.create"
READ_SCOPE = "https://www.googleapis.com/auth/gmail.readonly"
RESPONSE_LIMIT = 96 * 1024


@dataclass(frozen=True)
class Challenge:
    state: str
    message: str


def extract_reply(raw, content_type, request_id):
    if content_type == "application/json":
        frames = [json.loads(raw)]
    elif content_type == "text/event-stream":
        frames = []
        data = []
        for line in raw.decode().splitlines() + [""]:
            if not line and data:
                frames.append(json.loads("\n".join(data)))
                data = []
            elif line.startswith("data:"):
                data.append(line[5:].lstrip(" "))
    else:
        raise ValueError("Tipo de respuesta MCP no permitido.")
    # Refuse unexpected server callbacks, partial responses, and mismatched RPC IDs.
    if len(frames) != 1 or not isinstance(frames[0], dict):
        raise ValueError("Respuesta MCP ambigua.")
    frame = frames[0]
    result = frame.get("result")
    if (
        frame.get("jsonrpc") != "2.0"
        or frame.get("id") != request_id
        or "error" in frame
        or not isinstance(result, dict)
    ):
        raise ValueError("Gmail no confirmó la operación MCP.")
    return result


async def call(name, args, token, *, request_state=None, decision=None):
    if name not in {"create_draft", "get_draft"}:
        raise ValueError("Herramienta MCP no permitida.")
    params = {
        "name": name,
        "arguments": args,
        "_meta": {
            "io.modelcontextprotocol/protocolVersion": VERSION,
            "io.modelcontextprotocol/clientInfo": {"name": "Voz Studio Lab", "version": "1.0.0"},
            "io.modelcontextprotocol/clientCapabilities": {"elicitation": {"form": {}}},
        },
    }
    if request_state is not None:
        if name != "create_draft" or decision not in {"allow_once", "deny"}:
            raise ValueError("La decisión no corresponde a la aprobación de un borrador.")
        params.update(
            requestState=request_state,
            inputResponses={
                "approval_choice": (
                    {"action": "accept", "content": {"approval_choice": "ALLOW_ONCE"}}
                    if decision == "allow_once"
                    else {"action": "decline"}
                )
            },
        )
    headers = {
        "Authorization": "Bearer " + token,
        "Accept": "application/json, text/event-stream",
        "MCP-Protocol-Version": VERSION,
        "Mcp-Method": "tools/call",
        "Mcp-Name": name,
        "Accept-Language": "es-419, es;q=0.9, en;q=0.8",
    }
    request_id = uuid4().hex
    try:
        async with (
            httpx.AsyncClient(timeout=15, follow_redirects=False, trust_env=False) as http,
            http.stream(
                "POST",
                MCP,
                headers=headers,
                json={"jsonrpc": "2.0", "id": request_id, "method": "tools/call", "params": params},
            ) as response,
        ):
            response.raise_for_status()
            data = bytearray()
            async for chunk in response.aiter_bytes():
                if len(data) + len(chunk) > RESPONSE_LIMIT:
                    raise ValueError("La respuesta MCP excede el límite.")
                data.extend(chunk)
            mime = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
            return extract_reply(data, mime, request_id)
    except httpx.HTTPError as exc:
        # An uncertain write cannot be replayed. Never propagate provider response bodies.
        raise ValueError("Gmail MCP no confirmó la operación.") from exc


def fields(result):
    if result.get("resultType") not in (None, "complete") or result.get("isError") is True:
        raise ValueError("Gmail MCP no confirmó la operación.")
    value = result.get("structuredContent")
    if not isinstance(value, dict):
        content = result.get("content")
        if (
            not isinstance(content, list)
            or len(content) != 1
            or not isinstance(content[0], dict)
            or content[0].get("type") != "text"
            or not isinstance(content[0].get("text"), str)
        ):
            raise ValueError("Gmail MCP no confirmó el recurso.")
        value = json.loads(content[0]["text"])
    if not isinstance(value, dict):
        raise ValueError("Gmail MCP no confirmó el recurso.")  # noqa: TRY004
    return value


def form(result):
    requests = result.get("inputRequests")
    state = result.get("requestState")
    if not isinstance(requests, dict) or set(requests) != {"approval_choice"}:
        raise ValueError("Gmail pidió una confirmación no compatible.")
    request = requests["approval_choice"]
    params = request.get("params") if isinstance(request, dict) else None
    if (
        not isinstance(params, dict)
        or request.get("method") != "elicitation/create"
        or params.get("mode") != "form"
        or not isinstance(state, str)
        or not 1 <= len(state) <= 8192
    ):
        raise ValueError("Gmail pidió una confirmación no compatible.")
    schema = params.get("requestedSchema")
    properties = schema.get("properties") if isinstance(schema, dict) else None
    choice = properties.get("approval_choice") if isinstance(properties, dict) else None
    message = params.get("message")
    if (
        not isinstance(choice, dict)
        or set(properties) != {"approval_choice"}
        or schema.get("type") != "object"
        or schema.get("required") != ["approval_choice"]
        or choice.get("type") != "string"
        or not isinstance(choice.get("enum"), list)
        or "ALLOW_ONCE" not in choice["enum"]
        or not isinstance(message, str)
        or not 1 <= len(message) <= 2000
    ):
        raise ValueError("Gmail pidió una confirmación no compatible.")
    # This text is rendered as text, not HTML or clickable Markdown. No arbitrary forms or durable approvals.
    return Challenge(state, message)


async def draft(args, token, thread, *, request_state=None, decision=None):
    result = await call("create_draft", args, token, request_state=request_state, decision=decision)
    if decision == "deny":
        # The documented negative outcome is a complete tool error. Any other result needs readback.
        if result.get("resultType") == "complete" and result.get("isError") is True:
            return None
        raise ValueError("Gmail no confirmó el rechazo del borrador.")
    if result.get("resultType") == "input_required":
        if request_state is not None:
            raise ValueError("Gmail pidió una ronda adicional. Revisa el estado directamente en Gmail.")
        return form(result)

    created = fields(result)
    draft_id = created.get("id")
    if not isinstance(draft_id, str) or not ID.fullmatch(draft_id) or created.get("threadId") != thread:
        raise ValueError("Gmail no confirmó el borrador en el hilo aprobado.")
    lookup = fields(await call("get_draft", {"draftId": draft_id, "messageFormat": "METADATA_ONLY"}, token))
    labels = lookup.get("labelIds")
    if (
        lookup.get("id") != draft_id
        or lookup.get("threadId") != thread
        or not isinstance(labels, list)
        or "DRAFT" not in labels
        or "SENT" in labels
        or lookup.get("toRecipients") != args["to"]
        or lookup.get("ccRecipients")
        or lookup.get("bccRecipients")
    ):
        raise ValueError("No se verificó el borrador sin enviar. Revisa su estado directamente en Gmail.")
    return hashlib.sha256(draft_id.encode()).hexdigest()
