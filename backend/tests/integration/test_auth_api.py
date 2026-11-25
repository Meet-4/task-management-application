from __future__ import annotations

import asyncio
import os
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from uuid import UUID

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import make_url, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import Settings
from app.core.security import (
    CSRF_COOKIE_NAME,
    REFRESH_COOKIE_NAME,
    generate_password_reset_token,
    hash_password_reset_token,
)
from app.main import create_app
from app.models import AuthSession, PasswordResetToken, User
from app.services import auth as auth_service
from app.services.auth import (
    AuthResult,
    InvalidCurrentPasswordError,
    InvalidPasswordResetTokenError,
    InvalidRefreshTokenError,
    change_password,
    logout_all_devices,
    request_password_reset,
    reset_password,
    rotate_refresh_session,
)
from app.services.email import DueTodayDigestTask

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
    failed_login_attempts: int
    locked_until: datetime | None


@dataclass(frozen=True, slots=True)
class StoredAuthSession:
    id: UUID
    family_id: UUID
    token_hash: bytes
    replaced_by_session_id: UUID | None
    revoked_at: datetime | None
    revocation_reason: str | None


@dataclass(frozen=True, slots=True)
class StoredPasswordResetToken:
    token_hash: bytes
    expires_at: datetime
    used_at: datetime | None


@dataclass(frozen=True, slots=True)
class CapturedPasswordReset:
    recipient: str
    reset_token: str
    expires_minutes: int


class CapturingMailer:
    def __init__(self) -> None:
        self.messages: list[CapturedPasswordReset] = []

    async def send_due_today_digest(
        self,
        *,
        recipient: str,
        display_name: str,
        tasks: list[DueTodayDigestTask],
    ) -> None:
        """Unused by auth tests; satisfies the Mailer protocol."""

    async def send_task_assignment(
        self,
        *,
        recipient: str,
        owner_display_name: str,
        task_id: str,
        task_title: str,
    ) -> None:
        """Unused by auth tests; satisfies the Mailer protocol."""

    async def send_password_reset(
        self,
        *,
        recipient: str,
        reset_token: str,
        expires_minutes: int,
    ) -> None:
        self.messages.append(
            CapturedPasswordReset(
                recipient=recipient,
                reset_token=reset_token,
                expires_minutes=expires_minutes,
            )
        )


class FailingMailer:
    async def send_due_today_digest(
        self,
        *,
        recipient: str,
        display_name: str,
        tasks: list[DueTodayDigestTask],
    ) -> None:
        """Unused by auth tests; satisfies the Mailer protocol."""
        raise RuntimeError("simulated delivery failure")

    async def send_task_assignment(
        self,
        *,
        recipient: str,
        owner_display_name: str,
        task_id: str,
        task_title: str,
    ) -> None:
        """Unused by auth tests; satisfies the Mailer protocol."""
        raise RuntimeError("simulated delivery failure")

    async def send_password_reset(
        self,
        *,
        recipient: str,
        reset_token: str,
        expires_minutes: int,
    ) -> None:
        del recipient, reset_token, expires_minutes
        raise RuntimeError("simulated delivery failure")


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


def _test_settings(
    database_url: str,
    *,
    secure_cookies: bool = False,
    login_lockout_max_attempts: int = 5,
    login_lockout_seconds: int = 900,
) -> Settings:
    return Settings(
        _env_file=None,
        environment="test",
        database_url=database_url,
        jwt_secret_key="integration-test-signing-secret-with-more-than-32-characters",
        cookie_secure=secure_cookies,
        cookie_samesite="none" if secure_cookies else "lax",
        auth_rate_limit_enabled=False,
        login_lockout_max_attempts=login_lockout_max_attempts,
        login_lockout_seconds=login_lockout_seconds,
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
                failed_login_attempts=user.failed_login_attempts,
                locked_until=user.locked_until,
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


async def _stored_password_reset_tokens(
    database_url: str,
    user_id: UUID,
) -> list[StoredPasswordResetToken]:
    engine = create_async_engine(database_url)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with factory() as database_session:
            tokens = list(
                await database_session.scalars(
                    select(PasswordResetToken)
                    .where(PasswordResetToken.user_id == user_id)
                    .order_by(PasswordResetToken.created_at, PasswordResetToken.id)
                )
            )
            return [
                StoredPasswordResetToken(
                    token_hash=token.token_hash,
                    expires_at=token.expires_at,
                    used_at=token.used_at,
                )
                for token in tokens
            ]
    finally:
        await engine.dispose()


async def _set_lock_expired(database_url: str, user_id: UUID) -> None:
    engine = create_async_engine(database_url)
    try:
        async with engine.begin() as connection:
            await connection.execute(
                update(User)
                .where(User.id == user_id)
                .values(locked_until=datetime.now(UTC) - timedelta(seconds=1))
            )
    finally:
        await engine.dispose()


async def _expire_password_reset_token(database_url: str, token_hash: bytes) -> None:
    engine = create_async_engine(database_url)
    try:
        async with engine.begin() as connection:
            expired_at = datetime.now(UTC) - timedelta(seconds=1)
            await connection.execute(
                update(PasswordResetToken)
                .where(PasswordResetToken.token_hash == token_hash)
                .values(
                    created_at=expired_at - timedelta(days=1),
                    expires_at=expired_at,
                )
            )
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
def capturing_mailer() -> CapturingMailer:
    return CapturingMailer()


@pytest.fixture
def auth_client(
    auth_database_url: str,
    capturing_mailer: CapturingMailer,
) -> Iterator[TestClient]:
    with TestClient(
        create_app(_test_settings(auth_database_url), mailer=capturing_mailer)
    ) as client:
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
def test_login_lockout_counts_failures_expires_and_resets_on_success(
    auth_client: TestClient,
    auth_database_url: str,
) -> None:
    _, _, _ = _register(auth_client)
    user = asyncio.run(_stored_user(auth_database_url, "person@example.com"))

    for _ in range(4):
        response = auth_client.post(
            f"{AUTH_PREFIX}/login",
            json={"email": user.email, "password": "wrong password"},
        )
        assert response.status_code == 401
        assert response.json() == {"detail": "Invalid email or password"}

    locked = auth_client.post(
        f"{AUTH_PREFIX}/login",
        json={"email": user.email, "password": "wrong password"},
    )
    assert locked.status_code == 429
    assert locked.json() == {"detail": "Too many authentication attempts. Try again later."}
    assert int(locked.headers["retry-after"]) > 0

    stored = asyncio.run(_stored_user(auth_database_url, user.email))
    assert stored.failed_login_attempts == 5
    assert stored.locked_until is not None

    still_locked = auth_client.post(
        f"{AUTH_PREFIX}/login",
        json={"email": user.email, "password": VALID_PASSWORD},
    )
    assert still_locked.status_code == 429

    asyncio.run(_set_lock_expired(auth_database_url, user.id))
    recovered = auth_client.post(
        f"{AUTH_PREFIX}/login",
        json={"email": user.email, "password": VALID_PASSWORD},
    )
    assert recovered.status_code == 200
    stored = asyncio.run(_stored_user(auth_database_url, user.email))
    assert stored.failed_login_attempts == 0
    assert stored.locked_until is None


@pytest.mark.integration
def test_change_password_revokes_all_sessions_and_requires_new_password(
    auth_client: TestClient,
    auth_database_url: str,
) -> None:
    first_access, _, _ = _register(auth_client)
    second_login = auth_client.post(
        f"{AUTH_PREFIX}/login",
        json={"email": "person@example.com", "password": VALID_PASSWORD},
    )
    assert second_login.status_code == 200
    second_access = second_login.json()["access_token"]

    changed = auth_client.post(
        f"{AUTH_PREFIX}/password/change",
        headers={"Authorization": f"Bearer {first_access}"},
        json={
            "current_password": VALID_PASSWORD,
            "new_password": "a completely different secure password",
        },
    )
    assert changed.status_code == 204
    assert auth_client.cookies.get(REFRESH_COOKIE_NAME) is None
    assert auth_client.cookies.get(CSRF_COOKIE_NAME) is None

    for access_token in (first_access, second_access):
        assert (
            auth_client.get(
                f"{AUTH_PREFIX}/me",
                headers={"Authorization": f"Bearer {access_token}"},
            ).status_code
            == 401
        )

    user = asyncio.run(_stored_user(auth_database_url, "person@example.com"))
    sessions = asyncio.run(_stored_sessions(auth_database_url, user.id))
    assert len(sessions) == 2
    assert all(session.revocation_reason == "password_changed" for session in sessions)
    assert all(session.revoked_at is not None for session in sessions)

    old_login = auth_client.post(
        f"{AUTH_PREFIX}/login",
        json={"email": user.email, "password": VALID_PASSWORD},
    )
    assert old_login.status_code == 401
    new_login = auth_client.post(
        f"{AUTH_PREFIX}/login",
        json={
            "email": user.email,
            "password": "a completely different secure password",
        },
    )
    assert new_login.status_code == 200


@pytest.mark.integration
def test_change_password_rejects_wrong_current_password_without_revoking_session(
    auth_client: TestClient,
) -> None:
    access_token, _, _ = _register(auth_client)

    response = auth_client.post(
        f"{AUTH_PREFIX}/password/change",
        headers={"Authorization": f"Bearer {access_token}"},
        json={
            "current_password": "incorrect current password",
            "new_password": "a completely different secure password",
        },
    )
    assert response.status_code == 400
    assert (
        auth_client.get(
            f"{AUTH_PREFIX}/me",
            headers={"Authorization": f"Bearer {access_token}"},
        ).status_code
        == 200
    )


@pytest.mark.integration
def test_logout_all_revokes_every_session_and_clears_cookies(
    auth_client: TestClient,
    auth_database_url: str,
) -> None:
    first_access, _, _ = _register(auth_client)
    second_login = auth_client.post(
        f"{AUTH_PREFIX}/login",
        json={"email": "person@example.com", "password": VALID_PASSWORD},
    )
    assert second_login.status_code == 200
    second_access = second_login.json()["access_token"]

    response = auth_client.post(
        f"{AUTH_PREFIX}/logout-all",
        headers={"Authorization": f"Bearer {second_access}"},
    )
    assert response.status_code == 204
    assert auth_client.cookies.get(REFRESH_COOKIE_NAME) is None
    assert auth_client.cookies.get(CSRF_COOKIE_NAME) is None

    for access_token in (first_access, second_access):
        assert (
            auth_client.get(
                f"{AUTH_PREFIX}/me",
                headers={"Authorization": f"Bearer {access_token}"},
            ).status_code
            == 401
        )

    user = asyncio.run(_stored_user(auth_database_url, "person@example.com"))
    sessions = asyncio.run(_stored_sessions(auth_database_url, user.id))
    assert len(sessions) == 2
    assert all(session.revocation_reason == "logout" for session in sessions)


@pytest.mark.integration
def test_forgot_password_is_generic_and_persists_only_the_token_digest(
    auth_client: TestClient,
    auth_database_url: str,
    capturing_mailer: CapturingMailer,
) -> None:
    _, _, _ = _register(auth_client)
    user = asyncio.run(_stored_user(auth_database_url, "person@example.com"))

    known = auth_client.post(
        f"{AUTH_PREFIX}/password/forgot",
        json={"email": user.email},
    )
    unknown = auth_client.post(
        f"{AUTH_PREFIX}/password/forgot",
        json={"email": "unknown@example.com"},
    )
    assert known.status_code == unknown.status_code == 202
    assert known.json() == unknown.json()
    assert len(capturing_mailer.messages) == 1
    message = capturing_mailer.messages[0]
    assert message.recipient == user.email
    assert message.expires_minutes == 30

    stored_tokens = asyncio.run(_stored_password_reset_tokens(auth_database_url, user.id))
    assert len(stored_tokens) == 1
    assert stored_tokens[0].token_hash == hash_password_reset_token(message.reset_token)
    assert message.reset_token.encode() != stored_tokens[0].token_hash
    assert stored_tokens[0].used_at is None


@pytest.mark.integration
def test_password_reset_is_single_use_revokes_sessions_and_clears_lockout(
    auth_client: TestClient,
    auth_database_url: str,
    capturing_mailer: CapturingMailer,
) -> None:
    access_token, _, _ = _register(auth_client)
    auth_client.post(
        f"{AUTH_PREFIX}/login",
        json={"email": "person@example.com", "password": "wrong password"},
    )
    forgot = auth_client.post(
        f"{AUTH_PREFIX}/password/forgot",
        json={"email": "person@example.com"},
    )
    assert forgot.status_code == 202
    reset_token = capturing_mailer.messages[-1].reset_token

    reset = auth_client.post(
        f"{AUTH_PREFIX}/password/reset",
        json={
            "token": reset_token,
            "new_password": "a replacement password that is secure",
        },
    )
    assert reset.status_code == 204
    replay = auth_client.post(
        f"{AUTH_PREFIX}/password/reset",
        json={
            "token": reset_token,
            "new_password": "another replacement password value",
        },
    )
    assert replay.status_code == 400
    assert (
        auth_client.get(
            f"{AUTH_PREFIX}/me",
            headers={"Authorization": f"Bearer {access_token}"},
        ).status_code
        == 401
    )

    user = asyncio.run(_stored_user(auth_database_url, "person@example.com"))
    assert user.failed_login_attempts == 0
    assert user.locked_until is None
    stored_tokens = asyncio.run(_stored_password_reset_tokens(auth_database_url, user.id))
    assert len(stored_tokens) == 1
    assert stored_tokens[0].used_at is not None
    sessions = asyncio.run(_stored_sessions(auth_database_url, user.id))
    assert all(session.revocation_reason == "password_changed" for session in sessions)

    assert (
        auth_client.post(
            f"{AUTH_PREFIX}/login",
            json={"email": user.email, "password": VALID_PASSWORD},
        ).status_code
        == 401
    )
    assert (
        auth_client.post(
            f"{AUTH_PREFIX}/login",
            json={
                "email": user.email,
                "password": "a replacement password that is secure",
            },
        ).status_code
        == 200
    )


@pytest.mark.integration
def test_expired_password_reset_token_is_rejected(
    auth_client: TestClient,
    auth_database_url: str,
    capturing_mailer: CapturingMailer,
) -> None:
    _, _, _ = _register(auth_client)
    user = asyncio.run(_stored_user(auth_database_url, "person@example.com"))
    auth_client.post(
        f"{AUTH_PREFIX}/password/forgot",
        json={"email": user.email},
    )
    reset_token = capturing_mailer.messages[-1].reset_token
    asyncio.run(
        _expire_password_reset_token(
            auth_database_url,
            hash_password_reset_token(reset_token),
        )
    )

    response = auth_client.post(
        f"{AUTH_PREFIX}/password/reset",
        json={"token": reset_token, "new_password": "a replacement secure password"},
    )
    assert response.status_code == 400


@pytest.mark.integration
def test_forgot_password_does_not_disclose_mail_delivery_failure(
    auth_database_url: str,
) -> None:
    with TestClient(
        create_app(_test_settings(auth_database_url), mailer=FailingMailer())
    ) as client:
        _register(client)
        response = client.post(
            f"{AUTH_PREFIX}/password/forgot",
            json={"email": "person@example.com"},
        )

    assert response.status_code == 202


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


async def _wait_for_blocked_or_completed(
    observer: AsyncSession,
    task: asyncio.Task[None],
    pid: int,
) -> None:
    """Wait for an actual PostgreSQL lock wait, rather than a timing guess."""

    async def wait_for_activity() -> None:
        while not task.done():
            blockers = await observer.scalar(
                text("SELECT cardinality(pg_blocking_pids(:pid))"), {"pid": pid}
            )
            if blockers:
                return
            await asyncio.sleep(0.01)

    await asyncio.wait_for(wait_for_activity(), timeout=10)


@pytest.mark.integration
@pytest.mark.parametrize("revocation", ["logout", "change", "reset"])
def test_revocation_cannot_miss_an_in_flight_refresh_replacement(
    auth_client: TestClient,
    auth_database_url: str,
    capturing_mailer: CapturingMailer,
    revocation: str,
) -> None:
    _, refresh_token, csrf_token = _register(auth_client)
    user = asyncio.run(_stored_user(auth_database_url, "person@example.com"))
    assert (
        auth_client.post(f"{AUTH_PREFIX}/password/forgot", json={"email": user.email}).status_code
        == 202
    )
    reset_token = capturing_mailer.messages[-1].reset_token

    async def run_race() -> None:
        engine = create_async_engine(auth_database_url)
        factory = async_sessionmaker(engine, expire_on_commit=False)
        entered = asyncio.Event()
        release = asyncio.Event()
        original_new_result = auth_service._new_auth_result

        async def paused_new_result(
            session: AsyncSession,
            user: User,
            settings: Settings,
            *,
            now: datetime,
            family_id: UUID | None = None,
        ) -> tuple[AuthResult, AuthSession]:
            entered.set()
            await release.wait()
            return await original_new_result(session, user, settings, now=now, family_id=family_id)

        try:
            async with factory() as refreshing, factory() as revoking, factory() as observer:
                pid = await revoking.scalar(text("SELECT pg_backend_pid()"))
                assert isinstance(pid, int)

                async def revoke() -> None:
                    if revocation == "logout":
                        await logout_all_devices(revoking, user_id=user.id)
                    elif revocation == "change":
                        await change_password(
                            revoking,
                            user_id=user.id,
                            current_password=VALID_PASSWORD,
                            new_password="new password for concurrent credential change",
                        )
                    else:
                        await reset_password(
                            revoking,
                            reset_token=reset_token,
                            new_password="new password for concurrent credential reset",
                        )

                with patch.object(auth_service, "_new_auth_result", paused_new_result):
                    refreshing_task = asyncio.create_task(
                        rotate_refresh_session(
                            refreshing,
                            refresh_token=refresh_token,
                            csrf_token=csrf_token,
                            settings=_test_settings(auth_database_url),
                        )
                    )
                    await asyncio.wait_for(entered.wait(), timeout=10)
                    revoking_task = asyncio.create_task(revoke())
                    try:
                        await _wait_for_blocked_or_completed(observer, revoking_task, pid)
                    finally:
                        release.set()
                    await asyncio.wait_for(
                        asyncio.gather(refreshing_task, revoking_task), timeout=15
                    )
        finally:
            release.set()
            await engine.dispose()

    asyncio.run(run_race())
    sessions = asyncio.run(_stored_sessions(auth_database_url, user.id))
    assert len(sessions) == 2
    assert all(session.revoked_at is not None for session in sessions)


@pytest.mark.integration
def test_concurrent_recovery_requests_leave_only_one_live_token(
    auth_client: TestClient,
    auth_database_url: str,
    capturing_mailer: CapturingMailer,
) -> None:
    _register(auth_client)
    user = asyncio.run(_stored_user(auth_database_url, "person@example.com"))

    async def run_race() -> None:
        engine = create_async_engine(auth_database_url)
        factory = async_sessionmaker(engine, expire_on_commit=False)
        entered = asyncio.Event()
        release = asyncio.Event()
        try:
            async with factory() as first, factory() as second, factory() as observer:
                original_commit = first.commit

                async def paused_commit() -> None:
                    entered.set()
                    await release.wait()
                    await original_commit()

                pid = await second.scalar(text("SELECT pg_backend_pid()"))
                assert isinstance(pid, int)
                with patch.object(first, "commit", paused_commit):
                    first_task = asyncio.create_task(
                        request_password_reset(
                            first,
                            email=user.email,
                            settings=_test_settings(auth_database_url),
                            mailer=capturing_mailer,
                        )
                    )
                    await asyncio.wait_for(entered.wait(), timeout=10)
                    second_task = asyncio.create_task(
                        request_password_reset(
                            second,
                            email=user.email,
                            settings=_test_settings(auth_database_url),
                            mailer=capturing_mailer,
                        )
                    )
                    try:
                        await _wait_for_blocked_or_completed(observer, second_task, pid)
                    finally:
                        release.set()
                    await asyncio.wait_for(asyncio.gather(first_task, second_task), timeout=15)
        finally:
            release.set()
            await engine.dispose()

    asyncio.run(run_race())
    tokens = asyncio.run(_stored_password_reset_tokens(auth_database_url, user.id))
    assert len(tokens) == 2
    assert sum(token.used_at is None for token in tokens) == 1
    assert len(capturing_mailer.messages) == 2


@pytest.mark.integration
def test_password_change_invalidates_existing_reset_tokens(
    auth_client: TestClient,
    capturing_mailer: CapturingMailer,
) -> None:
    access_token, _, _ = _register(auth_client)
    assert (
        auth_client.post(
            f"{AUTH_PREFIX}/password/forgot", json={"email": "person@example.com"}
        ).status_code
        == 202
    )
    reset_token = capturing_mailer.messages[-1].reset_token
    assert (
        auth_client.post(
            f"{AUTH_PREFIX}/password/change",
            headers={"Authorization": f"Bearer {access_token}"},
            json={"current_password": VALID_PASSWORD, "new_password": "my new secure passphrase"},
        ).status_code
        == 204
    )
    assert (
        auth_client.post(
            f"{AUTH_PREFIX}/password/reset",
            json={"token": reset_token, "new_password": "a different secure passphrase"},
        ).status_code
        == 400
    )


@pytest.mark.integration
def test_password_change_rechecks_user_loaded_before_another_password_change(
    auth_client: TestClient,
    auth_database_url: str,
) -> None:
    _register(auth_client)
    user = asyncio.run(_stored_user(auth_database_url, "person@example.com"))

    async def run_stale_read() -> None:
        engine = create_async_engine(auth_database_url)
        factory = async_sessionmaker(engine, expire_on_commit=False)
        try:
            async with factory() as stale, factory() as other:
                loaded = await stale.get(User, user.id)
                assert loaded is not None
                await change_password(
                    other,
                    user_id=user.id,
                    current_password=VALID_PASSWORD,
                    new_password="first replacement secure passphrase",
                )
                with pytest.raises(InvalidCurrentPasswordError):
                    await change_password(
                        stale,
                        user_id=user.id,
                        current_password=VALID_PASSWORD,
                        new_password="stale replacement secure passphrase",
                    )
        finally:
            await engine.dispose()

    asyncio.run(run_stale_read())


@pytest.mark.integration
@pytest.mark.parametrize("distinct_tokens", [False, True])
def test_concurrent_password_resets_consume_all_tokens_without_deadlock(
    auth_client: TestClient,
    auth_database_url: str,
    distinct_tokens: bool,
) -> None:
    _register(auth_client)
    user = asyncio.run(_stored_user(auth_database_url, "person@example.com"))
    tokens = [generate_password_reset_token() for _ in range(2 if distinct_tokens else 1)]

    async def run_race() -> list[bool]:
        engine = create_async_engine(auth_database_url)
        factory = async_sessionmaker(engine, expire_on_commit=False)
        results: list[bool] = []
        try:
            async with factory() as setup:
                # Older deployments may have issued multiple valid recovery tokens.
                for token in tokens:
                    setup.add(
                        PasswordResetToken(
                            user_id=user.id,
                            token_hash=hash_password_reset_token(token),
                            expires_at=datetime.now(UTC) + timedelta(minutes=30),
                        )
                    )
                await setup.commit()
            async with (
                factory() as blocker,
                factory() as first,
                factory() as second,
                factory() as observer,
            ):
                await blocker.scalar(select(User).where(User.id == user.id).with_for_update())
                first_pid = await first.scalar(text("SELECT pg_backend_pid()"))
                second_pid = await second.scalar(text("SELECT pg_backend_pid()"))
                assert isinstance(first_pid, int) and isinstance(second_pid, int)

                async def reset_once(session: AsyncSession, token: str) -> None:
                    try:
                        await reset_password(
                            session,
                            reset_token=token,
                            new_password="concurrent reset replacement passphrase",
                        )
                    except InvalidPasswordResetTokenError:
                        results.append(False)
                    else:
                        results.append(True)

                first_task = asyncio.create_task(reset_once(first, tokens[0]))
                second_task = asyncio.create_task(reset_once(second, tokens[-1]))
                try:
                    await _wait_for_blocked_or_completed(observer, first_task, first_pid)
                    await _wait_for_blocked_or_completed(observer, second_task, second_pid)
                finally:
                    await blocker.rollback()
                await asyncio.wait_for(asyncio.gather(first_task, second_task), timeout=15)
            return results
        finally:
            await engine.dispose()

    assert sorted(asyncio.run(run_race())) == [False, True]
    stored_tokens = asyncio.run(_stored_password_reset_tokens(auth_database_url, user.id))
    assert all(token.used_at is not None for token in stored_tokens)
