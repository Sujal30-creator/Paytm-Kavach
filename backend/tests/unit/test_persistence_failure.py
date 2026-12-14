"""Database failures after the AI call, unexpected storage errors and log hygiene."""

import pytest

from app.main import create_app
from app.repositories.base import RepositoryError
from tests.ai.fakes import FakeGenAIClient, ok_response
from tests.api.test_live_text_fake import gemini_app
from tests.api.test_postgres_modes import TEXT, URL, StubRepository
from tests.conftest import make_client, session_headers
from tests.image_helpers import png_bytes


def settings(make_settings):
    return make_settings(persistence_mode="postgres", database_url=URL)


async def test_a_write_failure_after_a_successful_ai_call_returns_503_and_saves_nothing(
    make_settings, monkeypatch
):
    client = FakeGenAIClient(ok_response())
    repository = StubRepository(up=True)
    app = gemini_app(
        make_settings, monkeypatch, client, persistence_mode="postgres", database_url=URL
    )
    app.state.container.repository = repository
    repository.up = False
    async with make_client(app) as c:
        response = await c.post(TEXT, json={"text": "pay Rs. 499"}, headers=session_headers())
    assert len(client.calls) == 1  # the AI call happened, and its result was discarded
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "database_unavailable"
    assert "analysis_id" not in response.text and "result" not in response.json()
    assert repository.records == {}


async def test_an_image_write_failure_also_returns_503(make_settings):
    repository = StubRepository(up=False)
    app = create_app(settings(make_settings), repository=repository)
    async with make_client(app) as client:
        response = await client.post(
            "/api/v1/analysis/image",
            files={"file": ("a.png", png_bytes(), "image/png")},
            headers=session_headers(),
        )
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "database_unavailable"


async def test_an_unexpected_storage_error_is_an_internal_error_without_driver_text(
    make_settings, log_lines
):
    class Broken(StubRepository):
        async def add(self, record):
            raise RepositoryError("INSERT failed for SENTINEL-DRIVER-TEXT")

    app = create_app(settings(make_settings), repository=Broken())
    async with make_client(app) as client:
        response = await client.post(TEXT, json={"text": "hello"}, headers=session_headers())
    assert response.status_code == 500 and response.json()["error"]["code"] == "internal_error"
    assert "SENTINEL-DRIVER-TEXT" not in response.text
    assert "SENTINEL-DRIVER-TEXT" not in str(log_lines())


async def test_a_retrieval_failure_does_not_reveal_whether_a_record_exists(make_settings):
    repository = StubRepository(up=True)
    app = create_app(settings(make_settings), repository=repository)
    async with make_client(app) as client:
        created = await client.post(TEXT, json={"text": "hello"}, headers=session_headers())
        repository.up = False
        failed = await client.get(created.headers["Location"], headers=session_headers())
    assert failed.status_code == 503 and "result" not in failed.json()


@pytest.mark.parametrize("path", ["/health", "/docs", "/openapi.json"])
async def test_endpoints_that_need_no_database_work_while_it_is_down(make_settings, path):
    app = create_app(settings(make_settings), repository=StubRepository(up=False))
    async with make_client(app) as client:
        assert (await client.get(path)).status_code == 200
