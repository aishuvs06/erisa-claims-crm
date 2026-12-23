from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    database_url: str = f"sqlite:///{ROOT / 'claims.db'}"
    # "Today" is the business day in Plano, not the server's clock.
    app_timezone: str = "America/Chicago"

    # Turn on wherever the app is served over HTTPS.
    cookie_secure: bool = False
    session_hours: int = 12
    session_idle_minutes: int = 60

    max_upload_mb: int = 25

    llm_base_url: str = "http://localhost:11434/v1"
    llm_model: str = "llama3.1"
    llm_api_key: str = "not-needed-for-local"
    llm_timeout_seconds: float = 90


settings = Settings()
