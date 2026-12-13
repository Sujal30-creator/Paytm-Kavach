"""Public and internal analysis schemas.

Amounts are ``Decimal`` in code and decimal strings in JSON. No ``float`` is ever accepted for
money. Server-controlled values (identifiers, timestamps, metadata, derived amount fields)
are set in code and are never part of the provider-facing wire schema.
"""

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

SCHEMA_VERSION = "1"
MAX_SCHEMA_AMOUNT = Decimal("99999999.99")
TWO_PLACES = Decimal("0.01")


class InputType(StrEnum):
    TEXT = "text"
    IMAGE = "image"


class AnalysisStatus(StrEnum):
    COMPLETED = "completed"
    INSUFFICIENT_INPUT = "insufficient_input"


class DetectedLanguage(StrEnum):
    EN = "en"
    HI = "hi"
    HINGLISH = "hinglish"
    OTHER = "other"
    UNKNOWN = "unknown"


class FinancialIntent(StrEnum):
    PAYMENT_REQUEST = "payment_request"
    CREDENTIAL_OR_OTP_REQUEST = "credential_or_otp_request"
    ACCOUNT_VERIFICATION_REQUEST = "account_verification_request"
    REFUND_OR_REWARD_OFFER = "refund_or_reward_offer"
    INFORMATIONAL = "informational"
    NOT_FINANCIAL = "not_financial"
    CANNOT_DETERMINE = "cannot_determine"


class MessageCategory(StrEnum):
    UTILITY_BILL = "utility_bill"
    BANK_OR_WALLET_NOTICE = "bank_or_wallet_notice"
    MERCHANT_OR_SERVICE_CHARGE = "merchant_or_service_charge"
    PERSONAL_PAYMENT_REQUEST = "personal_payment_request"
    KYC_OR_ACCOUNT_UPDATE = "kyc_or_account_update"
    PRIZE_REFUND_OR_OFFER = "prize_refund_or_offer"
    OTHER_FINANCIAL = "other_financial"
    NOT_FINANCIAL = "not_financial"
    CANNOT_DETERMINE = "cannot_determine"


class AmountRole(StrEnum):
    REQUESTED = "requested"
    ALREADY_PAID = "already_paid"
    TOTAL_DUE = "total_due"
    MINIMUM_DUE = "minimum_due"
    LATE_FEE = "late_fee"
    DISCOUNT = "discount"
    REFERENCE = "reference"
    OTHER = "other"
    UNCLEAR = "unclear"


class Currency(StrEnum):
    INR = "INR"
    OTHER = "other"


class Grounding(StrEnum):
    GROUNDED = "grounded"
    NOT_GROUNDED = "not_grounded"
    NOT_CHECKABLE = "not_checkable"


class AmbiguityIndicator(StrEnum):
    # Server only
    AMOUNT_AMBIGUOUS = "amount_ambiguous"
    REQUESTED_AMOUNT_UNGROUNDED = "requested_amount_ungrounded"
    # Model allowed
    RECIPIENT_UNCLEAR = "recipient_unclear"
    ORGANISATION_UNCLEAR = "organisation_unclear"
    PURPOSE_UNCLEAR = "purpose_unclear"
    MULTIPLE_POSSIBLE_INTENTS = "multiple_possible_intents"
    MIXED_LANGUAGE = "mixed_language"


SERVER_ONLY_INDICATORS = frozenset(
    {AmbiguityIndicator.AMOUNT_AMBIGUOUS, AmbiguityIndicator.REQUESTED_AMOUNT_UNGROUNDED}
)


class ExecutionMode(StrEnum):
    MOCK = "mock"
    LIVE = "live"


class Persistence(StrEnum):
    EPHEMERAL = "ephemeral"
    DURABLE = "durable"


def _decimal_amount(value: Any) -> Any:
    """Accept str, int and Decimal. Reject float so money never passes through binary floats."""
    if isinstance(value, float):
        raise ValueError("amounts must be decimal strings, not floating point numbers")
    return value


def _quantise(value: Decimal) -> Decimal:
    if not value.is_finite():
        raise ValueError("amount must be a finite number")
    if value < 0:
        raise ValueError("amount must not be negative")
    if value > MAX_SCHEMA_AMOUNT:
        raise ValueError("amount is too large")
    if value.as_tuple().exponent < -2:  # type: ignore[operator]
        raise ValueError("amount must have at most two decimal places")
    return value.quantize(TWO_PLACES)


class Money(BaseModel):
    amount: Decimal
    currency: Currency | None = None

    @field_validator("amount", mode="before")
    @classmethod
    def _no_float(cls, value: Any) -> Any:
        return _decimal_amount(value)

    @field_validator("amount")
    @classmethod
    def _check(cls, value: Decimal) -> Decimal:
        return _quantise(value)


class ExtractedAmount(BaseModel):
    amount: Decimal
    currency: Currency | None = None
    role: AmountRole
    evidence_text: Annotated[str | None, Field(max_length=200)] = None
    grounding: Grounding

    @field_validator("amount", mode="before")
    @classmethod
    def _no_float(cls, value: Any) -> Any:
        return _decimal_amount(value)

    @field_validator("amount")
    @classmethod
    def _check(cls, value: Decimal) -> Decimal:
        return _quantise(value)


class Evidence(BaseModel):
    text: Annotated[str, Field(min_length=1, max_length=200)]
    found_in_input: bool | None = None


class ClaimedRecipient(BaseModel):
    name: Annotated[str | None, Field(max_length=120)] = None
    handle: Annotated[str | None, Field(max_length=120)] = None


class AnalysisResult(BaseModel):
    """The post-processed, minimised result. This is what is stored."""

    detected_language: DetectedLanguage
    financial_intent: FinancialIntent
    message_category: MessageCategory
    claimed_organisation: str | None = None
    claimed_recipient: ClaimedRecipient | None = None
    payment_purpose: str | None = None
    requested_amount: Money | None = None
    requested_amount_grounding: Grounding | None = None
    amount_ambiguity: bool = False
    amounts: list[ExtractedAmount] = Field(default_factory=list)
    deadlines: list[str] = Field(default_factory=list)
    urgency_indicators: list[str] = Field(default_factory=list)
    evidence: list[Evidence] = Field(default_factory=list)
    observed_facts: list[str] = Field(default_factory=list)
    inferred_concerns: list[str] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    ambiguity_indicators: list[AmbiguityIndicator] = Field(default_factory=list)
    explanation: str
    suggested_next_steps: list[str] = Field(default_factory=list)


class AnalysisMeta(BaseModel):
    """Server-controlled metadata. The model never supplies any of these values."""

    provider: str
    execution_mode: ExecutionMode
    model: str | None = None
    prompt_version: str
    schema_version: str = SCHEMA_VERSION
    external_ai_processing: bool
    persistence: Persistence
    verification_performed: Literal[False] = False
    request_id: str


class AnalysisResponse(BaseModel):
    analysis_id: UUID
    input_type: InputType
    status: AnalysisStatus
    created_at: datetime
    expires_at: datetime
    result: AnalysisResult
    meta: AnalysisMeta


class TextAnalysisRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    # The configured MAX_TEXT_CHARS is enforced after normalisation. This is a hard schema cap.
    text: Annotated[str, Field(max_length=20000)]
