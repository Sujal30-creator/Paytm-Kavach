"""Schemas for Feature 4 (Recipient Impersonation) and Feature 5 (Intent & Collect-Request).

All monetary values use ``Decimal`` (via ``MoneyString``), never ``float``.
"""

from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.analysis import FinancialIntent
from app.schemas.payment import MoneyString, _amount_validator, _currency_code


class CheckConcernLevel(StrEnum):
    NONE = "NONE"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


class SimulatedActionKind(StrEnum):
    PAY_DEBIT = "pay_debit"
    APPROVE_COLLECT_DEBIT = "approve_collect_debit"
    CHECK_ONLY = "check_only"


class CheckMeta(BaseModel):
    ai_used: Literal[False] = False
    payment_executed: Literal[False] = False
    verification_performed: Literal[False] = False
    request_id: str


class ImpersonationCheckRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    selected_recipient: Annotated[str, Field(min_length=1, max_length=160)]
    expected_recipient: Annotated[str, Field(min_length=1, max_length=160)] | None = None
    language: Literal["en", "hi"] = "en"


class ImpersonationCheckResponse(BaseModel):
    status: Literal["lookalike_detected", "no_lookalike_detected"]
    concern_level: CheckConcernLevel
    expected_recipient: str | None = None
    selected_recipient: str
    matched_reference: str | None = None
    techniques_triggered: list[str] = Field(default_factory=list)
    levenshtein_edits: int | None = None
    headline: str
    body: str
    guidance: str
    language: Literal["en", "hi"] = "en"
    meta: CheckMeta


class IntentCheckRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message_text: Annotated[str, Field(max_length=4000)] = ""
    # The analysis enum, so an unknown value is a 422 rather than silently ignored.
    extracted_financial_intent: FinancialIntent | None = None
    amount: MoneyString | None = None
    currency: str = "INR"
    # Required: a proposed debit is established only by an explicitly selected action.
    simulated_action: SimulatedActionKind
    language: Literal["en", "hi"] = "en"

    @field_validator("amount", mode="before")
    @classmethod
    def _amount(cls, value: Any) -> Any:
        if value is None:
            return None
        return _amount_validator(value)

    @field_validator("currency", mode="before")
    @classmethod
    def _currency(cls, value: Any) -> Any:
        return _currency_code(value)


class IntentCheckResponse(BaseModel):
    detected_intent: str
    expected_direction: str
    proposed_direction: str
    intent_mismatch: Literal["mismatch", "consistent", "uncertain"]
    concern_level: CheckConcernLevel
    amount: Decimal | None = None
    currency: str = "INR"
    expected_action_label: str
    proposed_action_label: str
    headline: str
    body: str
    guidance: str
    language: Literal["en", "hi"] = "en"
    meta: CheckMeta
