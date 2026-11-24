from __future__ import annotations

import logging
import math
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
    generate_password_reset_token,
    generate_refresh_token,
    hash_password,
    hash_password_reset_token,
    hash_refresh_token,
    validate_csrf_token,
    verify_password,
    verify_password_or_dummy,
)
from app.models import AuthSession, PasswordResetToken, User
from app.services.email import Mailer

logger = logging.getLogger(__name__)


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


class AccountLockedError(AuthServiceError):
    """Raised while an account's temporary password lock is active."""

    def __init__(self, retry_after: int) -> None:
        super().__init__("account is temporarily locked")
        self.retry_after = max(1, retry_after)


class InvalidCurrentPasswordError(AuthServiceError):
    """Raised when a password change cannot verify the current credential."""


class PasswordReuseError(AuthServiceError):
    """Raised when a replacement password matches the existing password."""


class InvalidPasswordResetTokenError(AuthServiceError):
    """Raised when a password-reset credential is invalid, expired, or consumed."""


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


async def _lock_user(session: AsyncSession, user_id: UUID) -> User | None:
    """Serialize credential changes before locking tokens or session rows.

    Refresh existing identity-map entries as the auth dependency may have read
    this user before another transaction changed their password.
    """
    return await session.scalar(
        select(User)
        .where(User.id == user_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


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
    user = await session.scalar(
        select(User)
        .where(User.email == normalized_email)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    password_valid = await to_thread.run_sync(
        verify_password_or_dummy,
        password,
        user.password_hash if user is not None else None,
    )
    if user is None:
        await session.rollback()
        raise InvalidCredentialsError

    now = _utc_now()
    if user.locked_until is not None:
        locked_until = _as_utc(user.locked_until)
        if locked_until > now:
            await session.rollback()
            raise AccountLockedError(math.ceil((locked_until - now).total_seconds()))
        user.locked_until = None
        user.failed_login_attempts = 0

    if not password_valid:
        user.failed_login_attempts += 1
        locked = user.failed_login_attempts >= settings.login_lockout_max_attempts
        if locked:
            user.locked_until = now + timedelta(seconds=settings.login_lockout_seconds)
        try:
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        if locked:
            raise AccountLockedError(settings.login_lockout_seconds)
        raise InvalidCredentialsError
    if not user.is_active:
        await session.rollback()
        raise InactiveUserError

    user.failed_login_attempts = 0
    user.locked_until = None
    try:
        result, _ = await _new_auth_result(
            session,
            user,
            settings,
            now=now,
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
    token_hash = hash_refresh_token(refresh_token)
    user_id = await session.scalar(
        select(AuthSession.user_id).where(AuthSession.token_hash == token_hash)
    )
    user = await _lock_user(session, user_id) if user_id is not None else None
    if user is None:
        await session.rollback()
        raise InvalidRefreshTokenError

    current_session = await session.scalar(
        select(AuthSession)
        .where(AuthSession.token_hash == token_hash)
        .with_for_update()
        .execution_options(populate_existing=True)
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
    token_hash = hash_refresh_token(refresh_token)
    user_id = await session.scalar(
        select(AuthSession.user_id).where(AuthSession.token_hash == token_hash)
    )
    user = await _lock_user(session, user_id) if user_id is not None else None
    if user is None:
        await session.rollback()
        return
    current_session = await session.scalar(
        select(AuthSession)
        .where(AuthSession.token_hash == token_hash)
        .with_for_update()
        .execution_options(populate_existing=True)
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


async def _revoke_user_sessions(
    session: AsyncSession,
    *,
    user_id: UUID,
    now: datetime,
    reason: str,
) -> None:
    await session.execute(
        update(AuthSession)
        .where(AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=now, revocation_reason=reason)
    )


async def change_password(
    session: AsyncSession,
    *,
    user_id: UUID,
    current_password: str,
    new_password: str,
) -> None:
    """Replace a verified password and revoke every active refresh session."""
    user = await _lock_user(session, user_id)
    if user is None or not await to_thread.run_sync(
        verify_password_or_dummy,
        current_password,
        user.password_hash if user is not None else None,
    ):
        await session.rollback()
        raise InvalidCurrentPasswordError
    if await to_thread.run_sync(verify_password, new_password, user.password_hash):
        await session.rollback()
        raise PasswordReuseError

    user.password_hash = await to_thread.run_sync(hash_password, new_password)
    user.failed_login_attempts = 0
    user.locked_until = None
    now = _utc_now()
    await _invalidate_password_reset_tokens(session, user_id=user.id, now=now)
    await _revoke_user_sessions(
        session,
        user_id=user.id,
        now=now,
        reason="password_changed",
    )
    try:
        await session.commit()
    except Exception:
        await session.rollback()
        raise


async def logout_all_devices(session: AsyncSession, *, user_id: UUID) -> None:
    """Revoke every active refresh session belonging to one user."""
    if await _lock_user(session, user_id) is None:
        await session.rollback()
        return
    await _revoke_user_sessions(
        session,
        user_id=user_id,
        now=_utc_now(),
        reason="logout",
    )
    try:
        await session.commit()
    except Exception:
        await session.rollback()
        raise


async def _invalidate_password_reset_tokens(
    session: AsyncSession,
    *,
    user_id: UUID,
    now: datetime,
) -> None:
    await session.execute(
        update(PasswordResetToken)
        .where(
            PasswordResetToken.user_id == user_id,
            PasswordResetToken.used_at.is_(None),
        )
        .values(used_at=now)
    )


async def request_password_reset(
    session: AsyncSession,
    *,
    email: str,
    settings: Settings,
    mailer: Mailer,
) -> None:
    """Persist and deliver a reset token without revealing account existence."""
    user = await session.scalar(
        select(User)
        .where(User.email == _normalize_email(email), User.is_active.is_(True))
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if user is None:
        await session.rollback()
        return

    now = _utc_now()
    await _invalidate_password_reset_tokens(session, user_id=user.id, now=now)
    reset_token = generate_password_reset_token()
    session.add(
        PasswordResetToken(
            user_id=user.id,
            token_hash=hash_password_reset_token(reset_token),
            expires_at=now + timedelta(minutes=settings.password_reset_token_ttl_minutes),
        )
    )
    try:
        await session.commit()
    except Exception:
        await session.rollback()
        raise

    try:
        await mailer.send_password_reset(
            recipient=user.email,
            reset_token=reset_token,
            expires_minutes=settings.password_reset_token_ttl_minutes,
        )
    except Exception:
        logger.warning("Password reset email delivery failed")


async def reset_password(
    session: AsyncSession,
    *,
    reset_token: str,
    new_password: str,
) -> None:
    """Consume a reset token, replace the password, and revoke all sessions."""
    token_hash = hash_password_reset_token(reset_token)
    user_id = await session.scalar(
        select(PasswordResetToken.user_id).where(PasswordResetToken.token_hash == token_hash)
    )
    user = await _lock_user(session, user_id) if user_id is not None else None
    if user is None or not user.is_active:
        await session.rollback()
        raise InvalidPasswordResetTokenError

    token = await session.scalar(
        select(PasswordResetToken)
        .where(PasswordResetToken.token_hash == token_hash)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    now = _utc_now()
    if token is None or token.used_at is not None or _as_utc(token.expires_at) <= now:
        await session.rollback()
        raise InvalidPasswordResetTokenError

    if await to_thread.run_sync(verify_password, new_password, user.password_hash):
        await session.rollback()
        raise PasswordReuseError

    user.password_hash = await to_thread.run_sync(hash_password, new_password)
    user.failed_login_attempts = 0
    user.locked_until = None
    await _invalidate_password_reset_tokens(session, user_id=user.id, now=now)
    await _revoke_user_sessions(
        session,
        user_id=user.id,
        now=now,
        reason="password_changed",
    )
    try:
        await session.commit()
    except Exception:
        await session.rollback()
        raise
