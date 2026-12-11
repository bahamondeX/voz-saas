from functools import lru_cache

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    environment: str = "development"
    studio_voice_models: str = ""  # Comma-separated models approved for this account and budget.
    studio_local_model: str = ""  # Optional installed Ollama model on loopback.
    database_url: str = "sqlite:///./voz.db"
    app_url: str = "http://localhost:3000"
    api_url: str = "http://localhost:8000"
    encryption_key: str = ""  # Fernet key; required when tokens or subaccounts are persisted.
    session_hours: int = 24
    legacy_action_dispatch_paused: bool = False
    acceptance_environment: bool = False
    acceptance_calendar_id: str = ""
    acceptance_availability_only: bool = False
    acceptance_workspace_consent: bool = False
    acceptance_gmail_recipient: str = ""
    acceptance_gmail_readonly: bool = False
    acceptance_gmail_mcp_draft: bool = False
    acceptance_gmail_thread_consent: bool = False
    acceptance_gmail_thread: str = ""
    acceptance_gmail_anchor: str = ""
    acceptance_gmail_case: str = ""
    acceptance_gmail_subject: str = ""
    studio_calendar_fixture: bool = False
    studio_drive_fixture: bool = False
    studio_composer_delivery: bool = False
    studio_composer_delivery_grants: str = "{}"
    studio_delivery_rehearsal_fixture: bool = False
    studio_delivery_rehearsal_fixture_grants: str = "{}"
    studio_slack_draft_fixture: bool = False
    studio_slack_draft_fixture_save: bool = False
    studio_slack_draft_fixture_grants: str = "{}"
    studio_gmail_draft_fixture: bool = False
    studio_gmail_draft_fixture_save: bool = False
    studio_gmail_draft_fixture_attach: bool = False
    studio_gmail_draft_fixture_grants: str = "{}"
    studio_hubspot_fixture: bool = False
    studio_hubspot_fixture_note: bool = False
    studio_hubspot_fixture_grants: str = "{}"
    studio_woocommerce_fixture: bool = False
    studio_woocommerce_fixture_note: bool = False
    studio_woocommerce_fixture_grants: str = "{}"
    studio_shopify_fixture: bool = False
    studio_shopify_fixture_note: bool = False
    studio_shopify_fixture_grants: str = "{}"
    studio_zendesk_fixture: bool = False
    studio_zendesk_fixture_note: bool = False
    studio_zendesk_fixture_grants: str = "{}"
    studio_notion_fixture: bool = False
    studio_notion_fixture_write: bool = False
    studio_notion_fixture_grants: str = "{}"
    studio_drive_fixture_file_write: bool = False
    studio_drive_fixture_rename_grants: str = "{}"
    studio_drive_fixture_draft_grants: str = "{}"
    studio_drive_fixture_sheet_grants: str = "{}"
    studio_drive_fixture_sheet_confirm: bool = False
    studio_drive_fixture_sheet_ui_save: bool = False
    studio_calendar_fixture_grants: str = "{}"
    studio_workspace_lab: bool = False
    studio_crm_lab: bool = False
    acceptance_crm_json: SecretStr = SecretStr("")
    studio_retail_lab: bool = False
    acceptance_retail_json: SecretStr = SecretStr("")
    studio_b2b_lab: bool = False
    acceptance_b2b_json: SecretStr = SecretStr("")
    acceptance_google_workspace: str = ""
    acceptance_google_folder: str = ""
    acceptance_google_doc: str = ""
    acceptance_google_sheet: str = ""
    acceptance_google_sheet_tab: int | None = None
    acceptance_google_slides: str = ""
    acceptance_google_tasks_list: str = ""
    acceptance_google_meet: bool = False
    acceptance_subjects: str = ""
    ob_auth_enabled: bool = False
    ob_auth_domain: str = "https://auth.oscarbahamonde.com"
    ob_auth_client_id: str = ""
    ob_auth_nitro_origin: str = "http://127.0.0.1:3000"
    servicedesk_workspaces: SecretStr = SecretStr("{}")
    google_client_id: str = ""
    google_client_secret: str = ""
    microsoft_commerce_enabled: bool = False
    microsoft_commerce_pilot_only: bool = True
    microsoft_client_id: str = ""
    microsoft_client_secret: str = ""
    notion_client_id: str = ""
    notion_client_secret: str = ""
    hubspot_client_id: str = ""
    hubspot_client_secret: str = ""
    elevenlabs_api_key: str = ""
    elevenlabs_voice_ids: str = ""
    elevenlabs_excluded_voice_ids: str = ""
    welcome_campaign_id: str = ""
    welcome_budget_cost_cents: int = 0
    welcome_cost_per_grant_cents: int = 325
    welcome_voice_usd_per_minute: str = "0.16"
    welcome_model_usd_per_minute: str = "0.04"
    welcome_stream_usd_per_minute: str = "0.0044"
    welcome_fixed_cost_cents: int = 10
    welcome_credit_units: int = 203
    welcome_days: int = 7
    welcome_phone_enabled: bool = False
    welcome_phone_retention_days: int = 7
    welcome_number_grace_days: int = 7
    welcome_max_rent_cost_cents: int = 115
    preview_daily_workspace_limit: int = 3
    preview_daily_platform_limit: int = 30
    preview_total_session_limit: int = 0
    preview_max_seconds: int = 90
    preview_budget_cents: int = 0
    preview_workspace_budget_cents: int = 35
    preview_voice_usd_per_minute: str = "0.16"
    preview_model_usd_per_minute: str = "0.04"
    preview_fixed_cents: int = 5
    preview_platform_concurrency: int = 2
    elevenlabs_webhook_secret: str = ""
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    max_numbers_per_workspace: int = 1
    phone_monthly_margin_usd: str = "2.00"
    agent_base_usd_per_minute: str = "0.10"
    telephony_usd_per_minute: str = "0.0085"
    usage_markup_percent: str = "15"
    usage_billing_enabled: bool = False
    usage_billing_start: int = 0
    registration_enabled: bool = False
    trust_proxy: bool = False
    proxy_secret: str = ""
    payments_enabled: bool = False
    mercado_pago_access_token: str = ""
    mercado_pago_webhook_secret: str = ""
    mercado_pago_collector_id: str = ""
    mercado_pago_live_mode: bool = False
    mercado_pago_test_account: bool = False
    billing_catalog_json: str = "[]"
    mcp_issuer: str = ""
    mcp_jwks_url: str = ""
    mcp_audience: str = ""

    @property
    def notion_fixture_enabled(self):
        return self.studio_notion_fixture and self.environment == "development" and not self.acceptance_environment

    @property
    def drive_fixture_enabled(self):
        return self.studio_drive_fixture and self.environment == "development" and not self.acceptance_environment

    @property
    def calendar_fixture_enabled(self):
        return self.studio_calendar_fixture and self.environment == "development" and not self.acceptance_environment

    @property
    def restricted_calendar(self):
        # Acceptance always fails closed. A local fixture may also pin its own target.
        return self.acceptance_environment or bool(self.acceptance_calendar_id)

    @property
    def secure(self):
        return self.environment == "production"

    @property
    def providers_ready(self):
        return bool(self.elevenlabs_api_key and self.twilio_account_sid and self.twilio_auth_token)

    @property
    def voice_ids(self):
        return [v.strip() for v in self.elevenlabs_voice_ids.split(",") if v.strip()]


@lru_cache
def settings():
    return Settings()
