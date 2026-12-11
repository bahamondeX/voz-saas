"""Normalize runtime and product surfaces without treating endpoints as new capabilities."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import get_args

from . import connector_inventory as inventory
from .studio_notion_mutations import Review as NotionReview

SURFACES = {
    "Asignación Composer": "composer-assignment", "Fixture Composer": "composer",
    "Contrato fixture Google": "composer", "Lab Google": "configuration",
    "Lab CRM": "configuration", "Lab B2B": "configuration", "Lab retail": "configuration",
    "Notion web/fixture": "configuration", "Graph comercial": "configuration",
    "Calendar Ajustes": "configuration", "Verificación Ajustes": "configuration", "Correo Ajustes": "configuration",
    "Voz /request": "voice", "Voz comercial": "voice", "Voz en Preview": "voice",
}
LEVELS = ("contract", "postgres", "browser", "synthetic-voice", "staging", "real")
NOTE_OPERATIONS = {
    "zendesk": "append-internal-note", "hubspot": "create-contact-note",
    "woocommerce": "append-internal-note", "shopify": "save-internal-draft",
    "gmail": "save-draft", "slack": "save-draft",
}
NOTION_WRITES = get_args(NotionReview.model_fields["action"].annotation)


@dataclass(frozen=True)
class Claim:
    connector: str
    surface: str
    operation: str
    state: str
    source: str


def fixture_operations(connector, path):
    if connector in NOTE_OPERATIONS:
        if path in ("/search", "/choose", "/channels", "/channels/choose", "/recipients"):
            return ("select-resource",)
        return (NOTE_OPERATIONS[connector],)
    if connector == "notion":
        if path.startswith("/mutations/"):
            return NOTION_WRITES
        return ({
            "/child-proposal": "create-child", "/children": "read", "/choose": "search",
        }.get(path, path.removeprefix("/")),)
    if connector == "google-calendar":
        return ("create-event" if path.startswith("/proposals") else "availability",)
    if connector == "google-sheets":
        return ("read-range" if path in ("/sheets", "/sheets/preview") else "edit-range",)
    if path.startswith("/file-writes/"):
        return ("rename-file",) if connector == "google-drive" else ("replace-line",)
    if connector == "google-docs":
        return ("replace-line",)
    return ({
        "/state": "select-files", "/connect": "select-files", "/picker": "select-files",
        "/selection": "select-files", "/choose": "search", "/read": "read",
    }.get(path, path.removeprefix("/")),)


def normalized():
    for connector, raw_surface, operation, target, detail in inventory.rows():
        if raw_surface not in SURFACES:
            continue
        surface = SURFACES[raw_surface]
        if raw_surface == "Notion web/fixture" and operation in NOTION_WRITES:
            # These commands use Composer fixture routes. Settings exposes search/read/append.
            continue
        scoped = (operation,)
        state = "registered"
        if raw_surface == "Asignación Composer":
            state = "assignment"
        elif raw_surface == "Fixture Composer":
            state = "fixture"
            if operation in {"send", "publish"}:
                state = "missing"
            elif operation != "attach-fixture":
                path = operation.split(" ", 1)[1].removeprefix("/" + connector)
                if connector in {"google-drive", "google-docs", "google-sheets"}:
                    path = path.removeprefix("/drive")
                scoped = fixture_operations(connector, path)
                if operation.split(" ", 1)[1].startswith("/drive/file-writes/"):
                    yield Claim("google-docs", surface, "replace-line", state, raw_surface + " · " + operation)
        elif raw_surface == "Contrato fixture Google":
            state = "fixture"
        elif raw_surface.startswith("Lab "):
            state = "lab"
            if raw_surface == "Lab CRM" and operation == "prepare":
                scoped = ("prepare · " + target + " · " + detail.split(";")[0],)
        if connector == "calendar" and surface == "voice":
            connector = "google-calendar"
        if connector == "google-calendar":
            if raw_surface == "Voz en Preview":
                scoped = ("availability",)
            elif raw_surface == "Lab Google":
                scoped = ({"book": "create-event", "reschedule": "reschedule-event"}.get(operation, operation),)
        for item in scoped:
            yield Claim(connector, surface, item, state, raw_surface + " · " + operation)
    yield Claim("zendesk", "voice", "append-internal-note", "fixture",
                "Voz en Preview · propuesta y confirmación de nota interna")
    yield Claim("google-calendar", "voice", "reschedule-event", "fixture",
                "Voz en Preview · revisión y traslado del evento elegido")
    yield Claim("notion", "voice", "create-child", "fixture",
                "Voz en Preview · propuesta y confirmación de subpágina")


# Attribution is intentionally explicit. A passing suite does not certify every route
# in its file, and a browser run of a simulation does not certify a provider.
BROWSER = {
    "google-calendar": {"availability", "create-event"},
    "google-drive": {"select-files", "search", "read", "rename-file"},
    "google-docs": {"replace-line"}, "google-sheets": {"read-range", "edit-range"},
    "notion": {"search", "read", *NOTION_WRITES},
    **{p: {"select-resource", op} for p, op in NOTE_OPERATIONS.items() if p != "gmail"},
    "gmail": {"select-resource", "save-draft", "attach-fixture"},
}
WIRE = {("google-calendar", "reschedule-event"), ("google-drive", "rename-file"),
        ("google-docs", "replace-line"), ("google-sheets", "edit-range"),
        ("woocommerce", "append-internal-note")}


def witness(key, state):
    connector, surface, operation = key
    if state == "missing":
        if key in {("gmail", "composer", "send"), ("slack", "composer", "publish")}:
            return {
                "reject-contract": "test_connector_release_guards.py; sin ruta de entrega externa",
                "wire-simulation": "test_studio_delivery_rehearsal.py::test_wire_receipt_recovers_without_replaying",
            }
        return {}
    if state == "assignment":
        return {}
    found = {}
    if surface == "composer" and operation in BROWSER.get(connector, ()):
        found.update(postgres="Suite PG de fixtures", browser="scripts/check-studio-onboarding.py")
    if surface == "composer" and (connector, operation) in WIRE:
        found.update(contract="Prueba de solicitud HTTP interceptada", postgres="Suite PG de fixtures")
    if (surface == "configuration" and connector in {"salesforce", "pipedrive", "intercom", "freshdesk"}
            and (operation == "read" or operation.startswith("prepare · "))):
        source = "test_crm_lab.py::test_scoped_provider_contract"
        found.update(contract=source, postgres=source)
    if surface == "configuration" and connector in {"quickbooks-online", "telegram"} and (
        operation == "read" or operation.startswith("prepare · ")
    ):
        test = ("test_quickbooks_settings_binds_followup_to_exact_synthetic_invoice" if connector == "quickbooks-online"
                else "test_telegram_settings_binds_local_notification_to_the_current_callback")
        source = "test_crm_lab.py::" + test
        found.update(contract=source, postgres=source)
    if key[:2] == ("gmail", "configuration") and operation in {"draft", "followup", "mail_thread"}:
        source = ("test_google_lab_gmail.py::test_settings_mail_thread_receipt_needs_current_pin_and_read_only_grant"
                  if operation == "mail_thread" else
                  "test_google_lab.py::test_gmail_settings_draft_and_readback_share_exact_effective_mailbox")
        found.update(contract=source, postgres=source)
    if surface == "configuration" and connector == "calendly" and (operation == "read" or operation.startswith("prepare · ")):
        source = "test_crm_lab.py::test_calendly_settings_reviews_only_pinned_event_and_grant_window"
        found.update(contract=source, postgres=source)
    if surface == "configuration" and connector in {"docusign", "zoom"} and (
        operation == "read" or operation.startswith("prepare · ")
    ):
        source = "test_crm_lab.py::test_settings_document_and_meeting_drafts_require_exact_current_grant"
        found.update(contract=source, postgres=source)
    if key == ("google-meet", "configuration", "meet-create"):
        source = "test_google_lab.py::test_meet_settings_requires_effective_grant_and_confirms_only_issued_space"
        found.update(contract=source, postgres=source)
    if key == ("google-drive", "configuration", "create"):
        source = "test_google_lab.py::test_drive_create_and_reconcile_use_effective_file_grant"
        found.update(contract=source, postgres=source)
    if key in {("google-calendar", "configuration", "create-event"), ("google-calendar", "configuration", "cleanup")}:
        source = "test_google_lab_calendar.py::test_reviewed_private_booking_cleanup_keeps_claim_until_confirmed"
        found.update(contract=source, postgres=source)
    if surface == "configuration" and connector == "woocommerce" and (operation == "read" or operation.startswith("prepare · ")):
        source = "test_crm_lab.py::test_woocommerce_support_draft_is_bound_to_the_verified_order_and_sku"
        found.update(contract=source, postgres=source)
    if surface == "configuration" and connector == "airtable" and (operation == "read" or operation.startswith("prepare · ")):
        source = "test_crm_lab.py::test_airtable_settings_keeps_exact_inventory_and_request_for_local_drafts"
        found.update(contract=source, postgres=source)
    if key == ("microsoft", "voice", "meeting"):
        source = "test_platform.py::test_outlook_voice_meeting_needs_write_scope_and_separate_invite"
        found.update(contract=source, postgres=source, **{"synthetic-voice": source})
    if (surface == "configuration" and connector in {"asana", "linear"}
            and (operation == "read" or operation.startswith("prepare · "))):
        source = "test_crm_lab.py::test_project_support_reads_and_prepares_against_exact_resource"
        found.update(contract=source, postgres=source)
    if connector in {"hubspot", "zendesk"} and surface == "configuration" and operation in {"read", "prepare"}:
        source = "test_b2b_lab.py::test_settings_support_read_and_draft_keeps_exact_grant"
        found.update(contract=source, postgres=source)
    if key == ("google-calendar", "voice", "reschedule-event"):
        source = "test_studio_calendar_fixture.py::test_calendar_voice_move_keeps_exact_event_and_never_replays"
        found.update(contract=source, postgres=source, **{"synthetic-voice": source})
        found["browser"] = "scripts/check-studio.py::test_voice_connector_reviews_browser"
    if key == ("notion", "voice", "create-child"):
        source = "test_studio_notion_mutations.py::test_voice_notion_reviews_exact_parent_then_checks_receipt"
        found.update(contract=source, postgres=source, **{"synthetic-voice": source})
        found["browser"] = "scripts/check-studio.py::test_voice_connector_reviews_browser"
    if key == ("zendesk", "voice", "append-internal-note"):
        source = "test_studio_zendesk_fixture.py::test_voice_relay_requires_separate_exact_review"
        found.update(contract=source, postgres=source, **{"synthetic-voice": source})
        found["browser"] = "scripts/check-studio.py::test_voice_connector_reviews_browser"
    if key == ("hubspot", "voice", "contact"):
        source = "test_platform.py::test_hubspot_voice_contact_is_only_owner_review_proposal"
        found.update(contract=source, postgres=source, **{"synthetic-voice": source})
    if key[:2] == ("notion", "configuration") and operation.startswith("prepare · "):
        source = "test_crm_lab.py::test_notion_paged_context_is_cited_only_after_review_of_same_grant"
        found.update(contract=source, postgres=source)
    if key == ("commerce", "voice", "quote"):
        source = "test_commerce.py::test_voice_quote_reviews_exact_documents_before_owner_cancels_without_mail"
        found.update(contract=source, postgres=source, **{"synthetic-voice": source})
    if key == ("commerce", "voice", "meeting_create"):
        source = "test_commerce.py::test_voice_booking_requires_exact_owner_review_with_separate_invitation"
        found.update(contract=source, postgres=source, **{"synthetic-voice": source})
    if connector == "commerce" and surface == "voice" and operation in {"meeting_update", "meeting_cancel"}:
        source = "test_commerce.py::test_voice_appointment_approves_exact_source_without_duplicate_effect"
        found.update(contract=source, postgres=source, **{"synthetic-voice": source})
    if key == ("commerce", "voice", "mail"):
        source = "test_commerce.py::test_voice_mail_requires_the_current_conversations_document_and_owner_review"
        found.update(contract=source, postgres=source, **{"synthetic-voice": source})
    if key in {("word", "configuration", "generate-docx"), ("onedrive", "configuration", "create-file")}:
        source = "test_commerce.py::test_word_and_onedrive_settings_recover_only_exact_document_bytes_and_parent"
        found.update(contract=source, postgres=source)
    if key == ("excel", "configuration", "create-lead-row"):
        source = "test_commerce.py::test_excel_settings_reconciles_exact_follow_up_row_without_replaying"
        found.update(contract=source, postgres=source)
    if key == ("google-slides", "configuration", "slide"):
        source = "test_google_lab.py::test_slides_settings_reconciles_exact_page_after_ambiguous_edit"
        found.update(contract=source, postgres=source)
    if key in {("google-docs", "configuration", "note"), ("google-sheets", "configuration", "row")}:
        source = "test_google_lab.py::test_settings_google_append_requires_exact_review_and_never_replays"
        found.update(contract=source, postgres=source)
    if key == ("notion", "configuration", "append-note"):
        found.update(contract="test_notion_pinned_contract.py", postgres="test_notion_pinned_contract.py")
    if key[:2] == ("notion", "configuration") and operation in {"search", "read"}:
        contract = "test_notion_pinned_contract.py"
        if operation == "read":
            contract += " y test_crm_lab.py (lectura B2B paginada y cita)"
        found.update(contract=contract, postgres="Suite PG Notion",
                     browser="scripts/check-notion-connected.py")
    if key in {("google-calendar", "voice", "availability"), ("servicedesk", "voice", "create_ticket"),
               ("servicedesk", "voice", "get_ticket_status")}:
        test = "test_preview_budget.py" if connector == "google-calendar" else "test_servicedesk.py"
        found.update(contract=test, postgres=test, **{"synthetic-voice": test})
    if key[:2] == ("slack", "configuration") and operation in {"read", "prepare", "approve"}:
        source = "test_b2b_lab.py::test_slack_sandbox_review_uses_same_verified_case_and_permits_only_local_approval"
        found.update(contract=source, postgres=source)
    if key[:2] == ("shopify", "configuration") and operation in {"read", "prepare"}:
        source = "test_retail_lab.py::test_shopify_sandbox_order_read_binds_local_proposal_to_current_grant"
        found.update(contract=source, postgres=source)
    if key[:2] == ("whatsapp", "configuration") and operation in {"read", "prepare"}:
        source = "test_retail_lab.py::test_fixture_walk_and_isolation"
        found.update(contract=source, postgres=source)
    if key[:2] == ("stripe", "configuration") and operation in {"read", "prepare"}:
        found.update(contract="test_retail_lab.py", postgres="test_retail_lab.py")
    if key[:2] == ("google-calendar", "configuration") and operation in {"configure-capabilities", "approve-event"}:
        found.update(contract="test_studio.py", postgres="test_studio.py")
        if operation == "approve-event":
            found["browser"] = "scripts/check-studio-onboarding.py"
    if key[:2] == ("commerce", "voice") and operation in {"availability", "contact_find", "price", "stock"}:
        source = "test_commerce.py::test_voice_read_from_published_recipe_with_revocation"
        found.update(contract=source, postgres=source, **{"synthetic-voice": source})
    if key[:2] == ("commerce", "voice") and operation in {"contact_create", "lead"}:
        source = "test_commerce.py::test_voice_crm_proposals_cancel_even_after_publication_revoked"
        found.update(contract=source, postgres=source, **{"synthetic-voice": source})
    if key == ("notion", "composer", "update-block"):
        found["postgres"] = "test_studio_notion_mutations.py · selección, diff y cancelación"
    if key == ("gmail", "composer", "attach-fixture"):
        found["postgres"] = "test_studio_gmail_draft_fixture.py · revisión y cancelación de adjunto local"
    if key == ("commerce", "voice", "status"):
        source = "test_commerce.py::test_voice_read_from_published_recipe_with_revocation[postgres-stock]"
        found.update(contract=source, postgres=source, **{"synthetic-voice": source})
    if key == ("microsoft", "voice", "availability"):
        source = "test_platform.py::test_microsoft_voice_availability_requires_calendar_scope_and_uses_default_calendar"
        found.update(contract=source, postgres=source, **{"synthetic-voice": source})
    if key == ("google-calendar", "voice", "meeting"):
        found.update(contract="test_studio.py", postgres="test_studio.py")
    if key in {("onedrive", "configuration", "list-items"), ("excel", "configuration", "list-tables-columns")}:
        source = "test_commerce.py::test_settings_resource_pagination_preserves_collection"
        if connector == "excel":
            source += " y test_settings_excel_columns_reads_exact_header_only"
        found.update(contract=source, postgres=source)
    if key == ("outlook-calendar", "configuration", "list-calendars"):
        found.update(contract="test_commerce.py", postgres="test_commerce.py")
    if key == ("gmail", "configuration", "verify-thread") or key == ("gmail", "configuration", "mail_reply"):
        found.update(contract="test_google_lab_gmail.py", postgres="test_google_lab_gmail.py")
    if key == ("slack", "configuration", "verify-channel"):
        found.update(contract="test_integration_catalog.py", postgres="test_integration_catalog.py")
    if key[1:] == ("configuration", "review-legacy-mail"):
        source = "test_platform.py" if connector == "gmail" else "test_studio.py"
        found.update(contract=source, postgres=source)
    if key == ("microsoft", "configuration", "review-mail-send"):
        found.update(contract="test_commerce.py", postgres="test_commerce.py")
    if key == ("microsoft", "voice", "email"):
        source = "test_platform.py::test_outlook_voice_proposal_requires_exact_owner_review_and_does_not_replay"
        found.update(contract=source, postgres=source, **{"synthetic-voice": source})
    if key == ("gmail", "voice", "email"):
        found.update(contract="test_platform.py::test_agent_only_drafts_owner_approves_email",
                     postgres="test_platform.py::test_agent_only_drafts_owner_approves_email")
    if key in {
        ("google-docs", "configuration", "read-doc"),
        ("google-sheets", "configuration", "read-row"),
        ("google-drive", "configuration", "find"),
    }:
        source = "test_google_lab.py::test_settings_google_selected_read_requires_current_pin_and_grant"
        found.update(contract=source, postgres=source)
    if key in {("google-calendar", "configuration", "availability"), ("google-tasks", "configuration", "tasks-read")}:
        test = ("test_calendar_settings_reviews_exact_window_without_publishing"
                if connector == "google-calendar" else "test_settings_tasks_uses_exact_list_and_minimal_result")
        source = "test_google_lab.py::" + test
        found.update(contract=source, postgres=source)
    if key == ("google-calendar", "configuration", "reschedule-event"):
        found.update(contract="test_google_lab_calendar.py", postgres="test_google_lab_calendar.py",
                     browser="scripts/check-studio-onboarding.py")
    return found


def report():
    groups = defaultdict(list)
    for claim in normalized():
        groups[(claim.connector, claim.surface, claim.operation)].append(claim)
    result = []
    for key, variants in sorted(groups.items()):
        states = {variant.state for variant in variants}
        if "missing" in states and len(states) > 1:
            raise ValueError(f"Conflicting capability claims: {key}, {states}")
        state = next(candidate for candidate in ("registered", "lab", "fixture", "assignment", "missing")
                     if candidate in states)
        result.append((*key, state, witness(key, state), sorted({variant.source for variant in variants})))
    return result


def markdown():
    rows = report()
    summary = ["# Cobertura de conectores por superficie", "",
               ("Cada fila cuenta una función del usuario por conector y superficie. Una secuencia de revisión,"
               " confirmación, cancelación y recibo cuenta como una función. Asignaciones de Composer y"
               " anuncios se contabilizan aparte del denominador funcional. Los niveles requieren evidencia"
               " atribuida. Las brechas declaradas cuentan en el denominador funcional."), "",
               "| Superficie | Aplicables | Registradas | Laboratorio | Fixture | Ausentes | Contrato | PG | Navegador | Voz sintética | Staging | Real |",
               "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for surface in ("composer", "configuration", "voice"):
        applicable = [row for row in rows if row[1] == surface]
        states = Counter(row[3] for row in applicable)
        levels = Counter(level for row in applicable for level in row[4])
        cells = [surface, len(applicable), *(states[k] for k in ("registered", "lab", "fixture", "missing")),
                 *(levels[level] for level in LEVELS)]
        summary.append("| " + " | ".join(map(str, cells)) + " |")
    functions = {(row[0], row[2]) for row in rows if row[3] != "assignment"}
    summary.extend(["", f"Funciones distintas por conector, antes de contar superficies: {len(functions)}.",
                    (f"Asignaciones configurables: {sum(row[3] == 'assignment' for row in rows)}. "
                    f"Filas de anuncio o listado: {sum(row[1] in {'Apps', 'Catálogo'} for row in inventory.rows())}."),
                    "", "## Diferencias entre superficies", "",
                    ("- Crear subpáginas, actualizar títulos y actualizar bloques de Notion pertenecen al fixture de Composer. "
                    "Ajustes ofrece búsqueda, lectura y la operación existente de añadir notas."),
                    ("- Las asignaciones del catálogo guardan una política de borrador. No registran herramientas nuevas "
                    "en el agente ni prueban la operación anunciada."),
                    ("- Las herramientas sintéticas confirman despacho o rechazo local. No certifican audio de un cliente "
                    "ni tráfico del proveedor. Las pruebas negativas se muestran aparte de la cobertura funcional."),
                    ("- Gmail y Slack tienen una simulación de laboratorio separada del borrador guardado "
                     "(test_studio_delivery_rehearsal.py y scripts/check-studio-delivery-rehearsal.py en Chromium). "
                     "Serializa el payload, reserva en PostgreSQL y concilia una observación simulada sin reenviar. "
                     "El despacho de Composer usa exclusivamente httpx.MockTransport dentro de la API de laboratorio. Su recibo dice «Simulación: no enviado». Falta conectar un transporte de proveedor autorizado tanto para Gmail como para Slack."),
                    ("- Gmail Composer tiene un contrato HTTP interceptado en PostgreSQL "
                     "(test_composer_gmail_send_contract.py), excluido de la imagen y sin ruta de aplicación. "
                     "La conciliación lee un recibo sintético y no aumenta la cobertura funcional."),
                    "", "## Funciones y evidencia", "",
                    "| Conector | Superficie | Función | Estado | Evidencia | Origen |",
                    "| --- | --- | --- | --- | --- | --- |"])
    for connector, surface, operation, state, levels, sources in rows:
        cells = (connector, surface, operation, state,
                 ", ".join(f"{level} · {ref}" for level, ref in levels.items()), "; ".join(sources))
        summary.append("| " + " | ".join(cell.replace("|", "\\|") for cell in cells) + " |")
    return "\n".join(summary) + "\n"


if __name__ == "__main__":
    print(markdown(), end="")
