"""Application settings. Every credential comes from the environment; nothing is hardcoded."""
from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "EstateFlow AI"
    environment: str = "development"
    log_level: str = "INFO"

    # Database: PostgreSQL in Docker/production; SQLite is accepted for local tests.
    database_url: str = "postgresql+psycopg://estateflow:estateflow@localhost:5432/estateflow"
    redis_url: str | None = None

    # Auth
    jwt_secret: str = Field(default="change-me-in-production-please-32b+", min_length=16)
    jwt_expire_minutes: int = 60 * 12
    cookie_secure: bool = False
    # Skip the sign-in screen by opening the seeded demo workspace as its admin. Ignored in production.
    demo_auto_login: bool = True
    cors_origins: str = "http://localhost:3000"

    # AI provider: "mock" (deterministic, no credentials), "gemini" or "openai"
    ai_provider: str = "mock"
    gemini_api_key: str | None = None
    gemini_model: str = "gemini-2.5-flash"
    gemini_embedding_model: str = "gemini-embedding-001"
    openai_api_key: str | None = None
    openai_model: str = "gpt-4.1-mini"
    openai_embedding_model: str = "text-embedding-3-small"

    # WhatsApp Business Cloud API (Meta)
    whatsapp_access_token: str | None = None
    whatsapp_phone_number_id: str | None = None
    whatsapp_business_account_id: str | None = None
    whatsapp_verify_token: str | None = None
    whatsapp_app_secret: str | None = None
    whatsapp_api_version: str = "v21.0"
    whatsapp_workspace_slug: str = "demo"  # workspace that receives inbound webhook traffic
    # Follow-ups outside the 24h window must use a Meta-approved template; name it here.
    whatsapp_followup_template: str | None = None
    whatsapp_template_language: str = "en"

    # Public/internal URL of this API, used in n8n callbacks
    api_base_url: str = "http://localhost:8000"

    # n8n
    n8n_base_url: str | None = None
    n8n_api_key: str | None = None
    n8n_webhook_base_url: str | None = None  # e.g. http://n8n:5678/webhook
    n8n_shared_secret: str | None = None  # HMAC secret for n8n <-> EstateFlow calls

    # SMTP
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_username: str | None = None
    smtp_password: str | None = None
    smtp_from: str | None = None
    smtp_use_tls: bool = True

    # Google Sheets / HubSpot (connection tests only)
    google_sheets_api_key: str | None = None
    google_sheets_spreadsheet_id: str | None = None
    hubspot_access_token: str | None = None

    # Rate limiting
    rate_limit_login_per_minute: int = 10
    rate_limit_ai_per_minute: int = 30

    # Scheduler
    scheduler_enabled: bool = True
    daily_report_hour_gst: int = 8  # Gulf Standard Time (UTC+4)

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


DEFAULT_JWT_SECRET = "change-me-in-production-please-32b+"


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    if s.environment == "production" and (s.jwt_secret == DEFAULT_JWT_SECRET or len(s.jwt_secret) < 32):
        raise RuntimeError("Set JWT_SECRET to a random value of at least 32 characters in production.")
    return s
