"""
Alembic environment — async SQLAlchemy configuration.

Uses `run_async_migrations` so Alembic runs over the same async engine
as the application.  The DATABASE_URL is read from `app.core.config`
so it always matches the app's runtime configuration.
"""

from __future__ import annotations

import asyncio
from logging.config import fileConfig

from sqlalchemy.ext.asyncio import create_async_engine

from alembic import context
from app.core.config import settings
from app.db.base import Base
from app.models import audit_log as _audit_log_models  # noqa: F401
from app.models import case_study as _case_study_models  # noqa: F401

# Import all models so Alembic can detect table changes
from app.models import contact as _contact_models  # noqa: F401
from app.models import newsletter as _newsletter_models  # noqa: F401
from app.models import page_view as _page_view_models  # noqa: F401
from app.models import resume as _resume_models  # noqa: F401

# Alembic Config object (provides access to .ini values)
config = context.config

# Set up logging from the alembic.ini [loggers] section
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Metadata for autogenerate support
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode (no live DB connection)."""
    context.configure(
        url=settings.database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    """Run migrations in 'online' mode with an async engine."""
    engine = create_async_engine(settings.database_url, echo=False)
    async with engine.connect() as connection:
        await connection.run_sync(
            lambda sync_conn: context.configure(
                connection=sync_conn,
                target_metadata=target_metadata,
                compare_type=True,
            )
        )
        async with connection.begin():
            await connection.run_sync(lambda _: context.run_migrations())

    await engine.dispose()


def run_migrations_online() -> None:
    # Integration tests supply a connection scoped to a disposable PostgreSQL schema.
    connection = config.attributes.get("connection")
    if connection is not None:
        context.configure(connection=connection, target_metadata=target_metadata, compare_type=True)
        with context.begin_transaction():
            context.run_migrations()
        return
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
