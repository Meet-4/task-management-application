from collections.abc import Iterator
from typing import cast

import pytest
from sqlalchemy import (
    CheckConstraint,
    DateTime,
    DefaultClause,
    Enum,
    ForeignKeyConstraint,
    Index,
    LargeBinary,
    Table,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import TSVECTOR
from sqlalchemy.orm import configure_mappers

from app.db.base import Base
from app.models import (
    AuthSession,
    PasswordResetToken,
    Task,
    TaskPriority,
    TaskRecurrence,
    TaskStatus,
    User,
)


@pytest.fixture(autouse=True)
def configured_mappers() -> Iterator[None]:
    """Fail model tests immediately when any relationship cannot be configured."""
    configure_mappers()
    yield


def test_all_models_are_registered_on_shared_metadata() -> None:
    assert set(Base.metadata.tables) == {
        "auth_sessions",
        "password_reset_tokens",
        "tasks",
        "users",
    }
    assert User.metadata is Base.metadata
    assert Task.metadata is Base.metadata
    assert AuthSession.metadata is Base.metadata
    assert PasswordResetToken.metadata is Base.metadata


def test_every_table_uses_uuid_primary_key_and_timezone_timestamps() -> None:
    for table in Base.metadata.sorted_tables:
        assert [column.name for column in table.primary_key.columns] == ["id"]
        assert table.c.id.type.python_type is not str
        id_default = table.c.id.server_default
        assert isinstance(id_default, DefaultClause)
        assert str(id_default.arg) == "gen_random_uuid()"
        created_at_type = table.c.created_at.type
        updated_at_type = table.c.updated_at.type
        assert isinstance(created_at_type, DateTime)
        assert isinstance(updated_at_type, DateTime)
        assert created_at_type.timezone is True
        assert updated_at_type.timezone is True


def test_user_identity_constraints_are_database_enforced() -> None:
    constraints = cast(Table, User.__table__).constraints
    check_names = {
        constraint.name for constraint in constraints if isinstance(constraint, CheckConstraint)
    }

    assert any(
        isinstance(constraint, UniqueConstraint) and tuple(constraint.columns.keys()) == ("email",)
        for constraint in constraints
    )
    assert {
        "ck_users_normalized_email",
        "ck_users_email_length",
        "ck_users_trimmed_display_name",
        "ck_users_display_name_length",
        "ck_users_failed_login_attempts_nonnegative",
    }.issubset(check_names)
    assert User.__table__.c.failed_login_attempts.nullable is False
    assert str(User.__table__.c.failed_login_attempts.server_default.arg) == "0"
    assert isinstance(User.__table__.c.locked_until.type, DateTime)
    assert User.__table__.c.locked_until.type.timezone is True


def test_task_ownership_enums_and_versioning_are_configured() -> None:
    owner_fk = next(iter(Task.__table__.c.owner_id.foreign_keys))
    status_type = Task.__table__.c.status.type
    priority_type = Task.__table__.c.priority.type
    recurrence_type = Task.__table__.c.recurrence.type

    assert owner_fk.target_fullname == "users.id"
    assert owner_fk.ondelete == "CASCADE"
    assert isinstance(status_type, Enum)
    assert status_type.name == "task_status"
    assert status_type.enums == [status.value for status in TaskStatus]
    assert isinstance(priority_type, Enum)
    assert priority_type.name == "task_priority"
    assert priority_type.enums == [priority.value for priority in TaskPriority]
    assert isinstance(recurrence_type, Enum)
    assert recurrence_type.name == "task_recurrence"
    assert recurrence_type.enums == [value.value for value in TaskRecurrence]
    assert Task.__table__.c.recurrence.nullable is False
    assert str(Task.__table__.c.recurrence.server_default.arg) == "'none'::task_recurrence"
    assert Task.__mapper__.version_id_col is Task.__table__.c.version


def test_task_query_indexes_are_owner_scoped() -> None:
    task_table = cast(Table, Task.__table__)
    indexes = {index.name: tuple(index.columns.keys()) for index in task_table.indexes}

    assert any(columns[:2] == ("owner_id", "status") for columns in indexes.values())
    assert ("owner_id", "due_at") in indexes.values()
    assert ("owner_id", "updated_at") in indexes.values()
    due_index = next(index for index in task_table.indexes if index.name == "ix_tasks_owner_due_at")
    assert due_index.dialect_options["postgresql"]["where"] is not None


def test_task_search_vector_is_stored_and_gin_indexed() -> None:
    task_table = cast(Table, Task.__table__)
    search_column = task_table.c.search_vector
    search_index = next(
        index for index in task_table.indexes if index.name == "ix_tasks_search_vector"
    )

    assert isinstance(search_column.type, TSVECTOR)
    assert search_column.nullable is False
    assert search_column.computed is not None
    assert search_column.computed.persisted is True
    expression = str(search_column.computed.sqltext)
    assert "setweight(to_tsvector('english'::regconfig" in expression
    assert "coalesce(title, '')" in expression
    assert "coalesce(description, '')" in expression
    assert tuple(search_index.columns.keys()) == ("search_vector",)
    assert search_index.dialect_options["postgresql"]["using"] == "gin"


def test_auth_sessions_support_cascade_and_single_use_rotation() -> None:
    auth_session_table = cast(Table, AuthSession.__table__)
    foreign_keys = {
        tuple(constraint.columns.keys()): constraint
        for constraint in auth_session_table.constraints
        if isinstance(constraint, ForeignKeyConstraint)
    }
    user_fk = foreign_keys[("user_id",)]
    self_fk = next(
        constraint for columns, constraint in foreign_keys.items() if columns != ("user_id",)
    )

    assert user_fk.referred_table is User.__table__
    assert user_fk.ondelete == "CASCADE"
    assert self_fk.referred_table is AuthSession.__table__
    assert self_fk.ondelete == "SET NULL"
    assert isinstance(auth_session_table.c.token_hash.type, LargeBinary)
    assert auth_session_table.c.token_hash.type.length == 32
    assert any(
        isinstance(constraint, UniqueConstraint)
        and any("token_hash" in column.name for column in constraint.columns)
        for constraint in auth_session_table.constraints
    )
    check_names = {
        constraint.name
        for constraint in auth_session_table.constraints
        if isinstance(constraint, CheckConstraint)
    }
    assert {
        "ck_auth_sessions_token_hash_length",
        "ck_auth_sessions_revocation_fields_match",
        "ck_auth_sessions_valid_revocation_reason",
    }.issubset(check_names)
    assert any(
        isinstance(constraint, UniqueConstraint)
        and tuple(constraint.columns.keys()) == tuple(self_fk.columns.keys())
        for constraint in auth_session_table.constraints
    )


def test_password_reset_tokens_store_only_digests_and_expiry_state() -> None:
    reset_table = cast(Table, PasswordResetToken.__table__)
    user_fk = next(
        constraint
        for constraint in reset_table.constraints
        if isinstance(constraint, ForeignKeyConstraint)
    )
    check_names = {
        constraint.name
        for constraint in reset_table.constraints
        if isinstance(constraint, CheckConstraint)
    }

    assert user_fk.referred_table is User.__table__
    assert user_fk.ondelete == "CASCADE"
    assert isinstance(reset_table.c.token_hash.type, LargeBinary)
    assert reset_table.c.token_hash.type.length == 32
    assert any(
        isinstance(constraint, UniqueConstraint)
        and tuple(constraint.columns.keys()) == ("token_hash",)
        for constraint in reset_table.constraints
    )
    assert {
        "ck_password_reset_tokens_token_hash_length",
        "ck_password_reset_tokens_expiration_after_creation",
        "ck_password_reset_tokens_use_after_creation",
    }.issubset(check_names)
    active_index = next(
        index
        for index in reset_table.indexes
        if index.name == "ix_password_reset_tokens_user_active"
    )
    assert tuple(active_index.columns.keys()) == ("user_id", "expires_at")
    assert active_index.dialect_options["postgresql"]["where"] is not None


def test_relationships_prevent_implicit_async_lazy_loading() -> None:
    assert User.tasks.property.lazy == "raise"
    assert User.auth_sessions.property.lazy == "raise"
    assert User.password_reset_tokens.property.lazy == "raise"
    assert Task.owner.property.lazy == "raise"
    assert AuthSession.user.property.lazy == "raise"
    assert PasswordResetToken.user.property.lazy == "raise"


def test_metadata_names_every_constraint_and_index() -> None:
    for table in Base.metadata.sorted_tables:
        assert all(constraint.name for constraint in table.constraints)
        assert all(isinstance(index, Index) and index.name for index in table.indexes)
