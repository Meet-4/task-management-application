from __future__ import annotations

import calendar
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, NoReturn
from uuid import UUID

from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute

from app.models import Tag, Task, TaskRecurrence, TaskStatus, User
from app.models.task_tag import task_tags
from app.schemas.task import SortOrder, TaskCreate, TaskQuery, TaskSortBy, TaskUpdate
from app.services import task_events

RESTORE_WINDOW = timedelta(minutes=5)
"""How long after a soft delete the task can still be restored."""

ASSIGNEE_WRITABLE_FIELDS = frozenset({"status"})
"""Task fields a shared-task assignee may change; everything else is owner-only."""


class TaskServiceError(Exception):
    """Base class for expected task-service failures."""


class TaskNotFoundError(TaskServiceError):
    """Raised when a task is not visible to its requesting owner."""


class TaskVersionConflictError(TaskServiceError):
    """Raised when a task changed after the client last read it."""

    def __init__(self, current_version: int) -> None:
        super().__init__("task version does not match")
        self.current_version = current_version


class TaskRestoreExpiredError(TaskServiceError):
    """Raised when a deleted task can no longer be restored."""


class TaskAssigneeNotFoundError(TaskServiceError):
    """Raised when an assignment targets an email without a registered user."""


class TaskWriteForbiddenError(TaskServiceError):
    """Raised when a shared-task assignee tries to change owner-only fields."""


@dataclass(frozen=True, slots=True)
class TaskPage:
    tasks: list[Task]
    total: int
    page: int
    page_size: int
    pages: int


@dataclass(frozen=True, slots=True)
class TaskUpdateResult:
    """Updated task plus the regenerated successor created by completion."""

    task: Task
    next_task_id: UUID | None
    new_assignee: User | None = None


def next_occurrence(base: datetime, recurrence: TaskRecurrence) -> datetime:
    """Shift one occurrence forward without leaving the month-end sane zone."""
    if base.tzinfo is None or base.utcoffset() is None:
        raise ValueError("recurrence anchors must include a timezone offset")

    if recurrence is TaskRecurrence.DAILY:
        return base + timedelta(days=1)
    if recurrence is TaskRecurrence.WEEKLY:
        return base + timedelta(weeks=1)
    if recurrence is TaskRecurrence.MONTHLY:
        year, month = (base.year + 1, 1) if base.month == 12 else (base.year, base.month + 1)
        day = min(base.day, calendar.monthrange(year, month)[1])
        return base.replace(year=year, month=month, day=day)
    raise ValueError(f"unsupported recurrence cadence: {recurrence}")


def should_regenerate(
    *,
    previous_status: TaskStatus,
    changes: Mapping[str, Any],
    updated_recurrence: TaskRecurrence,
) -> bool:
    """Regenerate only when a recurring task transitions into ``done``."""
    return (
        changes.get("status") is TaskStatus.DONE
        and previous_status is not TaskStatus.DONE
        and updated_recurrence is not TaskRecurrence.NONE
    )


def build_next_task(
    *,
    completed: Task,
    original_due_at: datetime | None,
    completed_at: datetime,
) -> Task:
    """Create the fresh successor instance for a finished recurring task."""
    if completed.recurrence is TaskRecurrence.NONE:
        raise ValueError("cannot regenerate a task without a recurrence cadence")

    anchor = original_due_at if original_due_at is not None else completed_at
    return Task(
        owner_id=completed.owner_id,
        title=completed.title,
        description=completed.description,
        status=TaskStatus.TODO,
        priority=completed.priority,
        recurrence=completed.recurrence,
        due_at=next_occurrence(anchor, completed.recurrence),
    )


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _task_filters(
    visibility: Any,
    query: TaskQuery,
) -> tuple[list[Any], Any | None]:
    """Build the filter list for one base visibility predicate."""

    filters: list[Any] = [visibility, Task.deleted_at.is_(None)]
    search_rank: Any | None = None
    if query.status is not None:
        filters.append(Task.status == query.status)
    if query.priority is not None:
        filters.append(Task.priority == query.priority)
    if query.due_from is not None:
        filters.append(Task.due_at >= query.due_from)
    if query.due_to is not None:
        filters.append(Task.due_at <= query.due_to)
    if query.tag_id is not None:
        # Semi-join through task_tags so pagination counts stay distinct. The
        # join on tags keeps the filter owner-scoped: a task matches only tags
        # owned by whoever owns the task, so foreign tag ids match nothing.
        tagged_task_ids = (
            select(task_tags.c.task_id)
            .join(Tag, Tag.id == task_tags.c.tag_id)
            .where(task_tags.c.tag_id == query.tag_id, Tag.owner_id == Task.owner_id)
        )
        filters.append(Task.id.in_(tagged_task_ids))
    if query.search is not None:
        if any(character.isalnum() for character in query.search):
            search_query = func.websearch_to_tsquery("english", query.search)
            filters.append(Task.search_vector.bool_op("@@")(search_query))
            search_rank = func.ts_rank_cd(Task.search_vector, search_query, 32)
        else:
            pattern = f"%{_escape_like(query.search)}%"
            filters.append(
                or_(
                    Task.title.ilike(pattern, escape="\\"),
                    Task.description.ilike(pattern, escape="\\"),
                )
            )
    return filters, search_rank


def _sort_column(sort_by: TaskSortBy) -> InstrumentedAttribute[Any]:
    columns: dict[TaskSortBy, InstrumentedAttribute[Any]] = {
        TaskSortBy.CREATED_AT: Task.created_at,
        TaskSortBy.UPDATED_AT: Task.updated_at,
        TaskSortBy.DUE_AT: Task.due_at,
        TaskSortBy.TITLE: Task.title,
    }
    return columns[sort_by]


async def resolve_assignee(session: AsyncSession, email: str) -> User:
    """Return the registered, active user an assignment email refers to."""

    assignee = await session.scalar(
        select(User).where(User.email == email.strip().lower(), User.is_active.is_(True))
    )
    if assignee is None:
        raise TaskAssigneeNotFoundError(email)
    return assignee


def validate_changes_for_actor(*, is_owner: bool, changed_fields: set[str]) -> None:
    """Allow owners every field; assignees may only touch the status field."""

    if is_owner:
        return
    illegal = changed_fields - ASSIGNEE_WRITABLE_FIELDS
    if illegal:
        raise TaskWriteForbiddenError(
            "shared tasks can only be completed; other fields belong to the owner"
        )


async def create_task(
    session: AsyncSession,
    *,
    owner_id: UUID,
    data: TaskCreate,
) -> Task:
    """Create a task owned by the authenticated user."""

    assignee: User | None = None
    if data.assignee_email is not None:
        assignee = await resolve_assignee(session, data.assignee_email)

    task = Task(
        owner_id=owner_id,
        assignee_id=assignee.id if assignee is not None else None,
        title=data.title,
        description=data.description,
        status=data.status,
        priority=data.priority,
        recurrence=data.recurrence,
        due_at=data.due_at,
        remind_me=data.remind_me,
    )
    session.add(task)
    try:
        await session.flush()
        await session.commit()
    except Exception:
        await session.rollback()
        raise
    return task


def _visible_to(viewer_id: UUID) -> Any:
    """Predicate matching tasks the viewer owns or that are shared with them."""

    return or_(Task.owner_id == viewer_id, Task.assignee_id == viewer_id)


async def get_task(
    session: AsyncSession,
    *,
    viewer_id: UUID,
    task_id: UUID,
) -> Task:
    """Return one task visible to its requesting owner or assignee."""

    task = await session.scalar(
        select(Task).where(
            Task.id == task_id,
            _visible_to(viewer_id),
            Task.deleted_at.is_(None),
        )
    )
    if task is None:
        raise TaskNotFoundError
    return task


async def list_tasks(
    session: AsyncSession,
    *,
    owner_id: UUID,
    query: TaskQuery,
) -> TaskPage:
    """List one user's tasks with safe filtering, sorting, and pagination."""

    return await _list_page(session, Task.owner_id == owner_id, query=query)


async def list_shared_tasks(
    session: AsyncSession,
    *,
    assignee_id: UUID,
    query: TaskQuery,
) -> TaskPage:
    """List the tasks other users shared with the given assignee."""

    return await _list_page(session, Task.assignee_id == assignee_id, query=query)


async def _list_page(
    session: AsyncSession,
    visibility: Any,
    *,
    query: TaskQuery,
) -> TaskPage:
    filters, search_rank = _task_filters(visibility, query)
    total = int(await session.scalar(select(func.count()).select_from(Task).where(*filters)) or 0)

    sort_column = _sort_column(query.sort_by)
    if query.sort_order is SortOrder.ASC:
        primary_order = sort_column.asc().nulls_last()
        secondary_order = Task.id.asc()
    else:
        primary_order = sort_column.desc().nulls_last()
        secondary_order = Task.id.desc()

    ordering = (
        (search_rank.desc(), primary_order, secondary_order)
        if search_rank is not None
        else (primary_order, secondary_order)
    )
    statement = (
        select(Task)
        .where(*filters)
        .order_by(*ordering)
        .offset((query.page - 1) * query.page_size)
        .limit(query.page_size)
    )
    tasks = list((await session.scalars(statement)).all())
    pages = (total + query.page_size - 1) // query.page_size
    return TaskPage(
        tasks=tasks,
        total=total,
        page=query.page,
        page_size=query.page_size,
        pages=pages,
    )


async def _raise_write_failure(
    session: AsyncSession,
    *,
    viewer_id: UUID,
    task_id: UUID,
    owner_scoped: bool = False,
) -> NoReturn:
    """Distinguish "missing" from "version conflict" for one write attempt.

    ``owner_scoped`` matches the delete/restore paths where only the owner may
    act; otherwise the task is also visible to its assignee.
    """

    visibility = Task.owner_id == viewer_id if owner_scoped else _visible_to(viewer_id)
    current_version = await session.scalar(
        select(Task.version).where(
            Task.id == task_id,
            visibility,
            Task.deleted_at.is_(None),
        )
    )
    await session.rollback()
    if current_version is None:
        raise TaskNotFoundError
    raise TaskVersionConflictError(current_version)


async def update_task(
    session: AsyncSession,
    *,
    actor_id: UUID,
    task_id: UUID,
    expected_version: int,
    data: TaskUpdate,
    completed_at: datetime | None = None,
) -> TaskUpdateResult:
    """Atomically update a task only when its client version is current.

    The owner may change every field, including assigning the task via
    ``assignee_email``. An assignee may change only the status. Completing a
    recurring task also creates its fresh successor in the same transaction,
    and the successor id is returned for the API response.
    """

    changes = data.model_dump(exclude_unset=True)
    current_state = (
        await session.execute(
            select(
                Task.status,
                Task.recurrence,
                Task.due_at,
                Task.owner_id,
                Task.assignee_id,
            ).where(
                Task.id == task_id,
                _visible_to(actor_id),
                Task.version == expected_version,
            )
        )
    ).one_or_none()
    if current_state is None:
        await _raise_write_failure(session, viewer_id=actor_id, task_id=task_id)

    is_owner = current_state.owner_id == actor_id
    try:
        validate_changes_for_actor(is_owner=is_owner, changed_fields=set(changes))
    except TaskWriteForbiddenError:
        await session.rollback()
        raise

    new_assignee: User | None = None
    if "assignee_email" in changes:
        requested = str(changes.pop("assignee_email") or "")
        if not requested.strip():
            # An empty assignment email clears the assignee.
            changes["assignee_id"] = None
        else:
            assignee = await resolve_assignee(session, requested)
            if assignee.id != current_state.assignee_id:
                new_assignee = assignee
            changes["assignee_id"] = assignee.id

    statement = (
        update(Task)
        .where(
            Task.id == task_id,
            _visible_to(actor_id),
            Task.version == expected_version,
        )
        .values(**changes, version=Task.version + 1)
        .returning(Task)
        .execution_options(synchronize_session=False)
    )
    next_task_id: UUID | None = None
    try:
        task = (await session.scalars(statement)).one_or_none()
        if task is None:
            await _raise_write_failure(session, viewer_id=actor_id, task_id=task_id)
        if should_regenerate(
            previous_status=current_state.status,
            changes=changes,
            updated_recurrence=task.recurrence,
        ):
            finished_at = completed_at if completed_at is not None else datetime.now(UTC)
            next_task = build_next_task(
                completed=task,
                original_due_at=current_state.due_at,
                completed_at=finished_at,
            )
            session.add(next_task)
            await session.flush()
            next_task_id = next_task.id
        await session.commit()
    except (TaskNotFoundError, TaskVersionConflictError):
        raise
    except Exception:
        await session.rollback()
        raise
    await task_events.publish_task_event(session, task, event_type="task.updated")
    return TaskUpdateResult(task=task, next_task_id=next_task_id, new_assignee=new_assignee)


async def delete_task(
    session: AsyncSession,
    *,
    owner_id: UUID,
    task_id: UUID,
    expected_version: int,
    now: datetime | None = None,
) -> Task:
    """Soft-delete an owner-visible task at the expected version."""

    deleted_at = (now or datetime.now(UTC)).astimezone(UTC)
    statement = (
        update(Task)
        .where(
            Task.id == task_id,
            Task.owner_id == owner_id,
            Task.version == expected_version,
            Task.deleted_at.is_(None),
        )
        .values(deleted_at=deleted_at, version=Task.version + 1)
        .returning(Task)
        .execution_options(synchronize_session=False)
    )
    try:
        task = (await session.scalars(statement)).one_or_none()
        if task is None:
            await _raise_write_failure(
                session, viewer_id=owner_id, task_id=task_id, owner_scoped=True
            )
        await session.commit()
    except (TaskNotFoundError, TaskVersionConflictError):
        raise
    except Exception:
        await session.rollback()
        raise
    await task_events.publish_task_event(session, task, event_type="task.deleted")
    return task


def restore_window_expired(deleted_at: datetime, now: datetime) -> bool:
    """Report whether the restore window has passed for one deletion."""

    return now.astimezone(UTC) - deleted_at.astimezone(UTC) > RESTORE_WINDOW


async def _raise_restore_failure(
    session: AsyncSession,
    *,
    owner_id: UUID,
    task_id: UUID,
    now: datetime,
) -> NoReturn:
    deleted_state = (
        await session.execute(
            select(Task.deleted_at, Task.version).where(
                Task.id == task_id,
                Task.owner_id == owner_id,
                Task.deleted_at.is_not(None),
            )
        )
    ).one_or_none()
    await session.rollback()
    if deleted_state is None:
        raise TaskNotFoundError
    deleted_at, current_version = deleted_state
    if deleted_at is None or current_version is None:
        raise TaskNotFoundError
    if restore_window_expired(deleted_at, now):
        raise TaskRestoreExpiredError
    raise TaskVersionConflictError(current_version)


async def restore_task(
    session: AsyncSession,
    *,
    owner_id: UUID,
    task_id: UUID,
    expected_version: int,
    now: datetime | None = None,
) -> Task:
    """Restore a recently soft-deleted task at the expected version."""

    restored_at = (now or datetime.now(UTC)).astimezone(UTC)
    statement = (
        update(Task)
        .where(
            Task.id == task_id,
            Task.owner_id == owner_id,
            Task.deleted_at.is_not(None),
            Task.deleted_at >= restored_at - RESTORE_WINDOW,
            Task.version == expected_version,
        )
        .values(deleted_at=None, version=Task.version + 1)
        .returning(Task)
        .execution_options(synchronize_session=False)
    )
    try:
        task = (await session.scalars(statement)).one_or_none()
        if task is None:
            await _raise_restore_failure(
                session, owner_id=owner_id, task_id=task_id, now=restored_at
            )
        await session.commit()
    except (TaskNotFoundError, TaskVersionConflictError, TaskRestoreExpiredError):
        raise
    except Exception:
        await session.rollback()
        raise
    await task_events.publish_task_event(session, task, event_type="task.updated")
    return task


def due_today_bounds(now: datetime) -> tuple[datetime, datetime]:
    """Return the inclusive-exclusive UTC bounds of `now`'s calendar day."""

    day_start = now.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    return day_start, day_start + timedelta(days=1)


async def list_due_today_tasks(
    session: AsyncSession,
    *,
    owner_id: UUID,
    due_from: datetime,
    due_to: datetime,
) -> list[Task]:
    """List a user's open, reminder-opted tasks due in the given window."""

    statement = (
        select(Task)
        .where(
            Task.owner_id == owner_id,
            Task.deleted_at.is_(None),
            Task.remind_me.is_(True),
            Task.status != TaskStatus.DONE,
            Task.due_at >= due_from,
            Task.due_at < due_to,
        )
        .order_by(Task.due_at.asc(), Task.id.asc())
    )
    return list((await session.scalars(statement)).all())
