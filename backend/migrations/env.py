"""Alembic environment for asynchronous PostgreSQL migrations."""

import asyncio
from logging.config import fileConfig
from pathlib import Path

import app.models  # noqa: F401  # Register all mapped models with Base.metadata.
from alembic import context
from app.db.base import Base
from sqlalchemy import URL, Connection, make_url, pool
from sqlalchemy.ext.asyncio import async_engine_from_config

from app.core.config import Settings

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata
BACKEND_DIR = Path(__file__).resolve().parents[1]


def get_database_url() -> URL:
    """Load and normalize the migration URL without placing secrets in Alembic config."""
    settings = Settings(_env_file=BACKEND_DIR / ".env")
    database_url = make_url(settings.database_url)

    # The application accepts a plain PostgreSQL URL for deployment-provider
    # compatibility, while Alembic's online runner always needs an async driver.
    if database_url.drivername == "postgresql":
        database_url = database_url.set(drivername="postgresql+asyncpg")

    return database_url


def configure_context(**kwargs: object) -> None:
    """Apply migration comparison defaults consistently in both run modes."""
    context.configure(
        target_metadata=target_metadata,
        compare_type=True,
        compare_server_default=True,
        **kwargs,
    )


def run_migrations_offline() -> None:
    """Generate SQL without opening a database connection."""
    configure_context(
        url=get_database_url(),
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    """Run migrations on the synchronous facade of an async connection."""
    configure_context(connection=connection)

    with context.begin_transaction():
        context.run_migrations()


async def run_migrations_online() -> None:
    """Run migrations using SQLAlchemy's async engine."""
    configuration = config.get_section(config.config_ini_section) or {}

    # Inject the URL directly into the options mapping. This avoids ConfigParser
    # interpolation of percent-encoded credentials and never writes secrets back
    # to alembic.ini.
    configuration["sqlalchemy.url"] = get_database_url()
    connectable = async_engine_from_config(
        configuration,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    try:
        async with connectable.connect() as connection:
            await connection.run_sync(do_run_migrations)
    finally:
        await connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_migrations_online())
