"""Liveness and readiness endpoint tests."""

import pytest

from app import APP_VERSION
from app.main import create_app
from tests.conftest import make_client


class ExplodingResource:
    """Fails the test on any use once armed. Proves liveness touches no provider or repository."""

    def __init__(self) -> None:
        object.__setattr__(self, "armed", False)

    def __getattribute__(self, name: str):
        if name == "armed" or not object.__getattribute__(self, "armed"):
            return "live" if name == "execution_mode" else object.__getattribute__(self, name)
        raise AssertionError(f"liveness must not use the provider or repository ({name})")


class StubMockProvider:
    execution_mode = "mock"


class StubLiveProvider:
    execution_mode = "live"

    def __init__(self) -> None:
        self.calls = 0

    def __getattr__(self, name: str):
        raise AssertionError(f"readiness must not call the provider ({name})")


class StubRepository:
    def __init__(self, ok: bool = True, raises: bool = False) -> None:
        self.ok, self.raises, self.pings = ok, raises, 0

    async def ping(self) -> bool:
        self.pings += 1
        if self.raises:
            raise ConnectionError("postgresql://user:SENTINEL-PW@host.test/db unreachable")
        return self.ok


async def test_liveness_body(client):
    response = await client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": APP_VERSION}


async def test_liveness_needs_no_session_header_and_makes_no_external_calls(make_settings):
    exploding = ExplodingResource()
    app = create_app(
        make_settings(ai_provider="gemini", gemini_api_key="k" * 12, gemini_model="m"),
        provider=exploding,
        repository=exploding,
    )
    object.__setattr__(exploding, "armed", True)  # any use from here on fails the test
    async with make_client(app) as c:
        response = await c.get("/health")
    assert response.status_code == 200


async def test_readiness_reports_mock_provider_and_memory_store_operational(client):
    response = await client.get("/api/v1/health/ready")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "version": APP_VERSION,
        "modes": {"ai_provider": "mock", "ai_execution_mode": "mock", "persistence": "memory"},
        "dependencies": {
            "ai_provider": {"status": "operational"},
            "database": {"status": "disabled"},
            "analysis_store": {"status": "operational"},
        },
    }


async def test_readiness_reports_a_missing_capability_as_disabled_not_operational(make_settings):
    app = create_app(make_settings())
    app.state.container.provider = None
    app.state.container.repository = None
    async with make_client(app) as c:
        body = (await c.get("/api/v1/health/ready")).json()
    assert body["dependencies"]["ai_provider"] == {"status": "disabled"}
    assert body["dependencies"]["analysis_store"] == {"status": "disabled"}


async def test_readiness_with_mock_provider_and_memory_store(make_settings):
    repo = StubRepository()
    app = create_app(make_settings(), provider=StubMockProvider(), repository=repo)
    async with make_client(app) as c:
        response = await c.get("/api/v1/health/ready")
    body = response.json()
    assert response.status_code == 200 and body["status"] == "ready"
    assert body["dependencies"]["ai_provider"] == {"status": "operational"}
    assert body["dependencies"]["database"] == {"status": "disabled"}
    assert body["dependencies"]["analysis_store"] == {"status": "operational"}
    assert repo.pings == 1


async def test_readiness_for_gemini_is_configured_and_makes_no_provider_call(make_settings):
    provider = StubLiveProvider()
    app = create_app(
        make_settings(ai_provider="gemini", gemini_api_key="k" * 12, gemini_model="m"),
        provider=provider,
    )
    async with make_client(app) as c:
        response = await c.get("/api/v1/health/ready")
    body = response.json()
    assert response.status_code == 200
    assert body["modes"] == {
        "ai_provider": "gemini",
        "ai_execution_mode": "live",
        "persistence": "memory",
    }
    assert body["dependencies"]["ai_provider"] == {"status": "configured"}


@pytest.mark.parametrize("repo", [StubRepository(ok=False), StubRepository(raises=True)])
async def test_unavailable_store_returns_503_with_the_readiness_report_body(make_settings, repo):
    app = create_app(make_settings(), repository=repo)
    async with make_client(app) as c:
        response = await c.get("/api/v1/health/ready")
    assert response.status_code == 503
    body = response.json()
    assert "error" not in body  # the report, not the standard error envelope
    assert body["status"] == "not_ready"
    assert body["dependencies"]["analysis_store"] == {"status": "unavailable"}
    assert "SENTINEL" not in response.text and "postgresql" not in response.text
    assert "X-Request-ID" in response.headers


async def test_readiness_check_is_bounded_by_the_timeout(make_settings):
    import asyncio

    class SlowRepository:
        async def ping(self) -> bool:
            await asyncio.sleep(5)
            return True

    app = create_app(make_settings(readiness_db_timeout_seconds=0.5), repository=SlowRepository())
    async with make_client(app) as c:
        response = await c.get("/api/v1/health/ready")
    assert response.status_code == 503
    assert response.json()["dependencies"]["analysis_store"] == {"status": "unavailable"}
