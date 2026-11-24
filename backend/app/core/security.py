"""Authentication cryptography and token primitives.

Only this module knows how passwords, access tokens, refresh tokens, and CSRF
tokens are represented. Keeping those details behind typed functions prevents
route and service code from weakening validation accidentally.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Final
from uuid import UUID, uuid4

import jwt
from jwt import InvalidTokenError
from pwdlib import PasswordHash
from pwdlib.exceptions import UnknownHashError

from app.core.config import Settings

ACCESS_TOKEN_ALGORITHM: Final = "HS256"  # noqa: S105 - algorithm identifier, not a secret
REFRESH_COOKIE_NAME: Final = "task_refresh"
CSRF_COOKIE_NAME: Final = "task_csrf"

_ACCESS_TOKEN_TYPE: Final = "access"  # noqa: S105 - token category, not a credential
_USER_SUBJECT_PREFIX: Final = "user:"
_CSRF_KEY_CONTEXT: Final = b"task-management:csrf:v1"
_CSRF_RANDOM_BYTES: Final = 32
_REFRESH_TOKEN_BYTES: Final = 48
_PASSWORD_RESET_TOKEN_BYTES: Final = 48
_MAX_CSRF_TOKEN_LENGTH: Final = 256
_MAX_ACCESS_TOKEN_LENGTH: Final = 4096
_REQUIRED_ACCESS_CLAIMS: Final = (
    "sub",
    "iss",
    "aud",
    "iat",
    "nbf",
    "exp",
    "jti",
    "typ",
    "sid",
)

_PASSWORD_HASH = PasswordHash.recommended()
_DUMMY_PASSWORD_HASH = _PASSWORD_HASH.hash(
    "authentication timing equalization value; never a user password"
)


class InvalidAccessTokenError(ValueError):
    """Raised when an access token fails cryptographic or claim validation."""


@dataclass(frozen=True, slots=True)
class EncodedAccessToken:
    token: str
    expires_in: int
    expires_at: datetime


@dataclass(frozen=True, slots=True)
class AccessTokenClaims:
    user_id: UUID
    session_id: UUID
    token_id: UUID
    issued_at: datetime
    not_before: datetime
    expires_at: datetime


def hash_password(password: str) -> str:
    """Hash a password with pwdlib's current recommended Argon2 settings."""

    return _PASSWORD_HASH.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    """Verify a password while treating an unrecognized stored hash as invalid."""

    try:
        return _PASSWORD_HASH.verify(password, password_hash)
    except (TypeError, ValueError, UnknownHashError):
        return False


def verify_password_or_dummy(password: str, password_hash: str | None) -> bool:
    """Always perform a password hash check to reduce account-enumeration timing leaks."""

    return verify_password(password, password_hash or _DUMMY_PASSWORD_HASH)


def generate_refresh_token() -> str:
    """Generate a 384-bit opaque refresh credential suitable for a cookie."""

    return secrets.token_urlsafe(_REFRESH_TOKEN_BYTES)


def hash_refresh_token(refresh_token: str) -> bytes:
    """Return the fixed-size digest stored in the database instead of the credential."""

    return hashlib.sha256(refresh_token.encode("utf-8")).digest()


def generate_password_reset_token() -> str:
    """Generate a 384-bit single-use credential suitable for an email link."""

    return secrets.token_urlsafe(_PASSWORD_RESET_TOKEN_BYTES)


def hash_password_reset_token(reset_token: str) -> bytes:
    """Return the fixed-size digest stored instead of a password-reset credential."""

    return hashlib.sha256(reset_token.encode("utf-8")).digest()


def create_access_token(
    user_id: UUID,
    session_id: UUID,
    settings: Settings,
    *,
    now: datetime | None = None,
) -> EncodedAccessToken:
    """Create a signed, short-lived access token with a fixed claim contract."""

    issued_at = _coerce_utc(now or datetime.now(UTC))
    expires_at = issued_at + timedelta(minutes=settings.access_token_ttl_minutes)
    token_id = uuid4()
    payload: dict[str, object] = {
        "sub": f"{_USER_SUBJECT_PREFIX}{user_id}",
        "iss": settings.jwt_issuer,
        "aud": settings.jwt_audience,
        "iat": issued_at,
        "nbf": issued_at,
        "exp": expires_at,
        "jti": str(token_id),
        "typ": _ACCESS_TOKEN_TYPE,
        "sid": str(session_id),
    }
    token = jwt.encode(
        payload,
        settings.jwt_secret_key.get_secret_value(),
        algorithm=ACCESS_TOKEN_ALGORITHM,
    )
    return EncodedAccessToken(
        token=token,
        expires_in=settings.access_token_ttl_minutes * 60,
        expires_at=expires_at,
    )


def decode_access_token(token: str, settings: Settings) -> AccessTokenClaims:
    """Verify an access token signature, algorithm, audience, issuer, and claims."""

    if not token or len(token) > _MAX_ACCESS_TOKEN_LENGTH:
        raise InvalidAccessTokenError("invalid access token")

    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret_key.get_secret_value(),
            algorithms=[ACCESS_TOKEN_ALGORITHM],
            audience=settings.jwt_audience,
            issuer=settings.jwt_issuer,
            options={"require": list(_REQUIRED_ACCESS_CLAIMS)},
        )
        if payload.get("typ") != _ACCESS_TOKEN_TYPE:
            raise InvalidAccessTokenError("unexpected token type")

        subject = _required_string_claim(payload, "sub")
        if not subject.startswith(_USER_SUBJECT_PREFIX):
            raise InvalidAccessTokenError("invalid token subject")

        return AccessTokenClaims(
            user_id=UUID(subject.removeprefix(_USER_SUBJECT_PREFIX)),
            session_id=UUID(_required_string_claim(payload, "sid")),
            token_id=UUID(_required_string_claim(payload, "jti")),
            issued_at=_timestamp_claim(payload, "iat"),
            not_before=_timestamp_claim(payload, "nbf"),
            expires_at=_timestamp_claim(payload, "exp"),
        )
    except InvalidAccessTokenError:
        raise
    except (InvalidTokenError, KeyError, TypeError, ValueError) as exc:
        raise InvalidAccessTokenError("invalid access token") from exc


def create_csrf_token(session_id: UUID, settings: Settings) -> str:
    """Create a signed double-submit token bound to one refresh session."""

    random_value = secrets.token_urlsafe(_CSRF_RANDOM_BYTES)
    signature = _csrf_signature(session_id, random_value, settings)
    return f"{random_value}.{signature}"


def validate_csrf_token(token: str, session_id: UUID, settings: Settings) -> bool:
    """Validate a bounded, signed CSRF token using a constant-time comparison."""

    if not token or len(token) > _MAX_CSRF_TOKEN_LENGTH:
        return False

    parts = token.split(".")
    if len(parts) != 2:
        return False
    random_value, submitted_signature = parts
    if not random_value or not submitted_signature:
        return False

    expected_signature = _csrf_signature(session_id, random_value, settings)
    return hmac.compare_digest(submitted_signature, expected_signature)


def _csrf_signature(session_id: UUID, random_value: str, settings: Settings) -> str:
    csrf_key = hmac.new(
        settings.jwt_secret_key.get_secret_value().encode("utf-8"),
        _CSRF_KEY_CONTEXT,
        hashlib.sha256,
    ).digest()
    session_value = str(session_id)
    message = (f"{len(session_value)}!{session_value}!{len(random_value)}!{random_value}").encode()
    signature = hmac.new(csrf_key, message, hashlib.sha256).digest()
    return base64.urlsafe_b64encode(signature).rstrip(b"=").decode("ascii")


def _required_string_claim(payload: dict[str, object], claim: str) -> str:
    value = payload[claim]
    if not isinstance(value, str) or not value:
        raise InvalidAccessTokenError(f"invalid {claim} claim")
    return value


def _timestamp_claim(payload: dict[str, object], claim: str) -> datetime:
    value = payload[claim]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise InvalidAccessTokenError(f"invalid {claim} claim")
    return datetime.fromtimestamp(value, tz=UTC)


def _coerce_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        raise ValueError("token timestamps must be timezone-aware")
    return value.astimezone(UTC)
