"""Downloadable templates and illustrative data for VOZ documents."""

import csv
from functools import lru_cache
from io import BytesIO, StringIO
from zipfile import ZIP_DEFLATED, ZipFile

from docx import Document
from openpyxl import Workbook
from openpyxl.worksheet.table import Table, TableStyleInfo

from .commerce_actions import MARKERS
from .presentations import presentation_template

CATALOG = (
    ("SKU", "Precio", "Stock", "Actualizado"),
    ("EJEMPLO-01", 100.00, 5, "2026-11-25"),
    ("EJEMPLO-02", 250.50, 2, "2026-11-25"),
)
FOLLOW_UP = (
    ("Referencia", "Nombre", "Correo", "Motivo"),
    ("EJEMPLO-01", "Contacto ilustrativo", "ejemplo@example.com", "Solicitó información (ejemplo)"),
)


def quote_template():
    document = Document()
    document.add_heading("Cotización comercial", 0)
    labels = ("Cliente", "Fecha", "Referencia", "Detalle", "Subtotal", "Impuesto", "Total PEN")
    for marker, label in zip(MARKERS, labels, strict=True):
        document.add_paragraph(label + ": {{" + marker + "}}")
    document.add_paragraph("Documento para revisión comercial.")
    output = BytesIO()
    document.save(output)
    return output.getvalue()


def workbook(name, rows):
    book = Workbook()
    sheet = book.active
    sheet.title = name
    for row in rows:
        sheet.append(row)
    table = Table(displayName=name, ref=sheet.dimensions)
    table.tableStyleInfo = TableStyleInfo(name="TableStyleMedium4", showRowStripes=True)
    sheet.add_table(table)
    sheet.freeze_panes = "A2"
    for column, width in zip("ABCD", (22, 24, 28, 40), strict=True):
        sheet.column_dimensions[column].width = width
    if name == "CatalogoPrecios":
        for cell in sheet["B"][1:]:
            cell.number_format = '"S/ "0.00'
    output = BytesIO()
    book.save(output)
    return output.getvalue()


def csv_example(rows):
    output = StringIO(newline="")
    csv.writer(output).writerows(rows)
    return output.getvalue()


@lru_cache(maxsize=1)
def starter_kit():
    output = BytesIO()
    with ZipFile(output, "w", ZIP_DEFLATED) as archive:
        archive.writestr("plantilla-cotizacion.docx", quote_template())
        archive.writestr("plantilla-presentacion.pptx", presentation_template())
        archive.writestr("precios-ejemplo.xlsx", workbook("CatalogoPrecios", CATALOG))
        archive.writestr("seguimiento-ejemplo.xlsx", workbook("SeguimientoComercial", FOLLOW_UP))
        archive.writestr("precios-ejemplo.csv", csv_example(
            (CATALOG[0], *((sku, f"{price:.2f}", stock, updated) for sku, price, stock, updated in CATALOG[1:]))
        ))
        archive.writestr("seguimiento-encabezados.csv", csv_example(FOLLOW_UP[:1]))
        archive.writestr(
            "LEEME.txt",
            """KIT DE EJEMPLO VOZ
Los precios en PEN, cantidades, fechas y contactos son ilustrativos. Usa únicamente tus propios datos.
El laboratorio genera DOCX y PPTX editables para revisión sin conectar Microsoft.
Word: usa {{cliente}}, {{fecha}}, {{referencia}}, {{detalle}}, {{subtotal}}, {{impuesto}}, {{total}}.
PowerPoint: usa {{negocio}}, {{cliente}}, {{servicios}}, {{propuesta}}, {{proximos_pasos}}.
Coloca cada variable en un párrafo de texto o una celda. Los archivos deben carecer de contenido activo.
Excel: mapea las tablas CatalogoPrecios y SeguimientoComercial con sus encabezados originales.
Actualizado es texto AAAA-MM-DD compatible con el importador. Excel conserva Precio y Stock como números.
La carga a OneDrive y el envío por Outlook requieren una cuenta vinculada y los permisos aprobados.
""",
        )
    return output.getvalue()
