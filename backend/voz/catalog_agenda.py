"""Scheduled work and commerce. Only operator-pinned objects can leave the sandbox boundary."""

import asyncio
import http.client
import json
import re
import ssl
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode
from uuid import UUID

import certifi
import httpx
from pydantic import Field

from .b2b_connectors import ConnectorFailure, Grant, authorization, provider_request


class Telegram(Grant):
    chat_id: int
    message_id: int = Field(gt=0)
    actor_id: int = Field(gt=0)


class Calendly(Grant):
    event_type: UUID
    event: UUID
    start: datetime


class Zoom(Grant):
    meeting: str = Field(pattern=r"^[0-9]{9,11}$")
    host: str = Field(pattern=r"^[A-Za-z0-9_-]{8,64}$")


class WooCommerce(Grant):
    # The connector targets a lab WordPress.com store, never an arbitrary callback or merchant URL.
    store: str = Field(pattern=r"^voz-lab-[a-z0-9-]{1,48}\.wordpress\.com$")
    key: str = Field(pattern=r"^ck_[a-f0-9]{40}$")
    order: int = Field(gt=0)
    product: int = Field(gt=0)


def require(ok):
    if not ok:
        raise ConnectorFailure("protocol")


async def get(client, url, grant, scopes, *, params=None, headers=None):
    auth = authorization(grant, frozenset(scopes))
    data, _ = await provider_request(client, "GET", url, headers={**auth, **(headers or {})}, params=params)
    require(isinstance(data, dict))
    return data


def telegram_status(reference, callback):
    # A callback identifies an explicit button press from the synthetic request.
    # It provides no delivery or read receipt.
    require(callback.get("data") == "ack:" + reference)
    return "Solicitud reconocida mediante el botón de Telegram"



def telegram_updates(token):
    # Telegram authenticates in the URL. Keep that URL out of HTTPX request logs.
    conn = http.client.HTTPSConnection(
        "api.telegram.org", timeout=2.5, context=ssl.create_default_context(cafile=certifi.where())
    )
    params = urlencode({"allowed_updates": '["callback_query"]', "limit": 100, "timeout": 0})
    try:
        conn.request("GET", f"/bot{token}/getUpdates?{params}")
        response = conn.getresponse()
        if response.status in (401, 403):
            raise ConnectorFailure("denied")
        if response.status == 429:
            raise ConnectorFailure("limit")
        if response.status != 200:
            raise ConnectorFailure("unavailable")
        body = response.read(256 * 1024 + 1)
        require(len(body) <= 256 * 1024)
        return json.loads(body)
    except (OSError, http.client.HTTPException):
        raise ConnectorFailure("unavailable") from None
    finally:
        conn.close()


async def telegram(_client, grant, reference):
    token = grant.token.get_secret_value()
    if grant.scopes != {"callback_query"} or not re.fullmatch(r"[0-9]{5,16}:[A-Za-z0-9_-]{20,100}", token):
        raise ConnectorFailure("denied")
    updates = await asyncio.to_thread(telegram_updates, token)
    require(updates.get("ok") is True and isinstance(updates.get("result"), list))
    for update in updates["result"]:
        callback = update.get("callback_query") or {}
        message = callback.get("message") or {}
        if (
            callback.get("id")
            and (callback.get("from") or {}).get("id") == grant.actor_id
            and (message.get("chat") or {}).get("id") == grant.chat_id
            and message.get("message_id") == grant.message_id
            and callback.get("data") == "ack:" + reference
        ):
            return telegram_status(reference, callback)
    raise ConnectorFailure("protocol")

def schedule_status(reference, event, times, event_type, *, window=None):
    require(event["name"] == reference and event["event_type"] == event_type)
    status = {"active": "activa", "canceled": "cancelada"}[event["status"]]
    available = [datetime.fromisoformat(t["start_time"]) for t in times if t["status"] == "available"]
    require(all(time.utcoffset() is not None for time in available))
    if window:
        start, end = window
        require(all(start <= time < end for time in available))
    slot = min(available).astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC") if available else "sin horarios"
    return f"Cita {status} · próximo horario disponible: {slot}"


async def calendly(client, grant, reference):
    root = "https://api.calendly.com/"
    kind = root + "event_types/" + str(grant.event_type)
    event_uri = root + "scheduled_events/" + str(grant.event)
    scopes = {"scheduled_events:read", "event_types:read"}
    event_type = (await get(client, kind, grant, scopes))["resource"]
    require(event_type["uri"] == kind and event_type["name"] == reference and event_type["secret"] is True)
    data = await get(client, event_uri, grant, scopes)
    event = data["resource"]
    require(event["uri"] == event_uri and event["name"] == reference and event["event_type"] == kind)
    booked_start = datetime.fromisoformat(event["start_time"])
    require(booked_start.utcoffset() is not None)
    require(grant.start.utcoffset() is not None)
    start = grant.start.astimezone(UTC)
    result = await get(
        client,
        root + "event_type_available_times",
        grant,
        scopes,
        params={
            "event_type": kind,
            "start_time": start.isoformat(),
            "end_time": (start + timedelta(days=1)).isoformat(),
        },
    )
    outcome = schedule_status(reference, event, result["collection"], kind, window=(start, start + timedelta(days=1)))
    booked = booked_start.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC")
    return f"{outcome} · inicio de la cita: {booked}"


def zoom_status(reference, meeting):
    require(meeting["topic"] == reference and meeting["type"] == 2)
    label = {"waiting": "en espera", "started": "iniciada", "finished": "terminada"}[meeting["status"]]
    return f"Reunión programada · {label} · {int(meeting['duration'])} min"


async def zoom(client, grant, reference):
    meeting = await get(
        client, "https://api.zoom.us/v2/meetings/" + grant.meeting, grant, {"meeting:read:meeting"}
    )
    require(str(meeting["id"]) == grant.meeting and meeting["host_id"] == grant.host)
    return zoom_status(reference, meeting)


def woo_status(reference, order, product):
    require(
        product["sku"] == reference
        and any(line["product_id"] == product["id"] for line in order["line_items"])
    )
    require(any(m.get("key") == "voz_lab_case" and m.get("value") == reference for m in order["meta_data"]))
    status = {
        "processing": "en proceso",
        "pending": "pendiente",
        "completed": "completado",
        "on-hold": "en espera",
    }[order["status"]]
    require(type(product["stock_quantity"]) is int and product["stock_quantity"] >= 0)
    return f"Pedido {status} · stock de la referencia: {product['stock_quantity']} unidades"


async def woo(client, grant, reference):
    require(grant.scopes == {"read"} and grant.token.get_secret_value().startswith("cs_"))
    root = f"https://{grant.store}/wp-json/wc/v3/"
    auth = httpx.BasicAuth(grant.key, grant.token.get_secret_value())
    order, _ = await provider_request(client, "GET", root + f"orders/{grant.order}", headers={}, auth=auth)
    require(
        order
        and order["id"] == grant.order
        and any(m.get("value") == reference and m.get("key") == "voz_lab_case" for m in order["meta_data"])
    )
    product, _ = await provider_request(
        client, "GET", root + f"products/{grant.product}", headers={}, auth=auth
    )
    require(product and product["id"] == grant.product)
    return woo_status(reference, order, product)


def fixture(provider, reference):
    if provider == "Telegram":
        return telegram_status(reference, {"data": "ack:" + reference})
    if provider == "Calendly":
        return schedule_status(
            reference,
            {"name": reference, "status": "active", "event_type": "LAB"},
            [{"status": "available", "start_time": "2026-12-01T15:00:00+00:00"}],
            "LAB",
        )
    if provider == "Zoom":
        return zoom_status(reference, {"topic": reference, "type": 2, "duration": 15, "status": "waiting"})
    return woo_status(
        reference,
        {
            "status": "processing",
            "line_items": [{"product_id": 12}],
            "meta_data": [{"key": "voz_lab_case", "value": reference}],
        },
        {"sku": reference, "id": 12, "stock_quantity": 8},
    )


CHANGES = {
    "Telegram": [
        ("Chat de prueba del caso", "Preparar la notificación de solicitud recibida y próxima revisión.")
    ],
    "Calendly": [
        ("Horario del tipo de evento consultado", "Proponer una reserva en el horario disponible."),
        ("Cita del caso", "Ofrecer la reprogramación como alternativa a la reserva."),
    ],
    "Zoom": [
        (
            "Reunión del caso",
            "Proponer una reunión de seguimiento de 15 minutos y solicitar su enlace al aprobar.",
        )
    ],
    "WooCommerce": [
        ("Pedido y SKU del caso", "Proponer una incidencia y revisión para cambio o devolución.")
    ],
}

READERS = {"Calendly": calendly, "Zoom": zoom, "WooCommerce": woo, "Telegram": telegram}
