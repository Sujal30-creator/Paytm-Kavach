"""Application factory, lifespan and API documentation tests."""

import pytest

from app import APP_VERSION
from app.main import create_app
from tests.conftest import make_client


async def test_app_starts_with_defaults_and_serves_requests(client):
    assert (await client.get("/health")).status_code == 200


async def test_documentation_endpoints_are_available(client):
    docs = await client.get("/docs")
    redoc = await client.get("/redoc")
    schema = await client.get("/openapi.json")
    assert docs.status_code == 200 and "swagger" in docs.text.lower()
    assert redoc.status_code == 200 and "redoc" in redoc.text.lower()
    assert schema.status_code == 200
    assert schema.headers["content-type"].startswith("application/json")


async def test_openapi_describes_both_health_routes_and_the_notice(client):
    schema = (await client.get("/openapi.json")).json()
    assert schema["info"]["version"] == APP_VERSION
    assert "/health" in schema["paths"]
    ready = schema["paths"]["/api/v1/health/ready"]["get"]
    assert {"200", "503"} <= set(ready["responses"])
    assert "intentional exception" in ready["responses"]["503"]["description"]
    description = schema["info"]["description"]
    assert "Gemini" in description and "Synthetic data only" in description
    assert "intentional exception" in description


async def test_openapi_contains_no_secret_values(make_settings):
    class Provider:
        execution_mode = "live"

    settings = make_settings(
        ai_provider="gemini", gemini_api_key="AIzaSyFAKEKEYVALUE1234567890ABCDEFG", gemini_model="m"
    )
    app = create_app(settings, provider=Provider())
    async with make_client(app) as c:
        text = (await c.get("/openapi.json")).text + (await c.get("/docs")).text
    assert "AIzaSyFAKEKEYVALUE" not in text


async def test_api_prefix_comes_from_settings(make_settings):
    app = create_app(make_settings(api_v1_prefix="/api/v2"))
    async with make_client(app) as c:
        assert (await c.get("/api/v2/health/ready")).status_code == 200
        assert (await c.get("/api/v1/health/ready")).status_code == 404


async def test_lifespan_closes_resources_on_shutdown(make_settings):
    closed: list[str] = []

    class Provider:
        execution_mode = "mock"

        async def aclose(self) -> None:
            closed.append("provider")

    class Repository:
        async def ping(self) -> bool:
            return True

        async def aclose(self) -> None:
            closed.append("repository")

    app = create_app(make_settings(), provider=Provider(), repository=Repository())
    async with app.router.lifespan_context(app):
        assert closed == []
    assert closed == ["provider", "repository"]


async def test_lifespan_closes_resources_even_if_one_close_is_missing(make_settings):
    app = create_app(make_settings())
    async with app.router.lifespan_context(app):
        pass  # nothing to close, must not raise


def test_environment_path_prints_configuration_errors_and_exits(monkeypatch, tmp_path, capsys):
    monkeypatch.chdir(tmp_path)  # no .env file here
    monkeypatch.setenv("AI_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "AIzaSyFAKEKEYVALUE1234567890ABCDEFG")
    with pytest.raises(SystemExit) as info:
        create_app()
    assert info.value.code == 1
    captured = capsys.readouterr().err
    assert "GEMINI_MODEL" in captured
    assert "AIzaSyFAKEKEYVALUE" not in captured


def test_environment_path_starts_with_no_configuration(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    app = create_app()
    assert app.title == "Paytm Kavach API"
