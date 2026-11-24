import hashlib
from datetime import UTC, datetime, timedelta
from typing import cast
from uuid import uuid4

import jwt
import pytest

from app.core.config import Settings
from app.core.security import (
    ACCESS_TOKEN_ALGORITHM,
    InvalidAccessTokenError,
    create_access_token,
    create_csrf_token,
    decode_access_token,
    generate_password_reset_token,
    generate_refresh_token,
    hash_password,
    hash_password_reset_token,
    hash_refresh_token,
    validate_csrf_token,
    verify_password,
    verify_password_or_dummy,
)


@pytest.fixture(scope="module")
def stored_password_hash() -> str:
    return hash_password("a sufficiently long test password")


def _replacement_settings(
    settings: Settings,
    *,
    secret: str | None = None,
    issuer: str | None = None,
    audience: str | None = None,
) -> Settings:
    return Settings(
        _env_file=None,
        environment="test",
        database_url=settings.database_url,
        jwt_secret_key=secret or settings.jwt_secret_key.get_secret_value(),
        jwt_issuer=issuer or settings.jwt_issuer,
        jwt_audience=audience or settings.jwt_audience,
        access_token_ttl_minutes=settings.access_token_ttl_minutes,
    )


def _payload(token: str) -> dict[str, object]:
    return cast(
        dict[str, object],
        jwt.decode(
            token,
            options={"verify_signature": False},
            algorithms=[ACCESS_TOKEN_ALGORITHM],
        ),
    )


def _encode(payload: dict[str, object], settings: Settings, *, algorithm: str = "HS256") -> str:
    return jwt.encode(
        payload,
        settings.jwt_secret_key.get_secret_value(),
        algorithm=algorithm,
    )


def test_passwords_use_argon2_and_verify_safely(stored_password_hash: str) -> None:
    assert stored_password_hash.startswith("$argon2")
    assert verify_password("a sufficiently long test password", stored_password_hash) is True
    assert verify_password("incorrect password", stored_password_hash) is False
    assert verify_password("anything", "not-a-recognized-password-hash") is False


def test_dummy_password_verification_fails_closed(stored_password_hash: str) -> None:
    assert verify_password_or_dummy("incorrect password", None) is False
    assert (
        verify_password_or_dummy(
            "a sufficiently long test password",
            stored_password_hash,
        )
        is True
    )


def test_refresh_tokens_are_random_and_only_fixed_size_digests_are_stored() -> None:
    first = generate_refresh_token()
    second = generate_refresh_token()

    assert first != second
    assert len(first) >= 64
    assert len(hash_refresh_token(first)) == 32
    assert hash_refresh_token(first) == hashlib.sha256(first.encode()).digest()


def test_password_reset_tokens_are_random_and_only_digests_are_stored() -> None:
    first = generate_password_reset_token()
    second = generate_password_reset_token()

    assert first != second
    assert len(first) >= 64
    assert len(hash_password_reset_token(first)) == 32
    assert hash_password_reset_token(first) == hashlib.sha256(first.encode()).digest()


def test_access_token_round_trip_has_expected_identity_claims(test_settings: Settings) -> None:
    user_id = uuid4()
    session_id = uuid4()
    now = datetime.now(UTC) - timedelta(seconds=1)

    encoded = create_access_token(user_id, session_id, test_settings, now=now)
    claims = decode_access_token(encoded.token, test_settings)

    assert claims.user_id == user_id
    assert claims.session_id == session_id
    assert claims.issued_at == now.replace(microsecond=0)
    assert claims.not_before == now.replace(microsecond=0)
    assert claims.expires_at == encoded.expires_at.replace(microsecond=0)
    assert encoded.expires_in == test_settings.access_token_ttl_minutes * 60


@pytest.mark.parametrize(
    ("setting_name", "setting_value"),
    [
        ("secret", "a-different-secret-that-is-at-least-32-characters"),
        ("issuer", "different-issuer"),
        ("audience", "different-audience"),
    ],
)
def test_access_token_rejects_wrong_verification_context(
    test_settings: Settings,
    setting_name: str,
    setting_value: str,
) -> None:
    encoded = create_access_token(uuid4(), uuid4(), test_settings)
    replacements = {setting_name: setting_value}
    other_settings = _replacement_settings(test_settings, **replacements)

    with pytest.raises(InvalidAccessTokenError):
        decode_access_token(encoded.token, other_settings)


@pytest.mark.parametrize(
    ("claim", "value"),
    [
        ("typ", "refresh"),
        ("sub", "not-a-user-subject"),
        ("sub", "user:not-a-uuid"),
        ("sid", "not-a-uuid"),
        ("jti", "not-a-uuid"),
        ("iat", "not-a-timestamp"),
    ],
)
def test_access_token_rejects_invalid_claim_values(
    test_settings: Settings,
    claim: str,
    value: object,
) -> None:
    encoded = create_access_token(uuid4(), uuid4(), test_settings)
    payload = _payload(encoded.token)
    payload[claim] = value

    with pytest.raises(InvalidAccessTokenError):
        decode_access_token(_encode(payload, test_settings), test_settings)


@pytest.mark.parametrize("claim", ["sub", "iss", "aud", "iat", "nbf", "exp", "jti", "typ", "sid"])
def test_access_token_requires_every_security_claim(test_settings: Settings, claim: str) -> None:
    encoded = create_access_token(uuid4(), uuid4(), test_settings)
    payload = _payload(encoded.token)
    del payload[claim]

    with pytest.raises(InvalidAccessTokenError):
        decode_access_token(_encode(payload, test_settings), test_settings)


def test_access_token_rejects_unapproved_algorithm(test_settings: Settings) -> None:
    encoded = create_access_token(uuid4(), uuid4(), test_settings)
    payload = _payload(encoded.token)
    token = jwt.encode(payload, "x" * 64, algorithm="HS384")

    with pytest.raises(InvalidAccessTokenError):
        decode_access_token(token, test_settings)


def test_access_token_rejects_expired_and_not_yet_valid_tokens(test_settings: Settings) -> None:
    expired_at = datetime.now(UTC) - timedelta(
        minutes=test_settings.access_token_ttl_minutes,
        seconds=1,
    )
    expired = create_access_token(uuid4(), uuid4(), test_settings, now=expired_at)
    future = create_access_token(
        uuid4(),
        uuid4(),
        test_settings,
        now=datetime.now(UTC) + timedelta(minutes=5),
    )

    with pytest.raises(InvalidAccessTokenError):
        decode_access_token(expired.token, test_settings)
    with pytest.raises(InvalidAccessTokenError):
        decode_access_token(future.token, test_settings)


@pytest.mark.parametrize("token", ["", "not-a-jwt", "x" * 4097])
def test_access_token_rejects_malformed_or_oversized_input(
    test_settings: Settings,
    token: str,
) -> None:
    with pytest.raises(InvalidAccessTokenError):
        decode_access_token(token, test_settings)


def test_csrf_token_is_signed_and_bound_to_one_session(test_settings: Settings) -> None:
    session_id = uuid4()
    token = create_csrf_token(session_id, test_settings)

    assert validate_csrf_token(token, session_id, test_settings) is True
    assert validate_csrf_token(token, uuid4(), test_settings) is False


@pytest.mark.parametrize("token", ["", "missing-dot", ".", "a.b.c", "x" * 257])
def test_csrf_token_rejects_malformed_or_oversized_input(
    test_settings: Settings,
    token: str,
) -> None:
    assert validate_csrf_token(token, uuid4(), test_settings) is False


def test_csrf_token_rejects_tampering(test_settings: Settings) -> None:
    session_id = uuid4()
    token = create_csrf_token(session_id, test_settings)
    random_value, signature = token.split(".")
    tampered = f"{random_value}x.{signature}"

    assert validate_csrf_token(tampered, session_id, test_settings) is False
