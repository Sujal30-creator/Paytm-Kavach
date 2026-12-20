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


class ManipulationTechnique(StrEnum):
    """Persuasion tactics the ML classifier can detect in a message."""

    URGENCY = "URGENCY"
    THREAT = "THREAT"
    IMPERSONATION = "IMPERSONATION"
    SECRECY = "SECRECY"
    REWARD_BAIT = "REWARD_BAIT"
    CREDENTIAL_REQUEST = "CREDENTIAL_REQUEST"
    ADVANCE_FEE = "ADVANCE_FEE"
    PRESSURE_TO_PAY = "PRESSURE_TO_PAY"


class ScamCategory(StrEnum):
    """Recognised scam scenario families."""

    FAKE_KYC_UPDATE = "fake_kyc_update"
    ELECTRICITY_DISCONNECTION = "electricity_disconnection"
    FAKE_REFUND = "fake_refund"
    CASHBACK_AND_REWARDS = "cashback_and_rewards"
    JOB_AND_TASK_SCAM = "job_and_task_scam"
    FAKE_CUSTOMER_SUPPORT = "fake_customer_support"
    GOVERNMENT_IMPERSONATION = "government_impersonation"
    INVESTMENT_MANIPULATION = "investment_manipulation"
    FAKE_DELIVERY_CHARGES = "fake_delivery_charges"
    EMERGENCY_MONEY_REQUEST = "emergency_money_request"


class SignalStrength(StrEnum):
    """Qualitative strength of a detected signal (no raw probabilities in API responses)."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class ScamConcernLevel(StrEnum):
    NONE = "NONE"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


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


class ManipulationSignal(BaseModel):
    """One detected manipulation technique or scam category from the ML classifier.

    ``kind`` distinguishes the two signal types. ``strength`` is a qualitative band
    (``low``, ``medium``, ``high``) mapped deterministically from the classifier threshold;
    raw probabilities are never exposed. ``matched_evidence`` lists the feature tokens that
    most contributed to the detection — the UI can display them as "warning signs". The
    classifier is deterministic Python; it never makes payment decisions.
    """

    kind: Annotated[str, Field(pattern=r"^(manipulation|scam_category)$")]
    label: str
    strength: SignalStrength
    matched_evidence: Annotated[list[str], Field(max_length=10)] = Field(default_factory=list)


class ScamAnalysis(BaseModel):
    """ML-generated scam and manipulation analysis attached to an ``AnalysisResult``.

    ``concern_level`` is HIGH when any high-priority manipulation technique is found, MEDIUM
    when only a scam category pattern is detected, and NONE when nothing is found. It is
    computed deterministically in Python from the detected signals, never by the ML model
    directly. ``recommended_action`` is a plain-language suggestion. It is NOT a verdict and
    does NOT establish whether the message is fraudulent.
    """

    concern_level: ScamConcernLevel
    signals: Annotated[list[ManipulationSignal], Field(max_length=20)] = Field(default_factory=list)
    recommended_action: Annotated[str | None, Field(max_length=400)] = None


class SemanticPatternMatch(BaseModel):
    """A catalogued scam scenario matched semantically against the incoming text.

    Complements ``ScamAnalysis``: Feature 1 detects manipulation tactics, while Feature 3
    identifies which previously catalogued scam pattern the message resembles.
    """

    pattern_id: Annotated[str, Field(max_length=80)]
    pattern_title: Annotated[str, Field(max_length=160)]
    pattern_title_hi: Annotated[str, Field(max_length=160)]
    category: Annotated[str, Field(max_length=80)]
    match_strength: SignalStrength
    common_characteristics: list[str] = Field(default_factory=list)
    common_characteristics_hi: list[str] = Field(default_factory=list)
    matched_cues: list[str] = Field(default_factory=list)
    guidance: Annotated[str, Field(max_length=400)]
    guidance_hi: Annotated[str, Field(max_length=400)]


class SemanticMatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: Annotated[str, Field(min_length=1, max_length=4000)]

    @field_validator("text")
    @classmethod
    def _non_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("text must not be blank")
        return value


class SemanticMatchMeta(BaseModel):
    ai_used: Literal[False] = False
    verification_performed: Literal[False] = False
    request_id: str


class SemanticMatchResponse(BaseModel):
    scam_analysis: ScamAnalysis | None = None
    semantic_patterns: list[SemanticPatternMatch] = Field(default_factory=list)
    meta: SemanticMatchMeta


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
    scam_analysis: ScamAnalysis | None = None
    semantic_patterns: list[SemanticPatternMatch] = Field(default_factory=list)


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
    language: Literal["en", "hi"] = "en"
