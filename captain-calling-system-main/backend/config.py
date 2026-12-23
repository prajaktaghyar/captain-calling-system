"""Application configuration loaded from environment variables (.env).

We never hardcode database passwords or secret keys in Python source files.
pydantic-settings automatically reads values from the .env file and validates
that required settings exist before the app starts.
"""

from functools import lru_cache
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed application settings."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Restaurant Management System"
    debug: bool = False

    # Required secrets — no insecure defaults hardcoded here.
    database_url: str
    secret_key: str

    algorithm: str = "HS256"
    access_token_expire_minutes: int = 480

    # Comma-separated list of allowed browser origins for CORS.
    cors_origins: str = "http://localhost:8000,http://127.0.0.1:8000"

    # Used only by backend/seed.py to create the first admin account.
    initial_admin_username: str = "admin"
    initial_admin_full_name: str = "Restaurant Admin"
    initial_admin_email: str | None = "admin@restaurant.local"
    initial_admin_password: str | None = None

    # Shared API key for physical ESP32 table devices (sent via X-Device-Key header).
    device_api_key: str | None = None

    @field_validator("secret_key")
    @classmethod
    def validate_secret_key(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 16:
            raise ValueError("SECRET_KEY must be at least 16 characters long.")
        return cleaned

    @field_validator("database_url")
    @classmethod
    def validate_database_url(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("DATABASE_URL must not be empty.")
        return cleaned

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance so .env is read only once."""
    return Settings()
