"""Application settings, read from environment variables (or backend/.env in development).

There are no hard-coded secrets. In production a missing or weak JWT_SECRET stops startup;
in development a random per-process secret is generated.
"""

import secrets
from functools import lru_cache

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "development"
    instance_id: str = "api-local"

    # Persistence and messaging (used from Phase 2 / Phase 4)
    database_url: str = ""
    # Tables live in a dedicated schema, NOT "public": Supabase exposes "public"
    # through its auto-generated Data API, which must never see password hashes.
    database_schema: str = "krikbuzz"
    # Small pools: Supabase's session pooler allows ~15 connections across both instances.
    db_pool_size: int = 4
    db_max_overflow: int = 2
    redis_url: str = ""

    # Simulator: the competition requires a delivery at least every 3 s; 2.5 s leaves margin
    # for database latency (ticks are fixed-rate, so latency never accumulates).
    simulator_enabled: bool = True
    ball_interval_seconds: float = Field(default=2.5, gt=0, le=3.0)
    # Development only: pause the simulator (and all its DB traffic) when no WebSocket viewer
    # has been connected for this many seconds, so serverless Postgres can suspend. 0 = never.
    simulator_idle_pause_seconds: int = 0

    # Realtime fan-out
    ws_queue_max: int = 512  # per-client buffer; a client this far behind is disconnected

    # Auth
    jwt_secret: str = ""
    jwt_ttl_minutes: int = 1440
    admin_email: str = ""
    admin_password: str = ""

    # Comma-separated list; empty means same-origin only
    cors_origins: str = ""

    # AI providers (used from Phase 6)
    groq_api_key: str = ""
    # Outgoing email (password reset). Any SMTP provider works, e.g. Gmail with an app password
    # (smtp.gmail.com:587) or Brevo (smtp-relay.brevo.com:587). Unset -> reset returns 503.
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_ssl: bool = False  # True for implicit TLS (port 465); otherwise STARTTLS is required
    mail_from: str = ""
    public_url: str = "http://localhost:5173"  # used in emailed links
    # Web Push (wicket alerts). Generate once with `python -m app.services.webpush`;
    # unset -> push routes answer 503. The subject must be a mailto: or https: contact.
    vapid_public_key: str = ""
    vapid_private_key: str = ""
    vapid_subject: str = ""
    # WebAuthn passkeys: the RP ID is the site's domain; origins are the exact page origins.
    webauthn_rp_id: str = "localhost"
    webauthn_rp_name: str = "Krikbuzz Live"
    webauthn_origins: str = "http://localhost:5173"
    gemini_api_key: str = ""
    # Azure OpenAI (optional; leads every AI chain when set). Endpoint like
    # https://<resource>.openai.azure.com, deployment = the model deployment's name.
    azure_openai_endpoint: str = ""
    azure_openai_key: str = ""
    azure_openai_deployment: str = ""
    # Local open-weights model behind an OpenAI-compatible server (llama.cpp), e.g.
    # http://llm:8080 in docker compose; the model name is only a label.
    local_llm_url: str = ""
    local_llm_model: str = ""
    # Mistral La Plateforme API key (free Experiment tier works); leads every chain when set.
    mistral_api_key: str = ""

    @model_validator(mode="after")
    def _production_guard(self) -> "Settings":
        if len(self.jwt_secret) >= 32:
            return self
        if self.app_env == "production":
            raise ValueError("JWT_SECRET must be set to a strong value (>=32 chars) in production")
        # Development only: random per-process secret (tokens die on restart, never leaks)
        self.jwt_secret = secrets.token_urlsafe(48)
        return self

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
