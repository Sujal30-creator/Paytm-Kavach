"""The four AI x persistence modes, with stub repositories and fake SDK clients (no database)."""

import pytest

from app.main import create_app
from app.repositories.base import RepositoryUnavailable
from app.repositories.memory import InMemoryRepository
from tests.ai.fakes import SYNTHETIC_KEY, FakeGenAIClient, ok_response
from tests.api.test_live_text_fake import gemini_app
from tests.conftest import make_client, session_headers

URL = "postgresql+asyncpg://u:p@h.test:5432/db"
TEXT = "/api/v1/analysis/text"


class StubRepository:
    """A durable-looking repository that is up or down. Records what it was asked to store."""

    durability = "durable"

    def __init__(self, *, up: bool = True) -> None:
        self.up = up
        self.records = {}
        self.closed = 0

    async def ping(self) -> bool:
        if not self.up:
            raise RepositoryUnavailable()
        return True

    async def add(self, record) -> None:
        if not self.up:
            raise RepositoryUnavailable()
        self.records[record.id] = record

    async def get(self, analysis_id, session_key, *, now):
        if not self.up:
            raise RepositoryUnavailable()
        record = self.records.get(analysis_id)
        return record if record and record.session_key == session_key else None

    async def delete_expired(self, *, now, limit) -> int:
        return 0

    async def aclose(self) -> None:
        self.closed += 1


def build(make_settings, monkeypatch, *, provider, persistence, repository=None):
    extra = {}
    if persistence == "postgres":
        extra = {"persistence_mode": "postgres", "database_url": URL}
    if provider == "mock":
        return create_app(make_settings(**extra), repository=repository)
    client = FakeGenAIClient(*[ok_response() for _ in range(5)])
    app = gemini_app(make_settings, monkeypatch, client, **extra) if repository is None else None
    if app is None:
        monkeypatch.setattr("app.ai.gemini.build_gemini_client", lambda *a, **k: client)
        app = create_app(
            make_settings(
                ai_provider="gemini", gemini_api_key=SYNTHETIC_KEY, gemini_model="m", **extra
            ),
            repository=repository,
        )
    app.state.fake_client = client
    return app


MODES = [
    ("mock", "memory"),
    ("gemini", "memory"),
    ("mock", "postgres"),
    ("gemini", "postgres"),
]


@pytest.mark.parametrize(("provider", "persistence"), MODES)
async def test_readiness_reports_each_mode_truthfully_when_storage_is_up(
    make_settings, monkeypatch, provider, persistence
):
    repository = StubRepository() if persistence == "postgres" else InMemoryRepository()
    app = build(
        make_settings,
        monkeypatch,
        provider=provider,
        persistence=persistence,
        repository=repository,
    )
    async with make_client(app) as client:
        response = await client.get("/api/v1/health/ready")
    body = response.json()
    assert response.status_code == 200 and body["status"] == "ready"
    assert body["modes"] == {
        "ai_provider": provider,
        "ai_execution_mode": "mock" if provider == "mock" else "live",
        "persistence": persistence,
    }
    deps = body["dependencies"]
    assert deps["analysis_store"]["status"] == "operational"
    assert deps["database"]["status"] == (
        "operational" if persistence == "postgres" else "disabled"
    )
    assert deps["ai_provider"]["status"] == ("operational" if provider == "mock" else "configured")


@pytest.mark.parametrize("provider", ["mock", "gemini"])
async def test_a_down_database_gives_503_readiness_but_a_live_health_endpoint(
    make_settings, monkeypatch, provider
):
    repository = StubRepository(up=False)
    app = build(
        make_settings, monkeypatch, provider=provider, persistence="postgres", repository=repository
    )
    async with make_client(app) as client:
        health = await client.get("/health")
        ready = await client.get("/api/v1/health/ready")
    assert health.status_code == 200 and health.json()["status"] == "ok"
    body = ready.json()
    assert ready.status_code == 503 and "error" not in body  # the documented exception
    assert body["status"] == "not_ready"
    assert body["dependencies"]["database"]["status"] == "unavailable"
    assert body["dependencies"]["analysis_store"]["status"] == "unavailable"
    assert body["modes"]["persistence"] == "postgres"


@pytest.mark.parametrize("provider", ["mock", "gemini"])
async def test_a_down_database_fails_database_operations_with_503(
    make_settings, monkeypatch, provider
):
    repository = StubRepository(up=False)
    app = build(
        make_settings, monkeypatch, provider=provider, persistence="postgres", repository=repository
    )
    async with make_client(app) as client:
        created = await client.post(TEXT, json={"text": "pay Rs. 499"}, headers=session_headers())
        fetched = await client.get(
            "/api/v1/analysis/3f2b6c1e-8f1a-4d0e-9a52-6a0c0d6f2b11", headers=session_headers()
        )
    for response in (created, fetched):
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "database_unavailable"
        assert response.headers["Retry-After"] == "5"
        assert response.json()["error"]["request_id"] == response.headers["X-Request-ID"]
    assert "analysis_id" not in created.text
    assert repository.records == {}


async def test_postgres_mode_never_falls_back_to_memory(make_settings):
    repository = StubRepository(up=False)
    app = create_app(
        make_settings(persistence_mode="postgres", database_url=URL), repository=repository
    )
    container = app.state.container
    assert container.repository is repository
    assert not isinstance(container.repository, InMemoryRepository)
    async with make_client(app) as client:
        response = await client.post(TEXT, json={"text": "hello"}, headers=session_headers())
        assert response.status_code == 503
        repository.up = True  # the database comes back: the same app works without a restart
        response = await client.post(TEXT, json={"text": "hello"}, headers=session_headers())
    assert response.status_code == 201 and len(repository.records) == 1


@pytest.mark.parametrize(("provider", "persistence"), MODES)
async def test_each_mode_creates_and_retrieves_an_analysis(
    make_settings, monkeypatch, provider, persistence
):
    repository = StubRepository() if persistence == "postgres" else None
    app = build(
        make_settings,
        monkeypatch,
        provider=provider,
        persistence=persistence,
        repository=repository,
    )
    async with make_client(app) as client:
        created = await client.post(TEXT, json={"text": "pay Rs. 499"}, headers=session_headers())
        fetched = await client.get(created.headers["Location"], headers=session_headers())
    assert created.status_code == 201 and fetched.status_code == 200
    assert fetched.json()["result"] == created.json()["result"]
    assert created.json()["meta"]["persistence"] == (
        "durable" if persistence == "postgres" else "ephemeral"
    )


async def test_the_default_development_mode_is_mock_and_memory(make_settings):
    container = create_app(make_settings()).state.container
    assert container.settings.ai_provider == "mock"
    assert container.settings.persistence_mode == "memory"
    assert isinstance(container.repository, InMemoryRepository)


async def test_shutdown_releases_the_repository(make_settings):
    repository = StubRepository()
    app = create_app(
        make_settings(persistence_mode="postgres", database_url=URL), repository=repository
    )
    async with app.router.lifespan_context(app):
        pass
    assert repository.closed == 1
