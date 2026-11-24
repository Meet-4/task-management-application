"""Unit tests for restore-window, digest bounds, and digest email content."""

from __future__ import annotations

import smtplib
from datetime import UTC, datetime, timedelta, timezone
from unittest.mock import MagicMock

import pytest

from app.core.config import Settings
from app.services.email import (
    DueTodayDigestTask,
    EmailDeliveryError,
    SmtpMailer,
    build_due_today_digest,
)
from app.services.tasks import RESTORE_WINDOW, due_today_bounds, restore_window_expired


def test_restore_window_is_five_minutes() -> None:
    assert timedelta(minutes=5) == RESTORE_WINDOW


@pytest.mark.parametrize(
    ("elapsed", "expired"),
    [
        (timedelta(minutes=0), False),
        (timedelta(minutes=4, seconds=59), False),
        (timedelta(minutes=5), False),
        (timedelta(minutes=5, seconds=1), True),
        (timedelta(hours=1), True),
    ],
)
def test_restore_window_expiry_boundary(elapsed: timedelta, expired: bool) -> None:
    now = datetime(2026, 11, 24, 12, 0, 0, tzinfo=UTC)
    deleted_at = now - elapsed

    assert restore_window_expired(deleted_at, now) is expired


def test_restore_window_normalizes_non_utc_inputs() -> None:
    ist = timezone(timedelta(hours=5, minutes=30))
    now = datetime(2026, 11, 24, 17, 31, 0, tzinfo=ist)
    deleted_at = datetime(2026, 11, 24, 17, 25, 0, tzinfo=ist)

    assert restore_window_expired(deleted_at, now) is True


def test_due_today_bounds_covers_one_utc_day() -> None:
    now = datetime(2026, 11, 24, 18, 45, 12, tzinfo=UTC)

    start, end = due_today_bounds(now)

    assert start == datetime(2026, 11, 24, 0, 0, 0, tzinfo=UTC)
    assert end == datetime(2026, 11, 25, 0, 0, 0, tzinfo=UTC)
    assert end - start == timedelta(days=1)


def test_due_today_bounds_converts_non_utc_input_to_utc() -> None:
    ist = timezone(timedelta(hours=5, minutes=30))
    now = datetime(2026, 11, 25, 2, 15, 0, tzinfo=ist)  # 2026-11-24 20:45 UTC

    start, end = due_today_bounds(now)

    assert start == datetime(2026, 11, 24, 0, 0, 0, tzinfo=UTC)
    assert end == datetime(2026, 11, 25, 0, 0, 0, tzinfo=UTC)


def test_digest_content_lists_each_task_with_utc_time() -> None:
    tasks = [
        DueTodayDigestTask(
            title="Prepare release",
            due_at=datetime(2026, 11, 24, 9, 30, 0, tzinfo=UTC),
        ),
        DueTodayDigestTask(
            title="Review roadmap",
            due_at=datetime(2026, 11, 24, 15, 0, 0, tzinfo=timezone(timedelta(hours=1))),
        ),
    ]

    subject, content = build_due_today_digest(display_name="Example Person", tasks=tasks)

    assert subject == "TaskFlow: 2 tasks due today"
    assert content.startswith("Hi Example Person,")
    assert "You have 2 tasks due today:" in content
    assert "- Prepare release (due 09:30 UTC)" in content
    assert "- Review roadmap (due 14:00 UTC)" in content


def test_digest_content_handles_single_task_and_missing_due_time() -> None:
    tasks = [DueTodayDigestTask(title="Untimed task", due_at=None)]

    subject, content = build_due_today_digest(display_name="Solo", tasks=tasks)

    assert subject == "TaskFlow: 1 task due today"
    assert "- Untimed task (due no time set)" in content


async def test_digest_email_requires_configured_smtp() -> None:
    settings = Settings(
        _env_file=None,
        smtp_host=None,
        smtp_from_email=None,
    )
    mailer = SmtpMailer(settings)

    with pytest.raises(EmailDeliveryError, match="SMTP is not configured"):
        await mailer.send_due_today_digest(
            recipient="user@example.com",
            display_name="Example Person",
            tasks=[DueTodayDigestTask(title="Any task", due_at=None)],
        )


async def test_digest_email_delivers_built_content_via_smtp(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    smtp_factory = MagicMock()
    monkeypatch.setattr(smtplib, "SMTP_SSL", smtp_factory)
    mailer = SmtpMailer(
        Settings(
            _env_file=None,
            smtp_host="smtp.example.com",
            smtp_port=465,
            smtp_from_email="reminders@example.com",
            smtp_starttls=False,
            smtp_ssl=True,
        )
    )
    client = smtp_factory.return_value

    await mailer.send_due_today_digest(
        recipient="user@example.com",
        display_name="Example Person",
        tasks=[
            DueTodayDigestTask(
                title="Prepare release",
                due_at=datetime(2026, 11, 24, 9, 30, 0, tzinfo=UTC),
            )
        ],
    )

    smtp_factory.assert_called_once()
    client.send_message.assert_called_once()
    message = client.send_message.call_args.args[0]
    assert message["Subject"] == "TaskFlow: 1 task due today"
    assert message["From"] == "reminders@example.com"
    assert message["To"] == "user@example.com"
    assert "- Prepare release (due 09:30 UTC)" in message.get_content()
