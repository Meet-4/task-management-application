from __future__ import annotations

from sqlalchemy import Column, ForeignKey, Index, Table, Uuid

from app.db.base import Base

task_tags = Table(
    "task_tags",
    Base.metadata,
    Column(
        "task_id",
        Uuid(as_uuid=True),
        ForeignKey("tasks.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "tag_id",
        Uuid(as_uuid=True),
        ForeignKey("tags.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Index("ix_task_tags_tag_id", "tag_id"),
)
