"""Application settings loaded from environment variables (see .env.example)."""

import json
from functools import lru_cache
from pathlib import Path
from typing import Annotated

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

# Comma-separated (or JSON) lists from the environment; NoDecode stops pydantic-settings forcing JSON.
CSVList = Annotated[list[str], NoDecode]

BASE_DIR = Path(__file__).resolve().parents[2]  # backend/


class Settings(BaseSettings):
    """Typed configuration. Every value can be overridden through the environment."""

    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")

    app_name: str = "AI Job Hunter"
    environment: str = "development"  # development | production | test
    api_prefix: str = "/api/v1"
    frontend_url: str = "http://localhost:5173"
    public_api_url: str = "http://localhost:8000"
    cors_origins: CSVList = Field(default_factory=lambda: ["http://localhost:5173", "http://localhost:8080"])

    # Security
    secret_key: str = "change-me-in-production-please-32chars"
    encryption_key: str = ""  # falls back to secret_key derivation when empty
    access_token_expire_minutes: int = 60 * 12
    jwt_algorithm: str = "HS256"

    # Storage
    database_url: str = f"sqlite:///{BASE_DIR / 'data' / 'app.db'}"
    redis_url: str = "redis://localhost:6379/0"
    data_dir: Path = BASE_DIR.parent / "data"
    max_upload_mb: int = 8

    # Behaviour
    demo_mode: bool = True
    run_tasks_inline: bool = False  # True → no Celery, everything runs synchronously
    discovery_interval_hours: int = 6
    http_user_agent: str = "AIJobHunter/1.0 (+self-hosted job search assistant)"
    http_min_delay_seconds: float = 2.0
    http_timeout_seconds: float = 20.0

    # Default LLM provider (users may override in Settings)
    llm_provider: str = "heuristic"  # heuristic | anthropic | openai_compatible
    llm_model: str = ""
    llm_api_key: str = ""
    llm_base_url: str = ""

    # Email / OAuth
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_use_tls: bool = True
    smtp_from: str = ""
    google_client_id: str = ""
    google_client_secret: str = ""
    microsoft_client_id: str = ""
    microsoft_client_secret: str = ""
    microsoft_tenant: str = "common"

    # Notifications
    telegram_bot_token: str = ""
    # Optional GitHub token (read-only, public repos) to raise the API rate limit from 60 to 5000 requests/hour.
    github_token: str = ""

    # Sources
    greenhouse_boards: CSVList = Field(default_factory=list)
    lever_boards: CSVList = Field(default_factory=list)
    extra_rss_feeds: CSVList = Field(default_factory=list)

    @field_validator("cors_origins", "greenhouse_boards", "lever_boards", "extra_rss_feeds", mode="before")
    @classmethod
    def _split_csv(cls, value: object) -> object:
        if isinstance(value, str):
            value = value.strip()
            if value.startswith("["):
                return json.loads(value)
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def uploads_dir(self) -> Path:
        return self.data_dir / "uploads"

    @property
    def exports_dir(self) -> Path:
        return self.data_dir / "exports"

    @property
    def generated_dir(self) -> Path:
        return self.data_dir / "generated_applications"

    def ensure_dirs(self) -> None:
        for path in (self.uploads_dir, self.exports_dir, self.generated_dir, self.data_dir / "logs"):
            path.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
