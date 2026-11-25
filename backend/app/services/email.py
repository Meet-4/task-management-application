from __future__ import annotations

import logging
import smtplib
import ssl
from dataclasses import dataclass
from datetime import UTC, datetime
from email.message import EmailMessage
from typing import Protocol
from urllib.parse import urlencode

from anyio import to_thread
from starlette.background import BackgroundTasks

from app.core.config import Settings

logger = logging.getLogger(__name__)


class EmailDeliveryError(RuntimeError):
    """Raised when a transactional email cannot be handed to SMTP."""


class Mailer(Protocol):
    async def send_password_reset(
        self,
        *,
        recipient: str,
        reset_token: str,
        expires_minutes: int,
    ) -> None:
        """Deliver a single-use password reset link."""

    async def send_due_today_digest(
        self,
        *,
        recipient: str,
        display_name: str,
        tasks: list[DueTodayDigestTask],
    ) -> None:
        """Deliver one user's tasks-due-today summary."""

    async def send_task_assignment(
        self,
        *,
        recipient: str,
        owner_display_name: str,
        task_id: str,
        task_title: str,
    ) -> None:
        """Deliver the notification sent when a task is assigned to a user."""


@dataclass(frozen=True, slots=True)
class DueTodayDigestTask:
    """One reminder-opted task summarized in the due-today digest."""

    title: str
    due_at: datetime | None


def build_due_today_digest(
    *,
    display_name: str,
    tasks: list[DueTodayDigestTask],
) -> tuple[str, str]:
    """Return the subject and plain-text body for one due-today digest."""

    count = len(tasks)
    subject = f"TaskFlow: {count} task{'s' if count != 1 else ''} due today"
    lines = [
        f"Hi {display_name},",
        "",
        f"You have {count} task{'s' if count != 1 else ''} due today:",
        "",
    ]
    for task in tasks:
        due = task.due_at.astimezone(UTC).strftime("%H:%M UTC") if task.due_at else "no time set"
        lines.append(f"- {task.title} (due {due})")
    lines += [
        "",
        "Sent by the TaskFlow due-today digest. You can turn per-task email",
        "reminders off by editing the task and unchecking 'Email me a reminder'.",
    ]
    return subject, "\n".join(lines)


def build_task_assignment_notification(
    *,
    owner_display_name: str,
    task_title: str,
) -> tuple[str, str]:
    """Return the subject and plain-text body for one assignment notice."""

    subject = "TaskFlow: a task was shared with you"
    body = "\n".join(
        (
            f"Hi,",
            "",
            f"{owner_display_name} shared a task with you:",
            "",
            f"- {task_title}",
            "",
            "Open TaskFlow to view the shared task and update its status.",
        )
    )
    return subject, body


class BackgroundMailer:
    """Deliver after the response so SMTP latency cannot reveal account existence."""

    def __init__(self, mailer: Mailer, tasks: BackgroundTasks) -> None:
        self._mailer = mailer
        self._tasks = tasks

    async def send_password_reset(
        self, *, recipient: str, reset_token: str, expires_minutes: int
    ) -> None:
        self._tasks.add_task(
            self._deliver,
            recipient=recipient,
            reset_token=reset_token,
            expires_minutes=expires_minutes,
        )

    async def _deliver(self, *, recipient: str, reset_token: str, expires_minutes: int) -> None:
        try:
            await self._mailer.send_password_reset(
                recipient=recipient, reset_token=reset_token, expires_minutes=expires_minutes
            )
        except Exception:
            logger.warning("Password reset email delivery failed")

    async def send_due_today_digest(
        self, *, recipient: str, display_name: str, tasks: list[DueTodayDigestTask]
    ) -> None:
        await self._mailer.send_due_today_digest(
            recipient=recipient, display_name=display_name, tasks=tasks
        )

    async def send_task_assignment(
        self, *, recipient: str, owner_display_name: str, task_id: str, task_title: str
    ) -> None:
        self._tasks.add_task(
            self._deliver_assignment,
            recipient=recipient,
            owner_display_name=owner_display_name,
            task_id=task_id,
            task_title=task_title,
        )

    async def _deliver_assignment(
        self, *, recipient: str, owner_display_name: str, task_id: str, task_title: str
    ) -> None:
        try:
            await self._mailer.send_task_assignment(
                recipient=recipient,
                owner_display_name=owner_display_name,
                task_id=task_id,
                task_title=task_title,
            )
        except Exception:
            logger.warning("Task assignment email delivery failed")


class SmtpMailer:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    async def send_password_reset(
        self,
        *,
        recipient: str,
        reset_token: str,
        expires_minutes: int,
    ) -> None:
        settings = self._settings
        if settings.smtp_host is None or settings.smtp_from_email is None:
            raise EmailDeliveryError("SMTP is not configured")

        separator = "&" if "?" in settings.password_reset_url else "?"
        reset_link = f"{settings.password_reset_url}{separator}{urlencode({'token': reset_token})}"
        message = EmailMessage()
        message["Subject"] = "Reset your Task Management password"
        message["From"] = str(settings.smtp_from_email)
        message["To"] = recipient
        message.set_content(
            "A password reset was requested for your account.\n\n"
            f"Reset your password: {reset_link}\n\n"
            f"This link expires in {expires_minutes} minutes. "
            "If you did not request it, you can ignore this message."
        )

        try:
            await to_thread.run_sync(self._send_message, message)
        except (OSError, smtplib.SMTPException) as exc:
            raise EmailDeliveryError("SMTP delivery failed") from exc

    async def send_due_today_digest(
        self,
        *,
        recipient: str,
        display_name: str,
        tasks: list[DueTodayDigestTask],
    ) -> None:
        settings = self._settings
        if settings.smtp_host is None or settings.smtp_from_email is None:
            raise EmailDeliveryError("SMTP is not configured")

        subject, content = build_due_today_digest(display_name=display_name, tasks=tasks)
        message = EmailMessage()
        message["Subject"] = subject
        message["From"] = str(settings.smtp_from_email)
        message["To"] = recipient
        message.set_content(content)

        try:
            await to_thread.run_sync(self._send_message, message)
        except (OSError, smtplib.SMTPException) as exc:
            raise EmailDeliveryError("SMTP delivery failed") from exc

    async def send_task_assignment(
        self,
        *,
        recipient: str,
        owner_display_name: str,
        task_id: str,
        task_title: str,
    ) -> None:
        settings = self._settings
        if settings.smtp_host is None or settings.smtp_from_email is None:
            raise EmailDeliveryError("SMTP is not configured")

        subject, content = build_task_assignment_notification(
            owner_display_name=owner_display_name,
            task_title=task_title,
        )
        message = EmailMessage()
        message["Subject"] = subject
        message["From"] = str(settings.smtp_from_email)
        message["To"] = recipient
        message.set_content(content)

        try:
            await to_thread.run_sync(self._send_message, message)
        except (OSError, smtplib.SMTPException) as exc:
            raise EmailDeliveryError("SMTP delivery failed") from exc

    def _send_message(self, message: EmailMessage) -> None:
        settings = self._settings
        if settings.smtp_host is None:
            raise EmailDeliveryError("SMTP is not configured")
        if settings.smtp_ssl:
            client: smtplib.SMTP = smtplib.SMTP_SSL(
                settings.smtp_host,
                settings.smtp_port,
                timeout=settings.smtp_timeout_seconds,
                context=ssl.create_default_context(),
            )
        else:
            client = smtplib.SMTP(
                settings.smtp_host,
                settings.smtp_port,
                timeout=settings.smtp_timeout_seconds,
            )

        with client:
            client.ehlo()
            if settings.smtp_starttls:
                client.starttls(context=ssl.create_default_context())
                client.ehlo()
            if settings.smtp_username is not None and settings.smtp_password is not None:
                client.login(
                    settings.smtp_username,
                    settings.smtp_password.get_secret_value(),
                )
            client.send_message(message)
