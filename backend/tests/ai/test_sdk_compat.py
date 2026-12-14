"""Verify the INSTALLED google-genai SDK behaves as the design assumes.

Everything here is offline. Requests go through an httpx mock transport, so the real SDK code
path (request building, timeouts, retry configuration, error classes, response parsing) runs
without any network access.
"""

import inspect
import json
import sys
from importlib import metadata

import httpx
import pytest
from google import genai
from google.genai import errors, types

from app.ai.wire import ModelExtraction

GOOD_JSON = {
    "candidates": [
        {"content": {"role": "model", "parts": [{"text": "{}"}]}, "finishReason": "STOP"}
    ]
}


def client_with(handler, *, retry_options=None, **options):
    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return genai.Client(
        api_key="synthetic-test-key",
        http_options=types.HttpOptions(
            httpx_async_client=http, retry_options=retry_options, **options
        ),
    )


def config(**kwargs):
    return types.GenerateContentConfig(**kwargs)


async def call(client, **kwargs):
    return await client.aio.models.generate_content(
        model="synthetic-model", contents="hi", config=config(**kwargs)
    )


def test_sdk_is_installed_for_python_311_and_the_old_package_is_not():
    assert sys.version_info[:2] == (3, 11)
    assert (
        metadata.version("google-genai") >= "3.9.0"
        or int(metadata.version("google-genai").split(".")[0]) >= 3
    )
    with pytest.raises(metadata.PackageNotFoundError):
        metadata.version("google-generativeai")


def test_async_interface_and_cleanup_exist():
    client = genai.Client(api_key="synthetic-test-key")
    assert inspect.iscoroutinefunction(client.aio.models.generate_content)
    assert inspect.iscoroutinefunction(client.aio.aclose)


async def test_async_client_can_be_closed():
    client = client_with(lambda request: httpx.Response(200, json=GOOD_JSON))
    await call(client)
    await client.aio.aclose()


async def test_timeout_is_in_milliseconds_and_becomes_seconds_on_the_request():
    seen = {}

    def handler(request):
        seen["timeout"] = request.extensions["timeout"]
        seen["server_timeout"] = request.headers.get("x-server-timeout")
        return httpx.Response(200, json=GOOD_JSON)

    await call(client_with(handler), http_options=types.HttpOptions(timeout=12500))
    assert seen["timeout"]["read"] == pytest.approx(12.5)
    assert seen["server_timeout"] == "13"


async def test_structured_output_request_shape_and_no_tools():
    seen = {}

    def handler(request):
        seen["body"] = json.loads(request.content)
        seen["url"] = str(request.url)
        seen["key_header"] = request.headers.get("x-goog-api-key")
        return httpx.Response(200, json=GOOD_JSON)

    await call(
        client_with(handler),
        system_instruction="SYSTEM-TEXT",
        response_mime_type="application/json",
        response_schema=ModelExtraction,
    )
    body = seen["body"]
    assert seen["url"].endswith("/models/synthetic-model:generateContent")
    assert seen["key_header"] == "synthetic-test-key"
    assert body["systemInstruction"]["parts"][0]["text"] == "SYSTEM-TEXT"
    assert body["generationConfig"]["responseMimeType"] == "application/json"
    assert "tools" not in body and "toolConfig" not in body
    assert "SYSTEM-TEXT" not in json.dumps(body["contents"])


async def test_model_extraction_converts_to_the_sdk_structured_output_schema():
    seen = {}

    def handler(request):
        seen["schema"] = json.loads(request.content)["generationConfig"]["responseSchema"]
        return httpx.Response(200, json=GOOD_JSON)

    await call(
        client_with(handler), response_mime_type="application/json", response_schema=ModelExtraction
    )
    schema = seen["schema"]
    assert schema["type"] == "OBJECT"
    assert set(schema["properties"]) == set(ModelExtraction.model_fields)
    serialised = json.dumps(schema)
    for construct in ("$ref", "$defs", "anyOf", "additionalProperties"):
        assert construct not in serialised, construct
    assert schema["properties"]["claimed_organisation"]["nullable"] is True
    assert schema["properties"]["financial_intent"]["enum"]
    amount = schema["properties"]["amounts"]["items"]
    assert amount["type"] == "OBJECT"
    # the schema carries only plain scalar types and enums
    assert {p["type"] for p in amount["properties"].values()} == {"STRING"}
    # Every property is required, so a model cannot silently omit `amounts` (nullable fields stay
    # nullable: required means present, not non-null).
    assert set(schema["required"]) == set(schema["properties"])
    assert set(amount["required"]) == set(amount["properties"])
    assert "amounts" in schema["required"]
    assert amount["properties"]["currency"]["nullable"] is True


async def test_default_sdk_client_makes_exactly_one_attempt():
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(
            503, json={"error": {"code": 503, "status": "UNAVAILABLE", "message": "x"}}
        )

    with pytest.raises(errors.ServerError):
        await call(client_with(handler))
    assert len(calls) == 1


async def test_retry_options_with_one_attempt_restrict_the_sdk_to_one_request():
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(
            503, json={"error": {"code": 503, "status": "UNAVAILABLE", "message": "x"}}
        )

    client = client_with(handler, retry_options=types.HttpRetryOptions(attempts=1))
    with pytest.raises(errors.ServerError):
        await call(client)
    assert len(calls) == 1


async def test_control_the_sdk_can_multiply_requests_when_retries_are_enabled():
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(
            503, json={"error": {"code": 503, "status": "UNAVAILABLE", "message": "x"}}
        )

    options = types.HttpRetryOptions(attempts=3, initial_delay=0.001, max_delay=0.002, jitter=0)
    with pytest.raises(errors.ServerError):
        await call(client_with(handler, retry_options=options))
    assert len(calls) == 3  # this is exactly what the application must prevent


@pytest.mark.parametrize(
    ("status", "body_status", "cls"),
    [
        (400, "INVALID_ARGUMENT", errors.ClientError),
        (401, "UNAUTHENTICATED", errors.ClientError),
        (403, "PERMISSION_DENIED", errors.ClientError),
        (404, "NOT_FOUND", errors.ClientError),
        (429, "RESOURCE_EXHAUSTED", errors.ClientError),
        (500, "INTERNAL", errors.ServerError),
        (503, "UNAVAILABLE", errors.ServerError),
        (504, "DEADLINE_EXCEEDED", errors.ServerError),
    ],
)
async def test_http_errors_become_the_documented_exception_classes(status, body_status, cls):
    def handler(request):
        return httpx.Response(
            status, json={"error": {"code": status, "status": body_status, "message": "msg"}}
        )

    with pytest.raises(cls) as info:
        await call(client_with(handler))
    assert isinstance(info.value, errors.APIError)
    assert info.value.code == status and info.value.status == body_status


def test_gateway_timeout_is_a_server_error_so_specific_mapping_must_come_first():
    assert issubclass(errors.ServerError, errors.APIError)
    assert errors.ServerError(504, {"error": {"code": 504}}).code == 504


async def test_blocked_prompt_is_represented_by_prompt_feedback():
    body = {"promptFeedback": {"blockReason": "SAFETY"}}
    response = await call(client_with(lambda r: httpx.Response(200, json=body)))
    assert response.text is None
    assert response.prompt_feedback.block_reason == types.BlockedReason.SAFETY
    assert not response.candidates


async def test_blocked_response_is_represented_by_the_finish_reason():
    body = {"candidates": [{"finishReason": "SAFETY"}]}
    response = await call(client_with(lambda r: httpx.Response(200, json=body)))
    assert response.text is None
    assert response.candidates[0].finish_reason == types.FinishReason.SAFETY


async def test_empty_response_has_no_text():
    response = await call(client_with(lambda r: httpx.Response(200, json={"candidates": []})))
    assert response.text is None


def test_generation_options_the_provider_relies_on_exist():
    fields = types.GenerateContentConfig.model_fields
    for name in (
        "system_instruction",
        "response_mime_type",
        "response_schema",
        "http_options",
        "temperature",
    ):
        assert name in fields
    assert "retry_options" in types.HttpOptions.model_fields
    assert "timeout" in types.HttpOptions.model_fields
    assert types.HttpRetryOptions(attempts=1).attempts == 1
