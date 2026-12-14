"""Startup capability tests.

Settings validation only checks that a configuration is well formed. Startup then reports
capabilities that do not exist in this build, and never substitutes another one silently.
"""

import pytest

from app.core.config import ConfigurationError
from app.main import create_app

GEMINI = dict(
    ai_provider="gemini", gemini_api_key="AIzaSyFAKEKEYVALUE1234567890ABCDEFG", gemini_model="m"
)
POSTGRES = dict(
    persistence_mode="postgres",
    database_url="postgresql+asyncpg://postgres.fakeref:fake-pass-word-123@pooler.example.test:5432/db",
)


def test_valid_gemini_configuration_starts_with_a_live_provider_and_its_limits(make_settings):
    app = create_app(make_settings(**GEMINI))  # builds the SDK client, makes no network call
    container = app.state.container
    assert container.provider.name == "gemini" and container.provider.model == "m"
    assert container.admission is not None and container.retry_policy is not None
    assert container.retry_policy.total_timeout == 45 and container.retry_policy.max_retries == 1


def test_mock_mode_has_no_live_limits(make_settings):
    container = create_app(make_settings()).state.container
    assert container.provider.name == "mock"
    assert container.admission is None and container.retry_policy is None


def test_valid_postgres_configuration_starts_with_a_lazy_repository(make_settings):
    # Changed in milestone 1.7: PostgreSQL persistence now exists. Startup opens no connection.
    from app.repositories.postgres import PostgresRepository

    container = create_app(make_settings(**POSTGRES)).state.container
    assert isinstance(container.repository, PostgresRepository)
    assert container.repository.durability == "durable"


def test_gemini_with_postgres_starts(make_settings, monkeypatch):
    from tests.ai.fakes import FakeGenAIClient

    monkeypatch.setattr("app.ai.gemini.build_gemini_client", lambda *a, **k: FakeGenAIClient())
    container = create_app(make_settings(**GEMINI, **POSTGRES)).state.container
    assert container.provider.name == "gemini" and container.repository.durability == "durable"


def test_a_configured_capability_that_was_not_created_is_never_replaced(make_settings):
    from app.core.container import build_container

    settings = make_settings(**POSTGRES)
    with pytest.raises(ConfigurationError) as info:
        build_container(settings, provider=object(), repository=None)
    assert "no PostgreSQL repository was created" in str(info.value)
    assert "fake-pass-word-123" not in str(info.value)


def test_an_injected_implementation_satisfies_the_capability(make_settings):
    class Provider:
        execution_mode = "live"

    class Repository:
        async def ping(self) -> bool:
            return True

    app = create_app(
        make_settings(**GEMINI, **POSTGRES), provider=Provider(), repository=Repository()
    )
    assert app.state.container.provider is not None


def test_default_mock_and_memory_modes_start_without_credentials(make_settings):
    app = create_app(make_settings())
    assert app.state.container.settings.ai_provider == "mock"
