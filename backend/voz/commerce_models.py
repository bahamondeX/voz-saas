from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, model_validator

Label = Annotated[str, Field(min_length=1, max_length=120)]
Sku = Annotated[str, Field(min_length=1, max_length=80, pattern=r"^[^\x00-\x1f]+$")]
ResourceId = Annotated[str, Field(min_length=1, max_length=240, pattern=r"^[A-Za-z0-9_!.{}=;\-$+,~]+$")]
Moment = Annotated[datetime, Field()]
Amount = Annotated[Decimal, Field(ge=0, le=10_000_000, decimal_places=2)]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class DriveItem(StrictModel):
    drive: ResourceId
    item: ResourceId


class Table(DriveItem):
    table: ResourceId


class PriceTable(Table):
    sku: Label
    price: Label
    stock: Label | None = None
    updated: Label | None = None

    @model_validator(mode="after")
    def stock_date(self):
        if bool(self.stock) != bool(self.updated):
            raise ValueError("Mapea stock y fecha de actualización juntos.")
        return self


class LeadTable(Table):
    key: Label
    name: Label
    email: Label
    reason: Label

    @model_validator(mode="after")
    def columns(self):
        if len({self.key, self.name, self.email, self.reason}) != 4:
            raise ValueError("Elige cuatro columnas distintas para el seguimiento.")
        return self


class SnapshotRow(StrictModel):
    sku: Sku
    price: Amount
    stock: int | None = Field(default=None, ge=0, le=1_000_000)


class Snapshot(StrictModel):
    updated: Moment
    rows: list[SnapshotRow] = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def check(self):
        if self.updated.utcoffset() is None:
            raise ValueError("Usa una fecha con zona horaria.")
        if len({r.sku.casefold() for r in self.rows}) != len(self.rows):
            raise ValueError("Cada SKU debe ser único.")
        return self


class Agenda(StrictModel):
    calendar: ResourceId
    weekdays: set[int] = Field(default_factory=lambda: {0, 1, 2, 3, 4}, min_length=1, max_length=7)
    opens: int = Field(default=9, ge=0, le=23)
    closes: int = Field(default=18, ge=1, le=24)
    min_notice_hours: int = Field(default=2, ge=0, le=72)
    max_minutes: int = Field(default=60, ge=15, le=240)
    preauthorized: list[EmailStr] = Field(default_factory=list, max_length=10)

    @model_validator(mode="after")
    def hours(self):
        if self.opens >= self.closes or any(day not in range(7) for day in self.weekdays):
            raise ValueError("Revisa días y horas de atención.")
        return self


class RecipeConfig(StrictModel):
    title: Label
    account_id: UUID
    prices: PriceTable | None = None
    snapshot: Snapshot | None = None
    leads: LeadTable | None = None
    template: DriveItem
    folder: DriveItem
    # Basis points set explicitly by the business after reviewing its pricing policy.
    tax_bps: int = Field(ge=0, le=10000)
    tax_mode: Literal["included", "added"]
    agenda: Agenda | None = None
    contacts: Literal["off", "read", "write"] = "off"
    mail_subject: Label = "Cotización solicitada"
    mail_body: str = Field(default="Adjuntamos la cotización solicitada.", min_length=1, max_length=4000)
    max_quote_total: Amount | None = None
    voice_tools: set[
        Literal[
            "quote",
            "mail",
            "price",
            "stock",
            "availability",
            "meeting_create",
            "meeting_update",
            "meeting_cancel",
            "contact_find",
            "contact_create",
            "lead",
        ]
    ] = Field(
        default_factory=lambda: {"quote"},
    )
    blocks: Literal["commercial_quote"] = "commercial_quote"

    @model_validator(mode="after")
    def price_source(self):
        if (self.prices is None) == (self.snapshot is None):
            raise ValueError("Elige una tabla en vivo o una importación con fecha.")
        if (
            self.voice_tools & {"availability", "meeting_create", "meeting_update", "meeting_cancel"}
            and not self.agenda
        ):
            raise ValueError("Selecciona calendario antes de exponer herramientas de agenda.")
        if "stock" in self.voice_tools and not (
            (self.prices and self.prices.stock)
            or (self.snapshot and any(r.stock is not None for r in self.snapshot.rows))
        ):
            raise ValueError("Selecciona una fuente de stock antes de exponer la herramienta.")
        if "contact_find" in self.voice_tools and self.contacts == "off":
            raise ValueError("Autoriza lectura de contactos antes de exponer la herramienta.")
        if "contact_create" in self.voice_tools and self.contacts != "write":
            raise ValueError("Autoriza escritura de contactos antes de exponer la herramienta.")
        if "lead" in self.voice_tools and not self.leads:
            raise ValueError("Selecciona la tabla de seguimiento antes de exponer la herramienta.")
        return self


class Line(StrictModel):
    sku: Sku
    quantity: int = Field(ge=1, le=1000)


class QuoteInput(StrictModel):
    name: Label
    email: EmailStr
    lines: list[Line] = Field(min_length=1, max_length=12)
    notes: str = Field(default="", max_length=500)

    @model_validator(mode="after")
    def distinct_skus(self):
        if len({line.sku.casefold() for line in self.lines}) != len(self.lines):
            raise ValueError("Consolida cada producto en una sola línea.")
        return self


class QuoteAction(QuoteInput):
    kind: Literal["quote"]


class MailAction(StrictModel):
    kind: Literal["mail"]
    document_job: UUID
    email: EmailStr
    subject: Label
    message: str = Field(min_length=1, max_length=4000)
    formats: set[Literal["docx", "pdf"]] = Field(min_length=1, max_length=2)


class CatalogAction(StrictModel):
    kind: Literal["price", "stock"]
    sku: Sku


class ContactAction(StrictModel):
    kind: Literal["contact_find", "contact_create", "lead"]
    email: EmailStr
    name: Label | None = None
    reason: str = Field(default="", max_length=500)

    @model_validator(mode="after")
    def name_required(self):
        if self.kind != "contact_find" and not self.name:
            raise ValueError("Indica el nombre del prospecto.")
        return self


class MeetingAction(StrictModel):
    kind: Literal["availability", "meeting_create", "meeting_update"]
    start: Moment
    end: Moment
    title: Label | None = None
    email: EmailStr | None = None
    appointment_id: UUID | None = None

    @model_validator(mode="after")
    def dates(self):
        from datetime import timedelta

        if (
            self.start.utcoffset() is None
            or self.end.utcoffset() is None
            or not timedelta(0) < self.end - self.start <= timedelta(days=7)
        ):
            raise ValueError("Usa un intervalo de hasta siete días con zona horaria.")
        if self.kind == "meeting_create" and (not self.title or not self.email):
            raise ValueError("Indica el asunto y el correo de la cita.")
        if self.kind == "meeting_update" and not self.appointment_id:
            raise ValueError("Elige una cita creada desde VOZ.")
        return self


class CancelAction(StrictModel):
    kind: Literal["meeting_cancel"]
    appointment_id: UUID


Action = Annotated[
    QuoteAction | MailAction | CatalogAction | ContactAction | MeetingAction | CancelAction,
    Field(discriminator="kind"),
]


class JobRequest(StrictModel):
    recipe_id: UUID
    request_id: UUID
    action: Action
    test: bool = False


class CallQuote(QuoteInput):
    conversation_id: str = Field(min_length=8, max_length=120, pattern=r"^[A-Za-z0-9_-]+$")
