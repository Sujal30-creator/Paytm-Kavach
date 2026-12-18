"""GET /api/v1/analysis/{analysis_id}: ownership, expiry and identical 404 bodies."""

import uuid
from datetime import UTC, datetime, timedelta

from app.ai.mock.provider import load_fixtures
from app.main import create_app
from tests.api.operations_contract import ANALYSIS_PATHS
from tests.conftest import SESSION_A, SESSION_B, make_client, session_headers

SAMPLE = next(s for f in load_fixtures() for s in f.samples)
POST = "/api/v1/analysis/text"


def comparable(error_body: dict) -> dict:
    error = dict(error_body["error"])
    error.pop("request_id")
    return error


class MutableClock:
    def __init__(self) -> None:
        self.now = datetime(2026, 12, 13, 10, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


async def test_same_session_retrieves_the_saved_analysis_at_the_location(client):
    created = await client.post(POST, json={"text": SAMPLE}, headers=session_headers())
    fetched = await client.get(created.headers["Location"], headers=session_headers())
    assert fetched.status_code == 200
    a, b = created.json(), fetched.json()
    assert a["analysis_id"] == b["analysis_id"]
    for key in ("input_type", "status", "created_at", "expires_at", "result"):
        assert a[key] == b[key]
    assert b["meta"]["request_id"] == fetched.headers["X-Request-ID"] != a["meta"]["request_id"]
    assert {k: v for k, v in a["meta"].items() if k != "request_id"} == {
        k: v for k, v in b["meta"].items() if k != "request_id"
    }


async def test_other_session_missing_and_expired_records_share_one_404_body(make_settings):
    clock = MutableClock()
    app = create_app(make_settings(analysis_retention_hours=1), clock=clock)
    async with make_client(app) as c:
        created = await c.post(POST, json={"text": SAMPLE}, headers=session_headers(SESSION_A))
        location = created.headers["Location"]

        other_session = await c.get(location, headers=session_headers(SESSION_B))
        missing = await c.get(
            f"/api/v1/analysis/{uuid.uuid4()}", headers=session_headers(SESSION_A)
        )

        assert (await c.get(location, headers=session_headers(SESSION_A))).status_code == 200
        clock.now += timedelta(hours=1)
        expired = await c.get(location, headers=session_headers(SESSION_A))

    for response in (other_session, missing, expired):
        assert response.status_code == 404
        assert response.json()["error"]["request_id"] == response.headers["X-Request-ID"]
    assert (
        comparable(other_session.json()) == comparable(missing.json()) == comparable(expired.json())
    )
    assert comparable(missing.json()) == {
        "code": "analysis_not_found",
        "message": "No analysis was found with this identifier.",
        "details": None,
    }
    assert other_session.text.replace(other_session.headers["X-Request-ID"], "") == (
        missing.text.replace(missing.headers["X-Request-ID"], "")
    )


async def test_retrieval_requires_a_valid_session_header(client):
    created = await client.post(POST, json={"text": SAMPLE}, headers=session_headers())
    location = created.headers["Location"]
    for headers in ({}, {"X-Demo-Session-Id": "nope"}):
        response = await client.get(location, headers=headers)
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "invalid_session"


async def test_invalid_analysis_id_is_a_validation_error(client):
    response = await client.get("/api/v1/analysis/not-a-uuid", headers=session_headers())
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    assert error["details"]["fields"][0]["location"] == "path.analysis_id"
    assert "not-a-uuid" not in response.text


async def test_sessions_are_isolated_in_both_directions(client):
    a = await client.post(POST, json={"text": SAMPLE}, headers=session_headers(SESSION_A))
    b = await client.post(POST, json={"text": SAMPLE}, headers=session_headers(SESSION_B))
    assert (
        await client.get(a.headers["Location"], headers=session_headers(SESSION_A))
    ).status_code == 200
    assert (
        await client.get(b.headers["Location"], headers=session_headers(SESSION_B))
    ).status_code == 200
    assert (
        await client.get(a.headers["Location"], headers=session_headers(SESSION_B))
    ).status_code == 404
    assert (
        await client.get(b.headers["Location"], headers=session_headers(SESSION_A))
    ).status_code == 404


async def test_there_is_no_endpoint_that_lists_or_searches_analyses(client):
    for path in ("/api/v1/analysis", "/api/v1/analysis/", "/api/v1/analyses"):
        response = await client.get(path, headers=session_headers())
        assert response.status_code in (404, 405, 307)
    schema = (await client.get("/openapi.json")).json()
    analysis_paths = sorted(p for p in schema["paths"] if "analysis" in p)
    # Milestone 2.4 added confirm; the ML milestone added semantic-match (a stateless check that
    # stores nothing). Nothing lists, searches or deletes analyses.
    assert analysis_paths == ANALYSIS_PATHS
    for path in analysis_paths:
        assert set(schema["paths"][path]) <= {"get", "post"}
    assert set(schema["paths"]["/api/v1/analysis/semantic-match"]) == {"post"}
    assert set(schema["paths"]["/api/v1/analysis/{analysis_id}"]) == {"get"}
