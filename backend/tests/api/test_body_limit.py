"""Request-body limit tests on a small test app."""

import httpx
import pytest
from fastapi import FastAPI, Request

from app.core.error_handlers import register_exception_handlers
from app.core.middleware import BodyLimitMiddleware, RequestContextMiddleware

LIMIT = 1000
CHUNK = 100


def build_app() -> tuple[FastAPI, dict[str, int]]:
    consumed = {"bytes": 0}
    app = FastAPI()
    register_exception_handlers(app)

    @app.post("/limited")
    async def limited(request: Request) -> dict:
        async for chunk in request.stream():
            consumed["bytes"] += len(chunk)
        return {"received": consumed["bytes"]}

    @app.post("/unlimited")
    async def unlimited(request: Request) -> dict:
        return {"received": len(await request.body())}

    app.add_middleware(BodyLimitMiddleware, limits={("POST", "/limited"): LIMIT})
    app.add_middleware(RequestContextMiddleware)
    return app, consumed


def client(app: FastAPI) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")


async def chunks(total: int):
    sent = 0
    while sent < total:
        n = min(CHUNK, total - sent)
        yield b"x" * n
        sent += n


async def test_body_within_the_limit_passes():
    app, _ = build_app()
    async with client(app) as c:
        response = await c.post("/limited", content=b"x" * LIMIT)
    assert response.status_code == 200 and response.json() == {"received": LIMIT}


async def test_declared_content_length_over_the_limit_is_rejected_before_reading():
    app, consumed = build_app()
    async with client(app) as c:
        response = await c.post("/limited", content=b"x" * (LIMIT + 1))
    assert response.status_code == 413
    body = response.json()["error"]
    assert (
        body["code"] == "payload_too_large"
        and body["request_id"] == response.headers["X-Request-ID"]
    )
    assert consumed["bytes"] == 0


async def test_chunked_body_without_content_length_is_stopped_at_the_limit():
    app, consumed = build_app()
    async with client(app) as c:
        request = c.build_request("POST", "/limited", content=chunks(50_000))
        assert "content-length" not in request.headers
        response = await c.send(request)
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "payload_too_large"
    assert consumed["bytes"] <= LIMIT  # nothing beyond the limit reaches the application


async def test_chunked_body_within_the_limit_passes():
    app, _ = build_app()
    async with client(app) as c:
        response = await c.post("/limited", content=chunks(LIMIT))
    assert response.status_code == 200


async def test_routes_without_a_limit_are_unaffected():
    app, _ = build_app()
    async with client(app) as c:
        response = await c.post("/unlimited", content=b"x" * 50_000)
    assert response.status_code == 200


@pytest.mark.parametrize("header", ["abc", "-"])
async def test_malformed_content_length_does_not_bypass_counting(header):
    app, consumed = build_app()
    async with client(app) as c:
        request = c.build_request("POST", "/limited", content=chunks(5000))
        request.headers["content-length"] = header
        response = await c.send(request)
    assert response.status_code == 413


# ---- Milestone 2.5: pattern limits for routes with a path parameter -----------------------------
import re  # noqa: E402


def pattern_app() -> FastAPI:
    app = FastAPI()
    register_exception_handlers(app)

    @app.post("/items/{item_id}/confirm")
    async def confirm(item_id: str, request: Request) -> dict:
        return {"received": len(await request.body())}

    @app.post("/items/{item_id}/other")
    async def other(item_id: str, request: Request) -> dict:
        return {"received": len(await request.body())}

    app.add_middleware(
        BodyLimitMiddleware,
        limits={},
        pattern_limits=[("POST", re.compile(r"/items/[^/]+/confirm"), LIMIT)],
    )
    app.add_middleware(RequestContextMiddleware)
    return app


async def test_a_pattern_limit_matches_a_dynamic_path_and_only_that_path():
    async with client(pattern_app()) as c:
        ok = await c.post("/items/abc/confirm", content=b"x" * LIMIT)
        big = await c.post("/items/abc/confirm", content=b"x" * (LIMIT + 1))
        elsewhere = await c.post("/items/abc/other", content=b"x" * (LIMIT * 5))
        deeper = await c.post("/items/abc/confirm/extra", content=b"x" * 10)
    assert ok.status_code == 200
    assert big.status_code == 413 and big.json()["error"]["code"] == "payload_too_large"
    assert big.json()["error"]["request_id"] == big.headers["X-Request-ID"]
    assert elsewhere.status_code == 200  # unrelated routes are unaffected
    assert deeper.status_code == 404


async def test_a_pattern_limit_counts_streamed_bodies_without_a_content_length():
    async with client(pattern_app()) as c:
        over = await c.post("/items/abc/confirm", content=chunks(LIMIT + CHUNK))
        exact = await c.post("/items/abc/confirm", content=chunks(LIMIT))
    assert over.status_code == 413
    assert exact.status_code == 200
