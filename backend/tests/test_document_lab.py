import json
import xml.etree.ElementTree as ET
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile

import respx
from docx import Document
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from pptx import Presentation
from sqlalchemy import select
from test_platform import ORIGIN, account, env, headers, ob_session  # noqa: F401

from voz.commerce_actions import MARKERS, iso_date, money
from voz.commerce_starter import quote_template, starter_kit
from voz.db import User, Workspace
from voz.document_lab import render_slot
from voz.main import app
from voz.presentations import presentation_template

API = "/api/v1/document-lab"
QUOTE = {"client": "Cliente A", "lines": [{"concept": "Visita técnica", "quantity": 2, "price": "100.00"}],
         "tax_mode": "added", "tax_rate": "18"}
PITCH = {"business": "Negocio de prueba", "client": "Cliente B", "services": ["Diagnóstico", "Implementación"],
         "proposal": "Un proyecto piloto", "next_steps": ["Confirmar el alcance"]}


def post(client, kind, data, *, template=None, auth=None):
    files = {"template": (f"plantilla.{kind}", template)} if template is not None else None
    return client.post(f"{API}/{kind}", data={"payload": json.dumps(data)},
                       files=files, headers=auth if auth is not None else headers(client))


def xml_text(kind, output):
    prefix, namespace = (
        ("word/document.xml", "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}") if kind == "docx"
        else ("ppt/slides/slide", "{http://schemas.openxmlformats.org/drawingml/2006/main}")
    )
    with ZipFile(BytesIO(output)) as package:
        parts = sorted(name for name in package.namelist() if name.startswith(prefix) and name.endswith(".xml"))
        return [" ".join(node.text or "" for node in ET.fromstring(package.read(part)).iter(namespace + "t"))
                for part in parts]


def rewrite(blob, name, content):
    result = BytesIO()
    with ZipFile(BytesIO(blob)) as source, ZipFile(result, "w", ZIP_DEFLATED) as target:
        for item in source.namelist():
            if item != name:
                target.writestr(item, source.read(item))
        target.writestr(name, content)
    return result.getvalue()


def test_ob_auth_csrf_isolation_and_no_usage(env):  # noqa: F811
    client, other = account(), account("two@example.com")
    with env() as db:
        from voz.ob_auth import bind_identity
        bind_identity(db, "ob-a", db.scalar(select(User).where(User.email == "one@example.com")))
        bind_identity(db, "ob-b", db.scalar(select(User).where(User.email == "two@example.com")))
    with respx.mock as mocked:
        ob_session(mocked)
        assert TestClient(app).get(API + "/docx/template").status_code == 401
        assert post(client, "docx", QUOTE, auth={"Origin": ORIGIN, "X-VOZ-Request": "1"}).status_code == 401
        client.cookies.set("ob_fixture", "ob-a")
        other.cookies.set("ob_fixture", "ob-b")
        assert post(client, "docx", QUOTE, auth={"Origin": ORIGIN}).status_code == 403
        assert post(client, "docx", QUOTE, auth={"Origin": "https://other.example", "X-VOZ-Request": "1"}).status_code == 403
        write = {"Origin": ORIGIN, "X-VOZ-Request": "1"}
        preview = post(client, "docx", QUOTE, auth=write)
        assert preview.status_code == 200
        assert preview.headers["X-VOZ-Total"] == "236.00"
        assert preview.headers["Cache-Control"] == "no-store"
        text = xml_text("docx", preview.content)[0]
        assert all(value in text for value in ("BORRADOR DE PRUEBA", "Cliente A", "S/ 236.00", "S/ 36.00", "Visita técnica"))
        second = post(other, "pptx", PITCH, auth=write)
        assert second.status_code == 200
        slides = xml_text("pptx", second.content)
        assert len(slides) == 4 and all("BORRADOR DE PRUEBA" in slide for slide in slides)
        assert "Cliente A" not in " ".join(slides)
        assert "Un proyecto piloto" in " ".join(slides)
    with env() as db:
        assert [w.balance_cents for w in db.scalars(select(Workspace))] == [0, 0]


def test_tax_policies_and_template_markers(env):  # noqa: F811
    client = account()
    document = Document()
    first = document.add_paragraph("Marca propia ")
    first.add_run("{{clie").bold = True
    first.add_run("nte}}").italic = True
    for key in MARKERS[1:]:
        document.add_paragraph("{{" + key + "}}")
    buf = BytesIO()
    document.save(buf)
    response = post(client, "docx", {**QUOTE, "tax_mode": "included"}, template=buf.getvalue())
    assert response.status_code == 200
    assert (response.headers["X-VOZ-Subtotal"], response.headers["X-VOZ-Tax"], response.headers["X-VOZ-Total"]) == (
        "169.49", "30.51", "200.00"
    )
    generated = Document(BytesIO(response.content))
    assert generated.paragraphs[1].runs[1].bold
    assert generated.paragraphs[1].text == "Marca propia Cliente A"

    no_tax = post(client, "docx", {**QUOTE, "tax_mode": "no_tax", "tax_rate": None})
    assert no_tax.headers["X-VOZ-Tax"] == "0.00" and no_tax.headers["X-VOZ-Total"] == "200.00"
    assert post(client, "docx", {**QUOTE, "tax_mode": "no_tax"}).status_code == 422
    bad = Document()
    bad.add_paragraph("{{cliente}}")
    buf = BytesIO()
    bad.save(buf)
    response = post(client, "docx", QUOTE, template=buf.getvalue())
    assert response.status_code == 422 and "{{total}}" in response.json()["detail"]

    deck = Presentation(BytesIO(presentation_template()))
    frame = deck.slides[0].shapes[1].text_frame
    run = frame.paragraphs[0].runs[0]
    run.font.bold = True
    result = BytesIO()
    deck.save(result)
    response = post(client, "pptx", PITCH, template=result.getvalue())
    assert response.status_code == 200
    opened = Presentation(BytesIO(response.content))
    assert opened.slides[0].shapes[1].text_frame.paragraphs[0].runs[0].font.bold
    assert opened.slide_width == deck.slide_width


def test_upload_and_rate_limits(env):  # noqa: F811
    client = account()
    template = quote_template()
    bad_cases = [
        b"bad ZIP",
        rewrite(template, "word/embeddings/object.xml", "<x/>"),
        rewrite(template, "_rels/suspect.xml", '<!DOCTYPE x [<!ENTITY test "data">]><x/>'),
        rewrite(template, "_rels/suspect.rels",
                '<Relationships><Relationship TargetMode="External" Target="https://example.com"/></Relationships>'),
        rewrite(template, "word/huge.xml", "<x>" + "a" * 1_600_000 + "</x>"),
        b"x" * 221_001,
    ]
    for bad in bad_cases:
        assert post(client, "docx", QUOTE, template=bad).status_code == 422
    assert post(client, "docx", QUOTE, template=b"x" * 256_001).status_code == 413
    with render_slot:
        assert post(client, "docx", QUOTE).status_code == 429
    assert post(client, "docx", QUOTE).status_code == 200
    assert post(client, "docx", QUOTE).status_code == 429


def test_spreadsheets_contains_real_tables_and_importable_values():
    with ZipFile(BytesIO(starter_kit())) as kit:
        prices = load_workbook(BytesIO(kit.read("precios-ejemplo.xlsx"))).active
        assert prices.tables["CatalogoPrecios"].ref == "A1:D3"
        assert [cell.value for cell in prices[1]] == ["SKU", "Precio", "Stock", "Actualizado"]
        assert prices["B3"].data_type == prices["C3"].data_type == "n"
        assert str(money(prices["B3"].value)) == "250.50"
        assert iso_date(prices["D3"].value) == "2026-11-25"
        assert kit.read("precios-ejemplo.csv").startswith(b"SKU,Precio,Stock,Actualizado")
        follow = load_workbook(BytesIO(kit.read("seguimiento-ejemplo.xlsx"))).active
        assert follow.tables["SeguimientoComercial"].ref == "A1:D2"
        assert [cell.value for cell in follow[1]] == ["Referencia", "Nombre", "Correo", "Motivo"]
        assert kit.read("seguimiento-encabezados.csv").strip() == b"Referencia,Nombre,Correo,Motivo"
