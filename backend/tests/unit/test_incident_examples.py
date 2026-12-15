"""The Phase 3 example JSON files are generated from, and validated against, the real schemas."""

import json

import pytest
from pydantic import TypeAdapter

from app.schemas.incident import (
    CreateIncidentRequest,
    DraftRequest,
    DraftView,
    IncidentResponse,
    PatchRequest,
    PlanRequest,
    ProtectionPlan,
)
from tests.incident_examples import EXAMPLES_DIR, build_examples, render

EXAMPLES = build_examples()


@pytest.mark.parametrize("name", sorted(EXAMPLES))
def test_each_example_file_matches_what_the_code_produces(name):
    path = EXAMPLES_DIR / f"{name}.json"
    assert path.exists(), f"run: uv run python -m tests.incident_examples ({name})"
    assert path.read_text(encoding="utf-8") == render(EXAMPLES[name])


def test_examples_validate_against_the_implemented_schemas_and_use_current_field_names():
    for name, value in EXAMPLES.items():
        text = json.dumps(value)
        for legacy in ("payment_made", "loss_reported", "suggested_category", "details_collected"):
            assert legacy not in text, (name, legacy)
        if name.startswith("plan_"):
            plan = ProtectionPlan.model_validate(value)
            assert "primary_category" in value["classification"]
            assert plan.meta.ai_used is False
        elif name.startswith("draft_"):
            DraftView.model_validate(value)
        elif name.startswith("incident_"):
            response = IncidentResponse.model_validate(value)
            assert response.meta.demo_only and response.meta.complaint_submitted is False
            assert response.meta.request_id == "0123456789abcdef"
            assert response.demo_reference in ("KVC-DEMO-ABCDEFGH", "KVC-DEMO-JKLMNPQR")
        elif name.startswith("request_plan_"):
            PlanRequest.model_validate(value)
        elif name.startswith("request_incident_create_") or name.startswith("create_request_"):
            CreateIncidentRequest.model_validate(value)
            assert "payment_status" in value and "primary_category" in value
        elif name.startswith("request_incident_draft_"):
            DraftRequest.model_validate(value)
        elif name.startswith("request_incident_"):
            TypeAdapter(PatchRequest).validate_python(value)
        else:
            raise AssertionError(f"unclassified example {name}")


def test_no_example_directory_file_is_orphaned():
    assert {p.stem for p in EXAMPLES_DIR.glob("*.json")} == set(EXAMPLES)
