"""The Phase 2 example files must validate against the models and match the backend today."""

import importlib.util
import json
import re
from pathlib import Path

import pytest

from app.main import create_app
from app.schemas.errors import ErrorResponse
from app.schemas.payment import (
    AssessmentResponse,
    AssessRequest,
    ConfirmationResponse,
    ConfirmRequest,
    MerchantDirectoryResponse,
)
from tests.conftest import make_client

REPO = Path(__file__).resolve().parents[3]
DIR = REPO / "docs" / "examples" / "payments"


def load_generator():
    spec = importlib.util.spec_from_file_location(
        "generate_handoff_docs", REPO / "backend" / "scripts" / "generate_handoff_docs.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


GENERATOR = load_generator()


def load(name: str) -> dict:
    return json.loads((DIR / f"{name}.json").read_text(encoding="utf-8"))


def test_the_example_set_is_exactly_the_documented_list():
    assert {p.stem for p in DIR.glob("*.json")} == set(GENERATOR.EXAMPLE_NAMES)
    assert len(GENERATOR.EXAMPLE_NAMES) == 22


@pytest.mark.parametrize("name", GENERATOR.EXAMPLE_NAMES)
def test_every_example_validates_against_the_models(name):
    example = load(name)
    status, body = example["response"]["status"], example["response"]["body"]
    request = example["request"]["body"]
    if status >= 400:
        parsed = ErrorResponse.model_validate(body)
        assert parsed.error.request_id == "0123456789abcdef"
    elif name == "merchant_directory":
        directory = MerchantDirectoryResponse.model_validate(body)
        assert len(directory.merchants) == 8
    elif example["request"]["path"].endswith("/confirm"):
        ConfirmationResponse.model_validate(body)
    else:
        parsed = AssessmentResponse.model_validate(body)
        assert parsed.meta.payment_executed is False and parsed.meta.ai_used is False
    if example["request"]["path"] == "/api/v1/payments/assess":
        AssessRequest.model_validate(request)
    elif example["request"]["path"].endswith("/confirm"):
        ConfirmRequest.model_validate(request)


def test_examples_hold_no_secrets_real_identifiers_or_times():
    for path in DIR.glob("*.json"):
        text = path.read_text(encoding="utf-8")
        assert not re.search(r"AIza|sk-[A-Za-z0-9]|postgres(ql)?(\+\w+)?://|supabase", text, re.I)
        assert "3f2b6c1e" not in text and "9c1d2e3f" not in text  # no demo session id
        assert not re.search(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d+)?\+", text)
        for found in re.findall(
            r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", text
        ):
            assert found.startswith("00000000-0000-4000-8000-"), found


async def test_the_examples_match_what_the_backend_returns_today(make_settings):
    app = create_app(make_settings())
    async with make_client(app) as client:
        live = await GENERATOR.build_payment_examples(client)
    assert set(live) == set(GENERATOR.EXAMPLE_NAMES)
    for name, example in live.items():
        assert example == load(name), (
            f"{name} has drifted: run `uv run python scripts/generate_handoff_docs.py "
            "--base-url http://127.0.0.1:8000 --payments` against a mock backend"
        )


def test_the_examples_cover_the_required_scenarios():
    outcomes = {
        name: load(name)["response"]["body"].get("outcome") for name in GENERATOR.EXAMPLE_NAMES
    }
    assert outcomes["assess_exact_match"] == "no_detected_mismatch"
    assert outcomes["assess_significant_overpayment"] == "strong_warning"
    assert outcomes["assess_underpayment"] == "review_required"
    assert outcomes["assess_recipient_mismatch"] == "strong_warning"
    assert outcomes["assess_unknown_recipient"] == "review_required"
    assert outcomes["assess_confirmation_required"] == "confirmation_required"
    assert outcomes["assess_ambiguous_candidates"] == "confirmation_required"
    assert outcomes["assess_insufficient_information"] == "insufficient_information"
    assert outcomes["assess_hindi_overpayment"] == "strong_warning"
    assert load("assess_hindi_overpayment")["response"]["body"]["warning"]["language"] == "hi"
    assert load("error_stale_confirmation")["response"]["status"] == 409
    assert load("error_assessment_not_found_other_session")["response"]["status"] == 404


# ---- the integration guide must keep up with the examples and the contract -----------------

GUIDE = REPO / "docs" / "payment-api-integration.md"
HANDOFF = REPO / "docs" / "frontend-handoff.md"


def test_the_guide_lists_every_example_file_and_the_handoff_points_to_it():
    text = GUIDE.read_text(encoding="utf-8")
    for name in GENERATOR.EXAMPLE_NAMES:
        assert f"`{name}`" in text or f"{name}.json" in text, name
    assert "payment-api-integration.md" in HANDOFF.read_text(encoding="utf-8")


def test_the_guide_states_the_required_rules():
    text = GUIDE.read_text(encoding="utf-8").lower()
    for phrase in (
        "decimal string",
        "do not calculate the risk outcome",
        "does **not** execute",
        "matches a synthetic demo directory entry",
        "not authentication",
        "crypto.randomuuid()",
    ):
        assert phrase in text, phrase
    for phrase in ("formdata", "content-type", "stale_confirmation", "silently retry", "16 kib"):
        assert phrase in text, phrase
    assert "has **not** been reviewed by native" in text or "not** been reviewed" in text


def test_the_guide_names_every_registered_phase_2_error_code_and_language():
    text = GUIDE.read_text(encoding="utf-8")
    for code in (
        "confirmation_not_applicable",
        "invalid_candidate",
        "unsupported_currency",
        "stale_confirmation",
        "assessment_not_found",
        "payload_too_large",
    ):
        assert f"`{code}`" in text, code
    assert '"hi"' in text and '"en"' in text


def test_the_typescript_types_name_every_response_field():
    text = GUIDE.read_text(encoding="utf-8")
    for model in (AssessmentResponse, ConfirmationResponse, MerchantDirectoryResponse):
        for field in model.model_fields:
            assert field in text, (model.__name__, field)
