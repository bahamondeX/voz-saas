"""Read exact issue matches and envelope metadata, without exposing people or signature links."""

from uuid import UUID

from .b2b_connectors import Grant, authorization, provider_request
from .catalog_agenda import get, require


class Linear(Grant):
    team: UUID
    organization: UUID


class DocuSign(Grant):
    account: UUID
    envelope: UUID
    template: UUID


# The server owns the complete GraphQL operation. Inputs are variables in a read-only query.
ISSUE_QUERY = """
query VozLabDuplicates($team: ID!, $title: String!) {
  organization { id }
  issues(first: 2, filter: {team: {id: {eq: $team}}, title: {eq: $title}}) {
    nodes { title team { id } state { type } }
    pageInfo { hasNextPage }
  }
}
"""
NO_MATCH = "Sin coincidencias exactas en el equipo autorizado"


def issue_status(ref, team, issues):
    nodes = issues["nodes"]
    require(isinstance(nodes, list) and len(nodes) <= 2)
    require(type(issues["pageInfo"]["hasNextPage"]) is bool)
    for item in nodes:
        require(item["title"] == ref and item["team"]["id"] == team)
    if len(nodes) > 1 or issues["pageInfo"]["hasNextPage"]:
        return "Varias coincidencias · revisar duplicados antes de elegir una incidencia"
    if not nodes:
        return NO_MATCH
    status = {
        "triage": "por clasificar",
        "backlog": "en cola",
        "unstarted": "pendiente",
        "started": "en curso",
        "completed": "completada",
        "canceled": "cancelada",
        "duplicate": "duplicada",
    }
    return "Una coincidencia exacta · incidencia " + status[nodes[0]["state"]["type"]]


async def linear(client, g, ref):
    headers = authorization(g, frozenset({"read"}))
    token = g.token.get_secret_value()
    if token.startswith("lin_api_"):
        # Linear accepts personal API keys directly in Authorization.
        headers["Authorization"] = token
    result, _ = await provider_request(
        client,
        "POST",
        "https://api.linear.app/graphql",
        headers=headers,
        json={"query": ISSUE_QUERY, "variables": {"team": str(g.team), "title": ref}},
    )
    require(
        result and not result.get("errors") and result["data"]["organization"]["id"] == str(g.organization)
    )
    return issue_status(ref, str(g.team), result["data"]["issues"])


def signature_status(ref, envelope, template):
    require(envelope["emailSubject"] == template["name"] == ref)
    states = {
        "created": "en borrador",
        "sent": "enviado",
        "delivered": "entregado",
        "signed": "firmado",
        "completed": "completado",
        "declined": "rechazado",
        "voided": "anulado",
    }
    return f"Sobre {states[envelope['status']]} · plantilla de laboratorio verificada"


async def docusign(client, g, ref):
    root = f"https://demo.docusign.net/restapi/v2.1/accounts/{g.account}/"
    envelope = await get(client, root + "envelopes/" + str(g.envelope), g, {"signature"})
    require(envelope["envelopeId"] == str(g.envelope) and envelope["emailSubject"] == ref)
    template = await get(client, root + "templates/" + str(g.template), g, {"signature"})
    require(template["templateId"] == str(g.template))
    return signature_status(ref, envelope, template)


def fixture(provider, ref):
    if provider == "Linear":
        issue = {"title": ref, "team": {"id": "lab-team"}, "state": {"type": "started"}}
        return issue_status(ref, "lab-team", {"nodes": [issue], "pageInfo": {"hasNextPage": False}})
    return signature_status(ref, {"emailSubject": ref, "status": "created"}, {"name": ref})


CHANGES = {
    "Linear": [("Equipo del caso", "Revisar las coincidencias y escalar la incidencia existente.")],
    "DocuSign": [
        (
            "Plantilla del caso",
            "Preparar el sobre de revisión con la plantilla consultada. Destinatarios pendientes de aprobación.",
        )
    ],
}
READERS = {"Linear": linear, "DocuSign": docusign}
