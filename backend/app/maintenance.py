"""Maintenance commands. Run from ``backend/``:

    uv run python -m app.maintenance purge-expired

``purge-expired`` physically deletes analysis records whose retention period has ended. Reads
already hide expired records, so this only reclaims space. It deletes in batches of
``CLEANUP_BATCH_SIZE``, prints only a count, never prints connection details or stored data,
refuses to run in memory mode, and is never scheduled automatically.
"""

import argparse
import asyncio
import sys
from collections.abc import Callable
from datetime import datetime
from typing import Any

from app.core.config import ConfigurationError, Settings, load_settings
from app.core.container import utc_now
from app.repositories.base import AnalysisRepository, RepositoryError, RepositoryUnavailable


async def purge_expired(repository: AnalysisRepository, *, batch_size: int, now: datetime) -> int:
    """Delete expired records in bounded batches and return how many were deleted.

    ``now`` is fixed for the whole run, so records that expire while it runs are left for the
    next run and the loop always ends: it stops at the first batch smaller than ``batch_size``.
    """
    total = 0
    while True:
        deleted = await repository.delete_expired(now=now, limit=batch_size)
        total += deleted
        if deleted < batch_size:
            return total


def _default_repository(settings: Settings) -> Any:
    from app.db.engine import build_engine
    from app.repositories.postgres import PostgresRepository

    return PostgresRepository(build_engine(settings, null_pool=True))


async def _run_purge(settings: Settings, factory: Callable[[Settings], Any], now: datetime) -> int:
    repository = factory(settings)
    try:
        return await purge_expired(repository, batch_size=settings.cleanup_batch_size, now=now)
    finally:
        closer = getattr(repository, "aclose", None)
        if closer is not None:
            await closer()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m app.maintenance", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("purge-expired", help="delete expired analysis records (PostgreSQL mode only)")
    return parser


def main(
    argv: list[str] | None = None,
    *,
    settings: Settings | None = None,
    repository_factory: Callable[[Settings], Any] = _default_repository,
    clock: Callable[[], datetime] = utc_now,
) -> int:
    build_parser().parse_args(argv)  # only one command exists, so it is purge-expired
    try:
        settings = settings or load_settings()
    except ConfigurationError as exc:
        print(f"error: invalid configuration\n{exc}", file=sys.stderr)
        return 2
    if settings.persistence_mode != "postgres":
        print(
            "error: purge-expired only runs with PERSISTENCE_MODE=postgres. "
            "Memory mode keeps nothing to purge.",
            file=sys.stderr,
        )
        return 2
    try:
        count = asyncio.run(_run_purge(settings, repository_factory, clock()))
    except RepositoryUnavailable:
        print("error: the database is unavailable. Nothing was deleted.", file=sys.stderr)
        return 1
    except RepositoryError:
        print("error: the cleanup failed. Check the database and try again.", file=sys.stderr)
        return 1
    print(f"Deleted {count} expired analysis record(s).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
