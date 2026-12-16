"""purge-expired also removes expired incidents (they have no foreign key to their source)."""

from datetime import timedelta

from app import maintenance
from app.repositories.incidents import InMemoryIncidentRepository
from app.repositories.memory import InMemoryRepository
from tests.incident_repository_contract import make_incident
from tests.repository_contract import KEY_A, T0


async def test_expired_incidents_are_purged_in_bounded_batches():
    repo = InMemoryIncidentRepository()
    old = [make_incident(created_at=T0 - timedelta(hours=48)) for _ in range(7)]
    live = make_incident()
    for record in [*old, live]:
        await repo.add(record)
    removed = await maintenance.purge_expired(repo, batch_size=3, now=T0)
    assert removed == 7
    assert await repo.get(live.id, KEY_A, now=T0) is not None


def test_the_command_prints_the_incident_count_only_when_something_was_deleted(
    make_settings, capsys
):
    settings = make_settings(
        persistence_mode="postgres", database_url="postgresql+asyncpg://u:p@127.0.0.1/x"
    )
    incidents = InMemoryIncidentRepository()
    import asyncio

    asyncio.run(incidents.add(make_incident(created_at=T0 - timedelta(hours=48))))
    code = maintenance.main(
        ["purge-expired"],
        settings=settings,
        repository_factory=lambda s: InMemoryRepository(),
        incident_factory=lambda s: incidents,
        clock=lambda: T0,
    )
    out, err = capsys.readouterr()
    assert code == 0 and err == ""
    assert out.splitlines() == [
        "Deleted 1 expired incident(s).",
        "Deleted 0 expired analysis record(s).",
    ]
    assert "postgresql" not in out and "127.0.0.1" not in out
