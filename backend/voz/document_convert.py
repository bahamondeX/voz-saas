"""Isolated, bounded extraction. Never executes macros or follows document links."""
import io
import re
import sys
import zipfile
from pathlib import Path


def convert(raw, name):
    ext = Path(name).suffix.lower()
    if ext == ".pdf":
        from pypdf import PdfReader
        if not raw.startswith(b"%PDF-"):
            raise ValueError("Formato PDF inválido")
        reader = PdfReader(io.BytesIO(raw))
        root = reader.trailer["/Root"]
        if "/OpenAction" in root or "/AA" in root or "/AcroForm" in root or (
            "/Names" in root and ("/JavaScript" in root["/Names"] or "/EmbeddedFiles" in root["/Names"])
        ):
            raise ValueError("PDF con contenido activo")
        if reader.is_encrypted or len(reader.pages) > 100:
            raise ValueError("PDF cifrado o de más de 100 páginas")
        text = ""
        extracted = []
        for i, page in enumerate(reader.pages):
            page_text = page.extract_text() or ""
            extracted.append(page_text)
            text += f"\n\n## Página {i + 1}\n\n" + page_text
            if len(text) > 60000:
                raise ValueError("Demasiado texto; divide el documento")
        if not re.search(r"\w{3}", " ".join(extracted)):
            raise ValueError("PDF sin texto; necesita OCR")
    elif ext in (".docx", ".xlsx"):
        expected = "word/document.xml" if ext == ".docx" else "xl/workbook.xml"
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            members = archive.infolist()
            if sum(f.file_size for f in members) > 20_000_000 or len(members) > 2000:
                raise ValueError("Documento demasiado grande al descomprimir")
            names = {f.filename.lower() for f in members}
            if expected not in names or any(
                re.search(r"(vbaproject|activex|/embeddings/|/externallinks/)", n) for n in names
            ):
                raise ValueError("Formato incorrecto o contenido activo")
        if ext == ".xlsx":
            return spreadsheet_markdown(raw, name)
        from docx import Document
        doc = Document(io.BytesIO(raw))
        parts = []
        for p in doc.paragraphs:
            prefix = "#" * min(int(p.style.name[-1]), 6) + " " if re.fullmatch(r"Heading [1-6]", p.style.name or "") else ""
            parts.append(prefix + p.text)
        for table in doc.tables:
            for i, row in enumerate(table.rows):
                parts.append("| " + " | ".join(c.text.replace("|", "\\|").replace("\n", " ") for c in row.cells) + " |")
                if i == 0:
                    parts.append("| " + " | ".join("---" for _ in row.cells) + " |")
        text = "\n\n".join(parts)
    elif ext in (".txt", ".md", ".csv"):
        text = raw.decode("utf-8-sig")
        if "\x00" in text or raw.startswith((b"%PDF", b"PK\x03\x04")):
            raise ValueError("El contenido no es texto UTF-8")
        if ext == ".csv":
            import csv
            rows = csv.reader(io.StringIO(text), strict=True)
            text = table_markdown(rows)
    else:
        raise ValueError("Formato no admitido")
    return finish(text, name)


def finish(text, name):
    text = text.replace("\x00", "").strip()
    if not text or not re.search(r"\w{3}", text):
        raise ValueError("No hay texto legible. Los PDF escaneados necesitan OCR antes de subirlos")
    if len(text) > 60000:
        raise ValueError("El texto supera 60.000 caracteres; divide el archivo")
    title = re.sub(r"[\r\n#<>]", " ", Path(name).stem)[:140]
    return f"# {title}\n\n{text}\n"


def table_markdown(rows):
    lines = []
    for i, row in enumerate(rows):
        if i >= 1000 or len(row) > 50:
            raise ValueError("Máximo 1.000 filas y 50 columnas por tabla")
        values = [("" if c is None else str(c)).replace("|", r"\|").replace("\r", " ").replace("\n", " ") for c in row]
        lines.append("| " + " | ".join(values) + " |")
        if i == 0:
            lines.append("| " + " | ".join("---" for _ in row) + " |")
    return "\n".join(lines)


def spreadsheet_markdown(raw, name):
    from openpyxl import load_workbook

    book = load_workbook(io.BytesIO(raw), read_only=True, data_only=True, keep_links=False)
    try:
        if len(book.worksheets) > 10:
            raise ValueError("Máximo 10 hojas")
        parts = []
        for sheet in book.worksheets:
            title = re.sub(r"[\r\n#<>]", " ", sheet.title)
            table = table_markdown(sheet.values)
            if table:
                parts.append(f"## Hoja {title}\n\n{table}")
        return finish("\n\n".join(parts), name)
    finally:
        book.close()


if __name__ == "__main__":
    try:
        import resource
        resource.setrlimit(resource.RLIMIT_CPU, (10, 10))
        if sys.platform != "darwin":
            resource.setrlimit(resource.RLIMIT_AS, (256 * 1024 * 1024, 256 * 1024 * 1024))
        print(convert(sys.stdin.buffer.read(5_000_001), sys.argv[1]))
    except Exception:  # noqa: BLE001 - the isolated process returns a generic failure
        sys.exit(2)
