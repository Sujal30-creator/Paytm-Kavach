"""CORS behaviour (design 6.1)."""

from app.main import create_app
from tests.conftest import make_client

ORIGIN = "http://localhost:3000"
PREFLIGHT = {
    "Origin": ORIGIN,
    "Access-Control-Request-Method": "POST",
    "Access-Control-Request-Headers": "content-type,x-demo-session-id,x-request-id",
}


async def test_preflight_for_allowed_origin(make_settings):
    app = create_app(make_settings(cors_origins=[ORIGIN]))
    async with make_client(app) as c:
        response = await c.options("/api/v1/health/ready", headers=PREFLIGHT)
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == ORIGIN
    allowed_methods = response.headers["access-control-allow-methods"]
    assert (
        "POST" in allowed_methods and "GET" in allowed_methods and "DELETE" not in allowed_methods
    )
    allowed_headers = response.headers["access-control-allow-headers"].lower()
    assert "x-demo-session-id" in allowed_headers and "x-request-id" in allowed_headers
    assert response.headers["access-control-max-age"] == "600"
    assert "access-control-allow-credentials" not in response.headers


async def test_preflight_for_other_origin_is_not_allowed(make_settings):
    app = create_app(make_settings(cors_origins=[ORIGIN]))
    async with make_client(app) as c:
        response = await c.options(
            "/api/v1/health/ready", headers={**PREFLIGHT, "Origin": "http://evil.example.test"}
        )
    assert "access-control-allow-origin" not in response.headers


async def test_actual_response_exposes_headers_for_allowed_origin(make_settings):
    app = create_app(make_settings(cors_origins=[ORIGIN]))
    async with make_client(app) as c:
        response = await c.get("/health", headers={"Origin": ORIGIN})
    assert response.headers["access-control-allow-origin"] == ORIGIN
    exposed = response.headers["access-control-expose-headers"].lower()
    assert "x-request-id" in exposed and "location" in exposed and "retry-after" in exposed
    assert "access-control-allow-credentials" not in response.headers


async def test_error_responses_also_carry_cors_headers(make_settings):
    app = create_app(make_settings(cors_origins=[ORIGIN]))
    async with make_client(app) as c:
        response = await c.get("/nope", headers={"Origin": ORIGIN})
    assert response.status_code == 404
    assert response.headers["access-control-allow-origin"] == ORIGIN


async def test_empty_origin_list_disables_cross_origin_access(make_settings):
    app = create_app(make_settings(cors_origins=[]))
    async with make_client(app) as c:
        simple = await c.get("/health", headers={"Origin": ORIGIN})
        preflight = await c.options("/api/v1/health/ready", headers=PREFLIGHT)
    assert "access-control-allow-origin" not in simple.headers
    assert "access-control-allow-origin" not in preflight.headers
