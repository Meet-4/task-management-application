from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    String,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.models.task_tag import task_tags

if TYPE_CHECKING:
    from app.models.task import Task
    from app.models.user import User


class Tag(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A colored label an owner can attach to any of their tasks."""

    __tablename__ = "tags"
    __table_args__ = (
        UniqueConstraint("owner_id", "name", name="uq_tags_owner_id_name"),
        CheckConstraint("name = btrim(name)", name="trimmed_name"),
        CheckConstraint("char_length(name) BETWEEN 1 AND 50", name="name_length"),
        CheckConstraint("color ~ '^#[0-9a-f]{6}$'", name="lowercase_hex_color"),
    )

    owner_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(50), nullable=False)
    color: Mapped[str] = mapped_column(
        String(7),
        nullable=False,
        default="#64748b",
        server_default=text("'#64748b'"),
    )

    owner: Mapped[User] = relationship(back_populates="tags", lazy="raise", passive_deletes=True)
    tasks: Mapped[list[Task]] = relationship(
        secondary=task_tags,
        back_populates="tags",
        lazy="raise",
        passive_deletes=True,
    )

    __mapper_args__ = {"eager_defaults": True}  # noqa: RUF012
