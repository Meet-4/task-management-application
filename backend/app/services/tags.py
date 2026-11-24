from __future__ import annotations

from typing import cast
from uuid import UUID

from sqlalchemy import Select, delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Tag, Task, task_tags
from app.schemas.tag import TagCreate, TagUpdate
from app.services.subtasks import bump_task_version, get_task_current_version
from app.services.tasks import TaskNotFoundError, TaskVersionConflictError

__all__ = [
    "TagAlreadyExistsError",
    "TagNotAttachedError",
    "TagNotFoundError",
    "TaskNotFoundError",
    "TaskVersionConflictError",
    "attach_tag_to_task",
    "create_tag",
    "delete_tag",
    "delete_task_tag",
    "list_tags",
    "list_task_tags",
    "update_tag",
]


class TagNotFoundError(Exception):
    """Raised when a tag is not visible to its requesting owner."""


class TagAlreadyExistsError(Exception):
    """Raised when an owner already has a tag with the requested name."""

    def __init__(self, name: str) -> None:
        super().__init__(f"a tag named {name!r} already exists")
        self.name = name


class TagNotAttachedError(Exception):
    """Raised when a tag is not attached to the given task."""


async def list_tags(
    session: AsyncSession,
    *,
    owner_id: UUID,
) -> list[Tag]:
    """List one owner's tags alphabetically."""

    statement = select(Tag).where(Tag.owner_id == owner_id).order_by(Tag.name.asc())
    return list((await session.scalars(statement)).all())


async def create_tag(
    session: AsyncSession,
    *,
    owner_id: UUID,
    data: TagCreate,
) -> Tag:
    """Create a tag owned by the authenticated user."""

    tag = Tag(owner_id=owner_id, name=data.name, color=data.color)
    session.add(tag)
    try:
        await session.flush()
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise TagAlreadyExistsError(data.name) from exc
    except Exception:
        await session.rollback()
        raise
    return tag


def _owner_tag_statement(owner_id: UUID, tag_id: UUID) -> Select[Tag]:
    return select(Tag).where(Tag.id == tag_id, Tag.owner_id == owner_id)


async def get_tag(
    session: AsyncSession,
    *,
    owner_id: UUID,
    tag_id: UUID,
) -> Tag:
    """Return one owner-visible tag without leaking other users' tags."""

    tag = cast(Tag | None, await session.scalar(_owner_tag_statement(owner_id, tag_id)))
    if tag is None:
        raise TagNotFoundError
    return tag


async def update_tag(
    session: AsyncSession,
    *,
    owner_id: UUID,
    tag_id: UUID,
    data: TagUpdate,
) -> Tag:
    """Rename or recolor one owner-visible tag."""

    changes = data.model_dump(exclude_unset=True)
    statement = (
        update(Tag)
        .where(Tag.id == tag_id, Tag.owner_id == owner_id)
        .values(**changes)
        .returning(Tag)
        .execution_options(synchronize_session=False)
    )
    try:
        tag = (await session.scalars(statement)).one_or_none()
        if tag is None:
            await session.rollback()
            raise TagNotFoundError
        await session.commit()
    except TagNotFoundError:
        raise
    except IntegrityError as exc:
        await session.rollback()
        raise TagAlreadyExistsError(str(changes.get("name", "requested"))) from exc
    except Exception:
        await session.rollback()
        raise
    return tag


async def delete_tag(
    session: AsyncSession,
    *,
    owner_id: UUID,
    tag_id: UUID,
) -> None:
    """Remove one owner-visible tag and every task attachment."""

    statement = (
        delete(Tag)
        .where(Tag.id == tag_id, Tag.owner_id == owner_id)
        .returning(Tag.id)
        .execution_options(synchronize_session=False)
    )
    try:
        deleted_id = (await session.scalars(statement)).one_or_none()
        if deleted_id is None:
            await session.rollback()
            raise TagNotFoundError
        await session.commit()
    except TagNotFoundError:
        raise
    except Exception:
        await session.rollback()
        raise


async def list_task_tags(
    session: AsyncSession,
    *,
    owner_id: UUID,
    task_id: UUID,
) -> list[Tag]:
    """List the tags attached to one owner-visible task."""

    await get_task_current_version(session, owner_id=owner_id, task_id=task_id)
    statement = (
        select(Tag)
        .join(task_tags, task_tags.c.tag_id == Tag.id)
        .join(Task, Task.id == task_tags.c.task_id)
        .where(task_tags.c.task_id == task_id, Task.owner_id == owner_id)
        .order_by(Tag.name.asc())
    )
    return list((await session.scalars(statement)).all())


async def attach_tag_to_task(
    session: AsyncSession,
    *,
    owner_id: UUID,
    task_id: UUID,
    tag_id: UUID,
    expected_version: int,
) -> tuple[Tag, int, bool]:
    """Attach one owner-visible tag to a task, advancing the task version.

    Attaching an already-attached tag is idempotent and keeps the version.
    """

    tag = await session.scalar(
        select(Tag).where(Tag.id == tag_id, Tag.owner_id == owner_id)
    )
    if tag is None:
        raise TagNotFoundError

    await get_task_current_version(session, owner_id=owner_id, task_id=task_id)

    already_attached = await session.scalar(
        select(task_tags.c.tag_id).where(
            task_tags.c.task_id == task_id,
            task_tags.c.tag_id == tag_id,
        )
    )
    if already_attached is not None:
        return tag, expected_version, False

    await session.execute(task_tags.insert().values(task_id=task_id, tag_id=tag_id))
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
    except IntegrityError as exc:
        await session.rollback()
        raise TagAlreadyExistsError(tag.name) from exc
    except Exception:
        await session.rollback()
        raise
    return tag, new_version, True


async def delete_task_tag(
    session: AsyncSession,
    *,
    owner_id: UUID,
    task_id: UUID,
    tag_id: UUID,
    expected_version: int,
) -> int:
    """Detach one tag from a task, advancing the task's optimistic version."""

    await get_task_current_version(session, owner_id=owner_id, task_id=task_id)

    statement = (
        delete(task_tags)
        .where(
            task_tags.c.task_id == task_id,
            task_tags.c.tag_id == tag_id,
        )
        .returning(task_tags.c.tag_id)
        .execution_options(synchronize_session=False)
    )
    try:
        detached_id = (await session.scalars(statement)).one_or_none()
        if detached_id is None:
            await session.rollback()
            raise TagNotAttachedError
        new_version = await bump_task_version(
            session,
            owner_id=owner_id,
            task_id=task_id,
            expected_version=expected_version,
        )
        await session.commit()
    except (TagNotAttachedError, TaskNotFoundError, TaskVersionConflictError):
        raise
    except Exception:
        await session.rollback()
        raise
    return new_version
