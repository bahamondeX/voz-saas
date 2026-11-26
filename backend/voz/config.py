from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    environment: str = "development"
    database_url: str = "sqlite:///./voz.db"
    app_url: str = "http://localhost:3000"
    api_url: str = "http://localhost:8000"
    encryption_key: str = ""  # Fernet key; required when tokens or subaccounts are persisted.
    session_hours: int = 24
    ob_auth_enabled: bool = False
    ob_auth_domain: str = "https://auth.oscarbahamonde.com"
    ob_auth_client_id: str = ""
    ob_auth_nitro_origin: str = "http://127.0.0.1:3000"
    google_client_id: str = ""
    google_client_secret: str = ""
    microsoft_commerce_enabled: bool = False
    microsoft_commerce_pilot_only: bool = True
    microsoft_client_id: str = ""
    microsoft_client_secret: str = ""
    hubspot_client_id: str = ""
    hubspot_client_secret: str = ""
    elevenlabs_api_key: str = ""
    elevenlabs_voice_ids: str = ""
    elevenlabs_webhook_secret: str = ""
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    max_numbers_per_workspace: int = 1
    phone_monthly_margin_usd: str = "2.00"
    registration_enabled: bool = False
    trust_proxy: bool = False
    proxy_secret: str = ""
    payments_enabled: bool = False
    mercado_pago_access_token: str = ""
    mercado_pago_webhook_secret: str = ""
    mercado_pago_collector_id: str = ""
    mercado_pago_live_mode: bool = False
    billing_catalog_json: str = "[]"
    mcp_issuer: str = ""
    mcp_jwks_url: str = ""
    mcp_audience: str = ""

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
