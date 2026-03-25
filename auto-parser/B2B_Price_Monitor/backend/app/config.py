from pathlib import Path
from pydantic_settings import BaseSettings

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR.parent / "data"


class Settings(BaseSettings):
    database_url: str = f"sqlite+aiosqlite:///{DATA_DIR / 'monitor.sqlite3'}"
    check_interval_seconds: int = 3600  # 1 hour
    server_port: int = 8099
    log_level: str = "INFO"
    playwright_headless: bool = True
    browser_profile_dir: str = str(DATA_DIR / "browser_profiles")

    model_config = {"env_file": str(BASE_DIR.parent / ".env"), "env_prefix": "MONITOR_"}


settings = Settings()
