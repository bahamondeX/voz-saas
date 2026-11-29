# Voz Studio: Phase 1A B2B lab

The Studio **Probar** entry point includes an isolated B2B exercise when
`STUDIO_B2B_LAB=true`. It is disabled by default and unavailable in production.
The scenario checks the three synthetic records pinned by a private operator to
one acceptance workspace. It does not claim conversational caller verification
or retrieve, display, or store arbitrary contact/ticket/chat content.

| Provider | Exercise | Transport and minimum grant |
| --- | --- | --- |
| HubSpot | Look up exactly one designated contact; verify its ID | [Official remote MCP](https://developers.hubspot.com/docs/apps/developer-platform/build-apps/integrate-with-the-remote-hubspot-mcp-server) through Streamable HTTP; read-only contact grant `crm.objects.contacts.read`. The tool and input schema must pass the server discovery check before invocation. |
| Zendesk | Look up the designated synthetic support ticket | [Official Tickets API](https://developer.zendesk.com/api-reference/ticketing/tickets/tickets/) with an OAuth token limited to `tickets:read`. [Zendesk Bridge](https://support.zendesk.com/hc/en-us/articles/11400026079130-Connecting-external-AI-agents-to-the-Zendesk-MCP-server-or-Zendesk-AI-agents-EAP) is early access and not assumed available. |
| Slack | Verify the designated channel exists, belongs to the workspace, is accessible to the installed member, is active and non-shared | The [official MCP inventory](https://docs.slack.dev/ai/slack-mcp-server/#slack-mcp-server-features) documents channel search/list/history, but not a metadata-only lookup restricted to one exact channel. Use official [conversations.info](https://docs.slack.dev/reference/methods/conversations.info/) and `channels:read`, no history or write scopes. |
| Slack | Prepare and approve a local escalation draft from a completed case | No Slack send or write grant in Phase 1A. Approving the demo persists a local transition without posting. Future sending needs separate design, a dedicated write grant, exact target/body confirmation and no blind retries. |

Through the normal Studio login, select **Probar → Atención y escalación B2B**.
Start with **Simulación**, consult the case, review each receipt, prepare a Slack
draft, then **Aprobar ensayo sin enviar**. Reload within the 15-minute demo
window to verify the receipt remains in the same workspace. Other workspaces
cannot read or approve these receipts.

## Real-provider acceptance

Only use dedicated free sandbox/developer accounts with non-PII fixture records.
Do not reuse live organizational connectors. Verify the HubSpot connector and
grant with its OAuth PKCE flow and the actual server's tools/list; provider
tool contracts are tested with fixtures here and are not yet verified live.
Keep app credentials, admin contact information and refresh tokens out of this
application test. Provide only short-lived read tokens with independently
verified grants using a private mode-0600 local `.env` or injected secret
environment. Template (placeholders, not values):

```text
STUDIO_B2B_LAB=true
ACCEPTANCE_ENVIRONMENT=true
ACCEPTANCE_B2B_JSON='{"workspace":"STUDIO_LAB_WORKSPACE_ID","hubspot":{"token":"PRIVATE_TEST_TOKEN","scopes":["crm.objects.contacts.read"]},"hubspot_contact":"HUBSPOT_CONTACT_NUMERIC_ID","zendesk":{"token":"PRIVATE_TEST_TOKEN","scopes":["tickets:read"]},"zendesk_subdomain":"SANDBOX_SUBDOMAIN","zendesk_ticket":"ZENDESK_TICKET_NUMERIC_ID","slack":{"token":"PRIVATE_TEST_TOKEN","scopes":["channels:read"]},"slack_channel":"SLACK_SANDBOX_CHANNEL_ID"}'
```

Each platform is read independently under a 2.5-second total request budget,
with bounded responses, no redirects, and no automatic retry. An absent or
rejected grant doesn't prevent the other independent reads. Escalation requires
all three sandbox operations to find the pinned resources. Label the demo
accepted against providers only when all three receipts display **Proveedor
real · Completada** against real sandboxes, and the local draft transitions with
`sent=false`. Error bodies, secret values, raw record IDs and provider content
don't enter receipts. Tests below use fixtures and do not certify live sandbox
behavior.

## Reproduce automated acceptance

```sh
cd backend
env -u ALL_PROXY -u HTTPS_PROXY -u HTTP_PROXY -u all_proxy -u https_proxy -u http_proxy \
  uv run --offline pytest tests/test_b2b_lab.py tests/test_google_lab.py -q
uv run --offline ruff check voz/b2b_lab.py voz/b2b_connectors.py tests/test_b2b_lab.py
cd ../frontend
npm run typecheck
```

For a HubSpot MCP installation that grants the mandatory account metadata scope
`oauth`, verify the installing portal and the full scope set with the official
token endpoint or its introspection endpoint. Pin the designated portal in
`hubspot_portal` and record the independently verified portal in `hubspot.portal`.
The connector accepts the additional metadata scope only when both portal IDs
match. It rejects additional scopes before making any provider request.
