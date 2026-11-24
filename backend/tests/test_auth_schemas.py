import pytest
from pydantic import ValidationError

from app.schemas.auth import (
    ChangePasswordRequest,
    ForgotPasswordRequest,
    LoginRequest,
    RegisterRequest,
    ResetPasswordRequest,
)


def test_registration_normalizes_identity_fields_and_accepts_passphrases() -> None:
    payload = RegisterRequest(
        email="  PERSON@Example.COM ",
        display_name="  Person Name  ",
        password="correct horse battery staple",
    )

    assert str(payload.email) == "person@example.com"
    assert payload.display_name == "Person Name"
    assert payload.password == " ".join(("correct", "horse", "battery", "staple"))


@pytest.mark.parametrize("password", ["x" * 15, "x" * 128, "長" * 15])
def test_registration_accepts_password_boundaries_and_unicode(password: str) -> None:
    payload = RegisterRequest(
        email="person@example.com",
        display_name="Person",
        password=password,
    )

    assert payload.password == password


@pytest.mark.parametrize("password", ["x" * 14, "x" * 129])
def test_registration_rejects_password_outside_bounds(password: str) -> None:
    with pytest.raises(ValidationError):
        RegisterRequest(
            email="person@example.com",
            display_name="Person",
            password=password,
        )


@pytest.mark.parametrize("email", ["not-an-email", "@example.com", "person@"])
def test_authentication_rejects_invalid_email(email: str) -> None:
    with pytest.raises(ValidationError):
        LoginRequest(email=email, password="password")


def test_registration_rejects_blank_or_oversized_display_name() -> None:
    with pytest.raises(ValidationError):
        RegisterRequest(
            email="person@example.com",
            display_name="   ",
            password="a sufficiently long password",
        )
    with pytest.raises(ValidationError):
        RegisterRequest(
            email="person@example.com",
            display_name="x" * 101,
            password="a sufficiently long password",
        )


def test_login_normalizes_email_and_enforces_password_transport_bounds() -> None:
    payload = LoginRequest(email=" PERSON@Example.COM ", password="x")
    assert str(payload.email) == "person@example.com"

    with pytest.raises(ValidationError):
        LoginRequest(email="person@example.com", password="")
    with pytest.raises(ValidationError):
        LoginRequest(email="person@example.com", password="x" * 129)


def test_password_change_requires_bounded_current_and_strong_new_password() -> None:
    payload = ChangePasswordRequest(
        current_password="current password value",
        new_password="a different secure passphrase",
    )

    assert payload.current_password == "current password value"  # noqa: S105
    assert payload.new_password == "a different secure passphrase"  # noqa: S105

    with pytest.raises(ValidationError):
        ChangePasswordRequest(current_password="", new_password="x" * 15)
    with pytest.raises(ValidationError):
        ChangePasswordRequest(current_password="current", new_password="x" * 14)
    with pytest.raises(ValidationError):
        ChangePasswordRequest(current_password="current", new_password="x" * 129)


def test_forgot_password_normalizes_email_without_revealing_identity() -> None:
    payload = ForgotPasswordRequest(email="  PERSON@Example.COM ")

    assert str(payload.email) == "person@example.com"

    with pytest.raises(ValidationError):
        ForgotPasswordRequest(email="not-an-email")


def test_password_reset_requires_bounded_token_and_strong_password() -> None:
    payload = ResetPasswordRequest(token="opaque-reset-token", new_password="x" * 15)

    assert payload.token == "opaque-reset-token"  # noqa: S105
    assert payload.new_password == "x" * 15

    with pytest.raises(ValidationError):
        ResetPasswordRequest(token="", new_password="x" * 15)
    with pytest.raises(ValidationError):
        ResetPasswordRequest(token="x" * 257, new_password="x" * 15)
    with pytest.raises(ValidationError):
        ResetPasswordRequest(token="opaque-reset-token", new_password="x" * 14)
