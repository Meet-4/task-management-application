import os

import pytest
from pydantic import ValidationError

from app.core.config import Settings


@pytest.fixture(autouse=True)
def isolate_task_api_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in tuple(os.environ):
        if name.startswith("TASK_API_"):
            monkeypatch.delenv(name)


def test_rejects_non_postgresql_database_url() -> None:
    with pytest.raises(ValidationError, match="DATABASE_URL must use PostgreSQL"):
        Settings(_env_file=None, database_url="sqlite+aiosqlite:///:memory:")


def test_normalizes_plain_postgresql_provider_url_for_async_engine() -> None:
    settings = Settings(
        _env_file=None,
        database_url="postgresql://app:secret@database:5432/task_management",
    )
    assert settings.database_url == (
        "postgresql+asyncpg://app:secret@database:5432/task_management"
    )


def test_rejects_short_jwt_signing_secret() -> None:
    with pytest.raises(ValidationError, match="at least 32 characters"):
        Settings(_env_file=None, jwt_secret_key="too-short")


def test_auth_rate_limit_defaults_are_enabled_and_bounded() -> None:
    settings = Settings(_env_file=None)

    assert settings.auth_rate_limit_enabled is True
    assert settings.auth_rate_limit_login_requests == 10
    assert settings.auth_rate_limit_register_requests == 10
    assert settings.auth_rate_limit_forgot_password_requests == 5
    assert settings.auth_rate_limit_max_keys == 10_000

    with pytest.raises(ValidationError, match="greater than or equal to 1"):
        Settings(_env_file=None, auth_rate_limit_login_requests=0)


def test_rejects_insecure_production_defaults() -> None:
    with pytest.raises(ValidationError, match="DATABASE_URL must be replaced"):
        Settings(_env_file=None, environment="production", cookie_secure=True)


def test_rejects_debug_mode_in_production() -> None:
    with pytest.raises(ValidationError, match="DEBUG must be disabled in production"):
        Settings(_env_file=None, environment="production", debug=True)


def test_rejects_default_jwt_secret_in_production() -> None:
    with pytest.raises(ValidationError, match="JWT_SECRET_KEY must be replaced"):
        Settings(
            _env_file=None,
            environment="production",
            database_url="postgresql+asyncpg://app:secret@database:5432/app",
            cookie_secure=True,
        )


def test_rejects_documented_placeholder_secrets_in_production() -> None:
    with pytest.raises(ValidationError, match="DATABASE_URL must be replaced"):
        Settings(
            _env_file=None,
            environment="production",
            database_url=(
                "postgresql+asyncpg://app:replace-with-a-random-password@database:5432/app"
            ),
            jwt_secret_key="a-production-secret-that-is-at-least-32-characters",
            cookie_secure=True,
        )

    with pytest.raises(ValidationError, match="JWT_SECRET_KEY must be replaced"):
        Settings(
            _env_file=None,
            environment="production",
            database_url="postgresql+asyncpg://app:secret@database:5432/app",
            jwt_secret_key="replace-with-at-least-32-random-characters",
            cookie_secure=True,
        )


def test_requires_secure_cookies_in_production() -> None:
    with pytest.raises(ValidationError, match="Secure cookies are required in production"):
        Settings(
            _env_file=None,
            environment="production",
            database_url="postgresql+asyncpg://app:secret@database:5432/app",
            jwt_secret_key="a-production-secret-that-is-at-least-32-characters",
        )


def test_rejects_wildcard_cors_with_production_credentials() -> None:
    with pytest.raises(ValidationError, match="Wildcard CORS origins"):
        Settings(
            _env_file=None,
            environment="production",
            database_url="postgresql+asyncpg://app:secret@database:5432/app",
            jwt_secret_key="a-production-secret-that-is-at-least-32-characters",
            cookie_secure=True,
            cors_origins=["*"],
        )


def test_rejects_wildcard_trusted_hosts_in_production() -> None:
    with pytest.raises(ValidationError, match="Wildcard trusted hosts"):
        Settings(
            _env_file=None,
            environment="production",
            database_url="postgresql+asyncpg://app:secret@database:5432/app",
            jwt_secret_key="a-production-secret-that-is-at-least-32-characters",
            cookie_secure=True,
            cors_origins=[],
            trusted_hosts=["*"],
        )


def test_requires_https_cors_origins_in_production() -> None:
    with pytest.raises(ValidationError, match="CORS origins must use HTTPS"):
        Settings(
            _env_file=None,
            environment="production",
            database_url="postgresql+asyncpg://app:secret@database:5432/app",
            jwt_secret_key="a-production-secret-that-is-at-least-32-characters",
            cookie_secure=True,
            cors_origins=["http://tasks.example.com"],
            trusted_hosts=["tasks.example.com"],
        )


def test_accepts_same_origin_production_configuration() -> None:
    settings = Settings(
        _env_file=None,
        environment="production",
        database_url="postgresql+asyncpg://app:secret@database:5432/app",
        jwt_secret_key="a-production-secret-that-is-at-least-32-characters",
        cookie_secure=True,
        cors_origins=[],
        trusted_hosts=["tasks.example.com"],
    )

    assert settings.environment == "production"


def test_rejects_insecure_cross_site_cookie() -> None:
    with pytest.raises(ValidationError, match="SameSite=None cookies must also be secure"):
        Settings(_env_file=None, cookie_samesite="none", cookie_secure=False)


def test_ignores_unprefixed_environment_variables(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEBUG", "release")

    settings = Settings(_env_file=None)

    assert settings.debug is False


def test_reads_namespaced_environment_variables(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TASK_API_DEBUG", "true")

    settings = Settings(_env_file=None)

    assert settings.debug is True
