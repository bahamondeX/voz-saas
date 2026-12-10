"""Typed Calendar booking boundary. This module provides no provider or transport."""

import json
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from typing import Literal, Protocol
from uuid import NAMESPACE_URL, uuid5

from pydantic import AwareDatetime, BaseModel, ConfigDict


class BookingPayload(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    resource: str
    summary: str
    start: AwareDatetime
    end: AwareDatetime
    timezone: str
    baseVersion: int


@dataclass(frozen=True)
class Booking:
    operation_id: str
    workspace_id: str
    payload: BookingPayload

    @property
    def event_id(self) -> str:
        return str(uuid5(NAMESPACE_URL, f"voz/calendar/{self.workspace_id}/{self.operation_id}"))

    @property
    def payload_digest(self) -> str:
        return sha256(json.dumps(self.payload.model_dump(mode="json"), sort_keys=True).encode()).hexdigest()


class BookingReceipt(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    eventId: str
    operationId: str
    resource: str
    payloadDigest: str

    def matches(self, booking: Booking) -> bool:
        return (
            self.eventId == booking.event_id
            and self.operationId == booking.operation_id
            and self.resource == booking.payload.resource
            and self.payloadDigest == booking.payload_digest
        )


@dataclass(frozen=True)
class Reserved:
    receipt: BookingReceipt


@dataclass(frozen=True)
class Rejected:
    status: Literal[403, 409, 429]
    retry_after: int | None = None


@dataclass(frozen=True)
class Uncertain:
    pass


class CalendarBookingAdapter(Protocol):
    """Reserve attempts one effect. Reconcile only reads evidence for the same booking."""

    def available(self, workspace_id: str, resource: str) -> tuple[datetime, ...]: ...

    def reserve(self, booking: Booking) -> Reserved | Rejected | Uncertain: ...

    def reconcile(self, booking: Booking) -> Reserved | Uncertain: ...
