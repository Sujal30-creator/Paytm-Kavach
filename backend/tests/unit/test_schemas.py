"""Schema tests: decimal strings, enums, server-controlled fields, forbidden concepts."""

import json
from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

import pytest
from pydantic import BaseModel, ValidationError

from app.ai.wire import ModelExtraction, WireAmount
from app.schemas.analysis import (
    AmountRole,
    AnalysisMeta,
    AnalysisResponse,
    AnalysisResult,
    AnalysisStatus,
    DetectedLanguage,
    ExtractedAmount,
    FinancialIntent,
    Grounding,
    InputType,
    MessageCategory,
    Money,
    TextAnalysisRequest,
)

FORBIDDEN_WORDS = ("risk", "safe", "verified", "confidence", "score", "probability")
ALLOWED_NAMES = {"verification_performed"}


def result(**kwargs) -> AnalysisResult:
    base = dict(
        detected_language="en",
        financial_intent="payment_request",
        message_category="utility_bill",
        explanation="Example.",
    )
    return AnalysisResult(**{**base, **kwargs})


def test_money_serialises_as_two_decimal_string_and_stays_decimal_in_code():
    money = Money(amount="499", currency="INR")
    assert money.amount == Decimal("499.00") and isinstance(money.amount, Decimal)
    assert money.model_dump(mode="json") == {"amount": "499.00", "currency": "INR"}
    assert json.loads(money.model_dump_json())["amount"] == "499.00"
    assert Money(amount=Decimal("1500.5")).model_dump(mode="json")["amount"] == "1500.50"


@pytest.mark.parametrize("bad", [499.0, 0.1, float("nan")])
def test_float_money_is_rejected(bad):
    with pytest.raises(ValidationError):
        Money(amount=bad)
    with pytest.raises(ValidationError):
        ExtractedAmount(amount=bad, role="requested", grounding="grounded")


@pytest.mark.parametrize("bad", ["-1", "100000000", "1.234", "abc", "NaN", "Infinity"])
def test_invalid_money_values_are_rejected(bad):
    with pytest.raises(ValidationError):
        Money(amount=bad)


def test_integer_and_decimal_inputs_are_accepted():
    assert Money(amount=5).amount == Decimal("5.00")
    assert Money(amount=Decimal("5")).amount == Decimal("5.00")


def test_unknown_enum_values_are_rejected():
    with pytest.raises(ValidationError):
        result(financial_intent="definitely_safe")
    with pytest.raises(ValidationError):
        result(detected_language="klingon")
    with pytest.raises(ValidationError):
        ExtractedAmount(amount="1", role="largest", grounding="grounded")


def test_language_enum_has_hinglish_and_unknown():
    values = {v.value for v in DetectedLanguage}
    assert values == {"en", "hi", "hinglish", "other", "unknown"}


def test_result_defaults_use_null_and_empty_lists():
    r = result()
    assert r.claimed_organisation is None and r.claimed_recipient is None
    assert r.requested_amount is None and r.requested_amount_grounding is None
    assert r.amount_ambiguity is False
    assert r.amounts == [] and r.evidence == [] and r.suggested_next_steps == []


def test_verification_performed_is_fixed_false():
    meta = dict(
        provider="mock",
        execution_mode="mock",
        prompt_version="v1",
        external_ai_processing=False,
        persistence="ephemeral",
        request_id="req-1",
    )
    assert AnalysisMeta(**meta).verification_performed is False
    with pytest.raises(ValidationError):
        AnalysisMeta(**meta, verification_performed=True)


def test_response_json_has_string_amounts_and_utc_timestamps():
    now = datetime(2026, 12, 13, 10, 0, tzinfo=UTC)
    response = AnalysisResponse(
        analysis_id=uuid4(),
        input_type=InputType.TEXT,
        status=AnalysisStatus.COMPLETED,
        created_at=now,
        expires_at=now,
        result=result(
            requested_amount=Money(amount="499", currency="INR"),
            requested_amount_grounding=Grounding.GROUNDED,
            amounts=[
                ExtractedAmount(
                    amount="499", currency="INR", role=AmountRole.REQUESTED, grounding="grounded"
                )
            ],
        ),
        meta=AnalysisMeta(
            provider="mock",
            execution_mode="mock",
            prompt_version="v1",
            external_ai_processing=False,
            persistence="ephemeral",
            request_id="req-1",
        ),
    )
    data = response.model_dump(mode="json")
    assert data["result"]["requested_amount"]["amount"] == "499.00"
    assert data["result"]["amounts"][0]["amount"] == "499.00"
    assert data["created_at"].endswith("Z") or data["created_at"].endswith("+00:00")
    assert data["meta"]["verification_performed"] is False


def test_wire_schema_ignores_server_controlled_and_unknown_fields():
    payload = {
        "sufficient_input": True,
        "detected_language": "en",
        "financial_intent": "payment_request",
        "message_category": "utility_bill",
        "explanation": "x",
        "analysis_id": "forged",
        "provider": "gemini",
        "execution_mode": "live",
        "verification_performed": True,
        "requested_amount": "999",
        "amount_ambiguity": True,
        "status": "completed",
        "amounts": [{"value": "5", "role": "requested", "grounding": "grounded", "x": 1}],
    }
    wire = ModelExtraction.model_validate(payload)
    dumped = wire.model_dump()
    for forged in (
        "analysis_id",
        "provider",
        "execution_mode",
        "verification_performed",
        "requested_amount",
        "amount_ambiguity",
        "status",
    ):
        assert forged not in dumped
    assert not hasattr(wire.amounts[0], "grounding")


def test_wire_schema_uses_plain_amount_strings_and_rejects_bad_enums():
    base = dict(
        sufficient_input=True,
        detected_language="en",
        financial_intent="payment_request",
        message_category="utility_bill",
        explanation="x",
    )
    assert ModelExtraction(**base, amounts=[WireAmount(value="499", role="requested")])
    with pytest.raises(ValidationError):
        ModelExtraction(**{**base, "financial_intent": "approved"})
    with pytest.raises(ValidationError):
        ModelExtraction(**{**base, "explanation": "x" * 1501})
    with pytest.raises(ValidationError):
        ModelExtraction(**base, amounts=[{"value": "5", "role": "biggest"}])


def _field_names(model: type[BaseModel], seen: set[type] | None = None) -> set[str]:
    seen = seen or set()
    names: set[str] = set()
    if model in seen:
        return names
    seen.add(model)
    for name, field in model.model_fields.items():
        names.add(name)
        for arg in _types_in(field.annotation):
            if isinstance(arg, type) and issubclass(arg, BaseModel):
                names |= _field_names(arg, seen)
    return names


def _types_in(annotation):
    yield annotation
    for arg in getattr(annotation, "__args__", ()) or ():
        yield from _types_in(arg)


def test_no_schema_field_expresses_risk_safety_verification_or_confidence():
    names = _field_names(AnalysisResponse) | _field_names(ModelExtraction)
    for name in names - ALLOWED_NAMES:
        assert not any(word in name for word in FORBIDDEN_WORDS), name


def test_text_request_has_a_hard_cap_and_ignores_extra_fields():
    assert TextAnalysisRequest(text="hello", ignored="x").text == "hello"
    with pytest.raises(ValidationError):
        TextAnalysisRequest(text="x" * 20001)
    with pytest.raises(ValidationError):
        TextAnalysisRequest()


def test_intent_and_category_have_not_financial_and_cannot_determine():
    for enum in (FinancialIntent, MessageCategory):
        values = {v.value for v in enum}
        assert {"not_financial", "cannot_determine"} <= values
