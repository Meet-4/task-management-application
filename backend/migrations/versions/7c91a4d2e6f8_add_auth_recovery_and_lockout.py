"""add auth recovery and lockout

Revision ID: 7c91a4d2e6f8
Revises: 3f6c8b2e9d41
Create Date: 2026-11-23 10:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "7c91a4d2e6f8"
down_revision: str | Sequence[str] | None = "3f6c8b2e9d41"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add persistent login lockouts and single-use password reset tokens."""
    op.add_column(
        "users",
        sa.Column("failed_login_attempts", sa.Integer(), server_default="0", nullable=False),
    )
    op.add_column("users", sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True))
    op.create_check_constraint(
        op.f("ck_users_failed_login_attempts_nonnegative"),
        "users",
        "failed_login_attempts >= 0",
    )

    op.create_table(
        "password_reset_tokens",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.LargeBinary(length=32), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "expires_at > created_at",
            name=op.f("ck_password_reset_tokens_expiration_after_creation"),
        ),
        sa.CheckConstraint(
            "octet_length(token_hash) = 32",
            name=op.f("ck_password_reset_tokens_token_hash_length"),
        ),
        sa.CheckConstraint(
            "used_at IS NULL OR used_at >= created_at",
            name=op.f("ck_password_reset_tokens_use_after_creation"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_password_reset_tokens_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_password_reset_tokens")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_password_reset_tokens_token_hash")),
    )
    op.create_index(
        "ix_password_reset_tokens_expires_at",
        "password_reset_tokens",
        ["expires_at"],
        unique=False,
    )
    op.create_index(
        "ix_password_reset_tokens_user_active",
        "password_reset_tokens",
        ["user_id", "expires_at"],
        unique=False,
        postgresql_where=sa.text("used_at IS NULL"),
    )
    op.execute(
        """
        CREATE TRIGGER trg_password_reset_tokens_set_updated_at
        BEFORE UPDATE ON password_reset_tokens
        FOR EACH ROW
        EXECUTE FUNCTION set_row_updated_at()
        """
    )


def downgrade() -> None:
    """Remove password recovery storage and login lockout state."""
    op.execute(
        "DROP TRIGGER trg_password_reset_tokens_set_updated_at ON password_reset_tokens"
    )
    op.drop_index(
        "ix_password_reset_tokens_user_active",
        table_name="password_reset_tokens",
        postgresql_where=sa.text("used_at IS NULL"),
    )
    op.drop_index("ix_password_reset_tokens_expires_at", table_name="password_reset_tokens")
    op.drop_table("password_reset_tokens")
    op.drop_constraint(
        op.f("ck_users_failed_login_attempts_nonnegative"),
        "users",
        type_="check",
    )
    op.drop_column("users", "locked_until")
    op.drop_column("users", "failed_login_attempts")
