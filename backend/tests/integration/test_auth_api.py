from __future__ import annotations

import asyncio
import os
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
from uuid import UUID

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import make_url, select, text, update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.config import Settings
from app.core.security import CSRF_COOKIE_NAME, REFRESH_COOKIE_NAME
from app.main import create_app
from app.models import AuthSession, User
from app.services.auth import InvalidRefreshTokenError, rotate_refresh_session

TEST_DATABASE_ENV = "TASK_API_TEST_DATABASE_URL"
BACKEND_DIR = Path(__file__).resolve().parents[2]
AUTH_PREFIX = "/api/v1/auth"
VALID_PASSWORD = "correct horse battery staple"  # noqa: S105 - test fixture


@dataclass(frozen=True, slots=True)
class StoredUser:
    id: UUID
    email: str
    password_hash: str
    is_active: bool


@dataclass(frozen=True, slots=True)
class StoredAuthSession:
    id: UUID
    family_id: UUID
    token_hash: bytes
    replaced_by_session_id: UUID | None
    revoked_at: datetime | None
    revocation_reason: str | None


def _require_test_database_url() -> str:
    database_url = os.getenv(TEST_DATABASE_ENV)
    if database_url is None:
        pytest.skip(f"set {TEST_DATABASE_ENV} to run PostgreSQL auth API tests")

    parsed_url = make_url(database_url)
    database_name = parsed_url.database or ""
    if parsed_url.get_backend_name() != "postgresql":
        pytest.fail(f"{TEST_DATABASE_ENV} must use PostgreSQL")
    if not database_name.endswith("_test"):
        pytest.fail(f"{TEST_DATABASE_ENV} database name must end with '_test'")
    return database_url


def _test_settings(database_url: str, *, secure_cookies: bool = False) -> Settings:
    return Settings(
        _env_file=None,
        environment="test",
        database_url=database_url,
        jwt_secret_key="integration-test-signing-secret-with-more-than-32-characters",
        cookie_secure=secure_cookies,
        cookie_samesite="none" if secure_cookies else "lax",
    )


async def _truncate_auth_data(database_url: str) -> None:
    engine = create_async_engine(database_url)
    try:
        async with engine.begin() as connection:
            await connection.execute(text("TRUNCATE TABLE users CASCADE"))
    finally:
        await engine.dispose()


async def _stored_user(database_url: str, email: str) -> StoredUser:
    engine = create_async_engine(database_url)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with factory() as database_session:
            user = await database_session.scalar(select(User).where(User.email == email))
            assert user is not None
            return StoredUser(
                id=user.id,
                email=user.email,
                password_hash=user.password_hash,
                is_active=user.is_active,
            )
    finally:
        await engine.dispose()


async def _stored_sessions(database_url: str, user_id: UUID) -> list[StoredAuthSession]:
    engine = create_async_engine(database_url)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with factory() as database_session:
            sessions = list(
                await database_session.scalars(
                    select(AuthSession)
                    .where(AuthSession.user_id == user_id)
                    .order_by(AuthSession.created_at, AuthSession.id)
                )
            )
            return [
                StoredAuthSession(
                    id=auth_session.id,
                    family_id=auth_session.family_id,
                    token_hash=auth_session.token_hash,
                    replaced_by_session_id=auth_session.replaced_by_session_id,
                    revoked_at=auth_session.revoked_at,
                    revocation_reason=auth_session.revocation_reason,
                )
                for auth_session in sessions
            ]
    finally:
        await engine.dispose()


async def _set_user_active(database_url: str, user_id: UUID, *, is_active: bool) -> None:
    engine = create_async_engine(database_url)
    try:
        async with engine.begin() as connection:
            await connection.execute(
                update(User).where(User.id == user_id).values(is_active=is_active)
            )
    finally:
        await engine.dispose()


async def _rotate_concurrently(
    database_url: str,
    refresh_token: str,
    csrf_token: str,
) -> list[tuple[bool, str | None]]:
    engine = create_async_engine(database_url)
    factory = async_sessionmaker(engine, expire_on_commit=False)

    async def rotate_once() -> tuple[bool, str | None]:
        async with factory() as database_session:
            try:
                result = await rotate_refresh_session(
                    database_session,
                    refresh_token=refresh_token,
                    csrf_token=csrf_token,
                    settings=_test_settings(database_url),
                )
            except InvalidRefreshTokenError:
                return False, None
            return True, result.access_token

    try:
        return list(await asyncio.gather(rotate_once(), rotate_once()))
    finally:
        await engine.dispose()


async def _expire_user_sessions(database_url: str, user_id: UUID) -> None:
    engine = create_async_engine(database_url)
    try:
        async with engine.begin() as connection:
            await connection.execute(
                text(
                    """
                    UPDATE auth_sessions
                    SET expires_at = created_at + INTERVAL '1 microsecond'
                    WHERE user_id = :user_id
                    """
                ),
                {"user_id": user_id},
            )
    finally:
        await engine.dispose()


@pytest.fixture(scope="module")
def auth_database_url() -> Iterator[str]:
    database_url = _require_test_database_url()
    alembic_config = Config(str(BACKEND_DIR / "alembic.ini"))
    with patch.dict(os.environ, {"TASK_API_DATABASE_URL": database_url}):
        command.upgrade(alembic_config, "head")
    asyncio.run(_truncate_auth_data(database_url))
    yield database_url
    asyncio.run(_truncate_auth_data(database_url))


@pytest.fixture(autouse=True)
def isolated_auth_rows(auth_database_url: str) -> Iterator[None]:
    asyncio.run(_truncate_auth_data(auth_database_url))
    yield
    asyncio.run(_truncate_auth_data(auth_database_url))


@pytest.fixture
def auth_client(auth_database_url: str) -> Iterator[TestClient]:
    with TestClient(create_app(_test_settings(auth_database_url))) as client:
        yield client


def _register(
    client: TestClient,
    *,
    email: str = "person@example.com",
    display_name: str = "Example Person",
    password: str = VALID_PASSWORD,
) -> tuple[str, str, str]:
    response = client.post(
        f"{AUTH_PREFIX}/register",
        json={"email": email, "display_name": display_name, "password": password},
    )
    assert response.status_code == 201, response.text
    access_token = response.json()["access_token"]
    refresh_token = client.cookies.get(REFRESH_COOKIE_NAME)
    csrf_token = client.cookies.get(CSRF_COOKIE_NAME)
    assert isinstance(access_token, str)
    assert refresh_token is not None
    assert csrf_token is not None
    return access_token, refresh_token, csrf_token


def _replace_auth_cookies(client: TestClient, refresh_token: str, csrf_token: str) -> None:
    client.cookies.clear()
    client.cookies.set(REFRESH_COOKIE_NAME, refresh_token, path=AUTH_PREFIX)
    client.cookies.set(CSRF_COOKIE_NAME, csrf_token, path="/")


@pytest.mark.integration
def test_register_normalizes_identity_hashes_password_and_sets_safe_cookies(
    auth_client: TestClient,
    auth_database_url: str,
) -> None:
    response = auth_client.post(
        f"{AUTH_PREFIX}/register",
        json={
            "email": "  PERSON@Example.COM ",
            "display_name": "  Example Person  ",
            "password": VALID_PASSWORD,
        },
    )

    assert response.status_code == 201
    payload = response.json()
    assert payload["token_type"] == "bearer"  # noqa: S105 - OAuth token type
    assert payload["expires_in"] == 900
    assert payload["user"]["email"] == "person@example.com"
    assert payload["user"]["display_name"] == "Example Person"
    assert "password_hash" not in payload["user"]
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["pragma"] == "no-cache"

    cookie_headers = response.headers.get_list("set-cookie")
    refresh_cookie = next(value for value in cookie_headers if value.startswith("task_refresh="))
    csrf_cookie = next(value for value in cookie_headers if value.startswith("task_csrf="))
    assert "HttpOnly" in refresh_cookie
    assert "Path=/api/v1/auth" in refresh_cookie
    assert "SameSite=lax" in refresh_cookie
    assert "Secure" not in refresh_cookie
    assert "HttpOnly" not in csrf_cookie
    assert "Path=/" in csrf_cookie

    stored_user = asyncio.run(_stored_user(auth_database_url, "person@example.com"))
    assert stored_user.password_hash != VALID_PASSWORD
    assert stored_user.password_hash.startswith("$argon2id$")
    stored_sessions = asyncio.run(_stored_sessions(auth_database_url, stored_user.id))
    raw_refresh_token = auth_client.cookies.get(REFRESH_COOKIE_NAME)
    assert raw_refresh_token is not None
    assert len(stored_sessions) == 1
    assert len(stored_sessions[0].token_hash) == 32
    assert stored_sessions[0].token_hash != raw_refresh_token.encode()


@pytest.mark.integration
def test_registration_validation_and_duplicate_email(auth_client: TestClient) -> None:
    _register(auth_client)
    duplicate = auth_client.post(
        f"{AUTH_PREFIX}/register",
        json={
            "email": "PERSON@example.com",
            "display_name": "Another Person",
            "password": VALID_PASSWORD,
        },
    )
    assert duplicate.status_code == 409
    assert duplicate.json() == {"detail": "An account with this email already exists"}

    invalid_payloads = (
        {"email": "not-an-email", "display_name": "Person", "password": VALID_PASSWORD},
        {"email": "person2@example.com", "display_name": "   ", "password": VALID_PASSWORD},
        {"email": "person3@example.com", "display_name": "Person", "password": "x" * 14},
        {"email": "person4@example.com", "display_name": "Person", "password": "x" * 129},
    )
    for payload in invalid_payloads:
        assert auth_client.post(f"{AUTH_PREFIX}/register", json=payload).status_code == 422


@pytest.mark.integration
def test_login_failures_are_generic_and_active_login_succeeds(
    auth_client: TestClient,
    auth_database_url: str,
) -> None:
    access_token, _, _ = _register(auth_client)
    user = asyncio.run(_stored_user(auth_database_url, "person@example.com"))

    wrong_password = auth_client.post(
        f"{AUTH_PREFIX}/login",
        json={"email": "person@example.com", "password": "definitely incorrect"},
    )
    missing_account = auth_client.post(
        f"{AUTH_PREFIX}/login",
        json={"email": "missing@example.com", "password": "definitely incorrect"},
    )
    assert wrong_password.status_code == 401
    assert missing_account.status_code == 401
    assert (
        wrong_password.json() == missing_account.json() == {"detail": "Invalid email or password"}
    )

    asyncio.run(_set_user_active(auth_database_url, user.id, is_active=False))
    inactive = auth_client.post(
        f"{AUTH_PREFIX}/login",
        json={"email": "person@example.com", "password": VALID_PASSWORD},
    )
    assert inactive.status_code == 401
    assert inactive.json() == wrong_password.json()
    inactive_me = auth_client.get(
        f"{AUTH_PREFIX}/me",
        headers={"Authorization": f"Bearer {access_token}"},
    )
    assert inactive_me.status_code == 403

    asyncio.run(_set_user_active(auth_database_url, user.id, is_active=True))
    success = auth_client.post(
        f"{AUTH_PREFIX}/login",
        json={"email": " PERSON@EXAMPLE.COM ", "password": VALID_PASSWORD},
    )
    assert success.status_code == 200
    assert success.json()["user"]["id"] == str(user.id)


@pytest.mark.integration
def test_me_requires_a_valid_live_bearer_session(auth_client: TestClient) -> None:
    access_token, _, _ = _register(auth_client)

    missing = auth_client.get(f"{AUTH_PREFIX}/me")
    malformed = auth_client.get(
        f"{AUTH_PREFIX}/me",
        headers={"Authorization": "Bearer not-a-jwt"},
    )
    success = auth_client.get(
        f"{AUTH_PREFIX}/me",
        headers={"Authorization": f"Bearer {access_token}"},
    )

    assert missing.status_code == 401
    assert malformed.status_code == 401
    assert missing.headers["www-authenticate"] == "Bearer"
    assert success.status_code == 200
    assert success.json()["email"] == "person@example.com"


@pytest.mark.integration
def test_refresh_rotates_session_csrf_and_invalidates_old_access(
    auth_client: TestClient,
    auth_database_url: str,
) -> None:
    old_access, old_refresh, old_csrf = _register(auth_client)
    user = asyncio.run(_stored_user(auth_database_url, "person@example.com"))

    response = auth_client.post(
        f"{AUTH_PREFIX}/refresh",
        headers={"X-CSRF-Token": old_csrf},
    )
    assert response.status_code == 200
    new_access = response.json()["access_token"]
    new_refresh = auth_client.cookies.get(REFRESH_COOKIE_NAME)
    new_csrf = auth_client.cookies.get(CSRF_COOKIE_NAME)
    assert new_access != old_access
    assert new_refresh is not None and new_refresh != old_refresh
    assert new_csrf is not None and new_csrf != old_csrf

    sessions = asyncio.run(_stored_sessions(auth_database_url, user.id))
    assert len(sessions) == 2
    old_session, new_session = sessions
    assert old_session.family_id == new_session.family_id
    assert old_session.revocation_reason == "rotated"
    assert old_session.revoked_at is not None
    assert old_session.replaced_by_session_id == new_session.id
    assert new_session.revoked_at is None

    assert (
        auth_client.get(
            f"{AUTH_PREFIX}/me",
            headers={"Authorization": f"Bearer {old_access}"},
        ).status_code
        == 401
    )
    assert (
        auth_client.get(
            f"{AUTH_PREFIX}/me",
            headers={"Authorization": f"Bearer {new_access}"},
        ).status_code
        == 200
    )


@pytest.mark.integration
def test_refresh_rejects_csrf_mismatch_without_consuming_session(
    auth_client: TestClient,
    auth_database_url: str,
) -> None:
    access_token, _, _ = _register(auth_client)
    response = auth_client.post(
        f"{AUTH_PREFIX}/refresh",
        headers={"X-CSRF-Token": "mismatched-token"},
    )
    assert response.status_code == 403
    assert response.json() == {"detail": "CSRF validation failed"}
    assert (
        auth_client.get(
            f"{AUTH_PREFIX}/me",
            headers={"Authorization": f"Bearer {access_token}"},
        ).status_code
        == 200
    )
    user = asyncio.run(_stored_user(auth_database_url, "person@example.com"))
    sessions = asyncio.run(_stored_sessions(auth_database_url, user.id))
    assert len(sessions) == 1
    assert sessions[0].revoked_at is None


@pytest.mark.integration
def test_expired_refresh_session_is_rejected_and_cookies_are_cleared(
    auth_client: TestClient,
    auth_database_url: str,
) -> None:
    _, _, csrf_token = _register(auth_client)
    user = asyncio.run(_stored_user(auth_database_url, "person@example.com"))
    asyncio.run(_expire_user_sessions(auth_database_url, user.id))

    response = auth_client.post(
        f"{AUTH_PREFIX}/refresh",
        headers={"X-CSRF-Token": csrf_token},
    )
    assert response.status_code == 401
    assert response.json() == {"detail": "Invalid or expired session"}
    cookie_headers = response.headers.get_list("set-cookie")
    assert any(
        value.startswith("task_refresh=") and "Max-Age=0" in value for value in cookie_headers
    )
    assert any(value.startswith("task_csrf=") and "Max-Age=0" in value for value in cookie_headers)


@pytest.mark.integration
def test_replayed_refresh_revokes_replacement_family_and_access(
    auth_client: TestClient,
    auth_database_url: str,
) -> None:
    _, old_refresh, old_csrf = _register(auth_client)
    first_refresh = auth_client.post(
        f"{AUTH_PREFIX}/refresh",
        headers={"X-CSRF-Token": old_csrf},
    )
    assert first_refresh.status_code == 200
    replacement_access = first_refresh.json()["access_token"]
    replacement_refresh = auth_client.cookies.get(REFRESH_COOKIE_NAME)
    replacement_csrf = auth_client.cookies.get(CSRF_COOKIE_NAME)
    assert replacement_refresh is not None
    assert replacement_csrf is not None

    _replace_auth_cookies(auth_client, old_refresh, old_csrf)
    replay = auth_client.post(
        f"{AUTH_PREFIX}/refresh",
        headers={"X-CSRF-Token": old_csrf},
    )
    assert replay.status_code == 401

    _replace_auth_cookies(auth_client, replacement_refresh, replacement_csrf)
    replacement_retry = auth_client.post(
        f"{AUTH_PREFIX}/refresh",
        headers={"X-CSRF-Token": replacement_csrf},
    )
    assert replacement_retry.status_code == 401
    assert (
        auth_client.get(
            f"{AUTH_PREFIX}/me",
            headers={"Authorization": f"Bearer {replacement_access}"},
        ).status_code
        == 401
    )

    user = asyncio.run(_stored_user(auth_database_url, "person@example.com"))
    sessions = asyncio.run(_stored_sessions(auth_database_url, user.id))
    assert len(sessions) == 2
    assert sessions[0].revocation_reason == "rotated"
    assert sessions[1].revocation_reason == "reuse_detected"
    assert sessions[1].revoked_at is not None


@pytest.mark.integration
def test_concurrent_refresh_allows_one_rotation_then_revokes_replayed_family(
    auth_client: TestClient,
    auth_database_url: str,
) -> None:
    _, refresh_token, csrf_token = _register(auth_client)
    user = asyncio.run(_stored_user(auth_database_url, "person@example.com"))

    results = asyncio.run(_rotate_concurrently(auth_database_url, refresh_token, csrf_token))
    assert sorted(success for success, _ in results) == [False, True]
    issued_access_token = next(token for success, token in results if success)
    assert issued_access_token is not None

    sessions = asyncio.run(_stored_sessions(auth_database_url, user.id))
    assert len(sessions) == 2
    assert sessions[0].revocation_reason == "rotated"
    assert sessions[1].revocation_reason == "reuse_detected"
    assert sessions[1].revoked_at is not None
    assert (
        auth_client.get(
            f"{AUTH_PREFIX}/me",
            headers={"Authorization": f"Bearer {issued_access_token}"},
        ).status_code
        == 401
    )


@pytest.mark.integration
def test_logout_revokes_session_clears_cookies_and_invalidates_access(
    auth_client: TestClient,
    auth_database_url: str,
) -> None:
    access_token, _, csrf_token = _register(auth_client)
    response = auth_client.post(
        f"{AUTH_PREFIX}/logout",
        headers={"X-CSRF-Token": csrf_token},
    )
    assert response.status_code == 204
    cookie_headers = response.headers.get_list("set-cookie")
    assert any(
        value.startswith("task_refresh=") and "Max-Age=0" in value and "Path=/api/v1/auth" in value
        for value in cookie_headers
    )
    assert any(
        value.startswith("task_csrf=") and "Max-Age=0" in value and "Path=/" in value
        for value in cookie_headers
    )
    assert (
        auth_client.get(
            f"{AUTH_PREFIX}/me",
            headers={"Authorization": f"Bearer {access_token}"},
        ).status_code
        == 401
    )

    user = asyncio.run(_stored_user(auth_database_url, "person@example.com"))
    sessions = asyncio.run(_stored_sessions(auth_database_url, user.id))
    assert sessions[0].revocation_reason == "logout"
    assert auth_client.post(f"{AUTH_PREFIX}/logout").status_code == 204


@pytest.mark.integration
def test_secure_cookie_configuration_and_openapi_bearer_scheme(
    auth_database_url: str,
) -> None:
    with TestClient(
        create_app(_test_settings(auth_database_url, secure_cookies=True)),
        base_url="https://testserver",
    ) as client:
        response = client.post(
            f"{AUTH_PREFIX}/register",
            json={
                "email": "secure@example.com",
                "display_name": "Secure Person",
                "password": VALID_PASSWORD,
            },
        )
        assert response.status_code == 201
        cookie_headers = response.headers.get_list("set-cookie")
        assert all("Secure" in value and "SameSite=none" in value for value in cookie_headers)

        openapi = client.get("/openapi.json").json()
        security_scheme = openapi["components"]["securitySchemes"]["AccessToken"]
        assert security_scheme["type"] == "http"
        assert security_scheme["scheme"] == "bearer"
        assert openapi["paths"][f"{AUTH_PREFIX}/me"]["get"]["security"] == [{"AccessToken": []}]
