# Cobertura de conectores por superficie

Cada fila cuenta una función del usuario por conector y superficie. Una secuencia de revisión, confirmación, cancelación y recibo cuenta como una función. Asignaciones de Composer y anuncios se contabilizan aparte del denominador funcional. Los niveles requieren evidencia atribuida. Las brechas declaradas cuentan en el denominador funcional.

| Superficie | Aplicables | Registradas | Laboratorio | Fixture | Ausentes | Contrato | PG | Navegador | Voz sintética | Staging | Real |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| composer | 29 | 0 | 0 | 27 | 2 | 5 | 27 | 26 | 0 | 0 | 0 |
| configuration | 83 | 16 | 67 | 0 | 0 | 73 | 73 | 4 | 0 | 0 | 0 |
| voice | 24 | 21 | 0 | 0 | 3 | 19 | 19 | 0 | 17 | 0 | 0 |

Funciones distintas por conector, antes de contar superficies: 128.
Asignaciones configurables: 43. Filas de anuncio o listado: 46.

## Diferencias entre superficies

- Crear subpáginas, actualizar títulos y actualizar bloques de Notion pertenecen al fixture de Composer. Ajustes ofrece búsqueda, lectura y la operación existente de añadir notas.
- Las asignaciones del catálogo guardan una política de borrador. No registran herramientas nuevas en el agente ni prueban la operación anunciada.
- Las herramientas sintéticas confirman despacho o rechazo local. No certifican audio de un cliente ni tráfico del proveedor. Las pruebas negativas se muestran aparte de la cobertura funcional.
- Gmail y Slack tienen una simulación de laboratorio separada del borrador guardado (test_studio_delivery_rehearsal.py y scripts/check-studio-delivery-rehearsal.py en Chromium). Su recibo dice «Simulación: no enviado». Las dos filas de entrega siguen ausentes.
- Gmail Composer tiene un contrato HTTP interceptado en PostgreSQL (test_composer_gmail_send_contract.py), excluido de la imagen y sin ruta de aplicación. La conciliación lee un recibo sintético y no aumenta la cobertura funcional.

## Funciones y evidencia

| Conector | Superficie | Función | Estado | Evidencia | Origen |
| --- | --- | --- | --- | --- | --- |
| airtable | composer-assignment | approval | assignment |  | Asignación Composer · approval |
| airtable | composer-assignment | read | assignment |  | Asignación Composer · read |
| airtable | configuration | prepare · Solicitud consultada · Actualizar su estado a En revisión tras aprobación | lab | contract · test_crm_lab.py::test_airtable_settings_keeps_exact_inventory_and_request_for_local_drafts, postgres · test_crm_lab.py::test_airtable_settings_keeps_exact_inventory_and_request_for_local_drafts | Lab CRM · prepare |
| airtable | configuration | prepare · Tabla de solicitudes del caso · Proponer un nuevo registro de revisión del inventario | lab | contract · test_crm_lab.py::test_airtable_settings_keeps_exact_inventory_and_request_for_local_drafts, postgres · test_crm_lab.py::test_airtable_settings_keeps_exact_inventory_and_request_for_local_drafts | Lab CRM · prepare |
| airtable | configuration | read | lab | contract · test_crm_lab.py::test_airtable_settings_keeps_exact_inventory_and_request_for_local_drafts, postgres · test_crm_lab.py::test_airtable_settings_keeps_exact_inventory_and_request_for_local_drafts | Lab CRM · read |
| asana | composer-assignment | approval | assignment |  | Asignación Composer · approval |
| asana | composer-assignment | read | assignment |  | Asignación Composer · read |
| asana | configuration | prepare · Proyecto del caso · Crear la tarea Revisar solicitud. Responsable propuesto: Operador de laboratorio. Fecha propuesta: 2026-12-02 | lab | contract · test_crm_lab.py::test_project_support_reads_and_prepares_against_exact_resource, postgres · test_crm_lab.py::test_project_support_reads_and_prepares_against_exact_resource | Lab CRM · prepare |
| asana | configuration | read | lab | contract · test_crm_lab.py::test_project_support_reads_and_prepares_against_exact_resource, postgres · test_crm_lab.py::test_project_support_reads_and_prepares_against_exact_resource | Lab CRM · read |
| calendly | composer-assignment | approval | assignment |  | Asignación Composer · approval |
| calendly | composer-assignment | read | assignment |  | Asignación Composer · read |
| calendly | configuration | prepare · Cita del caso · Ofrecer la reprogramación como alternativa a la reserva | lab | contract · test_crm_lab.py::test_calendly_settings_reviews_only_pinned_event_and_grant_window, postgres · test_crm_lab.py::test_calendly_settings_reviews_only_pinned_event_and_grant_window | Lab CRM · prepare |
| calendly | configuration | prepare · Horario del tipo de evento consultado · Proponer una reserva en el horario disponible | lab | contract · test_crm_lab.py::test_calendly_settings_reviews_only_pinned_event_and_grant_window, postgres · test_crm_lab.py::test_calendly_settings_reviews_only_pinned_event_and_grant_window | Lab CRM · prepare |
| calendly | configuration | read | lab | contract · test_crm_lab.py::test_calendly_settings_reviews_only_pinned_event_and_grant_window, postgres · test_crm_lab.py::test_calendly_settings_reviews_only_pinned_event_and_grant_window | Lab CRM · read |
| commerce | voice | availability | registered | contract · test_commerce.py::test_voice_read_from_published_recipe_with_revocation, postgres · test_commerce.py::test_voice_read_from_published_recipe_with_revocation, synthetic-voice · test_commerce.py::test_voice_read_from_published_recipe_with_revocation | Voz comercial · availability |
| commerce | voice | contact_create | registered | contract · test_commerce.py::test_voice_crm_proposals_cancel_even_after_publication_revoked, postgres · test_commerce.py::test_voice_crm_proposals_cancel_even_after_publication_revoked, synthetic-voice · test_commerce.py::test_voice_crm_proposals_cancel_even_after_publication_revoked | Voz comercial · contact_create |
| commerce | voice | contact_find | registered | contract · test_commerce.py::test_voice_read_from_published_recipe_with_revocation, postgres · test_commerce.py::test_voice_read_from_published_recipe_with_revocation, synthetic-voice · test_commerce.py::test_voice_read_from_published_recipe_with_revocation | Voz comercial · contact_find |
| commerce | voice | lead | registered | contract · test_commerce.py::test_voice_crm_proposals_cancel_even_after_publication_revoked, postgres · test_commerce.py::test_voice_crm_proposals_cancel_even_after_publication_revoked, synthetic-voice · test_commerce.py::test_voice_crm_proposals_cancel_even_after_publication_revoked | Voz comercial · lead |
| commerce | voice | mail | registered | contract · test_commerce.py::test_voice_mail_requires_the_current_conversations_document_and_owner_review, postgres · test_commerce.py::test_voice_mail_requires_the_current_conversations_document_and_owner_review, synthetic-voice · test_commerce.py::test_voice_mail_requires_the_current_conversations_document_and_owner_review | Voz comercial · mail |
| commerce | voice | meeting_cancel | registered | contract · test_commerce.py::test_voice_appointment_approves_exact_source_without_duplicate_effect, postgres · test_commerce.py::test_voice_appointment_approves_exact_source_without_duplicate_effect, synthetic-voice · test_commerce.py::test_voice_appointment_approves_exact_source_without_duplicate_effect | Voz comercial · meeting_cancel |
| commerce | voice | meeting_create | registered |  | Voz comercial · meeting_create |
| commerce | voice | meeting_update | registered | contract · test_commerce.py::test_voice_appointment_approves_exact_source_without_duplicate_effect, postgres · test_commerce.py::test_voice_appointment_approves_exact_source_without_duplicate_effect, synthetic-voice · test_commerce.py::test_voice_appointment_approves_exact_source_without_duplicate_effect | Voz comercial · meeting_update |
| commerce | voice | price | registered | contract · test_commerce.py::test_voice_read_from_published_recipe_with_revocation, postgres · test_commerce.py::test_voice_read_from_published_recipe_with_revocation, synthetic-voice · test_commerce.py::test_voice_read_from_published_recipe_with_revocation | Voz comercial · price |
| commerce | voice | quote | registered |  | Voz comercial · quote |
| commerce | voice | status | registered | contract · test_commerce.py::test_voice_read_from_published_recipe_with_revocation[postgres-stock], postgres · test_commerce.py::test_voice_read_from_published_recipe_with_revocation[postgres-stock], synthetic-voice · test_commerce.py::test_voice_read_from_published_recipe_with_revocation[postgres-stock] | Voz comercial · status |
| commerce | voice | stock | registered | contract · test_commerce.py::test_voice_read_from_published_recipe_with_revocation, postgres · test_commerce.py::test_voice_read_from_published_recipe_with_revocation, synthetic-voice · test_commerce.py::test_voice_read_from_published_recipe_with_revocation | Voz comercial · stock |
| docusign | configuration | prepare · Plantilla del caso · Preparar el sobre de revisión con la plantilla consultada. Destinatarios pendientes de aprobación | lab | contract · test_crm_lab.py::test_settings_document_and_meeting_drafts_require_exact_current_grant, postgres · test_crm_lab.py::test_settings_document_and_meeting_drafts_require_exact_current_grant | Lab CRM · prepare |
| docusign | configuration | read | lab | contract · test_crm_lab.py::test_settings_document_and_meeting_drafts_require_exact_current_grant, postgres · test_crm_lab.py::test_settings_document_and_meeting_drafts_require_exact_current_grant | Lab CRM · read |
| excel | configuration | create-lead-row | registered | contract · test_commerce.py::test_excel_settings_reconciles_exact_follow_up_row_without_replaying, postgres · test_commerce.py::test_excel_settings_reconciles_exact_follow_up_row_without_replaying | Graph comercial · create-lead-row |
| excel | configuration | list-tables-columns | registered | contract · test_commerce.py::test_settings_resource_pagination_preserves_collection y test_settings_excel_columns_reads_exact_header_only, postgres · test_commerce.py::test_settings_resource_pagination_preserves_collection y test_settings_excel_columns_reads_exact_header_only | Graph comercial · list-tables-columns |
| freshdesk | composer-assignment | approval | assignment |  | Asignación Composer · approval |
| freshdesk | composer-assignment | read | assignment |  | Asignación Composer · read |
| freshdesk | configuration | prepare · Clasificación · Asignar la categoría Consulta de laboratorio | lab | contract · test_crm_lab.py::test_scoped_provider_contract, postgres · test_crm_lab.py::test_scoped_provider_contract | Lab CRM · prepare |
| freshdesk | configuration | prepare · Equipo · Proponer la asignación al equipo de soporte de laboratorio | lab | contract · test_crm_lab.py::test_scoped_provider_contract, postgres · test_crm_lab.py::test_scoped_provider_contract | Lab CRM · prepare |
| freshdesk | configuration | prepare · Nuevo ticket · Proponer un ticket de seguimiento del caso | lab | contract · test_crm_lab.py::test_scoped_provider_contract, postgres · test_crm_lab.py::test_scoped_provider_contract | Lab CRM · prepare |
| freshdesk | configuration | read | lab | contract · test_crm_lab.py::test_scoped_provider_contract, postgres · test_crm_lab.py::test_scoped_provider_contract | Lab CRM · read |
| gmail | composer | attach-fixture | fixture | postgres · test_studio_gmail_draft_fixture.py · revisión y cancelación de adjunto local, browser · scripts/check-studio-onboarding.py | Fixture Composer · attach-fixture |
| gmail | composer | save-draft | fixture | postgres · Suite PG de fixtures, browser · scripts/check-studio-onboarding.py | Fixture Composer · GET /gmail/reviews/{operation}; Fixture Composer · POST /gmail/reviews; Fixture Composer · POST /gmail/reviews/{operation}/cancel; Fixture Composer · POST /gmail/reviews/{operation}/confirm |
| gmail | composer | select-resource | fixture | postgres · Suite PG de fixtures, browser · scripts/check-studio-onboarding.py | Fixture Composer · GET /gmail/recipients |
| gmail | composer | send | missing | reject-contract · test_connector_release_guards.py; sin ruta incluso con flags de borrador | Fixture Composer · send |
| gmail | composer-assignment | approval | assignment |  | Asignación Composer · approval |
| gmail | composer-assignment | read | assignment |  | Asignación Composer · read |
| gmail | configuration | draft | lab |  | Lab Google · draft |
| gmail | configuration | followup | lab |  | Lab Google · followup |
| gmail | configuration | mail_reply | lab | contract · test_google_lab_gmail.py, postgres · test_google_lab_gmail.py | Lab Google · mail_reply |
| gmail | configuration | mail_thread | lab |  | Lab Google · mail_thread |
| gmail | configuration | review-legacy-mail | registered | contract · test_platform.py, postgres · test_platform.py | Correo Ajustes · review-legacy-mail |
| gmail | configuration | verify-thread | registered | contract · test_google_lab_gmail.py, postgres · test_google_lab_gmail.py | Verificación Ajustes · verify-thread |
| gmail | voice | email | registered | contract · test_platform.py::test_agent_only_drafts_owner_approves_email, postgres · test_platform.py::test_agent_only_drafts_owner_approves_email | Voz /request · email |
| google-calendar | composer | availability | fixture | postgres · Suite PG de fixtures, browser · scripts/check-studio-onboarding.py | Fixture Composer · GET /calendar/availability; Fixture Composer · GET /calendar/calendars; Fixture Composer · GET /calendar/proposals/{proposal_id}; Fixture Composer · POST /calendar/proposals; Fixture Composer · POST /calendar/proposals/{proposal_id}/cancel; Fixture Composer · POST /calendar/proposals/{proposal_id}/confirm |
| google-calendar | composer | reschedule-event | fixture | contract · Prueba de solicitud HTTP interceptada, postgres · Suite PG de fixtures | Contrato fixture Google · reschedule-event |
| google-calendar | composer-assignment | book | assignment |  | Asignación Composer · book |
| google-calendar | composer-assignment | cleanup | assignment |  | Asignación Composer · cleanup |
| google-calendar | composer-assignment | read | assignment |  | Asignación Composer · read |
| google-calendar | composer-assignment | reschedule | assignment |  | Asignación Composer · reschedule |
| google-calendar | configuration | approve-event | registered | contract · test_studio.py, postgres · test_studio.py, browser · scripts/check-studio-onboarding.py | Calendar Ajustes · approve-event |
| google-calendar | configuration | availability | lab | contract · test_google_lab.py::test_calendar_settings_reviews_exact_window_without_publishing, postgres · test_google_lab.py::test_calendar_settings_reviews_exact_window_without_publishing | Lab Google · availability |
| google-calendar | configuration | cleanup | lab | contract · test_google_lab_calendar.py::test_reviewed_private_booking_cleanup_keeps_claim_until_confirmed, postgres · test_google_lab_calendar.py::test_reviewed_private_booking_cleanup_keeps_claim_until_confirmed | Lab Google · cleanup |
| google-calendar | configuration | configure-capabilities | registered | contract · test_studio.py, postgres · test_studio.py | Calendar Ajustes · configure-capabilities |
| google-calendar | configuration | create-event | lab | contract · test_google_lab_calendar.py::test_reviewed_private_booking_cleanup_keeps_claim_until_confirmed, postgres · test_google_lab_calendar.py::test_reviewed_private_booking_cleanup_keeps_claim_until_confirmed | Lab Google · book |
| google-calendar | configuration | reschedule-event | lab | contract · test_google_lab_calendar.py, postgres · test_google_lab_calendar.py, browser · scripts/check-studio-onboarding.py | Lab Google · reschedule |
| google-calendar | voice | availability | registered | contract · test_preview_budget.py, postgres · test_preview_budget.py, synthetic-voice · test_preview_budget.py | Voz /request · availability; Voz en Preview · consultar_disponibilidad |
| google-calendar | voice | meeting | registered | contract · test_studio.py, postgres · test_studio.py | Voz /request · meeting |
| google-calendar | voice | reschedule-event | missing | reject-contract · test_preview_budget.py; no equivale a implementación | Ausencia comprobada en despacho de voz |
| google-docs | composer | replace-line | fixture | postgres · Suite PG de fixtures, browser · scripts/check-studio-onboarding.py, contract · Prueba de solicitud HTTP interceptada | Contrato fixture Google · replace-line; Fixture Composer · GET /drive/file-writes/reviews/{operation}; Fixture Composer · POST /drive/diffs; Fixture Composer · POST /drive/file-writes/confirm; Fixture Composer · POST /drive/file-writes/reviews |
| google-docs | composer-assignment | read | assignment |  | Asignación Composer · read |
| google-docs | configuration | note | lab | contract · test_google_lab.py::test_settings_google_append_requires_exact_review_and_never_replays, postgres · test_google_lab.py::test_settings_google_append_requires_exact_review_and_never_replays | Lab Google · note |
| google-docs | configuration | read-doc | lab | contract · test_google_lab.py::test_settings_google_selected_read_requires_current_pin_and_grant, postgres · test_google_lab.py::test_settings_google_selected_read_requires_current_pin_and_grant | Lab Google · read-doc |
| google-drive | composer | read | fixture | postgres · Suite PG de fixtures, browser · scripts/check-studio-onboarding.py | Fixture Composer · POST /drive/read |
| google-drive | composer | rename-file | fixture | postgres · Suite PG de fixtures, browser · scripts/check-studio-onboarding.py, contract · Prueba de solicitud HTTP interceptada | Contrato fixture Google · rename-file; Fixture Composer · GET /drive/file-writes/reviews/{operation}; Fixture Composer · POST /drive/file-writes/confirm; Fixture Composer · POST /drive/file-writes/reviews |
| google-drive | composer | search | fixture | postgres · Suite PG de fixtures, browser · scripts/check-studio-onboarding.py | Fixture Composer · POST /drive/choose; Fixture Composer · POST /drive/search |
| google-drive | composer | select-files | fixture | postgres · Suite PG de fixtures, browser · scripts/check-studio-onboarding.py | Fixture Composer · GET /drive/picker; Fixture Composer · GET /drive/state; Fixture Composer · POST /drive/connect; Fixture Composer · PUT /drive/selection |
| google-drive | composer-assignment | read | assignment |  | Asignación Composer · read |
| google-drive | configuration | create | lab | contract · test_google_lab.py::test_drive_create_and_reconcile_use_effective_file_grant, postgres · test_google_lab.py::test_drive_create_and_reconcile_use_effective_file_grant | Lab Google · create |
| google-drive | configuration | find | lab | contract · test_google_lab.py::test_settings_google_selected_read_requires_current_pin_and_grant, postgres · test_google_lab.py::test_settings_google_selected_read_requires_current_pin_and_grant | Lab Google · find |
| google-meet | composer-assignment | approval | assignment |  | Asignación Composer · approval |
| google-meet | configuration | meet-create | lab |  | Lab Google · meet-create |
| google-sheets | composer | edit-range | fixture | postgres · Suite PG de fixtures, browser · scripts/check-studio-onboarding.py, contract · Prueba de solicitud HTTP interceptada | Contrato fixture Google · edit-range; Fixture Composer · GET /drive/sheets/fixture-receipts/{operation}; Fixture Composer · POST /drive/sheets/diffs; Fixture Composer · POST /drive/sheets/fixture-confirm |
| google-sheets | composer | read-range | fixture | postgres · Suite PG de fixtures, browser · scripts/check-studio-onboarding.py | Fixture Composer · POST /drive/sheets; Fixture Composer · POST /drive/sheets/preview |
| google-sheets | composer-assignment | approval | assignment |  | Asignación Composer · approval |
| google-sheets | composer-assignment | read | assignment |  | Asignación Composer · read |
| google-sheets | configuration | read-row | lab | contract · test_google_lab.py::test_settings_google_selected_read_requires_current_pin_and_grant, postgres · test_google_lab.py::test_settings_google_selected_read_requires_current_pin_and_grant | Lab Google · read-row |
| google-sheets | configuration | row | lab | contract · test_google_lab.py::test_settings_google_append_requires_exact_review_and_never_replays, postgres · test_google_lab.py::test_settings_google_append_requires_exact_review_and_never_replays | Lab Google · row |
| google-slides | composer-assignment | approval | assignment |  | Asignación Composer · approval |
| google-slides | configuration | slide | lab | contract · test_google_lab.py::test_slides_settings_reconciles_exact_page_after_ambiguous_edit, postgres · test_google_lab.py::test_slides_settings_reconciles_exact_page_after_ambiguous_edit | Lab Google · slide |
| google-tasks | composer-assignment | read | assignment |  | Asignación Composer · read |
| google-tasks | configuration | tasks-read | lab | contract · test_google_lab.py::test_settings_tasks_uses_exact_list_and_minimal_result, postgres · test_google_lab.py::test_settings_tasks_uses_exact_list_and_minimal_result | Lab Google · tasks-read |
| hubspot | composer | create-contact-note | fixture | postgres · Suite PG de fixtures, browser · scripts/check-studio-onboarding.py | Fixture Composer · GET /hubspot/reviews/{operation}; Fixture Composer · POST /hubspot/review; Fixture Composer · POST /hubspot/reviews/{operation}/cancel; Fixture Composer · POST /hubspot/reviews/{operation}/confirm |
| hubspot | composer | select-resource | fixture | postgres · Suite PG de fixtures, browser · scripts/check-studio-onboarding.py | Fixture Composer · POST /hubspot/choose; Fixture Composer · POST /hubspot/search |
| hubspot | composer-assignment | approval | assignment |  | Asignación Composer · approval |
| hubspot | composer-assignment | read | assignment |  | Asignación Composer · read |
| hubspot | configuration | prepare | lab | contract · test_b2b_lab.py::test_settings_support_read_and_draft_keeps_exact_grant, postgres · test_b2b_lab.py::test_settings_support_read_and_draft_keeps_exact_grant | Lab B2B · prepare |
| hubspot | configuration | read | lab | contract · test_b2b_lab.py::test_settings_support_read_and_draft_keeps_exact_grant, postgres · test_b2b_lab.py::test_settings_support_read_and_draft_keeps_exact_grant | Lab B2B · read |
| hubspot | voice | contact | registered | contract · test_platform.py::test_hubspot_voice_contact_is_only_owner_review_proposal, postgres · test_platform.py::test_hubspot_voice_contact_is_only_owner_review_proposal, synthetic-voice · test_platform.py::test_hubspot_voice_contact_is_only_owner_review_proposal | Voz /request · contact |
| intercom | composer-assignment | approval | assignment |  | Asignación Composer · approval |
| intercom | composer-assignment | read | assignment |  | Asignación Composer · read |
| intercom | configuration | prepare · Derivación · Proponer la transferencia de la conversación a soporte de segundo nivel | lab | contract · test_crm_lab.py::test_scoped_provider_contract, postgres · test_crm_lab.py::test_scoped_provider_contract | Lab CRM · prepare |
| intercom | configuration | prepare · Nota interna · Resumir el caso para el equipo de soporte | lab | contract · test_crm_lab.py::test_scoped_provider_contract, postgres · test_crm_lab.py::test_scoped_provider_contract | Lab CRM · prepare |
| intercom | configuration | read | lab | contract · test_crm_lab.py::test_scoped_provider_contract, postgres · test_crm_lab.py::test_scoped_provider_contract | Lab CRM · read |
| linear | composer-assignment | approval | assignment |  | Asignación Composer · approval |
| linear | composer-assignment | read | assignment |  | Asignación Composer · read |
| linear | configuration | prepare · Equipo del caso · Revisar las coincidencias y escalar la incidencia existente | lab | contract · test_crm_lab.py::test_project_support_reads_and_prepares_against_exact_resource, postgres · test_crm_lab.py::test_project_support_reads_and_prepares_against_exact_resource | Lab CRM · prepare |
| linear | configuration | read | lab | contract · test_crm_lab.py::test_project_support_reads_and_prepares_against_exact_resource, postgres · test_crm_lab.py::test_project_support_reads_and_prepares_against_exact_resource | Lab CRM · read |
| microsoft | configuration | review-legacy-mail | registered | contract · test_studio.py, postgres · test_studio.py | Correo Ajustes · review-legacy-mail |
| microsoft | configuration | review-mail-send | registered | contract · test_commerce.py, postgres · test_commerce.py | Graph comercial · review-mail-send |
| microsoft | voice | availability | registered | contract · test_platform.py::test_microsoft_voice_availability_requires_calendar_scope_and_uses_default_calendar, postgres · test_platform.py::test_microsoft_voice_availability_requires_calendar_scope_and_uses_default_calendar, synthetic-voice · test_platform.py::test_microsoft_voice_availability_requires_calendar_scope_and_uses_default_calendar | Voz /request · availability |
| microsoft | voice | email | registered | contract · test_platform.py::test_outlook_voice_proposal_requires_exact_owner_review_and_does_not_replay, postgres · test_platform.py::test_outlook_voice_proposal_requires_exact_owner_review_and_does_not_replay, synthetic-voice · test_platform.py::test_outlook_voice_proposal_requires_exact_owner_review_and_does_not_replay | Voz /request · email |
| microsoft | voice | meeting | registered | contract · test_platform.py::test_outlook_voice_meeting_needs_write_scope_and_separate_invite, postgres · test_platform.py::test_outlook_voice_meeting_needs_write_scope_and_separate_invite, synthetic-voice · test_platform.py::test_outlook_voice_meeting_needs_write_scope_and_separate_invite | Voz /request · meeting |
| notion | composer | create-child | fixture | postgres · Suite PG de fixtures, browser · scripts/check-studio-onboarding.py | Fixture Composer · GET /notion/mutations/{operation}; Fixture Composer · POST /notion/child-proposal; Fixture Composer · POST /notion/mutations/copy/view; Fixture Composer · POST /notion/mutations/review; Fixture Composer · POST /notion/mutations/{operation}/cancel; Fixture Composer · POST /notion/mutations/{operation}/confirm |
| notion | composer | read | fixture | postgres · Suite PG de fixtures, browser · scripts/check-studio-onboarding.py | Fixture Composer · POST /notion/children; Fixture Composer · POST /notion/read |
| notion | composer | search | fixture | postgres · Suite PG de fixtures, browser · scripts/check-studio-onboarding.py | Fixture Composer · POST /notion/choose; Fixture Composer · POST /notion/search |
| notion | composer | update-block | fixture | postgres · test_studio_notion_mutations.py · selección, diff y cancelación, browser · scripts/check-studio-onboarding.py | Fixture Composer · GET /notion/mutations/{operation}; Fixture Composer · POST /notion/mutations/copy/view; Fixture Composer · POST /notion/mutations/review; Fixture Composer · POST /notion/mutations/{operation}/cancel; Fixture Composer · POST /notion/mutations/{operation}/confirm |
| notion | composer | update-title | fixture | postgres · Suite PG de fixtures, browser · scripts/check-studio-onboarding.py | Fixture Composer · GET /notion/mutations/{operation}; Fixture Composer · POST /notion/mutations/copy/view; Fixture Composer · POST /notion/mutations/review; Fixture Composer · POST /notion/mutations/{operation}/cancel; Fixture Composer · POST /notion/mutations/{operation}/confirm |
| notion | composer-assignment | approval | assignment |  | Asignación Composer · approval |
| notion | composer-assignment | read | assignment |  | Asignación Composer · read |
| notion | configuration | append-note | registered | contract · test_notion_pinned_contract.py, postgres · test_notion_pinned_contract.py | Notion web/fixture · append-note |
| notion | configuration | prepare · Página seleccionada · Añadir una nota de llamada sobre la revisión de inventario | lab | contract · test_crm_lab.py::test_notion_paged_context_is_cited_only_after_review_of_same_grant, postgres · test_crm_lab.py::test_notion_paged_context_is_cited_only_after_review_of_same_grant | Lab CRM · prepare |
| notion | configuration | prepare · Registro del caso · Proponer la actualización del estado a seguimiento pendiente | lab | contract · test_crm_lab.py::test_notion_paged_context_is_cited_only_after_review_of_same_grant, postgres · test_crm_lab.py::test_notion_paged_context_is_cited_only_after_review_of_same_grant | Lab CRM · prepare |
| notion | configuration | read | registered | contract · test_notion_pinned_contract.py y test_crm_lab.py (lectura B2B paginada y cita), postgres · Suite PG Notion, browser · scripts/check-notion-connected.py | Lab CRM · read; Notion web/fixture · read |
| notion | configuration | search | registered | contract · test_notion_pinned_contract.py, postgres · Suite PG Notion, browser · scripts/check-notion-connected.py | Notion web/fixture · search |
| notion | voice | create-child | missing | reject-contract · test_preview_budget.py; no equivale a implementación | Ausencia comprobada en despacho de voz |
| onedrive | configuration | create-file | registered | contract · test_commerce.py::test_word_and_onedrive_settings_recover_only_exact_document_bytes_and_parent, postgres · test_commerce.py::test_word_and_onedrive_settings_recover_only_exact_document_bytes_and_parent | Graph comercial · create-file |
| onedrive | configuration | list-items | registered | contract · test_commerce.py::test_settings_resource_pagination_preserves_collection, postgres · test_commerce.py::test_settings_resource_pagination_preserves_collection | Graph comercial · list-items |
| outlook-calendar | configuration | list-calendars | registered | contract · test_commerce.py, postgres · test_commerce.py | Graph comercial · list-calendars |
| pipedrive | composer-assignment | approval | assignment |  | Asignación Composer · approval |
| pipedrive | composer-assignment | read | assignment |  | Asignación Composer · read |
| pipedrive | configuration | prepare · Negocio relacionado · Proponer el movimiento a cualificación tras verificar su vinculación | lab | contract · test_crm_lab.py::test_scoped_provider_contract, postgres · test_crm_lab.py::test_scoped_provider_contract | Lab CRM · prepare |
| pipedrive | configuration | prepare · Nuevo prospecto · Proponer el alta de un prospecto de seguimiento, sujeto a comprobación de duplicados | lab | contract · test_crm_lab.py::test_scoped_provider_contract, postgres · test_crm_lab.py::test_scoped_provider_contract | Lab CRM · prepare |
| pipedrive | configuration | prepare · Siguiente actividad · Programar una revisión comercial del prospecto | lab | contract · test_crm_lab.py::test_scoped_provider_contract, postgres · test_crm_lab.py::test_scoped_provider_contract | Lab CRM · prepare |
| pipedrive | configuration | read | lab | contract · test_crm_lab.py::test_scoped_provider_contract, postgres · test_crm_lab.py::test_scoped_provider_contract | Lab CRM · read |
| quickbooks-online | configuration | prepare · Factura del caso · Preparar el seguimiento del saldo consultado para revisión por cobranza | lab |  | Lab CRM · prepare |
| quickbooks-online | configuration | read | lab |  | Lab CRM · read |
| salesforce | configuration | prepare · Nota interna · Registrar la revisión comercial del caso | lab | contract · test_crm_lab.py::test_scoped_provider_contract, postgres · test_crm_lab.py::test_scoped_provider_contract | Lab CRM · prepare |
| salesforce | configuration | prepare · Oportunidad · Proponer la etapa de cualificación | lab | contract · test_crm_lab.py::test_scoped_provider_contract, postgres · test_crm_lab.py::test_scoped_provider_contract | Lab CRM · prepare |
| salesforce | configuration | prepare · Tarea de cuenta · Revisar requisitos con el cliente | lab | contract · test_crm_lab.py::test_scoped_provider_contract, postgres · test_crm_lab.py::test_scoped_provider_contract | Lab CRM · prepare |
| salesforce | configuration | read | lab | contract · test_crm_lab.py::test_scoped_provider_contract, postgres · test_crm_lab.py::test_scoped_provider_contract | Lab CRM · read |
| servicedesk | composer-assignment | create_ticket | assignment |  | Asignación Composer · create_ticket |
| servicedesk | composer-assignment | get_ticket_status | assignment |  | Asignación Composer · get_ticket_status |
| servicedesk | voice | create_ticket | registered | contract · test_servicedesk.py, postgres · test_servicedesk.py, synthetic-voice · test_servicedesk.py | Voz en Preview · create_ticket |
| servicedesk | voice | get_ticket_status | registered | contract · test_servicedesk.py, postgres · test_servicedesk.py, synthetic-voice · test_servicedesk.py | Voz en Preview · get_ticket_status |
| shopify | composer | save-internal-draft | fixture | postgres · Suite PG de fixtures, browser · scripts/check-studio-onboarding.py | Fixture Composer · GET /shopify/reviews/{operation}; Fixture Composer · POST /shopify/review; Fixture Composer · POST /shopify/reviews/{operation}/cancel; Fixture Composer · POST /shopify/reviews/{operation}/confirm |
| shopify | composer | select-resource | fixture | postgres · Suite PG de fixtures, browser · scripts/check-studio-onboarding.py | Fixture Composer · POST /shopify/choose; Fixture Composer · POST /shopify/search |
| shopify | composer-assignment | approval | assignment |  | Asignación Composer · approval |
| shopify | composer-assignment | read | assignment |  | Asignación Composer · read |
| shopify | configuration | prepare | lab | contract · test_retail_lab.py::test_shopify_sandbox_order_read_binds_local_proposal_to_current_grant, postgres · test_retail_lab.py::test_shopify_sandbox_order_read_binds_local_proposal_to_current_grant | Lab retail · prepare |
| shopify | configuration | read | lab | contract · test_retail_lab.py::test_shopify_sandbox_order_read_binds_local_proposal_to_current_grant, postgres · test_retail_lab.py::test_shopify_sandbox_order_read_binds_local_proposal_to_current_grant | Lab retail · read |
| slack | composer | publish | missing | reject-contract · test_connector_release_guards.py; sin ruta incluso con flags de borrador | Fixture Composer · publish |
| slack | composer | save-draft | fixture | postgres · Suite PG de fixtures, browser · scripts/check-studio-onboarding.py | Fixture Composer · GET /slack/reviews/{operation}; Fixture Composer · POST /slack/reviews; Fixture Composer · POST /slack/reviews/{operation}/cancel; Fixture Composer · POST /slack/reviews/{operation}/confirm |
| slack | composer | select-resource | fixture | postgres · Suite PG de fixtures, browser · scripts/check-studio-onboarding.py | Fixture Composer · GET /slack/channels; Fixture Composer · POST /slack/channels/choose |
| slack | composer-assignment | approval | assignment |  | Asignación Composer · approval |
| slack | composer-assignment | read | assignment |  | Asignación Composer · read |
| slack | configuration | approve | lab | contract · test_b2b_lab.py::test_slack_sandbox_review_uses_same_verified_case_and_permits_only_local_approval, postgres · test_b2b_lab.py::test_slack_sandbox_review_uses_same_verified_case_and_permits_only_local_approval | Lab B2B · approve |
| slack | configuration | prepare | lab | contract · test_b2b_lab.py::test_slack_sandbox_review_uses_same_verified_case_and_permits_only_local_approval, postgres · test_b2b_lab.py::test_slack_sandbox_review_uses_same_verified_case_and_permits_only_local_approval | Lab B2B · prepare |
| slack | configuration | read | lab | contract · test_b2b_lab.py::test_slack_sandbox_review_uses_same_verified_case_and_permits_only_local_approval, postgres · test_b2b_lab.py::test_slack_sandbox_review_uses_same_verified_case_and_permits_only_local_approval | Lab B2B · read |
| slack | configuration | verify-channel | registered | contract · test_integration_catalog.py, postgres · test_integration_catalog.py | Verificación Ajustes · verify-channel |
| stripe | configuration | prepare | lab | contract · test_retail_lab.py, postgres · test_retail_lab.py | Lab retail · prepare |
| stripe | configuration | read | lab | contract · test_retail_lab.py, postgres · test_retail_lab.py | Lab retail · read |
| telegram | configuration | prepare · Chat de prueba del caso · Preparar la notificación de solicitud recibida y próxima revisión | lab |  | Lab CRM · prepare |
| telegram | configuration | read | lab |  | Lab CRM · read |
| whatsapp | configuration | prepare | lab |  | Lab retail · prepare |
| whatsapp | configuration | read | lab |  | Lab retail · read |
| woocommerce | composer | append-internal-note | fixture | postgres · Suite PG de fixtures, browser · scripts/check-studio-onboarding.py, contract · Prueba de solicitud HTTP interceptada | Fixture Composer · GET /woocommerce/reviews/{operation}; Fixture Composer · POST /woocommerce/review; Fixture Composer · POST /woocommerce/reviews/{operation}/cancel; Fixture Composer · POST /woocommerce/reviews/{operation}/confirm |
| woocommerce | composer | select-resource | fixture | postgres · Suite PG de fixtures, browser · scripts/check-studio-onboarding.py | Fixture Composer · POST /woocommerce/choose; Fixture Composer · POST /woocommerce/search |
| woocommerce | composer-assignment | approval | assignment |  | Asignación Composer · approval |
| woocommerce | composer-assignment | read | assignment |  | Asignación Composer · read |
| woocommerce | configuration | prepare · Pedido y SKU del caso · Proponer una incidencia y revisión para cambio o devolución | lab | contract · test_crm_lab.py::test_woocommerce_support_draft_is_bound_to_the_verified_order_and_sku, postgres · test_crm_lab.py::test_woocommerce_support_draft_is_bound_to_the_verified_order_and_sku | Lab CRM · prepare |
| woocommerce | configuration | read | lab | contract · test_crm_lab.py::test_woocommerce_support_draft_is_bound_to_the_verified_order_and_sku, postgres · test_crm_lab.py::test_woocommerce_support_draft_is_bound_to_the_verified_order_and_sku | Lab CRM · read |
| word | configuration | generate-docx | registered | contract · test_commerce.py::test_word_and_onedrive_settings_recover_only_exact_document_bytes_and_parent, postgres · test_commerce.py::test_word_and_onedrive_settings_recover_only_exact_document_bytes_and_parent | Graph comercial · generate-docx |
| zendesk | composer | append-internal-note | fixture | postgres · Suite PG de fixtures, browser · scripts/check-studio-onboarding.py | Fixture Composer · GET /zendesk/reviews/{operation}; Fixture Composer · POST /zendesk/review; Fixture Composer · POST /zendesk/reviews/{operation}/cancel; Fixture Composer · POST /zendesk/reviews/{operation}/confirm |
| zendesk | composer | select-resource | fixture | postgres · Suite PG de fixtures, browser · scripts/check-studio-onboarding.py | Fixture Composer · POST /zendesk/choose; Fixture Composer · POST /zendesk/search |
| zendesk | composer-assignment | approval | assignment |  | Asignación Composer · approval |
| zendesk | composer-assignment | read | assignment |  | Asignación Composer · read |
| zendesk | configuration | prepare | lab | contract · test_b2b_lab.py::test_settings_support_read_and_draft_keeps_exact_grant, postgres · test_b2b_lab.py::test_settings_support_read_and_draft_keeps_exact_grant | Lab B2B · prepare |
| zendesk | configuration | read | lab | contract · test_b2b_lab.py::test_settings_support_read_and_draft_keeps_exact_grant, postgres · test_b2b_lab.py::test_settings_support_read_and_draft_keeps_exact_grant | Lab B2B · read |
| zendesk | voice | append-internal-note | missing | reject-contract · test_preview_budget.py; no equivale a implementación | Ausencia comprobada en despacho de voz |
| zoom | composer-assignment | approval | assignment |  | Asignación Composer · approval |
| zoom | composer-assignment | read | assignment |  | Asignación Composer · read |
| zoom | configuration | prepare · Reunión del caso · Proponer una reunión de seguimiento de 15 minutos y solicitar su enlace al aprobar | lab | contract · test_crm_lab.py::test_settings_document_and_meeting_drafts_require_exact_current_grant, postgres · test_crm_lab.py::test_settings_document_and_meeting_drafts_require_exact_current_grant | Lab CRM · prepare |
| zoom | configuration | read | lab | contract · test_crm_lab.py::test_settings_document_and_meeting_drafts_require_exact_current_grant, postgres · test_crm_lab.py::test_settings_document_and_meeting_drafts_require_exact_current_grant | Lab CRM · read |
