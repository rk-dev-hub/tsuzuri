"""アプリの設定。すべて環境変数（または .env）から読む。秘密情報をコードに置かない。"""

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# .env.example に載せているダミー値。これのままなら起動時に自動生成した値へ差し替える
DUMMY_SECRET_KEYS = {"", "change-me", "replace-with-a-long-random-string"}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "development"
    database_url: str = "postgresql+psycopg://tsuzuri:tsuzuri@localhost:5436/tsuzuri"
    secret_key: str = ""
    secret_key_file: Path = Path(".secrets/secret_key")

    cookie_secure: bool = False
    staff_session_hours: int = 12
    customer_token_expire_days: int = 7
    trusted_proxy_ips: str = ""

    mail_backend: str = "smtp"
    smtp_host: str = "localhost"
    smtp_port: int = 1026
    mail_from: str = "Tsuzuri <noreply@example.com>"
    booking_app_url: str = "http://localhost:3100"

    anthropic_api_key: str = ""
    tsuzuri_ai_model: str = "claude-haiku-5-5"
    tsuzuri_ai_hourly_limit: int = 60
    tsuzuri_fake_ai: bool = False

    static_dir: Path | None = None
    login_max_failures: int = Field(default=5, ge=1)
    login_window_seconds: int = Field(default=900, ge=1)

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def ai_enabled(self) -> bool:
        return self.tsuzuri_fake_ai or bool(self.anthropic_api_key)


@lru_cache
def get_settings() -> Settings:
    return Settings()
