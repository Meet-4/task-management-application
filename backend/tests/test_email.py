import smtplib
import ssl
from unittest.mock import AsyncMock, MagicMock

import pytest
from starlette.background import BackgroundTasks

from app.core.config import Settings
from app.services.email import BackgroundMailer, EmailDeliveryError, SmtpMailer


@pytest.mark.parametrize("implicit_tls", [False, True])
async def test_reset_email_uses_verified_tls_and_encodes_link(
    monkeypatch: pytest.MonkeyPatch, implicit_tls: bool
) -> None:
    smtp_factory = MagicMock()
    monkeypatch.setattr(smtplib, "SMTP_SSL" if implicit_tls else "SMTP", smtp_factory)
    settings = Settings(
        _env_file=None,
        smtp_host="smtp.example.com",
        smtp_port=465 if implicit_tls else 587,
        smtp_from_email="security@example.com",
        smtp_username="mailer",
        smtp_password="smtp-test-credential",
        smtp_starttls=not implicit_tls,
        smtp_ssl=implicit_tls,
        password_reset_url="https://tasks.example.com/reset-password",
    )
    await SmtpMailer(settings).send_password_reset(
        recipient="user@example.com", reset_token="test+token/value", expires_minutes=30
    )

    client = smtp_factory.return_value
    smtp_factory.assert_called_once()
    assert smtp_factory.call_args.args == ("smtp.example.com", settings.smtp_port)
    assert smtp_factory.call_args.kwargs["timeout"] == 10
    if implicit_tls:
        context = smtp_factory.call_args.kwargs["context"]
        client.starttls.assert_not_called()
    else:
        client.starttls.assert_called_once()
        context = client.starttls.call_args.kwargs["context"]
    assert isinstance(context, ssl.SSLContext)
    assert context.check_hostname is True
    assert context.verify_mode == ssl.CERT_REQUIRED
    client.login.assert_called_once_with("mailer", "smtp-test-credential")
    client.send_message.assert_called_once()
    message = client.send_message.call_args.args[0]
    assert message["To"] == "user@example.com"
    assert message["From"] == "security@example.com"
    assert "https://tasks.example.com/reset-password?token=test%2Btoken%2Fvalue" in (
        message.get_content()
    )
    assert "30 minutes" in message.get_content()
    assert "smtp-test-credential" not in message.as_string()


async def test_missing_smtp_configuration_fails_without_exposing_token() -> None:
    with pytest.raises(EmailDeliveryError, match="SMTP is not configured"):
        await SmtpMailer(Settings(_env_file=None)).send_password_reset(
            recipient="user@example.com", reset_token="test-reset-value", expires_minutes=30
        )


@pytest.mark.parametrize("error", [OSError("transport failure"), smtplib.SMTPException("failure")])
async def test_smtp_transport_errors_are_wrapped(
    monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    monkeypatch.setattr(smtplib, "SMTP", MagicMock(side_effect=error))
    settings = Settings(
        _env_file=None, smtp_host="smtp.example.com", smtp_from_email="security@example.com"
    )
    with pytest.raises(EmailDeliveryError, match="SMTP delivery failed"):
        await SmtpMailer(settings).send_password_reset(
            recipient="user@example.com", reset_token="test-reset-value", expires_minutes=30
        )


async def test_reset_delivery_is_deferred_until_after_response() -> None:
    mailer = MagicMock()
    mailer.send_password_reset = AsyncMock()
    tasks = BackgroundTasks()
    await BackgroundMailer(mailer, tasks).send_password_reset(
        recipient="user@example.com", reset_token="test-reset-value", expires_minutes=30
    )
    mailer.send_password_reset.assert_not_awaited()
    await tasks()
    mailer.send_password_reset.assert_awaited_once_with(
        recipient="user@example.com", reset_token="test-reset-value", expires_minutes=30
    )


async def test_background_delivery_failure_logs_no_credentials(
    caplog: pytest.LogCaptureFixture,
) -> None:
    mailer = MagicMock()
    mailer.send_password_reset = AsyncMock(side_effect=RuntimeError("test-reset-value"))
    tasks = BackgroundTasks()
    await BackgroundMailer(mailer, tasks).send_password_reset(
        recipient="user@example.com", reset_token="test-reset-value", expires_minutes=30
    )
    await tasks()
    assert "Password reset email delivery failed" in caplog.text
    assert "test-reset-value" not in caplog.text
    assert "user@example.com" not in caplog.text
