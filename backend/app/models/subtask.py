from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    String,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.task import Task


class Subtask(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One checklist entry attached to an owner's task."""

    __tablename__ = "subtasks"
    __table_args__ = (
        CheckConstraint("title = btrim(title)", name="trimmed_title"),
        CheckConstraint(
            "char_length(title) BETWEEN 1 AND 200",
            name="title_length",
        ),
        CheckConstraint("position >= 0", name="nonnegative_position"),
        Index("ix_subtasks_task_id_position", "task_id", "position"),
    )

    task_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("tasks.id", ondelete="CASCADE"),
        nullable=False,
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    position: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    is_done: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )

    task: Mapped[Task] = relationship(back_populates="subtasks", lazy="raise", passive_deletes=True)

    __mapper_args__ = {"eager_defaults": True}  # noqa: RUF012
