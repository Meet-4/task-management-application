"""add task recurrence

Revision ID: b8f4d6a2c31e
Revises: 7c91a4d2e6f8
Create Date: 2026-11-24 10:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# Revision identifiers, used by Alembic.
revision: str = "b8f4d6a2c31e"
down_revision: str | Sequence[str] | None = "c4a8e1f7b3d2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TASK_RECURRENCE_ENUM = postgresql.ENUM(
    "none",
    "daily",
    "weekly",
    "monthly",
    name="task_recurrence",
    create_type=False,
)


def upgrade() -> None:
    """Add the recurrence cadence used to regenerate completed tasks."""
    op.execute("CREATE TYPE task_recurrence AS ENUM ('none', 'daily', 'weekly', 'monthly')")
    op.add_column(
        "tasks",
        sa.Column(
            "recurrence",
            TASK_RECURRENCE_ENUM,
            server_default=sa.text("'none'::task_recurrence"),
            nullable=False,
        ),
    )


def downgrade() -> None:
    """Remove the recurrence cadence column and its enum type."""
    op.drop_column("tasks", "recurrence")
    op.execute("DROP TYPE task_recurrence")
