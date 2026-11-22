from functools import lru_cache
from typing import Literal, Self
from urllib.parse import urlsplit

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

    auth_rate_limit_enabled: bool = True
    auth_rate_limit_login_requests: int = Field(default=10, ge=1, le=1_000)
    auth_rate_limit_login_window_seconds: int = Field(default=60, ge=1, le=3_600)
    auth_rate_limit_register_requests: int = Field(default=10, ge=1, le=1_000)
    auth_rate_limit_register_window_seconds: int = Field(default=300, ge=1, le=3_600)
    auth_rate_limit_forgot_password_requests: int = Field(default=5, ge=1, le=1_000)
    auth_rate_limit_forgot_password_window_seconds: int = Field(
        default=300,
        ge=1,
        le=3_600,
    )
    auth_rate_limit_max_keys: int = Field(default=10_000, ge=100, le=1_000_000)

    cookie_secure: bool = False
    cookie_samesite: Literal["lax", "strict", "none"] = "lax"

    @model_validator(mode="after")
    def validate_security_configuration(self) -> Self:
        jwt_secret = self.jwt_secret_key.get_secret_value()

        if self.database_url.startswith("postgresql://"):
            self.database_url = self.database_url.replace(
                "postgresql://", "postgresql+asyncpg://", 1
            )
        elif not self.database_url.startswith("postgresql+asyncpg://"):
            raise ValueError("DATABASE_URL must use PostgreSQL with the asyncpg driver")

        if len(jwt_secret) < 32:
            raise ValueError("JWT_SECRET_KEY must contain at least 32 characters")

        if self.cookie_samesite == "none" and not self.cookie_secure:
            raise ValueError("SameSite=None cookies must also be secure")

        if self.environment == "production":
            if self.debug:
                raise ValueError("DEBUG must be disabled in production")
            if (
                self.database_url == DEFAULT_DATABASE_URL
                or "replace-with" in self.database_url.lower()
            ):
                raise ValueError("DATABASE_URL must be replaced in production")
            if jwt_secret == DEFAULT_JWT_SECRET or "replace-with" in jwt_secret.lower():
                raise ValueError("JWT_SECRET_KEY must be replaced in production")
            if not self.cookie_secure:
                raise ValueError("Secure cookies are required in production")
            if "*" in self.cors_origins:
                raise ValueError("Wildcard CORS origins are forbidden in production")
            if "*" in self.trusted_hosts:
                raise ValueError("Wildcard trusted hosts are forbidden in production")
            if any(
                (parts := urlsplit(origin)).scheme.lower() != "https"
                or not parts.netloc
                or bool(parts.path or parts.query or parts.fragment)
                for origin in self.cors_origins
            ):
                raise ValueError("Production CORS origins must use HTTPS")

        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
