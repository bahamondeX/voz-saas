"""Read the designated synthetic case with server-owned sandbox grants."""

import asyncio
from typing import Annotated, Literal
from uuid import UUID

import httpx
from pydantic import Field

from . import catalog_agenda, catalog_cases, catalog_work
from .b2b_connectors import ConnectorFailure, Grant, provider_request
from .retail_connectors import Strict

Provider = Literal[
    "Salesforce",
    "Pipedrive",
    "Intercom",
    "Freshdesk",
    "Telegram",
    "Calendly",
    "Zoom",
    "WooCommerce",
    "QuickBooks Online",
    "Notion",
    "Airtable",
    "Asana",
    "Linear",
    "DocuSign",
]
Slug = Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9-]{0,60}$")]
Ref = Annotated[str, Field(pattern=r"^VOZ-LAB-[A-Za-z0-9-]{4,60}$")]
HexId = Annotated[str, Field(pattern=r"^[a-fA-F0-9]{24}$")]


class Salesforce(Grant):
    instance: str = Field(pattern=r"^[a-z0-9-]+\.develop\.my\.salesforce\.com$")
    org: str = Field(pattern=r"^00D[a-zA-Z0-9]{12}([a-zA-Z0-9]{3})?$")
    account: str = Field(pattern=r"^001[a-zA-Z0-9]{12}([a-zA-Z0-9]{3})?$")
    opportunity: str = Field(pattern=r"^006[a-zA-Z0-9]{12}([a-zA-Z0-9]{3})?$")


class Pipedrive(Grant):
    tenant: Slug
    lead: UUID


class Intercom(Grant):
    app_id: str = Field(pattern=r"^[a-z0-9]{4,32}$")
    contact: HexId
    conversation: str = Field(pattern=r"^[0-9]{1,24}$")


class Freshdesk(Grant):
    tenant: Slug
    ticket: int = Field(gt=0)


class Case(Strict):
    workspace: str = Field(min_length=1, max_length=64)
    reference: Ref
    quickbooks_online: catalog_work.QuickBooks | None = None
    notion: catalog_work.Notion | None = None
    airtable: catalog_work.Airtable | None = None
    asana: catalog_work.Asana | None = None
    linear: catalog_cases.Linear | None = None
    docusign: catalog_cases.DocuSign | None = None
    telegram: catalog_agenda.Telegram | None = None
    calendly: catalog_agenda.Calendly | None = None
    zoom: catalog_agenda.Zoom | None = None
    woocommerce: catalog_agenda.WooCommerce | None = None
    salesforce: Salesforce | None = None
    pipedrive: Pipedrive | None = None
    intercom: Intercom | None = None
    freshdesk: Freshdesk | None = None


# These are sandbox operator pins. Enforce the corresponding object permissions in the provider as well.
async def get(client, url, *, grant, scopes, params=None, basic=False):
    if grant.scopes != frozenset(scopes) or not grant.token.get_secret_value():
        raise ConnectorFailure("denied")
    token = grant.token.get_secret_value()
    kwargs = {"auth": (token, "X")} if basic else {}
    headers = {} if basic else {"Authorization": "Bearer " + token}
    body, _ = await provider_request(client, "GET", url, headers=headers, params=params, **kwargs)
    if body is None:
        raise ConnectorFailure("unavailable")
    return body


def require(ok):
    if not ok:
        raise ConnectorFailure("protocol")


async def salesforce(client, g: Salesforce, ref):
    root = f"https://{g.instance}/services/data/v61.0/sobjects/"

    async def record(kind, key, fields):
        return await get(client, root + kind + "/" + key, grant=g, scopes={"api"}, params={"fields": fields})

    org = await record("Organization", g.org, "Id,OrganizationType")
    require(org.get("Id") == g.org and org.get("OrganizationType") == "Developer Edition")
    account = await record("Account", g.account, "Id,Name")
    require(account.get("Id") == g.account and account.get("Name") == ref)
    opp = await record("Opportunity", g.opportunity, "Id,Name,AccountId,IsClosed")
    require(
        opp.get("Id") == g.opportunity
        and opp.get("AccountId") == g.account
        and opp.get("Name") == ref
        and isinstance(opp.get("IsClosed"), bool)
    )
    return "Cuenta verificada · oportunidad " + ("cerrada" if opp["IsClosed"] else "abierta")


async def pipedrive(client, g: Pipedrive, ref):
    data = await get(
        client,
        f"https://{g.tenant}.pipedrive.com/api/v2/leads/search",
        grant=g,
        scopes={"leads:read"},
        params={"term": ref, "fields": "title", "exact_match": "true", "limit": 2},
    )
    require(data.get("success") is True)
    pagination = data.get("additional_data") or {}
    require(not pagination.get("next_cursor"))
    items = data["data"]["items"]
    require(isinstance(items, list) and len(items) == 1)
    item = items[0]["item"]
    require(item.get("id") == str(g.lead) and item.get("title") == ref and item.get("type") == "lead")
    return "Prospecto encontrado por referencia exacta"


async def intercom(client, g: Intercom, ref):
    scopes = {"read_contacts", "read_conversations"}
    contact = await get(client, f"https://api.intercom.io/contacts/{g.contact}", grant=g, scopes=scopes)
    require(
        contact.get("type") == "contact"
        and contact.get("id") == g.contact
        and contact.get("external_id") == ref
        and contact.get("workspace_id") == g.app_id
    )
    conversation = await get(
        client, f"https://api.intercom.io/conversations/{g.conversation}", grant=g, scopes=scopes
    )
    require(conversation["type"] == "conversation" and conversation["id"] == g.conversation)
    require(any(c.get("id") == g.contact for c in conversation["contacts"]["contacts"]))
    return (
        "Contacto verificado · conversación "
        + {"open": "abierta", "closed": "cerrada", "snoozed": "pospuesta"}[conversation["state"]]
    )


async def freshdesk(client, g: Freshdesk, ref):
    ticket = await get(
        client,
        f"https://{g.tenant}.freshdesk.com/api/v2/tickets/{g.ticket}",
        grant=g,
        scopes={"tickets:read"},
        basic=True,
    )
    require(ticket.get("id") == g.ticket and ticket.get("subject") == ref and ticket.get("status") == 2)
    return "Caso abierto verificado en el equipo de soporte"


READERS = {"Salesforce": salesforce, "Pipedrive": pipedrive, "Intercom": intercom, "Freshdesk": freshdesk}
FIXTURES = {
    "Salesforce": "Cuenta de prueba · oportunidad abierta",
    "Pipedrive": "Prospecto de prueba encontrado",
    "Intercom": "Contacto de prueba · conversación abierta",
    "Freshdesk": "Caso de prueba abierto",
}


CATALOG_BATCHES = (catalog_agenda, catalog_work, catalog_cases)
for batch in CATALOG_BATCHES:
    READERS.update(batch.READERS)


def fixture_result(provider, reference):
    for batch in CATALOG_BATCHES:
        if provider in batch.CHANGES:
            return batch.fixture(provider, reference)
    return FIXTURES[provider]


async def lookup(provider: Provider, lab: Case):
    grant = getattr(lab, provider.lower().replace(" ", "_"), None)
    if grant is None:
        raise ConnectorFailure("blocked")
    async with (
        asyncio.timeout(8),
        httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=2.5) as client,
    ):
        return await READERS[provider](client, grant, lab.reference)
