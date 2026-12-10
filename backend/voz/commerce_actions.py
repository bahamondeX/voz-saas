"""Typed Microsoft actions and document generation."""

import hashlib
import re
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from io import BytesIO
from urllib.parse import urlsplit
from zipfile import BadZipFile, ZipFile
from zoneinfo import ZoneInfo

from docx import Document
from docx.opc.exceptions import PackageNotFoundError
from lxml.etree import XMLSyntaxError
from pypdf import PdfReader
from pypdf.errors import PdfReadError

from .document_templates import TemplateError, replace_markers, required_markers, validate_template
from .microsoft import GraphError, item_path, segment

LIMA = ZoneInfo("America/Lima")
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
PDF = "application/pdf"
MARKERS = ("cliente", "fecha", "referencia", "detalle", "subtotal", "impuesto", "total")


def item(resource):
    return item_path(resource.drive, resource.item)


def table(resource):
    return f"{item(resource)}/workbook/tables/{segment(resource.table)}"


async def excel(graph, resource, fields):
    response = await graph.request("GET", table(resource) + "/range")
    values = response.get("values") or []
    if not values or len(values) > 1001 or len(values[0]) > 50:
        raise GraphError("tabla_limite_o_vacia")
    labels = values[0]
    if len(set(labels)) != len(labels) or not set(fields).issubset(labels):
        raise GraphError("columnas_invalidas")
    return labels, [dict(zip(labels, row, strict=True)) for row in values[1:]]


def money(value):
    try:
        amount = Decimal(str(value))
        if not amount.is_finite() or amount < 0 or amount > 10_000_000 or amount != round(amount, 2):
            raise ValueError
        return amount.quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError) as exc:
        raise GraphError("precio_invalido") from exc


def iso_date(value):
    try:
        return date.fromisoformat(str(value)).isoformat()
    except ValueError as exc:
        raise GraphError("fecha_stock_invalida") from exc


async def catalog(graph, cfg, skus, *, stock=False):
    if cfg.snapshot:
        rows = {r.sku.casefold(): r for r in cfg.snapshot.rows}
        result = {}
        for sku in skus:
            if sku.casefold() not in rows:
                raise GraphError("sku_no_encontrado")
            row = rows[sku.casefold()]
            if stock and row.stock is None:
                raise GraphError("stock_no_configurado")
            result[sku] = {
                "price": str(row.price),
                "stock": row.stock,
                "updated": cfg.snapshot.updated.isoformat(),
                "source": "importacion",
            }
        return result
    source = cfg.prices
    fields = [source.sku, source.price]
    if stock:
        if not source.stock or not source.updated:
            raise GraphError("stock_no_configurado")
        fields.extend((source.stock, source.updated))
    _, rows = await excel(graph, source, fields)
    result = {}
    for sku in skus:
        hits = [row for row in rows if str(row[source.sku]).strip().casefold() == sku.casefold()]
        if len(hits) != 1:
            raise GraphError("sku_no_encontrado" if not hits else "sku_duplicado")
        row = hits[0]
        out = {"price": str(money(row[source.price])), "source": "excel_en_vivo"}
        if stock:
            quantity = row[source.stock]
            if type(quantity) is not int or quantity < 0:
                raise GraphError("stock_invalido")
            out.update(stock=quantity, updated=iso_date(row[source.updated]))
        result[sku] = out
    return result


def calculate(lines, prices, cfg):
    rows = []
    for line in lines:
        price = money(prices[line.sku]["price"])
        rows.append(
            {
                "sku": line.sku,
                "quantity": line.quantity,
                "price": str(price),
                "line": str(price * line.quantity),
            }
        )
    base = sum(Decimal(row["line"]) for row in rows)
    rate = Decimal(cfg.tax_bps) / 10000
    if cfg.tax_mode == "included":
        tax = (base * rate / (1 + rate)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        subtotal, total = base - tax, base
    else:
        tax = (base * rate).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        subtotal, total = base, base + tax
    return {"subtotal": str(subtotal), "tax": str(tax), "total": str(total), "rows": rows, "currency": "PEN"}


def paragraphs(document):
    yield from document.paragraphs
    for table_ in document.tables:
        for row in table_.rows:
            for cell in row.cells:
                yield from cell.paragraphs


def render(template, fields, *, draft=False):
    if draft:
        template = validate_template(template, "docx")
    try:
        with ZipFile(BytesIO(template)) as package:
            entries = package.infolist()
            if (
                len(entries) > 300
                or sum(entry.file_size for entry in entries) > 15_000_000
                or any(
                    re.search(r"vbaProject|activeX|embeddings", e.filename, re.IGNORECASE) for e in entries
                )
            ):
                raise GraphError("plantilla_no_admitida")
        document = Document(BytesIO(template))
        if any(rel.is_external for part in document.part.package.parts for rel in part.rels.values()):
            raise GraphError("plantilla_con_enlaces_externos")
        found = set()
        for paragraph in paragraphs(document):
            if draft:
                replace_markers(paragraph.runs, fields, found)
                continue
            for run in paragraph.runs:
                if re.search(r"\{\{.*?\}\}", run.text):

                    def substitute(match):
                        key = match[1]
                        if key not in fields:
                            raise GraphError("plantilla_variables_invalidas")
                        found.add(key)
                        return fields[key]

                    run.text = re.sub(r"\{\{(\w+)\}\}", substitute, run.text)
        if draft:
            required_markers(found, MARKERS)
            first = document.paragraphs[0] if document.paragraphs else document.add_paragraph()
            first.insert_paragraph_before().add_run("BORRADOR DE PRUEBA · Cotización comercial").bold = True
        elif not set(MARKERS) <= found:
            raise GraphError("plantilla_variables_incompletas")
        output = BytesIO()
        document.save(output)
        if output.tell() > 1_300_000:
            raise GraphError("documento_excede_limite")
        return output.getvalue()
    except TemplateError:
        raise
    except (BadZipFile, PackageNotFoundError, XMLSyntaxError, KeyError, ValueError) as exc:
        raise GraphError("plantilla_docx_invalida") from exc


async def template_for(graph, cfg, expected=None):
    template = await graph.request("GET", item(cfg.template) + "/content", download=True, limit=1_300_000)
    fingerprint = hashlib.sha256(template).hexdigest()
    if expected and fingerprint != expected:
        raise GraphError("plantilla_modificada")
    return template, fingerprint


async def pdf_for(graph, resource):
    data = await graph.request(
        "GET", item(resource) + "/content", params={"format": "pdf"}, download=True, limit=1_300_000
    )
    try:
        if not PdfReader(BytesIO(data), strict=True).pages:
            raise GraphError("conversion_no_confirmada")
    except (PdfReadError, ValueError) as exc:
        raise GraphError("conversion_no_confirmada") from exc
    return data


def safe_link(link):
    url = urlsplit(link or "")
    if (
        url.scheme == "https"
        and url.hostname
        and url.hostname.endswith((".sharepoint.com", ".onedrive.com", ".1drv.com"))
        and not url.username
        and not url.password
    ):
        return link
    return None


def file_record(data, folder, filename):
    parent = data.get("parentReference") if isinstance(data, dict) else None
    if (not isinstance(parent, dict) or not isinstance(data.get("id"), str) or not data["id"]
            or data.get("name") != filename or parent.get("driveId") != folder.drive
            or parent.get("id") != folder.item or data.get("remoteItem")):
        raise GraphError("archivo_no_coincide", uncertain=True)
    return {"drive": folder.drive, "item": data["id"], "url": safe_link(data.get("webUrl"))}


async def upload(graph, folder, filename, content, content_type):
    # A unique filename is assigned by the persisted job. Never overwrite after approval.
    return await graph.request(
        "PUT",
        item(folder) + f":/{segment(filename)}:/content",
        content=content,
        headers={"Content-Type": content_type},
        params={"@microsoft.graph.conflictBehavior": "fail"},
        write=True,
    )


async def free(graph, agenda, start, end, *, ignore=None):
    path = f"/me/calendars/{segment(agenda.calendar)}/calendarView"
    events = await graph.collection(
        path,
        {
            "startDateTime": start.isoformat(),
            "endDateTime": end.isoformat(),
            "$select": "id,isCancelled,showAs",
            "$top": 100,
        },
    )
    return not any(
        (ignore is None or event.get("id") != ignore)
        and not event.get("isCancelled")
        and event.get("showAs") != "free"
        for event in events
    )


def check_booking(agenda, start, end):
    local, last = start.astimezone(LIMA), end.astimezone(LIMA)
    minutes = local.hour * 60 + local.minute
    end_minutes = last.hour * 60 + last.minute + bool(last.second or last.microsecond)
    if (
        local.weekday() not in agenda.weekdays
        or start < datetime.now(UTC) + timedelta(hours=agenda.min_notice_hours)
        or end - start > timedelta(minutes=agenda.max_minutes)
        or local.date() != last.date()
        or not agenda.opens * 60 <= minutes < end_minutes <= agenda.closes * 60
    ):
        raise GraphError("fuera_de_reglas_de_agenda")


def times(start, end):
    def moment(value):
        return {"dateTime": value.astimezone(UTC).replace(tzinfo=None).isoformat(), "timeZone": "UTC"}

    return {"start": moment(start), "end": moment(end)}


def same_utc_time(observed, expected):
    try:
        return (observed["timeZone"] == "UTC"
                and datetime.fromisoformat(observed["dateTime"]) == datetime.fromisoformat(expected["dateTime"]))
    except (KeyError, TypeError, ValueError):
        return False


def literal(value):
    return str(value).replace("'", "''")


async def contacts(graph, email):
    return await graph.collection(
        "/me/contacts",
        {
            "$filter": f"emailAddresses/any(a:a/address eq '{literal(email)}')",
            "$select": "id,displayName,emailAddresses",
            "$top": 25,
        },
    )


async def lead_row(graph, cfg, key, name, email, reason):
    fields = [cfg.key, cfg.name, cfg.email, cfg.reason]
    labels, rows = await excel(graph, cfg, fields)
    match = [row for row in rows if row[cfg.key] == key]
    if len(match) > 1:
        raise GraphError("seguimiento_duplicado")
    data = dict(zip(fields, [key, name, email, reason], strict=True))
    # User-supplied values must remain text in the workbook.
    escaped = {field: "'" + value if value.lstrip().startswith(("=", "+", "-", "@")) else value
               for field, value in data.items()}
    if match:
        if any(match[0][field] not in (data[field], escaped[field]) for field in fields):
            raise GraphError("seguimiento_no_coincide")
        return None
    return [escaped.get(label, "") for label in labels]
