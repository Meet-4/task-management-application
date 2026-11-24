"""add soft delete and task reminders

Revision ID: c4a8e1f7b3d2
Revises: 7c91a4d2e6f8
Create Date: 2026-11-24 10:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# Revision identifiers, used by Alembic.
revision: str = "c4a8e1f7b3d2"
down_revision: str | Sequence[str] | None = "7c91a4d2e6f8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add soft-delete timestamps and the per-task reminder opt-in."""
    op.add_column(
        "tasks",
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "tasks",
        sa.Column(
            "remind_me",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )


def downgrade() -> None:
    """Remove the reminder opt-in and soft-delete timestamps."""
    op.drop_column("tasks", "remind_me")
    op.drop_column("tasks", "deleted_at")
