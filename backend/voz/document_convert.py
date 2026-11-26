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
        reader = PdfReader(io.BytesIO(raw))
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
    elif ext == ".docx":
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            if sum(f.file_size for f in archive.infolist()) > 20_000_000 or len(archive.infolist()) > 2000:
                raise ValueError("Documento demasiado grande al descomprimir")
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
    elif ext in (".txt", ".md", ".csv", ".html", ".htm"):
        text = raw.decode("utf-8-sig")
        if ext in (".html", ".htm"):
            from bs4 import BeautifulSoup
            from markdownify import markdownify
            soup = BeautifulSoup(text, "html.parser")
            for tag in soup(["script", "style", "iframe", "object"]):
                tag.decompose()
            text = markdownify(str(soup), heading_style="ATX")
        elif ext == ".csv":
            import csv
            rows = list(csv.reader(io.StringIO(text)))
            text = "\n".join("| " + " | ".join(c.replace("|", "\\|").replace("\n", " ") for c in row) + " |" for row in rows)
            if rows:
                lines = text.splitlines()
                lines.insert(1, "| " + " | ".join("---" for _ in rows[0]) + " |")
                text = "\n".join(lines)
    else:
        raise ValueError("Formato no admitido")
    text = text.replace("\x00", "").strip()
    if not text or not re.search(r"\w{3}", text):
        raise ValueError("No hay texto legible. Los PDF escaneados necesitan OCR antes de subirlos")
    if len(text) > 60000:
        raise ValueError("El texto supera 60.000 caracteres; divide el archivo")
    title = re.sub(r"[\r\n#<>]", " ", Path(name).stem)[:140]
    return f"# {title}\n\n{text}\n"


if __name__ == "__main__":
    try:
        import resource
        resource.setrlimit(resource.RLIMIT_CPU, (10, 10))
        if sys.platform != "darwin":
            resource.setrlimit(resource.RLIMIT_AS, (256 * 1024 * 1024, 256 * 1024 * 1024))
        print(convert(sys.stdin.buffer.read(5_000_001), sys.argv[1]))
    except Exception:
        sys.exit(2)
