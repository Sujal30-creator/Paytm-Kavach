"""Request ID, access log and log-privacy tests."""

import json
import uuid

import pytest
from fastapi import FastAPI
from pydantic import BaseModel

from app.main import create_app
from tests.conftest import make_client

FAKE_KEY = "AIzaSyFAKEFAKEFAKEFAKEFAKEFAKEFAKE12345"
FAKE_DB_PASSWORD = "fake-pass-word-123"
FAKE_DB_URL = (
    f"postgresql+asyncpg://postgres.fakeref:{FAKE_DB_PASSWORD}@pooler.example.test:5432/db"
)
SENTINEL_TEXT = "SENTINEL-MESSAGE-TEXT-please-pay-otp-123456"


class Body(BaseModel):
    text: str


class StubProvider:
    execution_mode = "live"


def build_app(settings, **kwargs) -> FastAPI:
    app = create_app(settings, **kwargs)

    @app.post("/__test/body")
    async def body(payload: Body) -> dict:
        return {"ok": True}

    @app.get("/__test/boom")
    async def boom() -> None:
        raise RuntimeError(f"internal failure with {SENTINEL_TEXT}")

    return app


async def test_response_always_carries_a_request_id(client):
    for path in ("/health", "/nope", "/api/v1/health/ready"):
        response = await client.get(path)
        assert len(response.headers["X-Request-ID"]) >= 8


async def test_valid_incoming_request_id_is_echoed(client):
    response = await client.get("/health", headers={"X-Request-ID": "client-req-0001"})
    assert response.headers["X-Request-ID"] == "client-req-0001"


@pytest.mark.parametrize("bad", ["short", "has spaces in it!", "x" * 65, "bad/slash/id1"])
async def test_invalid_incoming_request_id_is_replaced(client, bad):
    response = await client.get("/health", headers={"X-Request-ID": bad})
    assert response.headers["X-Request-ID"] != bad
    assert len(response.headers["X-Request-ID"]) >= 8


async def test_request_id_is_in_error_body_and_logs(make_settings, log_lines):
    app = build_app(make_settings())
    async with make_client(app) as c:
        response = await c.get("/nope", headers={"X-Request-ID": "trace-me-12345"})
    assert response.json()["error"]["request_id"] == "trace-me-12345"
    entries = [e for e in log_lines() if e["event"] == "request.completed"]
    assert entries and entries[-1]["request_id"] == "trace-me-12345"
    assert entries[-1]["status"] == 404 and entries[-1]["route"] == "unmatched"


async def test_access_log_has_method_route_status_and_duration(make_settings, log_lines):
    async with make_client(create_app(make_settings())) as c:
        await c.get("/health")
    entry = [e for e in log_lines() if e["event"] == "request.completed"][-1]
    assert entry["method"] == "GET" and entry["route"] == "/health" and entry["status"] == 200
    assert isinstance(entry["duration_ms"], float)


async def test_logs_and_errors_exclude_submitted_content_and_secrets(make_settings, log_lines):
    session_id = str(uuid.uuid4())
    settings = make_settings(
        ai_provider="gemini",
        gemini_api_key=FAKE_KEY,
        gemini_model="model-x",
        persistence_mode="postgres",
        database_url=FAKE_DB_URL,
        log_level="DEBUG",
    )

    class StubRepository:
        async def ping(self) -> bool:
            return True

    app = build_app(settings, provider=StubProvider(), repository=StubRepository())
    async with make_client(app) as c:
        responses = [
            await c.post(
                "/__test/body",
                json={"text": 5, "extra": SENTINEL_TEXT},
                headers={"X-Demo-Session-Id": session_id, "Authorization": "Bearer SENTINEL-TOKEN"},
            ),
            await c.post(
                "/__test/body",
                content=SENTINEL_TEXT.encode(),
                headers={"Content-Type": "application/json"},
            ),
            await c.get("/__test/boom", headers={"X-Demo-Session-Id": session_id}),
            await c.get("/api/v1/health/ready"),
            await c.get("/openapi.json"),
        ]
    logs = json.dumps(log_lines())
    everything = logs + "".join(r.text for r in responses)
    for forbidden in (SENTINEL_TEXT, "SENTINEL-TOKEN", session_id, FAKE_KEY, FAKE_DB_PASSWORD):
        assert forbidden not in everything, forbidden
    assert "internal failure" not in everything


async def test_unhandled_exception_logs_type_only(make_settings, log_lines):
    async with make_client(build_app(make_settings())) as c:
        response = await c.get("/__test/boom")
    assert response.status_code == 500
    entry = [e for e in log_lines() if e["event"] == "request.unhandled_error"][0]
    assert entry["error_type"] == "RuntimeError" and entry["error_code"] == "internal_error"
    assert SENTINEL_TEXT not in json.dumps(log_lines())


async def test_route_template_hides_path_parameters_and_includes_the_prefix(
    make_settings, log_lines
):
    app = create_app(make_settings())

    @app.get("/api/v1/__test/items/{item_id}")
    async def item(item_id: str) -> dict:
        return {"ok": True}

    async with make_client(app) as c:
        await c.get("/api/v1/__test/items/SENTINEL-IDENTIFIER-77")
        await c.get("/api/v1/health/ready")
        await c.get("/docs")
        await c.get("/random/SENTINEL-UNKNOWN-PATH")
    entries = [e for e in log_lines() if e["event"] == "request.completed"]
    assert [e["route"] for e in entries] == [
        "/api/v1/__test/items/{item_id}",
        "/api/v1/health/ready",
        "/docs",
        "unmatched",
    ]
    assert "SENTINEL" not in json.dumps(entries)
