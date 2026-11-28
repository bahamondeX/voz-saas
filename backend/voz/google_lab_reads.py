"""Bounded reads of pinned laboratory fixtures; never return raw provider content."""

import re

import httpx
from fastapi import HTTPException

SHEET_ROW_LIMIT = 200
MAX_REPLY_BYTES = 256 * 1024


class InvalidGoogleRead(ValueError):
    """A provider reply could not be verified against an authorized read."""


async def bounded_google_read(method, url, headers, *, payload=None):
    buffer = bytearray()
    try:
        async with (
            httpx.AsyncClient(timeout=15, follow_redirects=False) as client,
            client.stream(method, url, headers=headers, json=payload) as reply,
        ):
            reply.raise_for_status()
            async for chunk in reply.aiter_bytes():
                if len(buffer) + len(chunk) > MAX_REPLY_BYTES:
                    raise InvalidGoogleRead("Respuesta de laboratorio fuera del límite.")
                buffer.extend(chunk)
    except httpx.HTTPError:
        raise HTTPException(502, "Google no confirmó la lectura de laboratorio.") from None
    toplevel = httpx.Response(200, content=bytes(buffer)).json()
    if not isinstance(toplevel, dict):
        raise InvalidGoogleRead("Respuesta de laboratorio inválida.")
    return toplevel


async def doc_case(doc_id, case, headers):
    doc = await bounded_google_read(
        "GET",
        f"https://docs.googleapis.com/v1/documents/{doc_id}?fields=documentId,body(content)",
        headers,
    )
    body = doc.get("body")
    if (
        doc.get("documentId") != doc_id
        or not isinstance(body, dict)
        or not isinstance(body.get("content"), list)
    ):
        raise InvalidGoogleRead("Google Docs no identificó el documento.")
    # Keep receipt limited to the synthetic case marker. Preserve text-run boundaries only within a
    # paragraph: a formatted reference can span runs, but cannot be stitched across paragraphs.
    marker = re.compile(r"(?<![A-Za-z0-9-])" + re.escape(case) + r"(?![A-Za-z0-9-])")
    pending = list(body["content"])
    while pending:
        node = pending.pop()
        if isinstance(node, dict):
            paragraph = node.get("paragraph")
            if isinstance(paragraph, dict):
                elements = paragraph.get("elements")
                if not isinstance(elements, list):
                    raise InvalidGoogleRead("Google Docs devolvió un párrafo inválido.")
                pieces = [
                    run.get("content", "")
                    for el in elements
                    if isinstance(el, dict) and isinstance(run := el.get("textRun"), dict)
                ]
                if marker.search("".join(p for p in pieces if isinstance(p, str))):
                    return "Referencia verificada en el documento · " + case
            else:
                pending.extend(node.values())
        elif isinstance(node, list):
            pending.extend(node)
    return "Referencia ausente del documento · " + case


async def sheet_case(sheet_id, tab_id, case, headers):
    grid = {
        "sheetId": tab_id,
        "startRowIndex": 0,
        "endRowIndex": SHEET_ROW_LIMIT,
        "startColumnIndex": 0,
        "endColumnIndex": 1,
    }
    report = await bounded_google_read(
        "POST",
        f"https://sheets.googleapis.com/v4/spreadsheets/{sheet_id}/values:batchGetByDataFilter",
        headers,
        payload={
            "dataFilters": [{"gridRange": grid}],
            "majorDimension": "ROWS",
            "valueRenderOption": "FORMULA",
        },
    )
    matches = report.get("valueRanges")
    if report.get("spreadsheetId") != sheet_id or not isinstance(matches, list) or len(matches) != 1:
        raise InvalidGoogleRead("Google Sheets no identificó la hoja autorizada.")
    result = matches[0]
    filters = result.get("dataFilters") if isinstance(result, dict) else None
    if not isinstance(filters, list) or len(filters) != 1 or not isinstance(filters[0], dict):
        raise InvalidGoogleRead("Google Sheets no confirmó la pestaña y el rango autorizados.")
    returned_grid = filters[0].get("gridRange")
    if tab_id == 0 and isinstance(returned_grid, dict) and "sheetId" not in returned_grid:
        # Sheets omits the default numeric ID from its echoed GridRange.
        # Verify the returned A1 range against the pinned tab's own metadata.
        metadata = await bounded_google_read(
            "POST", f"https://sheets.googleapis.com/v4/spreadsheets/{sheet_id}:getByDataFilter"
            "?fields=spreadsheetId,sheets(properties(sheetId,title))", headers,
            payload={"dataFilters": [{"gridRange": grid}], "includeGridData": False},
        )
        tabs = metadata.get("sheets")
        if metadata.get("spreadsheetId") != sheet_id or not isinstance(tabs, list) or len(tabs) != 1:
            raise InvalidGoogleRead("Google Sheets no identificó la pestaña cero.")
        tab = tabs[0].get("properties", {})
        title = tab.get("title")
        if tab.get("sheetId") != 0 or not isinstance(title, str) or not title:
            raise InvalidGoogleRead("Google Sheets no confirmó la pestaña cero.")
        column = f"!A1:A{SHEET_ROW_LIMIT}"
        quoted = "'" + title.replace("'", "''") + "'"
        if result.get("valueRange", {}).get("range") not in {title + column, quoted + column}:
            raise InvalidGoogleRead("La respuesta no coincide con el rango de la pestaña cero.")
        returned_grid = {"sheetId": 0, **returned_grid}
    if (
        set(filters[0]) != {"gridRange"}
        or not isinstance(returned_grid, dict)
        or {"startRowIndex": 0, "startColumnIndex": 0, **returned_grid} != grid
    ):
        raise InvalidGoogleRead("Google Sheets no confirmó la pestaña y el rango autorizados.")
    values = result.get("valueRange")
    if not isinstance(values, dict) or values.get("majorDimension", "ROWS") != "ROWS":
        raise InvalidGoogleRead("Google Sheets devolvió una dimensión inválida.")
    rows = values.get("values", [])
    if (
        not isinstance(rows, list)
        or len(rows) > SHEET_ROW_LIMIT
        or any(not isinstance(row, list) or len(row) > 1 for row in rows)
    ):
        raise InvalidGoogleRead("Google Sheets devolvió un rango no autorizado.")
    found = [offset for offset, row in enumerate(rows, 1) if row == [case]]
    if len(found) > 1:
        raise InvalidGoogleRead("La referencia aparece en varias filas.")
    if found:
        return f"Referencia verificada en fila {found[0]} · {case}"
    return f"Referencia ausente de las primeras {SHEET_ROW_LIMIT} filas · {case}"
