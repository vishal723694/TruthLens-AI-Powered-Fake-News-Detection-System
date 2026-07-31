from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings for the TruthLens authentication layer."""

    app_name: str = "TruthLens"
    environment: str = "development"
    debug: bool = False
    database_url: str = "sqlite:///./truthlens.db"
    jwt_secret_key: str = "truthlens-dev-secret-key-2026-change-me-in-production-!"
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


@lru_cache
def get_settings() -> Settings:
    return Settings()
