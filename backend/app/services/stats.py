"""Owner-scoped task statistics built from queryable aggregates.

The pure helpers below take plain counts and dates so the math can be unit
tested without a database; the async entry point runs the owner-scoped
queries and feeds the aggregates into those helpers.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from uuid import UUID

from sqlalchemy import ColumnElement, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Task, TaskPriority, TaskStatus

COMPLETION_WINDOW_DAYS = 30
ACTIVITY_WINDOW_DAYS = 7


@dataclass(frozen=True, slots=True)
class TaskStatsSummary:
    """Database aggregates shaped for the API response."""

    completion_rate_30d: float
    current_streak: int
    activity_7d: list[tuple[date, int]]
    overdue_count: int
    open_by_priority: dict[TaskPriority, int]


def completion_rate(created: int, completed: int) -> float:
    """Completed versus created inside the trailing window, capped at 100."""
    if created <= 0:
        return 0.0
    return round(min(100.0, completed / created * 100.0), 1)


def current_streak(completed_days: set[date], *, today: date) -> int:
    """Count consecutive completion days ending today or yesterday."""
    anchor = today if today in completed_days else today - timedelta(days=1)
    if anchor not in completed_days:
        return 0

    streak = 0
    cursor = anchor
    while cursor in completed_days:
        streak += 1
        cursor -= timedelta(days=1)
    return streak


def activity_by_day(
    completed_per_day: Mapping[date, int],
    *,
    today: date,
    days: int = ACTIVITY_WINDOW_DAYS,
) -> list[tuple[date, int]]:
    """Return ``days`` (day, completed) pairs, oldest first."""
    if days < 1:
        raise ValueError("activity windows must cover at least one day")

    return [
        (day, int(completed_per_day.get(day, 0)))
        for day in (today - timedelta(days=offset) for offset in range(days - 1, -1, -1))
    ]


def open_by_priority_counts(partial: Mapping[TaskPriority, int]) -> dict[TaskPriority, int]:
    """Zero-fill every priority so the breakdown always has three entries."""
    return {priority: int(partial.get(priority, 0)) for priority in TaskPriority}


def _utc_day() -> ColumnElement[date]:
    """Bucket the completion timestamp by its UTC calendar day."""
    return func.date(Task.updated_at.op("AT TIME ZONE")(text("'UTC'")))


async def get_task_stats(
    session: AsyncSession,
    *,
    owner_id: UUID,
    now: datetime | None = None,
) -> TaskStatsSummary:
    """Aggregate one user's completion, streak, and backlog statistics."""

    completed_at = (now or datetime.now(UTC)).astimezone(UTC)
    today = completed_at.date()
    window_start = completed_at - timedelta(days=COMPLETION_WINDOW_DAYS)

    owner_filter = Task.owner_id == owner_id

    created_30d = int(
        await session.scalar(
            select(func.count())
            .select_from(Task)
            .where(owner_filter, Task.created_at >= window_start),
        )
        or 0
    )
    completed_30d = int(
        await session.scalar(
            select(func.count())
            .select_from(Task)
            .where(owner_filter, Task.status == TaskStatus.DONE, Task.updated_at >= window_start),
        )
        or 0
    )

    completed_per_day_rows = (
        await session.execute(
            select(_utc_day(), func.count())
            .where(owner_filter, Task.status == TaskStatus.DONE)
            .group_by(_utc_day())
        )
    ).all()
    completed_per_day = {
        day: int(count)
        for day, count in completed_per_day_rows
        if isinstance(day, date)
    }

    overdue_count = int(
        await session.scalar(
            select(func.count())
            .select_from(Task)
            .where(owner_filter, Task.status != TaskStatus.DONE, Task.due_at < completed_at),
        )
        or 0
    )

    open_priority_rows = (
        await session.execute(
            select(Task.priority, func.count())
            .where(owner_filter, Task.status != TaskStatus.DONE)
            .group_by(Task.priority)
        )
    ).all()
    open_counts = {
        priority: int(count)
        for priority, count in open_priority_rows
        if isinstance(priority, TaskPriority)
    }

    return TaskStatsSummary(
        completion_rate_30d=completion_rate(created_30d, completed_30d),
        current_streak=current_streak(set(completed_per_day), today=today),
        activity_7d=activity_by_day(completed_per_day, today=today),
        overdue_count=overdue_count,
        open_by_priority=open_by_priority_counts(open_counts),
    )
