from functools import lru_cache
from typing import Literal

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All configuration comes from the environment. See `.env.example` for what each value does."""

    model_config = SettingsConfigDict(
        env_prefix="QAMIND_", env_file=".env", extra="ignore", env_ignore_empty=True
    )

    secret_key: str = Field(min_length=32)
    public_url: str = "http://localhost:3000"
    log_level: str = "INFO"

    database_url: str = "postgresql+psycopg://qamind:qamind@localhost:5432/qamind"
    redis_url: str = "redis://localhost:6379/0"
    rabbitmq_url: str = "amqp://qamind:qamind@localhost:5672"
    qdrant_url: str = "http://localhost:6333"
    qdrant_api_key: str | None = None

    s3_endpoint: str = "localhost:8333"
    s3_access_key: str = "qamind"
    s3_secret_key: str = "qamind-secret"
    s3_secure: bool = False
    s3_bucket: str = "qamind"

    allow_signup: bool = True
    session_days: int = 7
    login_max_failures: int = 10
    login_window_seconds: int = 900

    oidc_name: str = "single sign-on"
    oidc_discovery_url: str | None = None
    oidc_issuer: str | None = None
    oidc_client_id: str | None = None
    oidc_client_secret: str | None = None

    max_upload_mb: int = Field(20, le=95)  # the web server passes on at most 100 MB
    max_analysis_chars: int = Field(400_000, ge=2_000)  # what the model reads at once

    embedding_model: str = "BAAI/bge-small-en-v1.5"
    embedding_model_path: str | None = None
    embedding_cache_dir: str = ".cache/embeddings"
    # In Docker, “localhost” in a test address means the computer that Docker runs on.
    localhost_alias: str | None = None
    browser_path: str | None = None  # a Chromium to use instead of the one Playwright installs

    osv_url: str = "https://api.osv.dev"  # known vulnerabilities, only asked when a scan says so
    figma_api_url: str = "https://api.figma.com"

    chunk_chars: int = 1200
    chunk_overlap: int = 200

    # "local" is what .env files say that were written for the local model. It is gone, so that means "none".
    llm_provider: Literal["auto", "anthropic", "openai", "google", "none", "local"] = "auto"
    llm_model: str | None = None
    llm_effort: Literal["low", "medium", "high", "xhigh", "max"] = "medium"
    llm_max_tokens: int = 64_000
    anthropic_api_key: str | None = Field(None, validation_alias=AliasChoices("ANTHROPIC_API_KEY"))
    openai_api_key: str | None = Field(None, validation_alias=AliasChoices("OPENAI_API_KEY"))
    google_api_key: str | None = Field(None, validation_alias=AliasChoices("GOOGLE_API_KEY"))

    @property
    def cookie_secure(self) -> bool:
        return self.public_url.startswith("https://")

    @property
    def oidc_enabled(self) -> bool:
        return bool(self.oidc_discovery_url and self.oidc_client_id)


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
