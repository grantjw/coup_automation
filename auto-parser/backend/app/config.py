from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


_BACKEND_DIR = Path(__file__).resolve().parents[1]
_DEFAULT_DB_PATH = (_BACKEND_DIR / "data" / "price_finder.sqlite3").as_posix()


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_env: str = "dev"
    log_level: str = "INFO"

    # Example:
    # sqlite:////Users/you/path/to/backend/data/price_finder.sqlite3
    database_url: str = f"sqlite+aiosqlite:///{_DEFAULT_DB_PATH}"

    # Optional: for private sheets via service account
    google_service_account_json: str | None = None

    # Search defaults
    default_min_score: int = 75
    default_per_vendor_limit: int = 25

    # Auto-refresh interval in seconds (default: 2 hours)
    auto_refresh_interval_seconds: int = 7200


settings = Settings()
