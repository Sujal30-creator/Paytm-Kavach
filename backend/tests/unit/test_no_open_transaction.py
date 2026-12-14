"""No database session or transaction is open while the AI provider works (design 10.4)."""

import asyncio
from contextlib import asynccontextmanager

import httpx

from app.ai.mock.provider import MockProvider
from app.main import create_app
from app.repositories.postgres import PostgresRepository
from tests.conftest import make_client, session_headers

EVENTS: list[str]


class RecordingSession:
    def __init__(self, events):
        self._events = events

    async def __aenter__(self):
        self._events.append("session_open")
        return self

    async def __aexit__(self, *exc):
        self._events.append("session_close")

    @asynccontextmanager
    async def begin(self):
        self._events.append("transaction_begin")
        try:
            yield
        finally:
            self._events.append("transaction_end")

    def add(self, row):
        self._events.append("insert")

    async def execute(self, *args, **kwargs):
        self._events.append("execute")


class SlowProvider(MockProvider):
    def __init__(self, events):
        super().__init__()
        self._events = events

    async def analyse_text(self, input, *, timeout_seconds):
        self._events.append("provider_start")
        await asyncio.sleep(0.05)
        self._events.append("provider_end")
        return await super().analyse_text(input, timeout_seconds=timeout_seconds)

    async def analyse_image(self, input, *, timeout_seconds):
        self._events.append("provider_start")
        await asyncio.sleep(0.05)
        self._events.append("provider_end")
        return await super().analyse_image(input, timeout_seconds=timeout_seconds)


def build(make_settings):
    events: list[str] = []
    repository = PostgresRepository.__new__(PostgresRepository)  # no engine: sessions are faked
    repository._sessions = lambda: RecordingSession(events)
    app = create_app(
        make_settings(
            persistence_mode="postgres",
            database_url="postgresql+asyncpg://u:p@h.test:5432/db",
        ),
        provider=SlowProvider(events),
        repository=repository,
    )
    return app, events


def assert_no_session_around_the_provider(events):
    start, end = events.index("provider_start"), events.index("provider_end")
    assert not any(e.startswith(("session", "transaction")) for e in events[: end + 1])
    assert events[start + 1] == "provider_end"  # nothing database-related in between
    assert events[end + 1 :] == [
        "session_open",
        "transaction_begin",
        "insert",
        "transaction_end",
        "session_close",
    ]


async def test_text_analysis_opens_a_session_only_after_the_provider_returns(make_settings):
    app, events = build(make_settings)
    async with make_client(app) as client:
        response = await client.post(
            "/api/v1/analysis/text", json={"text": "hello"}, headers=session_headers()
        )
    assert response.status_code == 201
    assert_no_session_around_the_provider(events)


async def test_image_analysis_opens_a_session_only_after_the_provider_returns(make_settings):
    from tests.image_helpers import png_bytes

    app, events = build(make_settings)
    async with make_client(app) as client:
        response = await client.post(
            "/api/v1/analysis/image",
            files={"file": ("a.png", png_bytes(), "image/png")},
            headers=session_headers(),
        )
    assert response.status_code == 201
    assert_no_session_around_the_provider(events)


async def test_a_failed_provider_call_never_touches_the_database(make_settings):
    from app.ai.errors import ProviderUnavailable

    app, events = build(make_settings)

    class Failing(SlowProvider):
        async def analyse_text(self, input, *, timeout_seconds):
            self._events.append("provider_start")
            raise ProviderUnavailable("down")

    app.state.container.provider = Failing(events)
    async with make_client(app) as client:
        # mock providers are not retried, so this is one attempt
        response = await client.post(
            "/api/v1/analysis/text", json={"text": "hello"}, headers=session_headers()
        )
    assert response.status_code == 503
    assert events == ["provider_start"]
    assert isinstance(response, httpx.Response)
