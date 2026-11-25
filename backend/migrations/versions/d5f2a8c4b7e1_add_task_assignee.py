"""add task assignee for sharing

Revision ID: d5f2a8c4b7e1
Revises: b1e4c7d2a9f3
Create Date: 2026-11-25 10:05:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# Revision identifiers, used by Alembic.
revision: str = "d5f2a8c4b7e1"
down_revision: str | Sequence[str] | None = "b1e4c7d2a9f3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add the nullable task assignee column, FK, and lookup index."""
    op.add_column(
        "tasks",
        sa.Column("assignee_id", sa.Uuid(), nullable=True),
    )
    op.create_foreign_key(
        "fk_tasks_assignee_id_users",
        "tasks",
        "users",
        ["assignee_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        "ix_tasks_assignee_updated_at",
        "tasks",
        ["assignee_id", "updated_at"],
        postgresql_where=sa.text("assignee_id IS NOT NULL"),
    )


def downgrade() -> None:
    """Remove the assignee sharing column and its index."""
    op.drop_index(
        "ix_tasks_assignee_updated_at",
        table_name="tasks",
        postgresql_where=sa.text("assignee_id IS NOT NULL"),
    )
    op.drop_constraint("fk_tasks_assignee_id_users", "tasks", type_="foreignkey")
    op.drop_column("tasks", "assignee_id")
