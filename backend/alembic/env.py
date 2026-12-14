"""Async Alembic environment.

The database URL comes from the application settings (``DATABASE_URL``), never from
``alembic.ini``. Tests may pass a URL through ``config.attributes["database_url"]``. Migrations
run only when this command is run explicitly (``uv run alembic upgrade head``). The application
never runs them at startup.
"""

import asyncio

from sqlalchemy.engine import Connection

from alembic import context
from app.core.config import ConfigurationError, load_settings
from app.db.engine import build_engine
from app.db.models import Base

config = context.config
target_metadata = Base.metadata


def _settings_and_url():
    settings = config.attributes.get("settings")  # tests inject explicit settings
    if settings is None:
        try:
            settings = load_settings()
        except ConfigurationError as exc:
            raise SystemExit(f"Alembic cannot load the settings: {exc}") from None
    url = config.attributes.get("database_url")
    if url is None:
        if settings.database_url is None:
            raise SystemExit(
                "DATABASE_URL is not set. Alembic needs it (see docs/database-setup.md)."
            )
        url = settings.database_url.get_secret_value()
    return settings, url


def run_migrations_offline() -> None:
    _, url = _settings_and_url()
    context.configure(url=url, target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def _do_run(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    settings, url = _settings_and_url()
    engine = build_engine(settings, url=url, null_pool=True)
    try:
        async with engine.connect() as connection:
            await connection.run_sync(_do_run)
    finally:
        await engine.dispose()


def run_migrations_online() -> None:
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
