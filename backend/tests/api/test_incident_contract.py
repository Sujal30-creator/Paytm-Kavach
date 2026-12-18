"""Task 12.2: OpenAPI and HTTP contract checks for the five Phase 3 operations."""

import re
from uuid import uuid4

import pytest

from tests.api.operations_contract import (
    ALL_OPERATIONS,
    ML_OPERATIONS,
    MVP_OPERATIONS,
    operations_of,
)
from tests.conftest import SESSION_A, SESSION_B, session_headers
from tests.incident_api_helpers import (
    AI,
    INCIDENTS,
    PLAN,
    TEMPLATE,
    CountingProvider,
    analysis_and_assessment,
    api,
    build_app,
    create_body,
    create_incident,
    draft_url,
    facts_body,
)

A = session_headers(SESSION_A)
B = session_headers(SESSION_B)
PREFIX = "/api/v1"
PHASE3 = {
    ("post", "/api/v1/protection/plan"): "200",
    ("post", "/api/v1/incidents"): "201",
    ("get", "/api/v1/incidents/{incident_id}"): "200",
    ("patch", "/api/v1/incidents/{incident_id}"): "200",
    ("post", "/api/v1/incidents/{incident_id}/draft"): "200",
}
HTTP_METHODS = {"get", "post", "put", "patch", "delete", "options", "head"}


def test_nineteen_http_operations_are_registered_not_nineteen_paths(make_settings):
    schema = build_app(make_settings).openapi()
    paths = schema["paths"]
    operations = {(m, p) for p, item in paths.items() for m in item if m in HTTP_METHODS}
    assert len(operations) == 19
    assert operations_of(schema) == ALL_OPERATIONS  # the exact method and path set
    assert len(MVP_OPERATIONS) == 14 and len(ML_OPERATIONS) == 5
    assert len(paths) < len(operations)  # several paths carry more than one operation
    assert set(PHASE3) <= operations


@pytest.mark.parametrize(("method", "path"), sorted(PHASE3))
def test_each_phase3_operation_documents_its_session_header_status_and_errors(
    make_settings, method, path
):
    schema = build_app(make_settings).openapi()
    operation = schema["paths"][path][method]
    assert PHASE3[(method, path)] in operation["responses"]
    declared = {p["name"]: p for p in operation.get("parameters", [])}
    assert declared["X-Demo-Session-Id"]["in"] == "header"
    if "{incident_id}" in path:
        assert declared["incident_id"]["in"] == "path"
        assert declared["incident_id"]["schema"]["format"] == "uuid"
    assert "422" in operation["responses"] or "404" in operation["responses"]
    assert re.search(r"demo", operation.get("description", "") + operation["summary"], re.I)
    for status, body in operation["responses"].items():
        if status.startswith(("4", "5")) and status != "422":
            assert "ErrorResponse" in str(body), status


def test_response_models_are_the_documented_ones(make_settings):
    schema = build_app(make_settings).openapi()
    responses = {
        key: schema["paths"][key[1]][key[0]]["responses"][status]["content"]["application/json"][
            "schema"
        ]["$ref"].rsplit("/", 1)[1]
        for key, status in PHASE3.items()
    }
    assert responses[("post", f"{PREFIX}/protection/plan")] == "ProtectionPlan"
    assert {v for k, v in responses.items() if k[1] != f"{PREFIX}/protection/plan"} == {
        "IncidentResponse"
    }


async def test_success_statuses_and_the_location_header(make_settings):
    async with api(build_app(make_settings)) as c:
        plan = await c.post(PLAN, json=facts_body(), headers=A)
        created = await c.post(INCIDENTS, json=create_body(), headers=A)
        iid = created.json()["incident_id"]
        got = await c.get(f"{INCIDENTS}/{iid}", headers=A)
        drafted = await c.post(draft_url(iid), json=TEMPLATE, headers=A)
        patched = await c.patch(f"{INCIDENTS}/{iid}", json={"action": "mark_reviewed"}, headers=A)
    assert [r.status_code for r in (plan, created, got, drafted, patched)] == [
        200,
        201,
        200,
        200,
        200,
    ]
    assert created.headers["location"] == f"{PREFIX}/incidents/{iid}"
    for response in (plan, got, drafted, patched):
        assert "location" not in response.headers


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("post", PLAN, {"surprise": "SENTINEL-EXTRA-VALUE"}),
        ("post", INCIDENTS, {**create_body(), "surprise": "SENTINEL-EXTRA-VALUE"}),
        ("post", "DRAFT", {**TEMPLATE, "surprise": "SENTINEL-EXTRA-VALUE"}),
        ("patch", "ONE", {"action": "close", "surprise": "SENTINEL-EXTRA-VALUE"}),
        (
            "patch",
            "ONE",
            {
                "action": "update_facts",
                "customer_confirmed": True,
                "facts": {**facts_body(), "surprise": "SENTINEL-EXTRA-VALUE"},
            },
        ),
        (
            "patch",
            "ONE",
            {
                "action": "update_facts",
                "customer_confirmed": True,
                "facts": facts_body(),
                "surprise": "SENTINEL-EXTRA-VALUE",
            },
        ),
    ],
)
async def test_unexpected_fields_are_rejected_with_the_standard_envelope(
    make_settings, method, path, body
):
    async with api(build_app(make_settings)) as c:
        iid = (await create_incident(c))["incident_id"]
        url = {"DRAFT": draft_url(iid), "ONE": f"{INCIDENTS}/{iid}"}.get(path, path)
        r = await getattr(c, method)(url, json=body, headers=A)
    assert r.status_code == 422
    error = r.json()["error"]
    assert error["code"] == "validation_error" and set(error) == {
        "code",
        "message",
        "details",
        "request_id",
    }
    assert error["request_id"] == r.headers["x-request-id"]
    assert "SENTINEL-EXTRA-VALUE" not in r.text  # the field is named, its value is never echoed


async def test_every_documented_error_uses_the_envelope_and_a_matching_request_id(make_settings):
    async with api(build_app(make_settings)) as c:
        iid = (await create_incident(c))["incident_id"]
        await c.patch(f"{INCIDENTS}/{iid}", json={"action": "close"}, headers=A)
        cases = {
            "invalid_session": await c.get(f"{INCIDENTS}/{iid}"),
            "incident_not_found": await c.get(f"{INCIDENTS}/{uuid4()}", headers=A),
            "incident_closed": await c.patch(
                f"{INCIDENTS}/{iid}", json={"action": "close"}, headers=A
            ),
            "validation_error": await c.post(INCIDENTS, json={}, headers=A),
            "payload_too_large": await c.post(INCIDENTS, json={"x": "y" * 17000}, headers=A),
            "invalid_transition": await c.post(draft_url(iid), json=TEMPLATE, headers=A),
        }
    # a closed incident also answers a draft with incident_closed, so the transition case is
    # asserted through its own scenario in test_incidents.py. Here only the envelope matters.
    for code, r in cases.items():
        error = r.json()["error"]
        assert set(error) == {"code", "message", "details", "request_id"}, code
        assert error["request_id"] == r.headers["x-request-id"], code
        assert error["message"] and "Traceback" not in error["message"]
    assert cases["invalid_session"].json()["error"]["code"] == "invalid_session"
    assert cases["incident_not_found"].json()["error"]["code"] == "incident_not_found"
    assert cases["validation_error"].status_code == 422
    assert cases["payload_too_large"].status_code == 413


async def test_missing_expired_and_foreign_incidents_are_indistinguishable(make_settings):
    from tests.incident_api_helpers import Clock

    clock = Clock()
    async with api(build_app(make_settings, clock=clock)) as c:
        iid = (await create_incident(c))["incident_id"]
        foreign = await c.get(f"{INCIDENTS}/{iid}", headers=B)
        missing = await c.get(f"{INCIDENTS}/{uuid4()}", headers=A)
        clock.advance(hours=25)
        expired = await c.get(f"{INCIDENTS}/{iid}", headers=A)
    bodies = [{**r.json()["error"], "request_id": None} for r in (foreign, missing, expired)]
    assert bodies[0] == bodies[1] == bodies[2]
    assert foreign.status_code == missing.status_code == expired.status_code == 404


async def test_get_never_changes_stored_state(make_settings):
    app = build_app(make_settings)
    async with api(app) as c:
        iid = (await create_incident(c))["incident_id"]
        await c.post(draft_url(iid), json=TEMPLATE, headers=A)
        repository = app.state.container.incident_repository
        before = [r.model_dump_json() for r in repository._records.values()]
        for _ in range(3):
            assert (await c.get(f"{INCIDENTS}/{iid}", headers=A)).status_code == 200
        await c.get(f"{INCIDENTS}/{uuid4()}", headers=A)
        await c.get(f"{INCIDENTS}/{iid}", headers=B)
    assert [r.model_dump_json() for r in repository._records.values()] == before


async def test_planning_and_template_drafting_make_no_ai_call_but_ai_mode_does(make_settings):
    provider = CountingProvider()
    async with api(build_app(make_settings, provider=provider)) as c:
        analysis_id, assessment_id = await analysis_and_assessment(c)
        analysis_calls = provider.analysis_calls
        await c.post(
            PLAN, json={"analysis_id": analysis_id, "assessment_id": assessment_id}, headers=A
        )
        iid = (await create_incident(c))["incident_id"]
        await c.post(draft_url(iid), json=TEMPLATE, headers=A)
        await c.post(draft_url(iid), json={**TEMPLATE, "language": "hi"}, headers=A)
        assert provider.draft_calls == 0 and provider.analysis_calls == analysis_calls
        await c.post(draft_url(iid), json=AI, headers=A)
    assert provider.draft_calls == 1


async def test_every_incident_response_carries_the_demo_only_flags(make_settings):
    async with api(build_app(make_settings)) as c:
        created = await c.post(INCIDENTS, json=create_body(), headers=A)
        iid = created.json()["incident_id"]
        responses = [
            created,
            await c.get(f"{INCIDENTS}/{iid}", headers=A),
            await c.post(draft_url(iid), json=TEMPLATE, headers=A),
            await c.patch(f"{INCIDENTS}/{iid}", json={"action": "mark_reviewed"}, headers=A),
            await c.patch(f"{INCIDENTS}/{iid}", json={"action": "close"}, headers=A),
        ]
        plan = (await c.post(PLAN, json=facts_body(), headers=A)).json()
    for response in responses:
        meta = response.json()["meta"]
        assert meta["demo_only"] is True and meta["complaint_submitted"] is False
        assert meta["payment_executed"] is False and "Demo only" in meta["notice"]
    assert plan["meta"]["ai_used"] is False
    assert "demo_no_complaint_submitted" in [x["code"] for x in plan["limitations"]]


async def test_cors_preflight_for_every_phase3_route_and_exposed_headers(make_settings):
    origin = "http://localhost:3000"
    app = build_app(make_settings, settings={"cors_origins": [origin]})
    iid = uuid4()
    routes = [
        ("POST", PLAN),
        ("POST", INCIDENTS),
        ("GET", f"{INCIDENTS}/{iid}"),
        ("PATCH", f"{INCIDENTS}/{iid}"),
        ("POST", draft_url(str(iid))),
    ]
    async with api(app) as c:
        for method, path in routes:
            r = await c.options(
                path,
                headers={
                    "Origin": origin,
                    "Access-Control-Request-Method": method,
                    "Access-Control-Request-Headers": "content-type,x-demo-session-id",
                },
            )
            assert r.status_code == 200 and method in r.headers["access-control-allow-methods"], (
                path
            )
            assert "x-demo-session-id" in r.headers["access-control-allow-headers"].lower()
        created = await c.post(INCIDENTS, json=create_body(), headers={**A, "Origin": origin})
    exposed = created.headers["access-control-expose-headers"]
    assert "Location" in exposed and "X-Request-ID" in exposed and "Retry-After" in exposed
    assert created.headers["access-control-allow-origin"] == origin
