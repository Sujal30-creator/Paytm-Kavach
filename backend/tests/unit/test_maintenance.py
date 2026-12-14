"""purge-expired: batching, refusal in memory mode and output hygiene (no database needed)."""

from datetime import UTC, datetime, timedelta

import pytest

from app import maintenance
from app.repositories.base import RepositoryError, RepositoryUnavailable
from app.repositories.memory import InMemoryRepository
from tests.repository_contract import make_record

NOW = datetime(2026, 12, 14, 12, 0, tzinfo=UTC)
URL = "postgresql+asyncpg://kavach_user:s3cret-pass-word@db.example.test:5432/kavach"


class FakeRepository:
    """Deletes from a counted pool of expired rows, like the SQL does."""

    def __init__(self, expired: int, *, fail: Exception | None = None) -> None:
        self.expired = expired
        self.limits: list[int] = []
        self.nows: list[datetime] = []
        self.closed = 0
        self.fail = fail

    async def delete_expired(self, *, now, limit):
        if self.fail:
            raise self.fail
        self.limits.append(limit)
        self.nows.append(now)
        deleted = min(limit, self.expired)
        self.expired -= deleted
        return deleted

    async def aclose(self):
        self.closed += 1


@pytest.fixture
def pg_settings(make_settings):
    return make_settings(persistence_mode="postgres", database_url=URL, cleanup_batch_size=100)


@pytest.mark.parametrize(("expired", "calls"), [(0, 1), (99, 1), (100, 2), (250, 3), (300, 4)])
async def test_deletion_proceeds_in_batches_that_never_exceed_the_limit(expired, calls):
    repo = FakeRepository(expired)
    total = await maintenance.purge_expired(repo, batch_size=100, now=NOW)
    assert total == expired and repo.expired == 0
    assert len(repo.limits) == calls and set(repo.limits) == {100}


async def test_one_cutoff_time_is_used_for_the_whole_run():
    repo = FakeRepository(450)
    await maintenance.purge_expired(repo, batch_size=100, now=NOW)
    assert set(repo.nows) == {NOW}


async def test_only_expired_records_are_removed_from_a_real_repository():
    repo = InMemoryRepository()
    old = [make_record(created_at=NOW - timedelta(hours=48)) for _ in range(7)]
    fresh = make_record(created_at=NOW)
    await repo.add(fresh)
    for record in old:
        await repo.add(record)
    assert await maintenance.purge_expired(repo, batch_size=3, now=NOW) == 7
    assert await repo.get(fresh.id, fresh.session_key, now=NOW) is not None


def test_cli_prints_only_a_count(pg_settings, capsys):
    repo = FakeRepository(250)
    code = maintenance.main(
        ["purge-expired"],
        settings=pg_settings,
        repository_factory=lambda s: repo,
        clock=lambda: NOW,
    )
    out, err = capsys.readouterr()
    assert code == 0 and out.strip() == "Deleted 250 expired analysis record(s)." and err == ""
    assert repo.closed == 1  # the engine is always released
    for secret in ("s3cret-pass-word", "kavach_user", "db.example.test", "postgresql"):
        assert secret not in out + err


def test_cli_refuses_memory_mode_and_touches_nothing(make_settings, capsys):
    def forbidden(settings):
        raise AssertionError("no repository may be created in memory mode")

    code = maintenance.main(
        ["purge-expired"], settings=make_settings(), repository_factory=forbidden
    )
    assert code == 2
    assert "PERSISTENCE_MODE=postgres" in capsys.readouterr().err


@pytest.mark.parametrize("failure", [RepositoryUnavailable(), RepositoryError("x")])
def test_cli_reports_database_failures_without_details(pg_settings, capsys, failure):
    repo = FakeRepository(10, fail=failure)
    code = maintenance.main(
        ["purge-expired"], settings=pg_settings, repository_factory=lambda s: repo
    )
    out, err = capsys.readouterr()
    assert code == 1 and repo.closed == 1
    for secret in ("s3cret-pass-word", "kavach_user", "db.example.test"):
        assert secret not in out + err


def test_cli_reports_invalid_configuration_without_secrets(monkeypatch, capsys):
    monkeypatch.setenv("PERSISTENCE_MODE", "postgres")
    monkeypatch.setenv(
        "DATABASE_URL", "postgresql://user:s3cret-pass-word@h.test/db"
    )  # wrong scheme
    code = maintenance.main(["purge-expired"])
    err = capsys.readouterr().err
    assert code == 2 and "DATABASE_URL" in err and "s3cret-pass-word" not in err


def test_an_unknown_command_is_rejected():
    with pytest.raises(SystemExit):
        maintenance.main(["drop-everything"])


def test_the_default_repository_uses_a_one_shot_pool(pg_settings):
    repo = maintenance._default_repository(pg_settings)  # lazy: opens no connection
    assert repo._engine.pool.__class__.__name__ == "NullPool"
