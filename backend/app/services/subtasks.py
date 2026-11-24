from __future__ import annotations

from uuid import UUID

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.models import Subtask, Task, TaskStatus
from app.schemas.subtask import SubtaskCreate, SubtaskUpdate
from app.services.tasks import TaskNotFoundError, TaskVersionConflictError

__all__ = [
    "SubtaskNotFoundError",
    "TaskNotFoundError",
    "TaskVersionConflictError",
    "bump_task_version",
    "create_subtask",
    "delete_subtask",
    "get_task_current_version",
    "list_subtasks",
    "update_subtask",
]


class SubtaskNotFoundError(Exception):
    """Raised when a subtask is not visible to its requesting owner."""


async def get_task_current_version(
    session: AsyncSession,
    *,
    owner_id: UUID,
    task_id: UUID,
) -> int:
    """Return the current version of one owner-visible task."""

    version = await session.scalar(
        select(Task.version).where(Task.id == task_id, Task.owner_id == owner_id)
    )
    if version is None:
        raise TaskNotFoundError
    return version


async def bump_task_version(
    session: AsyncSession,
    *,
    owner_id: UUID,
    task_id: UUID,
    expected_version: int,
) -> int:
    """Atomically advance a task's version, refusing stale writers."""

    new_version = await session.scalar(
        update(Task)
        .where(
            Task.id == task_id,
            Task.owner_id == owner_id,
            Task.version == expected_version,
        )
        .values(version=Task.version + 1)
        .returning(Task.version)
        .execution_options(synchronize_session=False)
    )
    if new_version is None:
        current_version = await session.scalar(
            select(Task.version).where(Task.id == task_id, Task.owner_id == owner_id)
        )
        await session.rollback()
        if current_version is None:
            raise TaskNotFoundError
        raise TaskVersionConflictError(current_version)
    return new_version


def _owner_scoped_subtask(
    owner_id: UUID,
    task_id: UUID,
    subtask_id: UUID,
) -> list[ColumnElement[bool]]:
    """Build the owner-scoped predicate for one checklist entry."""

    return [
        Subtask.id == subtask_id,
        Subtask.task_id == task_id,
        Task.owner_id == owner_id,
    ]


async def list_subtasks(
    session: AsyncSession,
    *,
    owner_id: UUID,
    task_id: UUID,
) -> list[Subtask]:
    """List one owner-visible task's checklist in display order."""

    await get_task_current_version(session, owner_id=owner_id, task_id=task_id)

    statement = (
        select(Subtask)
        .join(Task, Task.id == Subtask.task_id)
        .where(Subtask.task_id == task_id, Task.owner_id == owner_id)
        .order_by(Subtask.position.asc(), Subtask.created_at.asc(), Subtask.id.asc())
    )
    return list((await session.scalars(statement)).all())


async def create_subtask(
    session: AsyncSession,
    *,
    owner_id: UUID,
    task_id: UUID,
    expected_version: int,
    data: SubtaskCreate,
) -> tuple[Subtask, int]:
    """Append a checklist entry and advance the task's optimistic version."""

    await get_task_current_version(session, owner_id=owner_id, task_id=task_id)

    position = data.position
    if position is None:
        position = int(
            await session.scalar(
                select(func.coalesce(func.max(Subtask.position), -1) + 1).where(
                    Subtask.task_id == task_id
                )
            )
            or 0
        )

    subtask = Subtask(task_id=task_id, title=data.title, position=position)
    session.add(subtask)
    try:
        await session.flush()
        new_version = await bump_task_version(
            session,
            owner_id=owner_id,
            task_id=task_id,
            expected_version=expected_version,
        )
        await session.commit()
    except (TaskNotFoundError, TaskVersionConflictError):
        raise
    except Exception:
        await session.rollback()
        raise
    return subtask, new_version


async def update_subtask(
    session: AsyncSession,
    *,
    owner_id: UUID,
    task_id: UUID,
    subtask_id: UUID,
    expected_version: int,
    data: SubtaskUpdate,
) -> tuple[Subtask, int]:
    """Update one checklist entry and advance the task's optimistic version."""

    changes = data.model_dump(exclude_unset=True)
    statement = (
        update(Subtask)
        .where(*_owner_scoped_subtask(owner_id, task_id, subtask_id))
        .values(**changes)
        .returning(Subtask)
        .execution_options(synchronize_session=False)
    )
    try:
        subtask = (await session.scalars(statement)).one_or_none()
        if subtask is None:
            await session.rollback()
            raise SubtaskNotFoundError
        new_version = await bump_task_version(
            session,
            owner_id=owner_id,
            task_id=task_id,
            expected_version=expected_version,
        )
        if changes.get("is_done") is True:
            remaining = await session.scalar(
                select(func.count())
                .select_from(Subtask)
                .where(Subtask.task_id == task_id, Subtask.is_done.is_(False))
            )
            total = await session.scalar(
                select(func.count()).select_from(Subtask).where(Subtask.task_id == task_id)
            )
            if remaining == 0 and (total or 0) > 0:
                await session.execute(
                    update(Task)
                    .where(
                        Task.id == task_id,
                        Task.owner_id == owner_id,
                        Task.status != TaskStatus.DONE,
                    )
                    .values(status=TaskStatus.DONE)
                )
        await session.commit()
    except (SubtaskNotFoundError, TaskNotFoundError, TaskVersionConflictError):
        raise
    except Exception:
        await session.rollback()
        raise
    return subtask, new_version


async def delete_subtask(
    session: AsyncSession,
    *,
    owner_id: UUID,
    task_id: UUID,
    subtask_id: UUID,
    expected_version: int,
) -> int:
    """Remove one checklist entry and advance the task's optimistic version."""

    statement = (
        delete(Subtask)
        .where(*_owner_scoped_subtask(owner_id, task_id, subtask_id))
        .returning(Subtask.id)
        .execution_options(synchronize_session=False)
    )
    try:
        deleted_id = (await session.scalars(statement)).one_or_none()
        if deleted_id is None:
            await session.rollback()
            raise SubtaskNotFoundError
        new_version = await bump_task_version(
            session,
            owner_id=owner_id,
            task_id=task_id,
            expected_version=expected_version,
        )
        await session.commit()
    except (SubtaskNotFoundError, TaskNotFoundError, TaskVersionConflictError):
        raise
    except Exception:
        await session.rollback()
        raise
    return new_version
