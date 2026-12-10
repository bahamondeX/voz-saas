"""Official read adapters, exercised against synthetic HTTP responses at pinned URLs."""

import asyncio
import json
from uuid import UUID

import httpx
import pytest

from voz import catalog_agenda as agenda
from voz import catalog_cases as cases
from voz import catalog_work as work
from voz.b2b_connectors import ConnectorFailure

REF = "VOZ-LAB-WIRE-CASE"
A, B, C = (str(UUID(int=n)) for n in (1, 2, 3))
REC = "rec" + "i" * 14
BASE = "app" + "b" * 14
T1, T2 = ("tbl" + ch * 14 for ch in "ij")
TOKEN = "fixture-only"


def contracts():
    cal = "https://api.calendly.com/"
    kind = cal + "event_types/" + B
    event = cal + "scheduled_events/" + A
    yield (
        agenda.calendly,
        agenda.Calendly(
            token=TOKEN,
            scopes={"event_types:read", "scheduled_events:read"},
            event_type=B,
            event=A,
            start="2026-12-01T12:00:00Z",
        ),
        [
            (kind, {"resource": {"uri": kind, "name": REF, "secret": True}}),
            (
                event,
                {
                    "resource": {
                        "uri": event,
                        "name": REF,
                        "status": "active",
                        "event_type": kind,
                        "start_time": "2026-12-01T14:00:00Z",
                    }
                },
            ),
            (
                cal + "event_type_available_times",
                {"collection": [{"status": "available", "start_time": "2026-12-01T15:00:00Z"}]},
            ),
        ],
        "15:00 UTC · inicio de la cita: 2026-12-01 14:00 UTC",
    )
    yield (
        agenda.zoom,
        agenda.Zoom(token=TOKEN, scopes={"meeting:read:meeting"}, meeting="123456789", host="lab-host"),
        [
            (
                "https://api.zoom.us/v2/meetings/123456789",
                {
                    "id": 123456789,
                    "host_id": "lab-host",
                    "topic": REF,
                    "type": 2,
                    "status": "waiting",
                    "duration": 15,
                },
            )
        ],
        "15 min",
    )
    woo = "https://voz-lab-demo.wordpress.com/wp-json/wc/v3/"
    yield (
        agenda.woo,
        agenda.WooCommerce(
            token="cs_fixture",
            scopes={"read"},
            key="ck_" + "a" * 40,
            store="voz-lab-demo.wordpress.com",
            order=1,
            product=2,
        ),
        [
            (
                woo + "orders/1",
                {
                    "id": 1,
                    "status": "processing",
                    "line_items": [{"product_id": 2}],
                    "meta_data": [{"key": "voz_lab_case", "value": REF}],
                },
            ),
            (woo + "products/2", {"id": 2, "sku": REF, "stock_quantity": 8}),
        ],
        "8 unidades",
    )
    yield (
        work.quickbooks,
        work.QuickBooks(token=TOKEN, scopes={"com.intuit.quickbooks.accounting"}, realm="11", invoice="22"),
        [
            (
                "https://sandbox-quickbooks.api.intuit.com/v3/company/11/invoice/22",
                {
                    "Invoice": {
                        "Id": "22",
                        "DocNumber": REF,
                        "CurrencyRef": {"value": "USD"},
                        "TotalAmt": 80,
                        "Balance": 25,
                    }
                },
            )
        ],
        "25.00",
    )
    notion = "https://api.notion.com/v1/"
    yield (
        work.notion_knowledge,
        work.Notion(token=TOKEN, scopes={"read_content"}, parent=A, page=B),
        [
            (
                notion + "pages/" + B,
                {
                    "id": B,
                    "object": "page",
                    "last_edited_time": "2026-12-10T00:00:00Z",
                    "parent": {"page_id": A},
                    "in_trash": False,
                    "properties": {"Name": {"type": "title", "title": [{"plain_text": REF}]}},
                },
            ),
            (
                notion + "blocks/" + B + "/children",
                {
                    "has_more": False,
                    "results": [
                        {
                            "id": C,
                            "type": "paragraph",
                            "paragraph": {
                                "rich_text": [
                                    {
                                        "plain_text": REF
                                        + " · Revisar el inventario antes de confirmar la solicitud."
                                    }
                                ]
                            },
                        }
                    ]
                },
            ),
            (
                notion + "pages/" + B,
                {
                    "id": B,
                    "object": "page",
                    "last_edited_time": "2026-12-10T00:00:00Z",
                    "parent": {"page_id": A},
                    "in_trash": False,
                    "properties": {"Name": {"type": "title", "title": [{"plain_text": REF}]}},
                },
            ),
        ],
        "inventario",
    )
    table = "https://api.airtable.com/v0/" + BASE + "/"
    req = "rec" + "r" * 14
    yield (
        work.airtable,
        work.Airtable(
            token=TOKEN,
            scopes={"data.records:read"},
            base=BASE,
            inventory_table=T1,
            requests_table=T2,
            inventory=REC,
            request=req,
        ),
        [
            (table + T1 + "/" + REC, {"id": REC, "fields": {"Reference": REF, "Units": 12}}),
            (
                table + T2 + "/" + req,
                {"id": req, "fields": {"Reference": REF, "Inventory": [REC], "Status": "Open"}},
            ),
        ],
        "12 unidades",
    )
    asana = "https://app.asana.com/api/1.0/"
    yield (
        work.asana,
        work.Asana(token=TOKEN, scopes={"projects:read", "tasks:read"}, project="11", task="22"),
        [
            (
                asana + "projects/11",
                {"data": {"gid": "11", "name": REF, "current_status_update": {"status_type": "on_track"}}},
            ),
            (
                asana + "tasks/22",
                {"data": {"gid": "22", "name": REF, "projects": [{"gid": "11"}], "completed": False}},
            ),
        ],
        "en plazo",
    )
    yield (
        cases.linear,
        cases.Linear(token=TOKEN, scopes={"read"}, team=A, organization=B),
        [
            (
                "https://api.linear.app/graphql",
                {
                    "data": {
                        "organization": {"id": B},
                        "issues": {"nodes": [], "pageInfo": {"hasNextPage": False}},
                    }
                },
            )
        ],
        cases.NO_MATCH,
    )
    yield (
        cases.linear,
        cases.Linear(token="lin_api_fixture", scopes={"read"}, team=A, organization=B),
        [
            (
                "https://api.linear.app/graphql",
                {
                    "data": {
                        "organization": {"id": B},
                        "issues": {"nodes": [], "pageInfo": {"hasNextPage": False}},
                    }
                },
            )
        ],
        cases.NO_MATCH,
    )
    ds = "https://demo.docusign.net/restapi/v2.1/accounts/" + A + "/"
    yield (
        cases.docusign,
        cases.DocuSign(token=TOKEN, scopes={"signature"}, account=A, envelope=B, template=C),
        [
            (ds + "envelopes/" + B, {"envelopeId": B, "emailSubject": REF, "status": "created"}),
            (ds + "templates/" + C, {"templateId": C, "name": REF}),
        ],
        "en borrador",
    )


@pytest.mark.parametrize(
    "reader,grant,rows,expected", list(contracts()), ids=lambda obj: getattr(obj, "__name__", None)
)
@pytest.mark.parametrize("wide_scope", [False, True])
def test_pinned_read_contract_and_permission_gate(reader, grant, rows, expected, wide_scope):
    calls = []

    def respond(request):
        url, body = rows[len(calls)]
        assert str(request.url).split("?")[0] == url
        assert request.headers.get("Authorization")
        if reader == work.notion_knowledge:
            assert request.headers["Notion-Version"] == "2026-03-11"
        if reader == cases.linear:
            assert request.method == "POST"
            token = grant.token.get_secret_value()
            assert request.headers["Authorization"] == (
                token if token == "lin_api_fixture" else f"Bearer {token}"
            )
            query = json.loads(request.content)
            assert query["query"].strip().startswith("query ") and "mutation" not in query["query"]
            assert query["variables"] == {"team": A, "title": REF}
        else:
            assert request.method == "GET"
        calls.append(url)
        return httpx.Response(200, json={**body, "private_fixture_field": "do-not-echo"})

    async def exercise():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            if wide_scope:
                wider = grant.model_copy(update={"scopes": grant.scopes | {"write"}})
                with pytest.raises(ConnectorFailure):
                    await reader(client, wider, REF)
                assert not calls
            else:
                outcome = await reader(client, grant, REF)
                assert expected in outcome and "do-not-echo" not in outcome
                assert len(calls) == len(rows)

    asyncio.run(exercise())
