import asyncio
import os
from collections.abc import Iterable
from pathlib import Path
from typing import TypedDict, cast

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, inspect, make_url, text
from sqlalchemy.ext.asyncio import create_async_engine

TEST_DATABASE_ENV = "TASK_API_TEST_DATABASE_URL"
BACKEND_DIR = Path(__file__).resolve().parents[2]
APPLICATION_TABLES = {"auth_sessions", "password_reset_tokens", "tasks", "users"}
APPLICATION_ENUMS = {"task_priority", "task_recurrence", "task_status"}
UPDATED_AT_TRIGGERS = {
    "trg_auth_sessions_set_updated_at",
    "trg_password_reset_tokens_set_updated_at",
    "trg_tasks_set_updated_at",
    "trg_users_set_updated_at",
}


class SchemaSnapshot(TypedDict):
    tables: set[str]
    enums: set[str]
    triggers: set[str]
    functions: set[str]
    task_indexes: set[tuple[str, ...]]
    task_search_generation: str | None
    task_search_index_definition: str | None
    task_owner_delete_rule: str | None
    task_assignee_delete_rule: str | None
    session_user_delete_rule: str | None
    reset_user_delete_rule: str | None


def _require_test_database_url() -> str:
    database_url = os.getenv(TEST_DATABASE_ENV)
    if database_url is None:
        pytest.skip(f"set {TEST_DATABASE_ENV} to run PostgreSQL migration tests")

    parsed_url = make_url(database_url)
    database_name = parsed_url.database or ""
    if parsed_url.get_backend_name() != "postgresql":
        pytest.fail(f"{TEST_DATABASE_ENV} must use PostgreSQL")
    if not database_name.endswith("_test"):
        pytest.fail(f"{TEST_DATABASE_ENV} database name must end with '_test'")

    return database_url


def _alembic_config() -> Config:
    return Config(str(BACKEND_DIR / "alembic.ini"))


def _query_names(connection: Connection, statement: str) -> set[str]:
    values = cast(Iterable[str], connection.execute(text(statement)).scalars())
    return set(values)


def _inspect_schema_artifacts(
    connection: Connection,
) -> tuple[set[str], set[str], set[str], set[str]]:
    inspector = inspect(connection)
    enums = _query_names(
        connection,
        """
        SELECT pg_type.typname
        FROM pg_catalog.pg_type
        JOIN pg_catalog.pg_namespace
          ON pg_namespace.oid = pg_type.typnamespace
        WHERE pg_namespace.nspname = 'public'
          AND pg_type.typtype = 'e'
        """,
    )
    triggers = _query_names(
        connection,
        """
        SELECT trigger_name
        FROM information_schema.triggers
        WHERE trigger_schema = 'public'
        """,
    )
    functions = _query_names(
        connection,
        """
        SELECT routine_name
        FROM information_schema.routines
        WHERE routine_schema = 'public'
        """,
    )
    return set(inspector.get_table_names()), enums, triggers, functions


def _inspect_schema(connection: Connection) -> SchemaSnapshot:
    inspector = inspect(connection)
    tables, enums, triggers, functions = _inspect_schema_artifacts(connection)
    task_indexes = {
        tuple(column for column in index["column_names"] if column is not None)
        for index in inspector.get_indexes("tasks")
        if index["column_names"] is not None
    }
    task_search_generation = connection.scalar(
        text(
            """
            SELECT is_generated || ':' || generation_expression
            FROM information_schema.columns
            WHERE table_schema = 'public'
              AND table_name = 'tasks'
              AND column_name = 'search_vector'
            """
        )
    )
    task_search_index_definition = connection.scalar(
        text(
            """
            SELECT indexdef
            FROM pg_catalog.pg_indexes
            WHERE schemaname = 'public'
              AND tablename = 'tasks'
              AND indexname = 'ix_tasks_search_vector'
            """
        )
    )

    task_owner_fk = next(
        foreign_key
        for foreign_key in inspector.get_foreign_keys("tasks")
        if foreign_key["constrained_columns"] == ["owner_id"]
    )
    task_assignee_fk = next(
        foreign_key
        for foreign_key in inspector.get_foreign_keys("tasks")
        if foreign_key["constrained_columns"] == ["assignee_id"]
    )
    session_user_fk = next(
        foreign_key
        for foreign_key in inspector.get_foreign_keys("auth_sessions")
        if foreign_key["constrained_columns"] == ["user_id"]
    )
    reset_user_fk = next(
        foreign_key
        for foreign_key in inspector.get_foreign_keys("password_reset_tokens")
        if foreign_key["constrained_columns"] == ["user_id"]
    )

    return {
        "tables": tables,
        "enums": enums,
        "triggers": triggers,
        "functions": functions,
        "task_indexes": task_indexes,
        "task_search_generation": task_search_generation,
        "task_search_index_definition": task_search_index_definition,
        "task_owner_delete_rule": task_owner_fk["options"].get("ondelete"),
        "task_assignee_delete_rule": task_assignee_fk["options"].get("ondelete"),
        "session_user_delete_rule": session_user_fk["options"].get("ondelete"),
        "reset_user_delete_rule": reset_user_fk["options"].get("ondelete"),
    }


async def _schema_snapshot(database_url: str) -> SchemaSnapshot:
    engine = create_async_engine(database_url)
    try:
        async with engine.connect() as connection:
            return await connection.run_sync(_inspect_schema)
    finally:
        await engine.dispose()


async def _schema_artifacts(database_url: str) -> tuple[set[str], set[str], set[str], set[str]]:
    engine = create_async_engine(database_url)
    try:
        async with engine.connect() as connection:
            return await connection.run_sync(_inspect_schema_artifacts)
    finally:
        await engine.dispose()


async def _exercise_database_contract(database_url: str) -> None:
    engine = create_async_engine(database_url)
    token_hash = bytes(range(32))
    try:
        async with engine.begin() as connection:
            user = (
                (
                    await connection.execute(
                        text(
                            """
                        INSERT INTO users (email, display_name, password_hash)
                        VALUES (:email, :display_name, :password_hash)
                        RETURNING id, created_at, updated_at
                        """
                        ),
                        {
                            "email": "database-contract@example.com",
                            "display_name": "Database Contract",
                            "password_hash": "test-password-hash-value-that-is-long-enough",
                        },
                    )
                )
                .mappings()
                .one()
            )

            task = (
                (
                    await connection.execute(
                        text(
                            """
                        INSERT INTO tasks (owner_id, title)
                        VALUES (:owner_id, :title)
                        RETURNING id, status::text AS status,
                                  priority::text AS priority, version
                        """
                        ),
                        {"owner_id": user["id"], "title": "Verify database contract"},
                    )
                )
                .mappings()
                .one()
            )
            session = (
                (
                    await connection.execute(
                        text(
                            """
                        INSERT INTO auth_sessions (user_id, token_hash, expires_at)
                        VALUES (:user_id, :token_hash, CURRENT_TIMESTAMP + INTERVAL '1 day')
                        RETURNING id, family_id
                        """
                        ),
                        {"user_id": user["id"], "token_hash": token_hash},
                    )
                )
                .mappings()
                .one()
            )
            reset_token = (
                (
                    await connection.execute(
                        text(
                            """
                        INSERT INTO password_reset_tokens (user_id, token_hash, expires_at)
                        VALUES (
                            :user_id,
                            :token_hash,
                            CURRENT_TIMESTAMP + INTERVAL '30 minutes'
                        )
                        RETURNING id
                        """
                        ),
                        {
                            "user_id": user["id"],
                            "token_hash": bytes(reversed(range(32))),
                        },
                    )
                )
                .mappings()
                .one()
            )

            await connection.execute(text("SELECT pg_sleep(0.01)"))
            updated_at = await connection.scalar(
                text(
                    """
                    UPDATE users
                    SET display_name = :display_name
                    WHERE id = :user_id
                    RETURNING updated_at
                    """
                ),
                {"display_name": "Updated Contract", "user_id": user["id"]},
            )

            assert task["id"] is not None
            assert task["status"] == "todo"
            assert task["priority"] == "medium"
            assert task["version"] == 1
            initial_search_match = await connection.scalar(
                text(
                    """
                    SELECT search_vector @@ websearch_to_tsquery('english', 'database contract')
                    FROM tasks
                    WHERE id = :task_id
                    """
                ),
                {"task_id": task["id"]},
            )
            updated_search_match = await connection.scalar(
                text(
                    """
                    UPDATE tasks
                    SET title = 'Ship searchable release',
                        description = 'Generated documents update automatically'
                    WHERE id = :task_id
                    RETURNING search_vector @@ websearch_to_tsquery('english', 'searchable release')
                    """
                ),
                {"task_id": task["id"]},
            )
            assert initial_search_match is True
            assert updated_search_match is True
            assert session["id"] is not None
            assert session["family_id"] is not None
            assert reset_token["id"] is not None
            assert updated_at is not None
            assert updated_at > user["updated_at"]

            await connection.execute(
                text("DELETE FROM users WHERE id = :user_id"),
                {"user_id": user["id"]},
            )
            task_count = await connection.scalar(
                text("SELECT count(*) FROM tasks WHERE owner_id = :user_id"),
                {"user_id": user["id"]},
            )
            session_count = await connection.scalar(
                text("SELECT count(*) FROM auth_sessions WHERE user_id = :user_id"),
                {"user_id": user["id"]},
            )
            reset_count = await connection.scalar(
                text("SELECT count(*) FROM password_reset_tokens WHERE user_id = :user_id"),
                {"user_id": user["id"]},
            )
            assert task_count == 0
            assert session_count == 0
            assert reset_count == 0
    finally:
        await engine.dispose()


@pytest.mark.integration
def test_initial_migration_round_trip(monkeypatch: pytest.MonkeyPatch) -> None:
    database_url = _require_test_database_url()
    monkeypatch.setenv("TASK_API_DATABASE_URL", database_url)
    config = _alembic_config()

    # This test is intentionally destructive only after the URL guard proves it
    # targets a dedicated database whose name ends in `_test`.
    command.downgrade(config, "base")
    try:
        command.upgrade(config, "head")

        snapshot = asyncio.run(_schema_snapshot(database_url))
        assert APPLICATION_TABLES.issubset(snapshot["tables"])
        assert APPLICATION_ENUMS.issubset(snapshot["enums"])
        assert UPDATED_AT_TRIGGERS.issubset(snapshot["triggers"])
        assert "set_row_updated_at" in snapshot["functions"]
        assert any(columns[:2] == ("owner_id", "status") for columns in snapshot["task_indexes"])
        assert ("owner_id", "due_at") in snapshot["task_indexes"]
        assert ("owner_id", "updated_at") in snapshot["task_indexes"]
        assert ("assignee_id", "updated_at") in snapshot["task_indexes"]
        assert ("search_vector",) in snapshot["task_indexes"]
        assert snapshot["task_search_generation"] is not None
        assert snapshot["task_search_generation"].startswith("ALWAYS:")
        assert "setweight(to_tsvector" in snapshot["task_search_generation"]
        assert snapshot["task_search_index_definition"] is not None
        assert "USING gin (search_vector)" in snapshot["task_search_index_definition"]
        assert snapshot["task_owner_delete_rule"] == "CASCADE"
        assert snapshot["task_assignee_delete_rule"] == "SET NULL"
        assert snapshot["session_user_delete_rule"] == "CASCADE"
        assert snapshot["reset_user_delete_rule"] == "CASCADE"

        command.downgrade(config, "base")
        tables, enums, triggers, functions = asyncio.run(_schema_artifacts(database_url))
        assert APPLICATION_TABLES.isdisjoint(tables)
        assert APPLICATION_ENUMS.isdisjoint(enums)
        assert UPDATED_AT_TRIGGERS.isdisjoint(triggers)
        assert "set_row_updated_at" not in functions
    finally:
        # Leave the dedicated test database ready for subsequent integration tests.
        command.upgrade(config, "head")


@pytest.mark.integration
def test_database_defaults_timestamp_trigger_and_user_cascade(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    database_url = _require_test_database_url()
    monkeypatch.setenv("TASK_API_DATABASE_URL", database_url)
    command.upgrade(_alembic_config(), "head")

    asyncio.run(_exercise_database_contract(database_url))
