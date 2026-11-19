from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

from anyio import to_thread
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.security import (
    create_access_token,
    create_csrf_token,
    generate_refresh_token,
    hash_password,
    hash_refresh_token,
    validate_csrf_token,
    verify_password_or_dummy,
)
from app.models import AuthSession, User


class AuthServiceError(Exception):
    """Base class for expected authentication failures."""


class EmailAlreadyRegisteredError(AuthServiceError):
    """Raised when a normalized email address is already registered."""


class InvalidCredentialsError(AuthServiceError):
    """Raised when login credentials are invalid."""


class InvalidRefreshTokenError(AuthServiceError):
    """Raised when a refresh token cannot be accepted."""


class CsrfValidationError(AuthServiceError):
    """Raised when a refresh-cookie request fails CSRF validation."""


class InactiveUserError(AuthServiceError):
    """Raised when authentication is attempted for an inactive account."""


@dataclass(frozen=True, slots=True)
class AuthResult:
    """Authentication material returned after a successful sign-in or refresh."""

    user: User
    access_token: str
    expires_in: int
    refresh_token: str
    csrf_token: str
    refresh_expires_at: datetime


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _normalize_email(email: str) -> str:
    return email.strip().lower()


async def _new_auth_result(
    session: AsyncSession,
    user: User,
    settings: Settings,
    *,
    now: datetime,
    family_id: UUID | None = None,
) -> tuple[AuthResult, AuthSession]:
    refresh_token = generate_refresh_token()
    refresh_expires_at = now + timedelta(days=settings.refresh_token_ttl_days)
    auth_session = AuthSession(
        user_id=user.id,
        token_hash=hash_refresh_token(refresh_token),
        expires_at=refresh_expires_at,
    )
    if family_id is not None:
        auth_session.family_id = family_id

    session.add(auth_session)
    await session.flush()

    access_token = create_access_token(
        user_id=user.id,
        session_id=auth_session.id,
        settings=settings,
        now=now,
    )
    result = AuthResult(
        user=user,
        access_token=access_token.token,
        expires_in=access_token.expires_in,
        refresh_token=refresh_token,
        csrf_token=create_csrf_token(auth_session.id, settings),
        refresh_expires_at=refresh_expires_at,
    )
    return result, auth_session


async def register_user(
    session: AsyncSession,
    *,
    email: str,
    display_name: str,
    password: str,
    settings: Settings,
) -> AuthResult:
    """Create a user and initial refresh session in one transaction."""
    normalized_email = _normalize_email(email)
    existing_user_id = await session.scalar(select(User.id).where(User.email == normalized_email))
    if existing_user_id is not None:
        await session.rollback()
        raise EmailAlreadyRegisteredError

    password_hash = await to_thread.run_sync(hash_password, password)
    user = User(
        email=normalized_email,
        display_name=display_name.strip(),
        password_hash=password_hash,
    )
    session.add(user)

    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        raise EmailAlreadyRegisteredError from exc

    try:
        result, _ = await _new_auth_result(
            session,
            user,
            settings,
            now=_utc_now(),
        )
        await session.commit()
    except Exception:
        await session.rollback()
        raise

    return result


async def authenticate_user(
    session: AsyncSession,
    *,
    email: str,
    password: str,
    settings: Settings,
) -> AuthResult:
    """Verify credentials and issue a new refresh-token family."""
    normalized_email = _normalize_email(email)
    user = await session.scalar(select(User).where(User.email == normalized_email))
    password_valid = await to_thread.run_sync(
        verify_password_or_dummy,
        password,
        user.password_hash if user is not None else None,
    )
    if user is None or not password_valid:
        await session.rollback()
        raise InvalidCredentialsError
    if not user.is_active:
        await session.rollback()
        raise InactiveUserError

    try:
        result, _ = await _new_auth_result(
            session,
            user,
            settings,
            now=_utc_now(),
        )
        await session.commit()
    except Exception:
        await session.rollback()
        raise

    return result


async def _revoke_active_family(
    session: AsyncSession,
    *,
    family_id: UUID,
    now: datetime,
    reason: str,
) -> None:
    await session.execute(
        update(AuthSession)
        .where(
            AuthSession.family_id == family_id,
            AuthSession.revoked_at.is_(None),
        )
        .values(
            revoked_at=now,
            revocation_reason=reason,
        )
    )


async def rotate_refresh_session(
    session: AsyncSession,
    *,
    refresh_token: str,
    csrf_token: str,
    settings: Settings,
) -> AuthResult:
    """Atomically consume a refresh token and issue its single-use replacement."""
    current_session = await session.scalar(
        select(AuthSession)
        .where(AuthSession.token_hash == hash_refresh_token(refresh_token))
        .with_for_update()
    )
    if current_session is None:
        await session.rollback()
        raise InvalidRefreshTokenError
    if not validate_csrf_token(csrf_token, current_session.id, settings):
        await session.rollback()
        raise CsrfValidationError

    now = _utc_now()
    if current_session.revoked_at is not None:
        if current_session.revocation_reason == "rotated":
            await _revoke_active_family(
                session,
                family_id=current_session.family_id,
                now=now,
                reason="reuse_detected",
            )
            await session.commit()
        else:
            await session.rollback()
        raise InvalidRefreshTokenError

    if _as_utc(current_session.expires_at) <= now:
        await session.rollback()
        raise InvalidRefreshTokenError

    user = await session.scalar(select(User).where(User.id == current_session.user_id))
    if user is None:
        await session.rollback()
        raise InvalidRefreshTokenError
    if not user.is_active:
        await _revoke_active_family(
            session,
            family_id=current_session.family_id,
            now=now,
            reason="admin",
        )
        await session.commit()
        raise InactiveUserError

    try:
        result, replacement = await _new_auth_result(
            session,
            user,
            settings,
            now=now,
            family_id=current_session.family_id,
        )
        current_session.last_used_at = now
        current_session.revoked_at = now
        current_session.revocation_reason = "rotated"
        current_session.replaced_by_session_id = replacement.id
        await session.commit()
    except Exception:
        await session.rollback()
        raise

    return result


async def revoke_refresh_session(
    session: AsyncSession,
    *,
    refresh_token: str,
    csrf_token: str,
    settings: Settings,
) -> None:
    """Revoke a refresh session; repeated logout remains idempotent."""
    current_session = await session.scalar(
        select(AuthSession)
        .where(AuthSession.token_hash == hash_refresh_token(refresh_token))
        .with_for_update()
    )
    if current_session is None:
        await session.rollback()
        return
    if not validate_csrf_token(csrf_token, current_session.id, settings):
        await session.rollback()
        raise CsrfValidationError
    if current_session.revoked_at is not None:
        await session.rollback()
        return

    current_session.revoked_at = _utc_now()
    current_session.revocation_reason = "logout"
    try:
        await session.commit()
    except Exception:
        await session.rollback()
        raise
