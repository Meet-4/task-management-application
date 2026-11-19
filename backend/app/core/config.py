from functools import lru_cache
from typing import Literal, Self

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_DATABASE_URL = (
    "postgresql+asyncpg://task_app:replace-with-a-long-random-local-password"
    "@localhost:5432/task_management"
)
# This placeholder is permitted only for non-production startup and is rejected below in production.
DEFAULT_JWT_SECRET = "development-only-change-me-use-32-characters"  # noqa: S105


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_prefix="TASK_API_",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "Task Management API"
    environment: Literal["local", "test", "staging", "production"] = "local"
    debug: bool = False
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    api_docs_enabled: bool = True

    database_url: str = DEFAULT_DATABASE_URL

    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:5173"])
    trusted_hosts: list[str] = Field(
        default_factory=lambda: ["localhost", "127.0.0.1", "testserver"]
    )

    jwt_secret_key: SecretStr = SecretStr(DEFAULT_JWT_SECRET)
    jwt_issuer: str = "task-management-api"
    jwt_audience: str = "task-management-web"
    access_token_ttl_minutes: int = Field(default=15, ge=5, le=60)
    refresh_token_ttl_days: int = Field(default=30, ge=1, le=90)

    cookie_secure: bool = False
    cookie_samesite: Literal["lax", "strict", "none"] = "lax"

    @model_validator(mode="after")
    def validate_security_configuration(self) -> Self:
        if self.database_url.startswith("postgresql://"):
            self.database_url = self.database_url.replace(
                "postgresql://", "postgresql+asyncpg://", 1
            )
        elif not self.database_url.startswith("postgresql+asyncpg://"):
            raise ValueError("DATABASE_URL must use PostgreSQL with the asyncpg driver")

        if len(self.jwt_secret_key.get_secret_value()) < 32:
            raise ValueError("JWT_SECRET_KEY must contain at least 32 characters")

        if self.cookie_samesite == "none" and not self.cookie_secure:
            raise ValueError("SameSite=None cookies must also be secure")

        if self.environment == "production":
            if self.debug:
                raise ValueError("DEBUG must be disabled in production")
            if self.database_url == DEFAULT_DATABASE_URL:
                raise ValueError("DATABASE_URL must be replaced in production")
            if self.jwt_secret_key.get_secret_value() == DEFAULT_JWT_SECRET:
                raise ValueError("JWT_SECRET_KEY must be replaced in production")
            if not self.cookie_secure:
                raise ValueError("Secure cookies are required in production")
            if "*" in self.cors_origins:
                raise ValueError("Wildcard CORS origins are forbidden in production")

        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
