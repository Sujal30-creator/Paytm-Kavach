"""OpenAPI consistency: every endpoint, schema, documented error and the AI-processing notice."""

import pytest

from app.core.errors import ERROR_SPECS
from tests.ai.fakes import SYNTHETIC_KEY

ROUTES = {
    ("get", "/health"): {"200"},
    ("get", "/api/v1/health/ready"): {"200", "503"},
    ("post", "/api/v1/analysis/text"): {"201", "413", "422", "429", "502", "503", "504"},
    ("post", "/api/v1/analysis/image"): {"201", "413", "415", "422", "429", "502", "503", "504"},
    ("get", "/api/v1/analysis/{analysis_id}"): {"200", "404", "422", "503"},
}


@pytest.fixture
async def schema(client):
    return (await client.get("/openapi.json")).json()


def resolve(schema, ref):
    node = schema
    for part in ref.removeprefix("#/").split("/"):
        node = node[part]
    return node


async def test_the_five_phase_1_endpoints_exist(schema):
    # A superset check on purpose: approved Phase 2 endpoints must not break this test.
    found = {(m, p) for p, ops in schema["paths"].items() for m in ops}
    assert set(ROUTES) <= found
    assert not any("analyses" in p or p.rstrip("/").endswith("/analysis") for p in schema["paths"])


@pytest.mark.parametrize(("method", "path"), sorted(ROUTES))
async def test_each_endpoint_documents_its_success_and_error_responses(schema, method, path):
    operation = schema["paths"][path][method]
    assert set(operation["responses"]) >= ROUTES[(method, path)]
    assert operation.get("summary") and operation.get("tags")


@pytest.mark.parametrize(
    ("method", "path"), [r for r in sorted(ROUTES) if r[1].startswith("/api/v1/analysis")]
)
async def test_error_responses_use_the_standard_envelope_schema(schema, method, path):
    for status, response in schema["paths"][path][method]["responses"].items():
        if status[0] in "45" and status != "422":
            body = response["content"]["application/json"]["schema"]
            assert body["$ref"].endswith("/ErrorResponse"), (path, status)
    envelope = schema["components"]["schemas"]["ErrorResponse"]
    detail = resolve(schema, envelope["properties"]["error"]["$ref"])
    assert set(detail["properties"]) >= {"code", "message", "details", "request_id"}


async def test_request_and_response_schemas_are_wired_to_the_models(schema):
    text = schema["paths"]["/api/v1/analysis/text"]["post"]
    assert text["requestBody"]["content"]["application/json"]["schema"]["$ref"].endswith(
        "/TextAnalysisRequest"
    )
    image = schema["paths"]["/api/v1/analysis/image"]["post"]
    assert "multipart/form-data" in image["requestBody"]["content"]
    for operation in (text, image, schema["paths"]["/api/v1/analysis/{analysis_id}"]["get"]):
        success = next(r for s, r in operation["responses"].items() if s in ("200", "201"))
        assert success["content"]["application/json"]["schema"]["$ref"].endswith(
            "/AnalysisResponse"
        )
    assert schema["paths"]["/api/v1/analysis/text"]["post"]["responses"]["201"]
    required_headers = {p["name"] for p in text.get("parameters", []) if p.get("in") == "header"}
    assert "X-Demo-Session-Id" in required_headers or "x-demo-session-id" in {
        h.lower() for h in required_headers
    }


async def test_money_is_documented_as_a_string_never_a_number(schema):
    components = schema["components"]["schemas"]
    for name in ("Money", "ExtractedAmount"):
        amount = components[name]["properties"]["amount"]
        kinds = {amount.get("type")} | {a.get("type") for a in amount.get("anyOf", [])}
        assert "string" in kinds and "number" not in kinds, name


async def test_the_ai_processing_notice_and_synthetic_data_rule_are_documented(schema):
    description = schema["info"]["description"]
    assert "Synthetic data only" in description and "Gemini" in description
    for path in ("/api/v1/analysis/text", "/api/v1/analysis/image"):
        text = schema["paths"][path]["post"]["description"]
        assert "Gemini" in text and "synthetic" in text.lower(), path


async def test_the_readiness_exception_to_the_error_envelope_is_documented(schema):
    ready = schema["paths"]["/api/v1/health/ready"]["get"]["responses"]["503"]
    assert "intentional exception" in ready["description"]
    body = ready["content"]["application/json"]["schema"]["$ref"]
    assert body.endswith("/ReadinessResponse") and "ErrorResponse" not in body


async def test_the_documented_error_codes_are_registered_codes(schema):
    text = str(schema["paths"])
    for code in (
        "ai_output_invalid",
        "unsupported_media_type",
        "invalid_image",
        "payload_too_large",
    ):
        assert code in ERROR_SPECS and code in text, code


async def test_the_openapi_document_holds_no_secret_values(make_settings, monkeypatch):
    from app.main import create_app
    from tests.ai.fakes import FakeGenAIClient
    from tests.api.test_live_text_fake import gemini_app
    from tests.conftest import make_client

    app = gemini_app(
        make_settings,
        monkeypatch,
        FakeGenAIClient(),
        persistence_mode="postgres",
        database_url="postgresql+asyncpg://u:s3cret-db-pass@h.test:5432/db",
    )
    assert isinstance(app, type(create_app(make_settings())))
    async with make_client(app) as c:
        text = (await c.get("/openapi.json")).text + (await c.get("/docs")).text
    assert SYNTHETIC_KEY not in text and "s3cret-db-pass" not in text and "h.test" not in text


# ---- Phase 2 endpoints (Milestone 2.5) ---------------------------------------------------------
PHASE2 = [
    ("post", "/api/v1/analysis/{analysis_id}/confirm", "200", "ConfirmationResponse"),
    ("post", "/api/v1/payments/assess", "201", "AssessmentResponse"),
    ("get", "/api/v1/payments/assessments/{assessment_id}", "200", "AssessmentResponse"),
    ("get", "/api/v1/demo/merchants", "200", "MerchantDirectoryResponse"),
]


@pytest.mark.parametrize(("method", "path", "status", "model"), PHASE2)
async def test_phase_2_endpoints_are_documented_with_their_response_models(
    schema, method, path, status, model
):
    operation = schema["paths"][path][method]
    ref = operation["responses"][status]["content"]["application/json"]["schema"]["$ref"]
    assert ref.endswith(f"/{model}")
    assert operation["summary"] and operation["description"] if method == "post" else True


@pytest.mark.parametrize(
    ("method", "path", "codes"),
    [
        ("post", "/api/v1/analysis/{analysis_id}/confirm", {"404", "409", "422", "503"}),
        ("post", "/api/v1/payments/assess", {"404", "409", "422", "503"}),
        ("get", "/api/v1/payments/assessments/{assessment_id}", {"404", "422", "503"}),
    ],
)
async def test_phase_2_error_responses_use_the_envelope(schema, method, path, codes):
    responses = schema["paths"][path][method]["responses"]
    assert codes <= set(responses)
    for code in codes:
        ref = responses[code]["content"]["application/json"]["schema"]["$ref"]
        assert ref.endswith("/ErrorResponse")


async def test_request_money_is_documented_as_a_decimal_string_not_a_number(schema):
    schemas = schema["components"]["schemas"]
    amount = schemas["ProposedPayment"]["properties"]["amount"]
    assert amount["type"] == "string" and "anyOf" not in amount
    corrected = schemas["ConfirmRequest"]["properties"]["amount"]
    assert {a.get("type") for a in corrected["anyOf"]} == {"string", "null"}


async def test_the_language_choices_and_the_no_execution_notice_are_documented(schema):
    languages = schema["components"]["schemas"]["AssessRequest"]["properties"]["language"]
    assert languages["enum"] == ["en", "hi"] and languages["default"] == "en"
    warning = schema["components"]["schemas"]["WarningMessage"]["properties"]
    assert {"limitation_notes", "action_labels"} <= set(warning)
    text = schema["paths"]["/api/v1/payments/assess"]["post"]["description"]
    assert "No payment is" in text and "synthetic demo directory entry" in text
    confirm = schema["paths"]["/api/v1/analysis/{analysis_id}/confirm"]["post"]["description"]
    assert "not verification" in confirm and "no payment is" in confirm.lower()


async def test_the_merchant_directory_needs_no_session_header(schema):
    operation = schema["paths"]["/api/v1/demo/merchants"]["get"]
    assert not any(p.get("name") == "X-Demo-Session-Id" for p in operation.get("parameters", []))
