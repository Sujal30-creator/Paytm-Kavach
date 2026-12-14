"""Async SQLAlchemy engine and session factory.

Connections are lazy: creating the engine opens nothing, so a database that is down at startup
does not stop the application. The URL and credentials are never logged. Nothing is sent as a
connection startup parameter (no ``server_settings``), because shared poolers such as Supabase's
Session Pooler can reject unknown startup parameters. Timestamps are stored as ``timestamptz``,
so the session time zone does not matter.

TLS: ``DB_SSL_MODE=require`` passes the asyncpg ``ssl="require"`` argument. Verified against
asyncpg 0.32: it encrypts the connection and refuses to fall back to plain text, but it does not
verify the server certificate (the same as libpq ``sslmode=require``). ``disable`` passes
``ssl=False`` and is accepted by settings only for local and test environments.
"""

from typing import Any

from sqlalchemy.engine import URL, make_url
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import Settings


def ssl_argument(mode: str) -> str | bool:
    """Map ``DB_SSL_MODE`` to the asyncpg ``ssl`` connect argument."""
    if mode == "require":
        return "require"
    if mode == "disable":
        return False
    raise ValueError("unsupported DB_SSL_MODE")


def connect_arguments(settings: Settings) -> dict[str, Any]:
    return {
        "ssl": ssl_argument(settings.db_ssl_mode),
        "timeout": settings.db_connect_timeout_seconds,
    }


def database_url(settings: Settings) -> URL:
    if settings.database_url is None:
        raise ValueError("DATABASE_URL is not configured")
    return make_url(settings.database_url.get_secret_value())


def build_engine(
    settings: Settings, *, url: str | URL | None = None, null_pool: bool = False
) -> AsyncEngine:
    """Create the engine from settings. Makes no connection.

    ``url`` overrides the configured URL (tests and Alembic only). ``null_pool`` gives the
    one-shot engine that migrations and the maintenance command use.
    """
    target = make_url(url) if isinstance(url, str) else (url or database_url(settings))
    options: dict[str, Any] = {
        "connect_args": connect_arguments(settings),
        "pool_pre_ping": True,
        "hide_parameters": True,  # statement parameters (stored values) never appear in errors
        "echo": False,
    }
    if null_pool:
        options["poolclass"] = NullPool
    else:
        options.update(
            pool_size=settings.db_pool_size,
            max_overflow=settings.db_max_overflow,
            pool_timeout=settings.db_pool_timeout_seconds,
            pool_recycle=settings.db_pool_recycle_seconds,
        )
    return create_async_engine(target, **options)


def build_sessionmaker(engine: AsyncEngine) -> async_sessionmaker:
    return async_sessionmaker(engine, expire_on_commit=False)
