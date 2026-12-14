"""Phase 2 payment schemas: requests, responses and the vocabulary of the assessment.

Money is ``Decimal`` in code and a decimal string with exactly two places in JSON. Phase 1 rules are
reused: floats are rejected and amounts have at most two decimals. Proposed and typed amounts are
additionally strict: they must be greater than zero, are never rounded for the customer, and reject
booleans, signs, exponent notation and excess precision.
"""

import re
from datetime import datetime
from decimal import Context, Decimal, InvalidOperation, localcontext
from enum import StrEnum
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    WithJsonSchema,
    field_validator,
    model_validator,
)

from app.schemas.analysis import MAX_SCHEMA_AMOUNT, TWO_PLACES, AmountRole, InputType

PAYMENT_SCHEMA_VERSION = "1"
SUPPORTED_CURRENCY = "INR"
CANDIDATE_ID_PATTERN = r"^c[1-9][0-9]?$"


# ---- vocabulary --------------------------------------------------------------------------------


class AssessmentOutcome(StrEnum):
    NO_DETECTED_MISMATCH = "no_detected_mismatch"
    REVIEW_REQUIRED = "review_required"
    STRONG_WARNING = "strong_warning"
    CONFIRMATION_REQUIRED = "confirmation_required"
    INSUFFICIENT_INFORMATION = "insufficient_information"


class SignalCode(StrEnum):
    """Declaration order is the fixed tie-break order used when signals are sorted (design 10)."""

    AMOUNT_MISMATCH = "amount_mismatch"
    SIGNIFICANT_OVERPAYMENT = "significant_overpayment"
    SIGNIFICANT_UNDERPAYMENT = "significant_underpayment"
    SIGNIFICANT_CUSTOMER_CORRECTION = "significant_customer_correction"
    RECIPIENT_MISMATCH = "recipient_mismatch"
    RECIPIENT_UNKNOWN = "recipient_unknown"
    RECIPIENT_NOT_COMPARABLE = "recipient_not_comparable"
    AMOUNT_CONFIRMATION_REQUIRED = "amount_confirmation_required"
    AMBIGUOUS_REQUESTED_AMOUNT = "ambiguous_requested_amount"
    COMPLETED_PAYMENT_CONTEXT = "completed_payment_context"
    INSUFFICIENT_PAYMENT_CONTEXT = "insufficient_payment_context"
    CURRENCY_MISMATCH = "currency_mismatch"
    URGENCY_PRESENT = "urgency_present"


class SignalSeverity(StrEnum):
    INFO = "info"
    REVIEW = "review"
    STRONG = "strong"


class AmountSource(StrEnum):
    """Where an amount comes from. Customer confirmation is never merchant verification."""

    AI_EXTRACTED = "ai_extracted"
    GROUNDED_TEXT = "grounded_text"
    CUSTOMER_CONFIRMED = "customer_confirmed"
    CUSTOMER_CORRECTED = "customer_corrected"


class Direction(StrEnum):
    OVER = "over"
    UNDER = "under"
    EQUAL = "equal"


class RecipientStatus(StrEnum):
    IDENTIFIER_MATCH = "identifier_match"
    NAME_ONLY_MATCH = "name_only_match"
    MISMATCH = "mismatch"
    UNKNOWN = "unknown"
    NOT_COMPARABLE = "not_comparable"


class RecommendedAction(StrEnum):
    """Suggestions for the UI. Never actions that were performed."""

    REVIEW_AMOUNT = "review_amount"
    REVIEW_RECIPIENT = "review_recipient"
    CONFIRM_AMOUNT = "confirm_amount"
    CHECK_OFFICIAL_SOURCE = "check_official_source"
    CANCEL_PAYMENT = "cancel_payment"


class ConfirmationState(StrEnum):
    NOT_NEEDED = "not_needed"
    REQUIRED = "required"
    NOT_APPLICABLE = "not_applicable"
    CUSTOMER_CONFIRMED = "customer_confirmed"
    CUSTOMER_CORRECTED = "customer_corrected"


class RelatedAmountReason(StrEnum):
    TOTAL_DUE = "proposed_matches_total_due"
    ALREADY_PAID = "proposed_matches_already_paid"
    MINIMUM_DUE = "proposed_matches_minimum_due"
    LATE_FEE = "proposed_matches_late_fee"
    DISCOUNT = "proposed_matches_discount"
    REFERENCE = "proposed_matches_reference"
    OTHER_REQUESTED = "proposed_matches_other_requested"
    MULTIPLE = "proposed_matches_multiple_amounts"


# ---- amount parsing ----------------------------------------------------------------------------

_PLAIN_AMOUNT = re.compile(r"^\d{1,12}(?:\.\d{1,12})?$")


def parse_payment_amount(value: Any, *, max_amount: Decimal = MAX_SCHEMA_AMOUNT) -> Decimal:
    """Strictly parse a customer-supplied amount. Raises ``ValueError`` with a safe message.

    Accepts a plain decimal string ("4999.00"), an ``int`` or a ``Decimal``. Rejects booleans,
    floats, signs, exponents, NaN, infinity, zero, negative values, values above ``max_amount`` and
    any value that needs more than two decimal places. Nothing is ever rounded. "4999.000" is
    accepted because it is exactly 4999.00.
    """
    if isinstance(value, bool) or isinstance(value, float):
        raise ValueError("amount must be a decimal string, not a boolean or floating point number")
    if isinstance(value, str):
        if value.startswith("-"):
            raise ValueError("amount must be greater than zero")
        if not _PLAIN_AMOUNT.match(value):
            raise ValueError("amount must be a plain decimal string such as 499.00")
        number = Decimal(value)
    elif isinstance(value, int):
        number = Decimal(value)
    elif isinstance(value, Decimal):
        number = value
    else:
        raise ValueError("amount must be a decimal string")
    if not number.is_finite():
        raise ValueError("amount must be a finite number")
    if number <= 0:
        raise ValueError("amount must be greater than zero")
    if number > max_amount:
        raise ValueError("amount is too large")
    try:
        with localcontext(Context(prec=34)):  # never depends on the global decimal context
            quantised = number.quantize(TWO_PLACES)
    except InvalidOperation:
        raise ValueError("amount is not valid") from None
    if number != quantised:
        raise ValueError("amount must have at most two decimal places")
    return quantised


def _amount_validator(value: Any) -> Any:
    return parse_payment_amount(value)


def _currency_code(value: Any) -> Any:
    if not isinstance(value, str):
        raise ValueError("currency must be a three-letter code such as INR")
    code = value.strip().upper()
    if not re.fullmatch(r"[A-Z]{3}", code):
        raise ValueError("currency must be a three-letter code such as INR")
    return code


# Request amounts are documented as decimal strings in OpenAPI. The validators below already reject
# JSON numbers (floats), so the schema says what the API actually accepts.
MoneyString = Annotated[
    Decimal,
    WithJsonSchema(
        {
            "type": "string",
            "pattern": r"^\d{1,12}(\.\d{1,2})?$",
            "examples": ["499.00"],
            "description": "A decimal string with at most two decimals. Never a JSON number.",
        }
    ),
]


# ---- requests ----------------------------------------------------------------------------------


class RecipientInput(BaseModel):
    """The proposed payee. At most one of the three fields. A typed handle is never stored."""

    model_config = ConfigDict(extra="forbid")

    merchant_id: Annotated[str, Field(min_length=1, max_length=64)] | None = None
    handle: Annotated[str, Field(min_length=1, max_length=120)] | None = None
    display_name: Annotated[str, Field(min_length=1, max_length=120)] | None = None

    @model_validator(mode="after")
    def _at_most_one(self) -> "RecipientInput":
        given = [v for v in (self.merchant_id, self.handle, self.display_name) if v is not None]
        if len(given) > 1:
            raise ValueError("give at most one of merchant_id, handle and display_name")
        return self


class ProposedPayment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    amount: MoneyString
    currency: str
    recipient: RecipientInput | None = None

    @field_validator("amount", mode="before")
    @classmethod
    def _amount(cls, value: Any) -> Any:
        return _amount_validator(value)

    @field_validator("currency", mode="before")
    @classmethod
    def _currency(cls, value: Any) -> Any:
        return _currency_code(value)


class AssessRequest(BaseModel):
    """There is deliberately no field that marks an amount as confirmed. The server resolves
    confirmation from its own stored state. ``confirmation_id`` only pins a version."""

    model_config = ConfigDict(extra="forbid")

    analysis_id: UUID
    proposed_payment: ProposedPayment
    confirmation_id: UUID | None = None
    language: Literal["en", "hi"] = "en"


class ConfirmRequest(BaseModel):
    """Confirm one server-made candidate, or correct with a typed amount."""

    model_config = ConfigDict(extra="forbid")

    action: Literal["confirm", "correct"]
    candidate_id: Annotated[str, Field(pattern=CANDIDATE_ID_PATTERN)] | None = None
    amount: MoneyString | None = None
    currency: str | None = None

    @field_validator("amount", mode="before")
    @classmethod
    def _amount(cls, value: Any) -> Any:
        return None if value is None else _amount_validator(value)

    @field_validator("currency", mode="before")
    @classmethod
    def _currency(cls, value: Any) -> Any:
        return None if value is None else _currency_code(value)

    @model_validator(mode="after")
    def _shape(self) -> "ConfirmRequest":
        if self.action == "confirm":
            if self.candidate_id is None:
                raise ValueError("candidate_id is required to confirm")
            if self.amount is not None or self.currency is not None:
                raise ValueError("amount and currency are not allowed when confirming a candidate")
        else:
            if self.amount is None or self.currency is None:
                raise ValueError("amount and currency are required to correct")
            if self.candidate_id is not None:
                raise ValueError("candidate_id is not allowed when correcting")
        return self


# ---- response parts ----------------------------------------------------------------------------


class ExpectedAmountView(BaseModel):
    amount: Decimal
    currency: str | None = None
    source: AmountSource
    # For a customer correction: the value that was read from the message, kept so the correction
    # never hides the original. ``None`` when nothing single was extracted.
    original_extracted_amount: Decimal | None = None


class ProposedAmountView(BaseModel):
    amount: Decimal
    currency: str


class RelatedAmount(BaseModel):
    """The proposed amount equals another amount stored in the analysis. A detail, not a signal."""

    reason: RelatedAmountReason
    roles: list[AmountRole]
    amount: Decimal
    currency: str | None = None
    uncertain: bool = False  # a matching amount was read from an image or written in words
    paid_amount: Decimal | None = None  # the single stated paid amount, quoted, never computed


class ComparisonView(BaseModel):
    difference: Decimal  # absolute, exact
    direction: Direction
    relative_percent: Decimal | None = None  # display only: two decimals, half up. Never decides.
    exact_match: bool
    significant: bool
    related_amount: RelatedAmount | None = None


class AmountsView(BaseModel):
    expected: ExpectedAmountView | None = None
    proposed: ProposedAmountView
    comparison: ComparisonView | None = None


class RecipientSummary(BaseModel):
    kind: Literal["merchant", "unlisted", "masked", "ambiguous"]
    merchant_id: str | None = None
    display_name: str | None = None


class RecipientView(BaseModel):
    status: RecipientStatus
    reason: str
    expected: RecipientSummary | None = None
    proposed: RecipientSummary | None = None


class Candidate(BaseModel):
    candidate_id: str
    amount: Decimal
    currency: str | None = None
    role: AmountRole
    source: AmountSource


class ConfirmationView(BaseModel):
    state: ConfirmationState
    confirmation_id: UUID | None = None
    revision: int | None = None
    candidates: list[Candidate] = Field(default_factory=list)


class Signal(BaseModel):
    code: SignalCode
    severity: SignalSeverity
    reason: str
    details: dict[str, str | list[str]] = Field(default_factory=dict)


class LocalisedNote(BaseModel):
    """Customer-facing text for a code that appears elsewhere in the response. ``code`` is stable
    in every language and is what the frontend should key on."""

    code: str
    text: str


class WarningMessage(BaseModel):
    headline: str
    body: str
    language: Literal["en", "hi"] = "en"
    template_version: str = "1"
    # Text for the entries of `limitations` and `recommended_actions`, in the same order. The codes
    # never change with the language. Empty on assessments saved before localisation.
    limitation_notes: list[LocalisedNote] = Field(default_factory=list)
    action_labels: list[LocalisedNote] = Field(default_factory=list)


class AnalysisSummary(BaseModel):
    input_type: InputType
    financial_intent: str
    message_category: str
    claimed_organisation: str | None = None
    deadlines: list[str] = Field(default_factory=list)


class Thresholds(BaseModel):
    significant_percent: Decimal
    significant_min_amount: Decimal


class AssessmentMeta(BaseModel):
    directory_version: str = "1"
    directory_synthetic: Literal[True] = True
    thresholds: Thresholds
    schema_version: str = PAYMENT_SCHEMA_VERSION
    ai_used: Literal[False] = False
    payment_executed: Literal[False] = False
    verification_performed: Literal[False] = False
    request_id: str


class AssessmentDetail(BaseModel):
    """Everything the engine decides. The service adds identifiers, timestamps and metadata."""

    outcome: AssessmentOutcome
    analysis: AnalysisSummary
    amounts: AmountsView
    recipient: RecipientView
    confirmation: ConfirmationView
    signals: list[Signal]
    warning: WarningMessage
    recommended_actions: list[RecommendedAction]
    limitations: list[str]


class AssessmentResponse(AssessmentDetail):
    assessment_id: UUID
    analysis_id: UUID
    created_at: datetime
    expires_at: datetime
    meta: AssessmentMeta


class ConfirmationResponse(BaseModel):
    confirmation_id: UUID
    analysis_id: UUID
    state: Literal[ConfirmationState.CUSTOMER_CONFIRMED, ConfirmationState.CUSTOMER_CORRECTED]
    revision: int
    candidate_id: str | None = None
    expected_amount: ExpectedAmountView
    differs_from_extracted: bool
    created_at: datetime
    expires_at: datetime
    notice: str = "Recorded as your confirmation. It is not verification by the merchant or Paytm."
    meta: dict[str, Any]


class MerchantView(BaseModel):
    merchant_id: str
    display_name: str
    category: str
    synthetic_payment_handle: str


class MerchantDirectoryResponse(BaseModel):
    directory_version: str
    synthetic: Literal[True] = True
    notice: str
    merchants: list[MerchantView]
