"""The frontend handoff documents and example files must match the real backend behaviour."""

import importlib.util
import json
import re
from pathlib import Path

import pytest

from app.ai.mock.provider import load_fixtures
from app.core.errors import ERROR_SPECS
from app.schemas.analysis import AnalysisResponse
from app.schemas.errors import ErrorResponse
from app.schemas.health import HealthResponse, ReadinessResponse
from tests.conftest import session_headers

REPO = Path(__file__).resolve().parents[3]
DOCS = REPO / "docs"
EXAMPLES = DOCS / "examples"
HANDOFF = DOCS / "frontend-handoff.md"
FIXTURES = {f.id: f for f in load_fixtures()}
IMAGES = REPO / "backend" / "tests" / "ai" / "eval" / "images"
MANIFEST = json.loads((IMAGES / "manifest.json").read_text(encoding="utf-8"))["images"]

CAPTURED_ERRORS = {
    "validation_error",
    "invalid_session",
    "analysis_not_found",
    "payload_too_large",
    "unsupported_media_type",
    "invalid_image",
    "not_found",
    "method_not_allowed",
}


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def test_every_fixture_has_a_captured_response_that_validates_against_the_schema():
    names = {p.stem for p in (EXAMPLES / "analysis").glob("*.json")} - {"request"}
    assert names == set(FIXTURES)
    for name in names:
        parsed = AnalysisResponse.model_validate(load(EXAMPLES / "analysis" / f"{name}.json"))
        assert parsed.meta.provider == "mock" and parsed.meta.verification_performed is False


@pytest.mark.parametrize("fixture_id", sorted(FIXTURES))
async def test_captured_results_match_what_the_backend_returns_today(client, fixture_id):
    fixture = FIXTURES[fixture_id]
    if fixture.image_sha256:
        entry = next(e for e in MANIFEST if e["fixture_id"] == fixture_id)
        data = (IMAGES / entry["files"]["png"]).read_bytes()
        response = await client.post(
            "/api/v1/analysis/image",
            files={"file": ("x.png", data, "image/png")},
            headers=session_headers(),
        )
    else:
        sample = fixture.samples[0] if fixture.samples else "an unregistered message"
        response = await client.post(
            "/api/v1/analysis/text", json={"text": sample}, headers=session_headers()
        )
    live = response.json()
    captured = load(EXAMPLES / "analysis" / f"{fixture_id}.json")
    assert live["result"] == captured["result"]
    assert live["status"] == captured["status"]
    assert {k: v for k, v in live["meta"].items() if k != "request_id"} == {
        k: v for k, v in captured["meta"].items() if k != "request_id"
    }


def test_error_examples_use_the_envelope_and_the_registry_messages():
    seen: set[str] = set()
    for path in (EXAMPLES / "errors").rglob("*.json"):
        body = ErrorResponse.model_validate(load(path))
        assert body.error.code == path.stem
        if path.stem != "validation_error":
            assert body.error.message == ERROR_SPECS[path.stem].message
        seen.add(path.stem)
    assert seen == set(ERROR_SPECS)
    captured = {p.stem for p in (EXAMPLES / "errors").glob("*.json")}
    assert captured == CAPTURED_ERRORS
    illustrative = {p.stem for p in (EXAMPLES / "errors" / "illustrative").glob("*.json")}
    assert illustrative == set(ERROR_SPECS) - CAPTURED_ERRORS


def test_health_and_readiness_examples_validate():
    HealthResponse.model_validate(load(EXAMPLES / "health.json"))
    readiness = ReadinessResponse.model_validate(load(EXAMPLES / "readiness.json"))
    assert readiness.dependencies.database.status == "disabled"
    assert readiness.dependencies.ai_provider.status == "operational"
    assert readiness.dependencies.analysis_store.status == "operational"


def test_handoff_document_contains_every_fixture_message_and_error_code():
    text = HANDOFF.read_text(encoding="utf-8")
    for fixture in FIXTURES.values():
        for sample in fixture.samples:
            assert sample in text, fixture.id
    for code in ERROR_SPECS:
        assert f"`{code}`" in text, code


def test_handoff_document_covers_the_integration_essentials():
    text = HANDOFF.read_text(encoding="utf-8")
    for phrase in (
        "NEXT_PUBLIC_API_BASE_URL",
        'CORS_ORIGINS=["http://localhost:3000"]',
        "X-Demo-Session-Id",
        "crypto.randomUUID()",
        "Location",
        "X-Request-ID",
        "requested_amount_grounding",
        "not_checkable",
        "amount_ambiguity",
        "never convert",
        "not the error envelope",
        "synthetic",
        "uv run uvicorn app.main:create_app --factory",
        "without a Gemini key",
    ):
        assert phrase.lower() in text.lower(), phrase
    assert not re.search(r"\bis safe\b", text.replace("whether a payment is safe", ""))


def test_catalogue_matches_a_fresh_render_from_the_code():
    spec = importlib.util.spec_from_file_location(
        "generate_handoff_docs", REPO / "backend" / "scripts" / "generate_handoff_docs.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    rendered = module.render_catalogue(module.catalogue_rows_in_process())
    assert (DOCS / "mock-fixture-catalogue.md").read_text(encoding="utf-8") == rendered
