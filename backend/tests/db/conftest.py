"""Fixtures for the ``db`` tests.

These tests are destructive (migration downgrade, TRUNCATE). They run only against the database
named by ``TEST_DATABASE_URL``, and only if it is a disposable local database: loopback host and
database name ``kavach_test``. The URL is checked before any connection and the connected
database name is checked again before any destructive statement. ``DATABASE_URL`` is never used,
so these tests can never reach Supabase or any other remote database.
"""

import asyncio
import os
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncEngine

from alembic import command
from app.core.config import Settings
from app.db.engine import build_engine
from app.repositories.postgres import PostgresRepository
from app.repositories.postgres_incidents import PostgresIncidentRepository
from app.repositories.postgres_payments import PostgresPaymentRepository

REQUIRED_DATABASE = "kavach_test"
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}
BACKEND = Path(__file__).resolve().parents[2]


def pytest_collection_modifyitems(items):
    for item in items:
        if "tests/db/" in str(item.fspath) and item.get_closest_marker("db") is None:
            item.add_marker(pytest.mark.db)  # everything in tests/db is a db test


def _test_url() -> str:
    url = os.environ.get("TEST_DATABASE_URL", "").strip()
    if not url:
        pytest.skip("TEST_DATABASE_URL is not set (see docs/database-setup.md)")
    try:
        parsed = make_url(url)
    except Exception:
        pytest.fail("TEST_DATABASE_URL is not a valid database URL", pytrace=False)
    if parsed.drivername != "postgresql+asyncpg":
        pytest.fail("TEST_DATABASE_URL must use the postgresql+asyncpg scheme", pytrace=False)
    if parsed.host not in LOOPBACK_HOSTS:
        pytest.fail(
            "REFUSED: TEST_DATABASE_URL must point to a loopback host (127.0.0.1 or localhost). "
            "The db tests are destructive and never run against a remote database.",
            pytrace=False,
        )
    if parsed.database != REQUIRED_DATABASE:
        pytest.fail(
            f"REFUSED: the db tests only run against a database named {REQUIRED_DATABASE!r}.",
            pytrace=False,
        )
    return url


@pytest.fixture(scope="session")
def test_database_url() -> str:
    return _test_url()


def make_db_settings(url: str, **overrides) -> Settings:
    # No env file: DATABASE_URL from the environment is deliberately not consulted.
    values = dict(
        app_env="test",
        persistence_mode="postgres",
        database_url=url,
        db_ssl_mode="disable",  # the local test server has no TLS
        db_connect_timeout_seconds=3,
    )
    values.update(overrides)
    return Settings(_env_file=None, **values)


@pytest.fixture
def db_settings(test_database_url: str) -> Settings:
    return make_db_settings(test_database_url)


async def assert_disposable(engine: AsyncEngine) -> None:
    """Confirm the live connection really is the disposable test database (destructive guard)."""
    async with engine.connect() as connection:
        name = (await connection.execute(text("SELECT current_database()"))).scalar_one()
    if name != REQUIRED_DATABASE:
        pytest.fail(f"REFUSED: connected to {name!r}, not {REQUIRED_DATABASE!r}", pytrace=False)


def alembic_config(url: str) -> Config:
    config = Config(str(BACKEND / "alembic.ini"))
    config.attributes["database_url"] = url
    config.attributes["settings"] = make_db_settings(url)
    return config


async def run_alembic(url: str, action: str, revision: str) -> None:
    config = alembic_config(url)
    function = getattr(command, action)
    # Alembic's async environment starts its own event loop, so run it in a worker thread.
    await asyncio.to_thread(function, config, revision)


@pytest.fixture
async def engine(db_settings: Settings, test_database_url: str) -> AsyncIterator[AsyncEngine]:
    engine = build_engine(db_settings)
    try:
        try:
            await assert_disposable(engine)
        except pytest.fail.Exception:
            raise
        except Exception:
            pytest.skip("the local PostgreSQL test database is not reachable")
        yield engine
    finally:
        await engine.dispose()


@pytest.fixture
async def migrated(engine: AsyncEngine, test_database_url: str) -> AsyncEngine:
    """The test database at the latest revision with an empty ``analysis_records`` table."""
    await assert_disposable(engine)
    await run_alembic(test_database_url, "upgrade", "head")
    async with engine.begin() as connection:
        await connection.execute(text("TRUNCATE TABLE analysis_records CASCADE"))
        await connection.execute(text("TRUNCATE TABLE incidents"))  # no FK to analysis_records
    return engine


@pytest.fixture
async def repository(migrated: AsyncEngine) -> PostgresRepository:
    return PostgresRepository(migrated)


@pytest.fixture
async def payment_repository(migrated: AsyncEngine) -> PostgresPaymentRepository:
    return PostgresPaymentRepository(migrated)


@pytest.fixture
async def incident_repository(migrated: AsyncEngine) -> PostgresIncidentRepository:
    return PostgresIncidentRepository(migrated)
