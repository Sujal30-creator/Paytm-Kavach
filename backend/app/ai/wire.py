"""Provider-facing structured-output schema.

Plain types only (strings, booleans, string enums, nullable strings, flat lists of small
objects), because structured-output support differs between providers. It contains no
server-controlled fields: unknown fields supplied by a provider are ignored.
"""

from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.analysis import (
    AmbiguityIndicator,
    AmountRole,
    DetectedLanguage,
    FinancialIntent,
    MessageCategory,
)


def _require_all_fields(schema: dict[str, Any], model: type[BaseModel]) -> None:
    """Mark every property as required in the schema sent to the provider.

    Optional fields may legally be omitted by a model. Omitting ``amounts`` would silently turn
    a message with a payment amount into one with none. Python validation stays lenient (lists
    default to empty and nullable fields to ``None``), and the Gemini provider additionally
    rejects a response that omits ``amounts``. Nullable fields stay nullable: required here
    means "must be present", not "must have a value".
    """
    schema["required"] = list(schema.get("properties", {}))


Short = Annotated[str, Field(max_length=100)]
Medium = Annotated[str, Field(max_length=200)]
Long = Annotated[str, Field(max_length=400)]


class WireAmount(BaseModel):
    model_config = ConfigDict(extra="ignore", json_schema_extra=_require_all_fields)

    value: Annotated[str, Field(min_length=1, max_length=40)]
    currency: str | None = None
    role: AmountRole
    evidence_text: Long | None = None


class ModelExtraction(BaseModel):
    model_config = ConfigDict(extra="ignore", json_schema_extra=_require_all_fields)

    sufficient_input: bool
    detected_language: DetectedLanguage
    financial_intent: FinancialIntent
    message_category: MessageCategory
    claimed_organisation: Annotated[str, Field(max_length=120)] | None = None
    claimed_recipient_name: Annotated[str, Field(max_length=120)] | None = None
    claimed_recipient_handle: Annotated[str, Field(max_length=120)] | None = None
    payment_purpose: Medium | None = None
    amounts: Annotated[list[WireAmount], Field(max_length=20)] = Field(default_factory=list)
    deadlines: Annotated[list[Short], Field(max_length=10)] = Field(default_factory=list)
    urgency_indicators: Annotated[list[Short], Field(max_length=10)] = Field(default_factory=list)
    evidence: Annotated[list[Long], Field(max_length=20)] = Field(default_factory=list)
    observed_facts: Annotated[list[Long], Field(max_length=20)] = Field(default_factory=list)
    inferred_concerns: Annotated[list[Long], Field(max_length=20)] = Field(default_factory=list)
    missing_information: Annotated[list[Medium], Field(max_length=20)] = Field(default_factory=list)
    ambiguity_indicators: list[AmbiguityIndicator] = Field(default_factory=list)
    explanation: Annotated[str, Field(max_length=1500)]
    suggested_next_steps: Annotated[
        list[Annotated[str, Field(max_length=300)]], Field(max_length=10)
    ] = Field(default_factory=list)


class ModelDraft(BaseModel):
    """The complaint narrative a model may write: three short, placeholder-bearing strings.

    The model never writes a value. Facts, amounts and dates are inserted by Python from the
    placeholders. Unknown keys are detected by ``app.ai.draft_validation`` before this model is
    built, because provider schema enforcement differs and does not replace validation.
    """

    model_config = ConfigDict(extra="ignore", json_schema_extra=_require_all_fields)

    summary: Annotated[str, Field(min_length=1, max_length=400)]
    discrepancy_description: Annotated[str, Field(max_length=300)] | None = None
    requested_assistance: Annotated[str, Field(min_length=1, max_length=300)]
