from functools import lru_cache

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEV_SECRET = "truthlens-dev-secret-key-2026-change-me-in-production-!"


class Settings(BaseSettings):
    """Application settings for the TruthLens authentication layer."""

    app_name: str = "TruthLens"
    environment: str = "development"
    debug: bool = False
    database_url: str = "sqlite:///./truthlens.db"
    jwt_secret_key: str = DEV_SECRET
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 7
    password_reset_token_expire_hours: int = 2
    bcrypt_rounds: int = 12

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    @model_validator(mode="after")
    def _require_real_secret_outside_dev(self) -> "Settings":
        if self.environment.lower() not in {"development", "test"} and self.jwt_secret_key == DEV_SECRET:
            raise ValueError("Set JWT_SECRET_KEY: the built-in development secret is not allowed in production")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
