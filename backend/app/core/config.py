from functools import lru_cache
from typing import Literal, Self
from urllib.parse import urlsplit

from pydantic import EmailStr, Field, SecretStr, model_validator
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

    login_lockout_max_attempts: int = Field(default=5, ge=2, le=50)
    login_lockout_seconds: int = Field(default=900, ge=30, le=86_400)

    password_reset_token_ttl_minutes: int = Field(default=30, ge=5, le=1_440)
    password_reset_url: str = "http://127.0.0.1:5173/reset-password"  # noqa: S105
    smtp_host: str | None = Field(default=None, min_length=1, max_length=255)
    smtp_port: int = Field(default=587, ge=1, le=65_535)
    smtp_username: str | None = Field(default=None, min_length=1, max_length=320)
    smtp_password: SecretStr | None = None
    smtp_from_email: EmailStr | None = None
    smtp_starttls: bool = True
    smtp_ssl: bool = False
    smtp_timeout_seconds: int = Field(default=10, ge=1, le=60)

    cookie_secure: bool = False
    cookie_samesite: Literal["lax", "strict", "none"] = "lax"

    @model_validator(mode="after")
    def validate_security_configuration(self) -> Self:
        jwt_secret = self.jwt_secret_key.get_secret_value()
        smtp_password = (
            self.smtp_password.get_secret_value() if self.smtp_password is not None else None
        )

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

        reset_url = urlsplit(self.password_reset_url)
        if (
            reset_url.scheme.lower() not in {"http", "https"}
            or not reset_url.netloc
            or reset_url.username is not None
            or reset_url.password is not None
            or bool(reset_url.query or reset_url.fragment)
        ):
            raise ValueError(
                "PASSWORD_RESET_URL must be an HTTP(S) URL without query or fragment or credentials"
            )

        if self.smtp_ssl and self.smtp_starttls:
            raise ValueError("SMTP_SSL and SMTP_STARTTLS cannot both be enabled")
        if (self.smtp_username is None) != (smtp_password is None):
            raise ValueError("SMTP_USERNAME and SMTP_PASSWORD must be configured together")
        smtp_configured = any(
            value is not None
            for value in (
                self.smtp_host,
                self.smtp_username,
                smtp_password,
                self.smtp_from_email,
            )
        )
        if smtp_configured and (self.smtp_host is None or self.smtp_from_email is None):
            raise ValueError("SMTP_HOST and SMTP_FROM_EMAIL are required when SMTP is configured")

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
            if reset_url.scheme.lower() != "https":
                raise ValueError("PASSWORD_RESET_URL must use HTTPS in production")
            if self.smtp_host is None or self.smtp_from_email is None:
                raise ValueError("SMTP must be configured in production")
            if not self.smtp_ssl and not self.smtp_starttls:
                raise ValueError("SMTP must use TLS in production")

        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
