"""Live mode must never produce or store a mock result, whatever fails."""

import pytest

from app.ai.gemini import GeminiProvider
from app.ai.mock.provider import MockProvider
from app.main import create_app
from tests.ai.fakes import SYNTHETIC_KEY, FakeGenAIClient
from tests.conftest import make_client, session_headers


def test_the_container_holds_exactly_one_provider_and_it_is_the_configured_one(
    make_settings, monkeypatch
):
    monkeypatch.setattr("app.ai.gemini.build_gemini_client", lambda *a, **k: FakeGenAIClient())
    live = create_app(
        make_settings(ai_provider="gemini", gemini_api_key=SYNTHETIC_KEY, gemini_model="m")
    ).state.container
    assert isinstance(live.provider, GeminiProvider)
    assert not hasattr(live, "fallback_provider") and not hasattr(live, "mock_provider")
    assert isinstance(create_app(make_settings()).state.container.provider, MockProvider)


def test_the_gemini_module_does_not_know_about_the_mock_provider():
    import inspect

    import app.ai.gemini as gemini
    import app.services.analysis_service as service

    assert "mock" not in inspect.getsource(gemini).lower().replace("mock transport", "")
    assert "MockProvider" not in inspect.getsource(service)


@pytest.mark.parametrize("failure", [RuntimeError("boom"), TimeoutError(), ValueError("x")])
async def test_an_unexpected_failure_in_live_mode_is_an_error_not_a_mock_success(
    make_settings, monkeypatch, failure
):
    def forbidden(*args, **kwargs):
        raise AssertionError("mock fallback attempted")

    monkeypatch.setattr(MockProvider, "analyse_text", forbidden)
    monkeypatch.setattr(
        "app.ai.gemini.build_gemini_client", lambda *a, **k: FakeGenAIClient(failure, failure)
    )
    app = create_app(
        make_settings(ai_provider="gemini", gemini_api_key=SYNTHETIC_KEY, gemini_model="m")
    )
    async with make_client(app) as c:
        response = await c.post(
            "/api/v1/analysis/text", json={"text": "pay Rs. 499"}, headers=session_headers()
        )
    assert response.status_code >= 500 or response.status_code == 504
    assert response.json()["error"]["code"].startswith("ai_")
    assert len(app.state.container.repository) == 0
