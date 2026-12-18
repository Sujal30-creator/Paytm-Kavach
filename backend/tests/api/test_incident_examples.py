"""Task 13.3: the Phase 3 API captures validate against the models and match the backend today."""

import importlib.util
import json
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from pydantic import TypeAdapter

from app.main import create_app
from app.schemas.errors import ErrorResponse
from app.schemas.incident import (
    CreateIncidentRequest,
    DraftRequest,
    IncidentResponse,
    PatchRequest,
    PlanRequest,
    ProtectionPlan,
)
from tests.conftest import make_client

REPO = Path(__file__).resolve().parents[3]
DIR = REPO / "docs" / "examples" / "incidents" / "api"
GUIDE = REPO / "docs" / "incident-api-integration.md"
HANDOFF = REPO / "docs" / "frontend-handoff.md"


def load_generator():
    spec = importlib.util.spec_from_file_location(
        "generate_handoff_docs", REPO / "backend" / "scripts" / "generate_handoff_docs.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


GENERATOR = load_generator()
NAMES = GENERATOR.INCIDENT_EXAMPLE_NAMES


def load(name: str) -> dict:
    return json.loads((DIR / f"{name}.json").read_text(encoding="utf-8"))


def test_the_example_set_is_exactly_the_documented_list():
    assert {p.stem for p in DIR.glob("*.json")} == set(NAMES)
    assert len(NAMES) == len(set(NAMES)) == 21


@pytest.mark.parametrize("name", NAMES)
def test_every_example_validates_against_the_models(name):
    example = load(name)
    request, response = example["request"], example["response"]
    status, body, payload = response["status"], response["body"], request["body"]
    assert set(example) == {"description", "request", "response"}
    assert request["headers"] == ["X-Demo-Session-Id"]
    if status >= 400:
        parsed = ErrorResponse.model_validate(body)
        assert parsed.error.request_id == "0123456789abcdef"
    elif request["path"].endswith("/protection/plan"):
        plan = ProtectionPlan.model_validate(body)
        assert plan.meta.ai_used is False
    else:
        incident = IncidentResponse.model_validate(body)
        assert incident.meta.demo_only and incident.meta.complaint_submitted is False
        assert (
            incident.meta.payment_executed is False
            and incident.meta.request_id == "0123456789abcdef"
        )
    path, method = request["path"], request["method"]
    if path.endswith("/protection/plan"):
        PlanRequest.model_validate(payload)
    elif method == "POST" and path.endswith("/draft"):
        if name != "error_missing_consent":
            DraftRequest.model_validate(payload)
    elif method == "POST" and path.endswith("/incidents") and name != "error_unknown_field":
        CreateIncidentRequest.model_validate(payload)
    elif method == "PATCH":
        TypeAdapter(PatchRequest).validate_python(payload)
    if status == 201:
        assert response["location"] == f"/api/v1/incidents/{body['incident_id']}"
    else:
        assert response["location"] is None


def test_examples_are_deterministic_and_hold_no_secrets_real_identifiers_or_odd_times():
    for path in DIR.glob("*.json"):
        text = path.read_text(encoding="utf-8")
        assert not re.search(r"AIza|sk-[A-Za-z0-9]|postgres(ql)?(\+\w+)?://|supabase", text, re.I)
        assert "3f2b6c1e" not in text and "9c1d2e3f" not in text  # no demo session id
        for found in re.findall(
            r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", text
        ):
            assert found.startswith("00000000-0000-4000-8000-"), found
        for stamp in re.findall(
            r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d)", text
        ):
            assert re.fullmatch(r"2026-12-1[56]T\d\d:\d\d:00Z", stamp), stamp
        assert "KVC-DEMO-" not in text.replace("KVC-DEMO-ABCDEFGH", "")
        assert "[[" not in text


async def test_the_examples_match_what_the_backend_returns_today(make_settings):
    tick = iter(range(1, 1000))
    base = datetime(2026, 12, 15, 10, 0, 0, tzinfo=UTC)
    app = create_app(make_settings(), clock=lambda: base + timedelta(seconds=next(tick)))
    async with make_client(app) as client:
        live = await GENERATOR.build_incident_examples(client)
    assert set(live) == set(NAMES)
    for name, example in live.items():
        assert example == load(name), (
            f"{name} has drifted: run `uv run python scripts/generate_handoff_docs.py "
            "--base-url http://127.0.0.1:8000 --incidents` against a mock backend"
        )


def test_the_examples_cover_the_required_scenarios():
    body = lambda name: load(name)["response"]["body"]  # noqa: E731
    assert body("plan_unpaid_linked")["situation"]["key"] == "not_made_with_proposal"
    assert body("plan_unpaid_linked")["discrepancy"] is None
    assert body("plan_sensitive_information_hindi")["language"] == "hi"
    assert (
        body("plan_missing_information")["classification"]["other_reason"]
        == "insufficient_information"
    )
    created = body("create_standalone_incorrect_amount")
    assert created["plan"]["discrepancy"]["difference"] == "4500.00"
    assert (
        created["status"] == "guidance_available"
        and created["source"]["source_state"] == "not_linked"
    )
    assert body("create_linked_unpaid_request")["source"]["source_state"] == "available"
    assert body("draft_template_english")["draft"]["generation"]["execution"] == "template"
    ai = body("draft_ai_with_consent")
    assert ai["draft"]["generation"]["execution"] == "mock" and ai["ai_drafts"]["used"] == 1
    hindi = body("draft_ai_hindi_with_consent")
    assert hindi["draft"]["language"] == "hi"
    assert hindi["draft"]["discrepancy"]["difference"] == ai["draft"]["discrepancy"]["difference"]
    stale = body("patch_update_facts_makes_draft_stale")
    assert (
        stale["draft_state"] == "stale" and stale["draft"] is None and stale["stale_draft_notice"]
    )
    assert body("get_incident_with_stale_draft")["draft"] is None
    assert body("draft_regenerated_template")["draft"]["discrepancy"]["difference"] == "5500.00"
    assert body("patch_mark_reviewed")["status"] == "customer_reviewed"
    external = body("patch_report_external_submission")["external_submission"]
    assert external["verified"] is False and external["reported_by"] == "customer"
    assert body("patch_close")["status"] == "closed_by_customer"
    codes = {
        n: load(n)["response"]["body"]["error"]["code"] for n in NAMES if n.startswith("error_")
    }
    assert codes == {
        "error_other_session": "incident_not_found",
        "error_closed_incident": "incident_closed",
        "error_draft_limit_reached": "draft_limit_reached",
        "error_missing_consent": "validation_error",
        "error_invalid_transition": "invalid_transition",
        "error_unknown_field": "validation_error",
    }
    assert load("error_other_session")["response"]["status"] == 404
    assert load("error_draft_limit_reached")["response"]["status"] == 409


def test_the_guide_lists_every_example_and_the_handoff_points_to_it():
    text = GUIDE.read_text(encoding="utf-8")
    for name in NAMES:
        assert f"`{name}`" in text, name
    for section in (
        "## 4. Endpoints",
        "## 5. The seven screens",
        "## 7. UI states and errors",
        "## 8. Retry rules",
        "## 9. What the UI must never say",
        "## 11. TypeScript",
    ):
        assert section in text, section
    assert "```mermaid" in text and "stateDiagram" in text
    handoff = HANDOFF.read_text(encoding="utf-8")
    assert "incident-api-integration.md" in handoff and "nineteen operations" in handoff
    for code in (
        "incident_not_found",
        "incident_closed",
        "invalid_transition",
        "draft_limit_reached",
    ):
        assert f"`{code}`" in text and f"`{code}`" in handoff


def test_the_guide_documents_every_phase3_route_and_the_honesty_rules():
    text = GUIDE.read_text(encoding="utf-8")
    for route in (
        "POST /api/v1/protection/plan",
        "POST /api/v1/incidents",
        "GET /api/v1/incidents/{incident_id}",
        "POST /api/v1/incidents/{incident_id}/draft",
        "PATCH /api/v1/incidents/{incident_id}",
    ):
        assert route in text, route
    lowered = text.lower()
    for phrase in (
        "same `x-demo-session-id`",
        "never retry",
        "not a complaint number",
        "does not verify it",
        "machine-authored",
        "decimal",
    ):
        assert phrase in lowered or phrase.replace("`", "") in lowered, phrase


def test_the_typescript_types_name_every_response_field():
    text = GUIDE.read_text(encoding="utf-8")
    for field in IncidentResponse.model_fields:
        assert re.search(rf"\b{field}\??:", text), field
    for field in ("difference", "direction", "basis", "currency"):
        assert re.search(rf"\b{field}\??:", text), field
