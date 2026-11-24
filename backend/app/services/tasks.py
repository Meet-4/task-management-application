from __future__ import annotations

from dataclasses import dataclass
from typing import Any, NoReturn
from uuid import UUID

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute

from app.models import Task
from app.schemas.task import SortOrder, TaskCreate, TaskQuery, TaskSortBy, TaskUpdate


class TaskServiceError(Exception):
    """Base class for expected task-service failures."""


class TaskNotFoundError(TaskServiceError):
    """Raised when a task is not visible to its requesting owner."""


class TaskVersionConflictError(TaskServiceError):
    """Raised when a task changed after the client last read it."""

    def __init__(self, current_version: int) -> None:
        super().__init__("task version does not match")
        self.current_version = current_version


@dataclass(frozen=True, slots=True)
class TaskPage:
    tasks: list[Task]
    total: int
    page: int
    page_size: int
    pages: int


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _task_filters(owner_id: UUID, query: TaskQuery) -> tuple[list[Any], Any | None]:
    filters: list[Any] = [Task.owner_id == owner_id]
    search_rank: Any | None = None
    if query.status is not None:
        filters.append(Task.status == query.status)
    if query.priority is not None:
        filters.append(Task.priority == query.priority)
    if query.due_from is not None:
        filters.append(Task.due_at >= query.due_from)
    if query.due_to is not None:
        filters.append(Task.due_at <= query.due_to)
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


async def create_task(
    session: AsyncSession,
    *,
    owner_id: UUID,
    data: TaskCreate,
) -> Task:
    """Create a task owned by the authenticated user."""

    task = Task(
        owner_id=owner_id,
        title=data.title,
        description=data.description,
        status=data.status,
        priority=data.priority,
        due_at=data.due_at,
    )
    session.add(task)
    try:
        await session.flush()
        await session.commit()
    except Exception:
        await session.rollback()
        raise
    return task


async def get_task(
    session: AsyncSession,
    *,
    owner_id: UUID,
    task_id: UUID,
) -> Task:
    """Return one owner-visible task without revealing other users' IDs."""

    task = await session.scalar(select(Task).where(Task.id == task_id, Task.owner_id == owner_id))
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

    filters, search_rank = _task_filters(owner_id, query)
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
    owner_id: UUID,
    task_id: UUID,
) -> NoReturn:
    current_version = await session.scalar(
        select(Task.version).where(Task.id == task_id, Task.owner_id == owner_id)
    )
    await session.rollback()
    if current_version is None:
        raise TaskNotFoundError
    raise TaskVersionConflictError(current_version)


async def update_task(
    session: AsyncSession,
    *,
    owner_id: UUID,
    task_id: UUID,
    expected_version: int,
    data: TaskUpdate,
) -> Task:
    """Atomically update a task only when its client version is current."""

    changes = data.model_dump(exclude_unset=True)
    statement = (
        update(Task)
        .where(
            Task.id == task_id,
            Task.owner_id == owner_id,
            Task.version == expected_version,
        )
        .values(**changes, version=Task.version + 1)
        .returning(Task)
        .execution_options(synchronize_session=False)
    )
    try:
        task = (await session.scalars(statement)).one_or_none()
        if task is None:
            await _raise_write_failure(session, owner_id=owner_id, task_id=task_id)
        await session.commit()
    except (TaskNotFoundError, TaskVersionConflictError):
        raise
    except Exception:
        await session.rollback()
        raise
    return task


async def delete_task(
    session: AsyncSession,
    *,
    owner_id: UUID,
    task_id: UUID,
    expected_version: int,
) -> None:
    """Atomically delete an owner-visible task at the expected version."""

    statement = (
        delete(Task)
        .where(
            Task.id == task_id,
            Task.owner_id == owner_id,
            Task.version == expected_version,
        )
        .returning(Task.id)
        .execution_options(synchronize_session=False)
    )
    try:
        deleted_id = (await session.scalars(statement)).one_or_none()
        if deleted_id is None:
            await _raise_write_failure(session, owner_id=owner_id, task_id=task_id)
        await session.commit()
    except (TaskNotFoundError, TaskVersionConflictError):
        raise
    except Exception:
        await session.rollback()
        raise
