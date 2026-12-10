"""Read pinned finance, knowledge, inventory and work records from the laboratory."""

from decimal import Decimal
from uuid import UUID

from pydantic import Field

from . import notion
from .b2b_connectors import Grant
from .catalog_agenda import get, require


class QuickBooks(Grant):
    realm: str = Field(pattern=r"^[0-9]{1,32}$")
    invoice: str = Field(pattern=r"^[0-9]{1,32}$")


class Notion(Grant):
    parent: UUID
    page: UUID


class Airtable(Grant):
    base: str = Field(pattern=r"^app[A-Za-z0-9]{14}$")
    inventory_table: str = Field(pattern=r"^tbl[A-Za-z0-9]{14}$")
    requests_table: str = Field(pattern=r"^tbl[A-Za-z0-9]{14}$")
    inventory: str = Field(pattern=r"^rec[A-Za-z0-9]{14}$")
    request: str = Field(pattern=r"^rec[A-Za-z0-9]{14}$")


class Asana(Grant):
    project: str = Field(pattern=r"^[0-9]{1,32}$")
    task: str = Field(pattern=r"^[0-9]{1,32}$")
    project_name: str | None = Field(default=None, min_length=1, max_length=120)


def invoice_status(ref, invoice):
    require(invoice["DocNumber"] == ref and invoice["CurrencyRef"]["value"] == "USD")
    total, balance = invoice["TotalAmt"], invoice["Balance"]
    require(all(type(v) in (int, float) and 0 <= v < 1e9 for v in (total, balance)) and balance <= total)
    return f"Factura USD {Decimal(str(total)):.2f} · saldo USD {Decimal(str(balance)):.2f}"


async def quickbooks(client, g, ref):
    url = f"https://sandbox-quickbooks.api.intuit.com/v3/company/{g.realm}/invoice/{g.invoice}"
    data = await get(client, url, g, {"com.intuit.quickbooks.accounting"})
    require(data["Invoice"]["Id"] == g.invoice)
    return invoice_status(ref, data["Invoice"])


def knowledge(ref, page, blocks):
    in_trash = page.get("in_trash", page.get("archived"))
    require(notion.title(page) == ref and in_trash is False)
    for block in blocks:
        if block.get("type") == "paragraph":
            text = "".join(part["plain_text"] for part in block["paragraph"]["rich_text"])
            if text == ref + " · Revisar el inventario antes de confirmar la solicitud.":
                return "Conocimiento del caso · revisar el inventario antes de confirmar la solicitud"
    require(False)


async def notion_knowledge(client, g, ref):
    page_id = str(g.page)
    headers = {"Notion-Version": notion.VERSION}
    page_url = notion.ORIGIN + "pages/" + page_id
    blocks_url = notion.ORIGIN + "blocks/" + page_id + "/children"
    scopes = {"read_content"}

    def valid_page(page):
        require(page["object"] == "page" and page["id"] == page_id
                and page["parent"].get("page_id") == str(g.parent) and notion.title(page) == ref
                and page.get("in_trash") is False)
        revision = page.get("last_edited_time")
        require(isinstance(revision, str) and bool(revision))
        return revision

    page = await get(client, page_url, g, scopes, headers=headers)
    revision = valid_page(page)
    seen = set()
    cursor = None
    citation = None
    expected = ref + " · Revisar el inventario antes de confirmar la solicitud."
    for _ in range(4):
        params = {"page_size": 20}
        if cursor:
            params["start_cursor"] = cursor
        result = await get(client, blocks_url, g, scopes, headers=headers, params=params)
        blocks = result.get("results")
        require(isinstance(blocks, list) and len(blocks) <= 20)
        for block in blocks:
            if block.get("type") != "paragraph" or block.get("in_trash") or block.get("archived"):
                continue
            parts = block["paragraph"]["rich_text"]
            if (citation is None and len(parts) <= 20
                    and all(isinstance(part.get("plain_text"), str) and len(part["plain_text"]) <= 2000 for part in parts)
                    and "".join(part["plain_text"] for part in parts) == expected):
                citation = str(UUID(block["id"]))
        latest = await get(client, page_url, g, scopes, headers=headers)
        require(valid_page(latest) == revision)
        if result.get("has_more") is False:
            require(citation and not result.get("next_cursor"))
            return f"Conocimiento del caso · revisar el inventario antes de confirmar la solicitud · bloque {citation}"
        cursor = result.get("next_cursor")
        require(result.get("has_more") is True and isinstance(cursor, str)
                and 0 < len(cursor) <= 1600 and cursor not in seen)
        seen.add(cursor)
    require(False)


def inventory_status(ref, inventory, request, item_id):
    require(inventory["Reference"] == request["Reference"] == ref and request["Inventory"] == [item_id])
    stock = inventory["Units"]
    require(type(stock) is int and stock >= 0)
    status = {"Open": "abierta", "Closed": "cerrada"}[request["Status"]]
    return f"Inventario: {stock} unidades · solicitud {status}"


async def airtable(client, g, ref):
    root = f"https://api.airtable.com/v0/{g.base}/"
    inventory = await get(client, root + g.inventory_table + "/" + g.inventory, g, {"data.records:read"})
    require(inventory["id"] == g.inventory and inventory["fields"]["Reference"] == ref)
    request = await get(client, root + g.requests_table + "/" + g.request, g, {"data.records:read"})
    require(request["id"] == g.request)
    return inventory_status(ref, inventory["fields"], request["fields"], g.inventory)


def project_status(ref, project, task, project_name=None):
    require(project["name"] == (project_name or ref) and task["name"] == ref)
    require(project["gid"] in [p["gid"] for p in task["projects"]])
    require(type(task["completed"]) is bool)
    if project_name is not None:
        return "Proyecto verificado · tarea " + ("completada" if task["completed"] else "pendiente")
    label = {
        "on_track": "en plazo",
        "at_risk": "en riesgo",
        "off_track": "retrasado",
        "complete": "completado",
    }[project["current_status_update"]["status_type"]]
    return f"Proyecto {label} · tarea " + ("completada" if task["completed"] else "pendiente")


async def asana(client, g, ref):
    root = "https://app.asana.com/api/1.0/"
    scopes = {"projects:read", "tasks:read"}
    project = (
        await get(
            client,
            root + "projects/" + g.project,
            g,
            scopes,
            params={"opt_fields": "name" if g.project_name else "name,current_status_update.status_type"},
        )
    )["data"]
    require(project["gid"] == g.project and project["name"] == (g.project_name or ref))
    task = (
        await get(
            client, root + "tasks/" + g.task, g, scopes, params={"opt_fields": "name,completed,projects.gid"}
        )
    )["data"]
    require(task["gid"] == g.task)
    return project_status(ref, project, task, g.project_name)


def fixture(provider, ref):
    if provider == "QuickBooks Online":
        return invoice_status(
            ref, {"DocNumber": ref, "CurrencyRef": {"value": "USD"}, "TotalAmt": 80, "Balance": 25}
        )
    if provider == "Notion":
        page = {"archived": False, "properties": {"Name": {"type": "title", "title": [{"plain_text": ref}]}}}
        blocks = [
            {
                "type": "paragraph",
                "paragraph": {
                    "rich_text": [
                        {"plain_text": ref + " · Revisar el inventario antes de confirmar la solicitud."}
                    ]
                },
            }
        ]
        return knowledge(ref, page, blocks)
    if provider == "Airtable":
        return inventory_status(
            ref,
            {"Reference": ref, "Units": 12},
            {"Reference": ref, "Inventory": ["item"], "Status": "Open"},
            "item",
        )
    return project_status(
        ref,
        {"gid": "project", "name": ref, "current_status_update": {"status_type": "on_track"}},
        {"name": ref, "projects": [{"gid": "project"}], "completed": False},
    )


CHANGES = {
    "QuickBooks Online": [
        ("Factura del caso", "Preparar el seguimiento del saldo consultado para revisión por cobranza.")
    ],
    "Notion": [
        ("Página seleccionada", "Añadir una nota de llamada sobre la revisión de inventario."),
        ("Registro del caso", "Proponer la actualización del estado a seguimiento pendiente."),
    ],
    "Airtable": [
        ("Tabla de solicitudes del caso", "Proponer un nuevo registro de revisión del inventario."),
        ("Solicitud consultada", "Actualizar su estado a En revisión tras aprobación."),
    ],
    "Asana": [
        (
            "Proyecto del caso",
            "Crear la tarea Revisar solicitud. Responsable propuesto: Operador de laboratorio. Fecha propuesta: 2026-12-02.",
        )
    ],
}
READERS = {"QuickBooks Online": quickbooks, "Notion": notion_knowledge, "Airtable": airtable, "Asana": asana}
