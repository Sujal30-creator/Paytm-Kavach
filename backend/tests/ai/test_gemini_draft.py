"""GeminiProvider.draft_complaint with a fake SDK client. No network, no live call."""

import json
import logging

import pytest
from google.genai import errors as genai_errors
from google.genai import types

from app.ai import errors
from app.ai.gemini import GeminiProvider, build_gemini_provider
from app.ai.prompts.loader import load_complaint_prompts, load_prompts
from app.ai.provider import DraftInput
from app.ai.retry import RetryPolicy, call_with_budget
from app.ai.wire import ModelDraft
from app.schemas.incident import DraftKind, IncidentCategory, Language, Placeholder
from tests.ai.fakes import SYNTHETIC_KEY, FakeGenAIClient, blocked_prompt_response, text_response

P = Placeholder
ITEM = DraftInput(
    Language.EN,
    IncidentCategory.INCORRECT_AMOUNT,
    DraftKind.PAYMENT_COMPLAINT,
    (P.INTENDED_AMOUNT, P.REPORTED_AMOUNT, P.DIFFERENCE, P.INCIDENT_DATE),
    "v1",
)
GOOD = {
    "summary": "I am writing to request a review of a payment with an incorrect amount.",
    "discrepancy_description": (
        "I intended an amount of [[intended_amount]], but the amount in my report is "
        "[[reported_amount]], a difference of [[difference]]."
    ),
    "requested_assistance": "Please review this payment and advise what steps are available.",
}


def provider(client) -> GeminiProvider:
    return GeminiProvider(
        client,
        model="synthetic-model",
        prompts=load_prompts("v1"),
        complaint_prompts=load_complaint_prompts("v1"),
    )


def reply(**overrides) -> types.GenerateContentResponse:
    return text_response(json.dumps({**GOOD, **overrides}))


async def draft(p, seconds=5.0):
    return await p.draft_complaint(ITEM, timeout_seconds=seconds)


def api_error(code, status=""):
    cls = genai_errors.ServerError if code >= 500 else genai_errors.ClientError
    return cls(code, {"error": {"code": code, "status": status, "message": "m"}})


async def test_a_valid_response_is_returned_as_a_validated_draft():
    client = FakeGenAIClient(reply())
    result = await draft(provider(client))
    assert isinstance(result, ModelDraft)
    assert result.discrepancy_description.count("[[") == 3
    assert len(client.calls) == 1


async def test_a_fenced_response_is_accepted():
    fenced = text_response("```json\n" + json.dumps(GOOD) + "\n```")
    assert (await draft(provider(FakeGenAIClient(fenced)))).summary == GOOD["summary"]


async def test_the_prompt_holds_only_enums_and_placeholder_names():
    client = FakeGenAIClient(reply())
    await draft(provider(client))
    call = client.calls[0]
    prompt = " ".join(call["contents"])
    for expected in ("en", "incorrect_amount", "payment_complaint", "[[reported_amount]]"):
        assert expected in prompt
    # None of these can appear: the input type cannot carry them.
    for forbidden in ("4999", "499", "2026", "₹", "@", "http", "SENTINEL"):
        assert forbidden not in prompt
    assert "{{" not in prompt  # every token was filled
    assert call["config"].system_instruction == load_complaint_prompts("v1").system


async def test_request_config_has_the_draft_schema_and_no_tools():
    client = FakeGenAIClient(reply())
    await draft(provider(client))
    config = client.calls[0]["config"]
    assert config.response_schema is ModelDraft
    assert config.response_mime_type == "application/json"
    assert not config.tools and config.tool_config is None
    assert config.automatic_function_calling is None
    assert client.calls[0]["model"] == "synthetic-model"


@pytest.mark.parametrize(
    ("response", "reason"),
    [
        (text_response("not json"), "draft_not_json"),
        (text_response("[]"), "draft_not_object"),
        (text_response(json.dumps({"summary": "Please help."})), "draft_missing_fields"),
        (
            text_response(json.dumps({**GOOD, "bonus": "x"})),
            "draft_unknown_fields",
        ),
        (reply(summary="Please pay Rs. 4999."), "draft_invalid:numeral_character"),
        (
            reply(summary="I have already contacted my bank and they refused assistance."),
            "draft_invalid:sentence_opener_not_approved",
        ),
        (
            reply(discrepancy_description="I intended [[intended_amount]] and [[unknown]]."),
            "draft_invalid:unknown_or_malformed_placeholder",
        ),
        (
            reply(discrepancy_description="I intended [[incident_date]]."),
            "draft_invalid:discrepancy_placeholders_required",
        ),
        (
            reply(requested_assistance="Please ask a lawyer."),
            "draft_invalid:unsupported_claim_word",
        ),
    ],
)
async def test_invalid_output_becomes_provider_output_invalid_with_a_safe_tag(response, reason):
    with pytest.raises(errors.ProviderOutputInvalid) as caught:
        await draft(provider(FakeGenAIClient(response)))
    assert (
        caught.value.reason.split(":")[0] == reason.split(":")[0] or reason in caught.value.reason
    )
    assert caught.value.to_app_error().code == "ai_output_invalid"


async def test_empty_blocked_and_truncated_responses_map_to_typed_errors():
    with pytest.raises(errors.ProviderOutputInvalid, match="ai_output_invalid"):
        await draft(provider(FakeGenAIClient(text_response(None))))
    with pytest.raises(errors.ProviderOutputInvalid):
        await draft(provider(FakeGenAIClient(text_response("   "))))
    with pytest.raises(errors.ProviderInputRejected):
        await draft(provider(FakeGenAIClient(blocked_prompt_response())))
    with pytest.raises(errors.ProviderInputRejected):
        await draft(
            provider(FakeGenAIClient(text_response("{}", finish=types.FinishReason.SAFETY)))
        )
    with pytest.raises(errors.ProviderOutputInvalid):
        await draft(
            provider(
                FakeGenAIClient(
                    text_response(json.dumps(GOOD), finish=types.FinishReason.MAX_TOKENS)
                )
            )
        )


@pytest.mark.parametrize(
    ("failure", "expected"),
    [
        (TimeoutError(), errors.ProviderTimeout),
        (api_error(504, "DEADLINE_EXCEEDED"), errors.ProviderTimeout),
        (api_error(429, "RESOURCE_EXHAUSTED"), errors.ProviderRateLimited),
        (api_error(503, "UNAVAILABLE"), errors.ProviderUnavailable),
        (api_error(403, "PERMISSION_DENIED"), errors.ProviderMisconfigured),
        (api_error(400, "INVALID_ARGUMENT"), errors.ProviderInputRejected),
    ],
)
async def test_sdk_failures_use_the_existing_error_mapping(failure, expected):
    with pytest.raises(expected):
        await draft(provider(FakeGenAIClient(failure)))


async def test_one_invalid_output_is_retried_once_through_the_existing_budget():
    client = FakeGenAIClient(reply(summary="Please pay Rs. 4999."), reply())
    p = provider(client)
    sleeps: list[float] = []

    async def no_sleep(seconds):
        sleeps.append(seconds)

    result = await call_with_budget(
        lambda t: p.draft_complaint(ITEM, timeout_seconds=t),
        RetryPolicy(total_timeout=45, attempt_timeout=25, max_retries=2, backoff_base=1.0),
        sleep=no_sleep,
        uniform=lambda a, b: 0.0,
    )
    assert result.summary == GOOD["summary"]
    assert len(client.calls) == 2  # exactly one retry, no nested loop inside the provider


async def test_a_second_invalid_output_is_raised_as_ai_output_invalid():
    bad = reply(summary="I already contacted my bank.")
    client = FakeGenAIClient(bad, bad, reply())
    p = provider(client)

    async def no_sleep(seconds):
        return None

    with pytest.raises(errors.ProviderOutputInvalid):
        await call_with_budget(
            lambda t: p.draft_complaint(ITEM, timeout_seconds=t),
            RetryPolicy(45, 25, 2, 1.0),
            sleep=no_sleep,
            uniform=lambda a, b: 0.0,
        )
    assert len(client.calls) == 2  # the invalid-output retry limit is one


async def test_misconfigured_when_complaint_prompts_are_missing():
    bare = GeminiProvider(FakeGenAIClient(), model="m", prompts=load_prompts("v1"))
    with pytest.raises(errors.ProviderMisconfigured):
        await draft(bare)


async def test_failures_log_only_codes_never_model_text_or_prompts(caplog):
    caplog.set_level(logging.DEBUG)
    bad = reply(summary="Please send 4999 SENTINEL-LEAK to user@upi.")
    with pytest.raises(errors.ProviderOutputInvalid):
        await draft(provider(FakeGenAIClient(bad)))
    with pytest.raises(errors.ProviderUnavailable):
        await draft(provider(FakeGenAIClient(api_error(503, "UNAVAILABLE"))))
    logged = " ".join(r.getMessage() + str(getattr(r, "fields", "")) for r in caplog.records)
    for secret in ("SENTINEL-LEAK", "4999", "user@upi", "I am writing"):
        assert secret not in logged


def test_the_live_builder_loads_the_separate_complaint_prompt_version(make_settings, monkeypatch):
    monkeypatch.setattr("app.ai.gemini.build_gemini_client", lambda key, **kw: FakeGenAIClient())
    settings = make_settings(
        ai_provider="gemini", gemini_api_key=SYNTHETIC_KEY, gemini_model="synthetic-model"
    )
    built = build_gemini_provider(settings)
    assert built._complaint_prompts.version == "v1"
    assert built._prompts.version == "v1"
