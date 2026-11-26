"""Bounded validation and text replacement for uploaded Office templates."""

import re
from io import BytesIO
from pathlib import PurePosixPath
from zipfile import ZIP_DEFLATED, ZIP_STORED, BadZipFile, ZipFile

from lxml import etree
from PIL import Image

MAX_TEMPLATE = 220_000
TOKEN = re.compile(r"\{\{([a-z_]+)\}\}")
ACTIVE_PART = re.compile(r"vba|activex|embeddings|customui|webextensions|oleobject|control", re.IGNORECASE)
ACTIVE_ELEMENTS = {"altChunk", "object", "oleObj", "control", "externalData", "instrText", "fldSimple"}
PRINTER_PART = re.compile(r"(?:word|ppt)/printerSettings/printerSettings[0-9]+\.bin")
MAIN_TYPES = {
    "docx": ("word/document.xml", "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"),
    "pptx": ("ppt/presentation.xml", "application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"),
}


class TemplateError(ValueError):
    pass


def read_xml(data):
    root = etree.fromstring(data, parser=etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False))
    if root.getroottree().docinfo.doctype:
        raise TemplateError("La plantilla contiene declaraciones XML no admitidas.")
    return root


def check_image(blob, suffix):
    with Image.open(BytesIO(blob), formats=["PNG", "JPEG"]) as image:
        if image.width * image.height > 4_000_000 or getattr(image, "n_frames", 1) > 1:
            raise TemplateError("La plantilla contiene una imagen demasiado grande o animada.")
        if image.format != ("PNG" if suffix == ".png" else "JPEG"):
            raise TemplateError("El formato de una imagen no coincide con su extensión.")
        image.verify()


def validate_template(blob, kind):
    if len(blob) > MAX_TEMPLATE:
        raise TemplateError("La plantilla supera el límite de 220 KB.")
    main, content_type = MAIN_TYPES[kind]
    try:
        with ZipFile(BytesIO(blob)) as archive:
            entries = archive.infolist()
            names = {entry.filename for entry in entries}
            if (
                len(entries) > 160 or len(names) != len(entries)
                or sum(entry.file_size for entry in entries) > 5_000_000
                or any(entry.file_size > 1_500_000 or entry.file_size > 120 * max(entry.compress_size, 1)
                       for entry in entries)
            ):
                raise TemplateError("El archivo comprimido excede el límite de tamaño o complejidad.")
            if not {main, "[Content_Types].xml", "_rels/.rels"} <= names:
                raise TemplateError(f"Selecciona un archivo {kind.upper()} válido.")
            printer_parts = {name for name in names if PRINTER_PART.fullmatch(name)}
            rebuilt = {}
            node_count = 0
            for entry in entries:
                name = entry.filename
                if name in printer_parts:
                    continue
                suffix = ".rels" if name.endswith(".rels") else PurePosixPath(name).suffix.lower()
                if (
                    name.startswith("/") or any(part in ("", ".", "..") for part in name.split("/"))
                    or any(char in name for char in "\\%?#:") or ACTIVE_PART.search(name)
                    or entry.flag_bits & 1 or entry.compress_type not in (ZIP_DEFLATED, ZIP_STORED)
                    or suffix not in (".xml", ".rels", ".png", ".jpg", ".jpeg")
                ):
                    raise TemplateError("La plantilla contiene partes no admitidas. Retira macros y objetos incrustados.")
                data = archive.read(entry)
                if suffix in (".png", ".jpg", ".jpeg"):
                    check_image(data, suffix)
                    if printer_parts:
                        rebuilt[name] = data
                    continue
                root = read_xml(data)
                if name == "[Content_Types].xml" and not any(
                    child.get("PartName") == "/" + main and child.get("ContentType") == content_type
                    for child in root
                ):
                    raise TemplateError(f"Usa {kind.upper()} sin macros.")
                for item in root.iter():
                    node_count += 1
                    if node_count > 45_000:
                        raise TemplateError("La plantilla contiene demasiados elementos de Office.")
                    if not isinstance(item.tag, str):
                        continue
                    local = etree.QName(item).localname
                    if local in ACTIVE_ELEMENTS or ACTIVE_PART.search(item.get("ContentType", "")):
                        raise TemplateError("Retira los campos activos, macros y objetos de la plantilla.")
                    if local in ("hlinkClick", "hlinkMouseOver") and item.get("action"):
                        raise TemplateError("Retira las acciones interactivas de la plantilla PowerPoint.")
                    if suffix == ".rels" and local == "Relationship":
                        target = item.get("Target", "")
                        if item.get("TargetMode", "Internal") != "Internal" or re.search(r"[:%\\]|^//", target):
                            raise TemplateError("Retira los enlaces y las relaciones externas de la plantilla.")
                        if ACTIVE_PART.search(item.get("Type", "")):
                            raise TemplateError("Retira los objetos y complementos de la plantilla.")
                if printer_parts:
                    for item in list(root.iter()):
                        if item.getparent() is not None and isinstance(item.tag, str) and (
                            item.get("Type", "").endswith("/printerSettings")
                            or item.get("ContentType", "").endswith(".printerSettings")
                            or etree.QName(item).localname in ("printerSettings", "prnPr")
                        ):
                            item.getparent().remove(item)
                    rebuilt[name] = etree.tostring(root, encoding="UTF-8", xml_declaration=True)
            if printer_parts:
                result = BytesIO()
                with ZipFile(result, "w", ZIP_DEFLATED) as clean:
                    for name, data in rebuilt.items():
                        clean.writestr(name, data)
                return result.getvalue()
            return blob
    except (BadZipFile, etree.XMLSyntaxError, OSError, KeyError, RuntimeError, Image.DecompressionBombError) as exc:
        raise TemplateError(f"El archivo no es un {kind.upper()} compatible o está dañado.") from exc


def replace_markers(runs, fields, found):
    """Replace across formatted runs, keeping surrounding text styles."""
    text = "".join(run.text for run in runs)
    matches = list(TOKEN.finditer(text))
    residue = TOKEN.sub("", text)
    if "{{" in residue or "}}" in residue:
        raise TemplateError("Escribe cada marcador como {{variable}}, dentro del mismo párrafo.")
    if not matches:
        return
    spans = []
    offset = 0
    for run in runs:
        end = offset + len(run.text)
        spans.append((offset, end, run))
        offset = end
    for match in reversed(matches):
        name = match[1]
        if name not in fields:
            raise TemplateError(f"Marcador desconocido: {{{{{name}}}}}.")
        found.add(name)
        value = fields[name]
        for start, end, run in spans:
            if start >= match.end() or end <= match.start():
                continue
            left = max(0, match.start() - start)
            right = min(end, match.end()) - start
            run.text = run.text[:left] + value + run.text[right:]
            value = ""


def required_markers(found, fields):
    missing = set(fields) - found
    if missing:
        markers = ", ".join("{{" + key + "}}" for key in sorted(missing))
        raise TemplateError("Faltan marcadores en la plantilla: " + markers + ".")
