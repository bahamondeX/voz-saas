"""Authenticated previews. Inputs and rendered files exist only for the HTTP request."""

from datetime import datetime
from decimal import Decimal
from functools import lru_cache
from threading import Lock
from types import SimpleNamespace
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError
from sqlalchemy.orm import Session as DB

from .commerce_actions import DOCX, LIMA, calculate, render
from .commerce_starter import quote_template
from .db import get_db
from .document_templates import MAX_TEMPLATE, TemplateError
from .microsoft import GraphError
from .presentations import PPTX, presentation_template, render_presentation
from .security import current_user, throttle, workspace_for

router = APIRouter(prefix="/api/v1/document-lab")
render_slot = Lock()  # One render per API process. The pilot runs one API worker.
Kind = Literal["docx", "pptx"]
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Detail = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=420)]
FORMATS = {"docx": ("cotizacion", DOCX), "pptx": ("presentacion", PPTX)}


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class QuoteLine(Payload):
    concept: ShortText
    quantity: Annotated[int, Field(strict=True, ge=1, le=1000)]
    price: Annotated[str, StringConstraints(pattern=r"^[0-9]{1,8}(?:\.[0-9]{1,2})?$")]


class Quote(Payload):
    client: ShortText
    lines: list[QuoteLine] = Field(min_length=1, max_length=20)
    tax_mode: Literal["no_tax", "included", "added"]
    tax_rate: Annotated[str, StringConstraints(pattern=r"^(?:[0-9]{1,2}|100)(?:\.[0-9]{1,2})?$")] | None


class Pitch(Payload):
    business: ShortText
    client: ShortText
    services: list[ShortText] = Field(min_length=1, max_length=5)
    proposal: Detail
    next_steps: list[ShortText] = Field(min_length=1, max_length=5)


def attachment(kind, content, *, template=False, totals=None):
    label, mime = FORMATS[kind]
    prefix = "plantilla" if template else "borrador"
    headers = {"Content-Disposition": f'attachment; filename="{prefix}-{label}.{kind}"'}
    if totals:
        headers.update({f"X-VOZ-{key}": totals[key] for key in ("subtotal", "tax", "total")})
    return Response(content, media_type=mime, headers=headers)


@lru_cache(maxsize=2)
def initial_template(kind):
    return quote_template() if kind == "docx" else presentation_template()


@router.get("/{kind}/template")
def download_template(kind: Kind, user=Depends(current_user), db: DB = Depends(get_db)):
    workspace_for(db, user)
    return attachment(kind, initial_template(kind), template=True)


def quote_values(data):
    rate = Decimal(data.tax_rate) if data.tax_rate is not None else None
    if data.tax_mode == "no_tax" and rate is not None:
        raise TemplateError("Deja la tasa vacía si eliges sin impuesto.")
    if data.tax_mode != "no_tax" and (rate is None or not 0 < rate <= 100):
        raise TemplateError("Indica la tasa explícitamente, entre 0,01 % y 100 %.")
    config = SimpleNamespace(tax_mode=data.tax_mode, tax_bps=int((rate or 0) * 100))
    keys = [str(index) for index in range(len(data.lines))]
    lines = [SimpleNamespace(sku=key, quantity=row.quantity) for key, row in zip(keys, data.lines, strict=True)]
    catalog = {key: {"price": row.price} for key, row in zip(keys, data.lines, strict=True)}
    totals = calculate(lines, catalog, config)
    detail = "\n".join(
        f"{item.concept} · {row['quantity']} × S/ {row['price']} = S/ {row['line']}"
        for item, row in zip(data.lines, totals["rows"], strict=True)
    )
    tax = {
        "no_tax": "Sin impuesto",
        "included": "Incluido",
        "added": "Añadido",
    }[data.tax_mode]
    if rate is not None:
        tax += f" ({rate} %)"
    return {
        "cliente": data.client,
        "fecha": datetime.now(LIMA).date().isoformat(),
        "referencia": "Vista previa VOZ",
        "detalle": detail,
        "subtotal": "S/ " + totals["subtotal"],
        "impuesto": f"{tax} · S/ {totals['tax']}",
        "total": "S/ " + totals["total"],
    }, totals


@router.post("/{kind}")
def preview_document(
    kind: Kind,
    payload: Annotated[str, Form()],
    template: Annotated[UploadFile | None, File()] = None,
    user=Depends(current_user),
    db: DB = Depends(get_db),
):
    workspace = workspace_for(db, user)
    throttle(db, "document-preview:" + workspace.id, 8, 60)
    if not render_slot.acquire(blocking=False):
        raise HTTPException(429, "Hay otro documento en preparación. Reintenta en unos segundos.")
    try:
        if len(payload) > 12_000:
            raise TemplateError("Reduce el texto o la cantidad de conceptos de la vista previa.")
        blob = template.file.read(MAX_TEMPLATE + 1) if template else initial_template(kind)
        if template and not (template.filename or "").lower().endswith("." + kind):
            raise TemplateError(f"Selecciona una plantilla .{kind}.")
        if kind == "docx":
            fields, totals = quote_values(Quote.model_validate_json(payload))
            return attachment(kind, render(blob, fields, draft=True), totals=totals)
        data = Pitch.model_validate_json(payload)
        fields = {
            "negocio": data.business, "cliente": data.client, "servicios": " • ".join(data.services),
            "propuesta": data.proposal, "proximos_pasos": " • ".join(data.next_steps),
        }
        return attachment(kind, render_presentation(blob, fields))
    except ValidationError as exc:
        raise HTTPException(422, "Revisa los campos obligatorios, las cantidades y los importes con dos decimales.") from exc
    except TemplateError as exc:
        raise HTTPException(422, str(exc)) from exc
    except GraphError as exc:
        message = (
            "El precio unitario debe estar entre S/ 0,00 y S/ 10 000 000,00."
            if exc.code == "precio_invalido" else "Word no pudo generar el documento. Prueba con la plantilla inicial."
        )
        raise HTTPException(422, message) from exc
    finally:
        render_slot.release()
