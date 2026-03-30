from pathlib import Path
from pydantic_settings import BaseSettings

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR.parent / "data"


class Settings(BaseSettings):
    database_url: str = f"sqlite+aiosqlite:///{DATA_DIR / 'monitor.sqlite3'}"
    check_interval_seconds: int = 10800  # 3 hours
    compare_interval_seconds: int = 21600  # 6 hours
    server_port: int = 8099
    log_level: str = "INFO"
    playwright_headless: bool = True
    browser_profile_dir: str = str(DATA_DIR / "browser_profiles")

    # Email notifications (optional — leave smtp_host empty to disable)
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    email_from: str = ""
    email_to: str = ""  # comma-separated recipient addresses

    model_config = {"env_file": str(BASE_DIR.parent / ".env"), "env_prefix": "MONITOR_"}


settings = Settings()
