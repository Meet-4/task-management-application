from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Computed,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.models.enums import TaskPriority, TaskRecurrence, TaskStatus, enum_values

if TYPE_CHECKING:
    from app.models.subtask import Subtask
    from app.models.tag import Tag
    from app.models.user import User


class Task(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "tasks"
    __table_args__ = (
        CheckConstraint("title = btrim(title)", name="trimmed_title"),
        CheckConstraint(
            "char_length(title) BETWEEN 1 AND 200",
            name="title_length",
        ),
        CheckConstraint(
            "description IS NULL OR char_length(description) <= 10000",
            name="description_length",
        ),
        CheckConstraint("version >= 1", name="positive_version"),
        Index("ix_tasks_owner_status_updated_at", "owner_id", "status", "updated_at"),
        Index(
            "ix_tasks_owner_due_at",
            "owner_id",
            "due_at",
            postgresql_where=text("due_at IS NOT NULL"),
        ),
        Index("ix_tasks_owner_updated_at", "owner_id", "updated_at"),
        Index(
            "ix_tasks_assignee_updated_at",
            "assignee_id",
            "updated_at",
            postgresql_where=text("assignee_id IS NOT NULL"),
        ),
        Index("ix_tasks_search_vector", "search_vector", postgresql_using="gin"),
    )

    owner_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    assignee_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[TaskStatus] = mapped_column(
        Enum(
            TaskStatus,
            name="task_status",
            values_callable=enum_values,
            validate_strings=True,
        ),
        nullable=False,
        default=TaskStatus.TODO,
        server_default=text("'todo'::task_status"),
    )
    priority: Mapped[TaskPriority] = mapped_column(
        Enum(
            TaskPriority,
            name="task_priority",
            values_callable=enum_values,
            validate_strings=True,
        ),
        nullable=False,
        default=TaskPriority.MEDIUM,
        server_default=text("'medium'::task_priority"),
    )
    recurrence: Mapped[TaskRecurrence] = mapped_column(
        Enum(
            TaskRecurrence,
            name="task_recurrence",
            values_callable=enum_values,
            validate_strings=True,
        ),
        nullable=False,
        default=TaskRecurrence.NONE,
        server_default=text("'none'::task_recurrence"),
    )
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    remind_me: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default=text("1"),
    )
    search_vector: Mapped[str] = mapped_column(
        TSVECTOR,
        Computed(
            "setweight(to_tsvector('english'::regconfig, coalesce(title, '')), 'A') || "
            "setweight(to_tsvector('english'::regconfig, coalesce(description, '')), 'B')",
            persisted=True,
        ),
        nullable=False,
    )

    owner: Mapped[User] = relationship(
        back_populates="tasks",
        foreign_keys="Task.owner_id",
        lazy="raise",
    )
    assignee: Mapped[User | None] = relationship(
        back_populates="assigned_tasks",
        foreign_keys="Task.assignee_id",
        lazy="raise",
    )
    subtasks: Mapped[list[Subtask]] = relationship(
        back_populates="task",
        cascade="all, delete-orphan",
        order_by="Subtask.position",
        passive_deletes=True,
        lazy="raise",
    )
    tags: Mapped[list[Tag]] = relationship(
        secondary="task_tags",
        back_populates="tasks",
        lazy="raise",
    )

    __mapper_args__ = {  # noqa: RUF012
        "eager_defaults": True,
        "version_id_col": version,
    }
