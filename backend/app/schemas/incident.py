"""Phase 3 incident schemas: what the customer tells Kavach, and the protection plan built from it.

Everything here is deterministic vocabulary. No free text from a model, no scores or probabilities.
Money is ``Decimal`` (a two-place decimal string in JSON), INR only. An incident states what the
customer reported. Nothing here claims fraud, a stolen balance, a refund or a submitted complaint.

Request and response models that need persistence or drafting (``IncidentResponse``, ``DraftView``)
arrive with the milestones that build those features. This module defines only the shared parts.
"""

from datetime import date, datetime
from enum import StrEnum
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    field_validator,
    model_validator,
)

from app.schemas.analysis import Persistence
from app.schemas.payment import SUPPORTED_CURRENCY, MoneyString, parse_payment_amount

INCIDENT_SCHEMA_VERSION = "1"
MAX_DESCRIPTION_HARD_CAP = 1000
MAX_SHARED_INFO_TYPES = 5
MAX_REPORTED_PROBLEMS = 6


# ---- vocabulary --------------------------------------------------------------------------------


class IncidentCategory(StrEnum):
    """What the incident is about. Declaration order is the classification priority order."""

    SENSITIVE_INFORMATION_SHARED = "sensitive_information_shared"
    UNAUTHORISED_TRANSACTION = "unauthorised_transaction"
    INCORRECT_RECIPIENT = "incorrect_recipient"
    DUPLICATE_PAYMENT = "duplicate_payment"
    INCORRECT_AMOUNT = "incorrect_amount"
    IMPERSONATION = "impersonation"
    SUSPICIOUS_PAYMENT_REQUEST = "suspicious_payment_request"
    OTHER = "other"


class PaymentStatus(StrEnum):
    """Whether money left the account, by the customer's own statement."""

    NOT_MADE = "not_made"
    MADE_BY_CUSTOMER = "made_by_customer"
    MADE_WITHOUT_CUSTOMER_AUTHORISATION = "made_without_customer_authorisation"
    UNKNOWN = "unknown"


class SensitiveSharing(StrEnum):
    YES = "yes"
    NO = "no"
    UNSURE = "unsure"


class SharedInfoType(StrEnum):
    """Types only. The value of a secret is never asked for or stored."""

    OTP = "otp"
    UPI_PIN = "upi_pin"
    CARD_DETAILS = "card_details"
    PASSWORD = "password"
    OTHER = "other"


class CustomerProblem(StrEnum):
    UNRECOGNISED_TRANSACTION = "unrecognised_transaction"
    WRONG_AMOUNT = "wrong_amount"
    WRONG_RECIPIENT = "wrong_recipient"
    DUPLICATE_PAYMENT = "duplicate_payment"
    IMPERSONATION = "impersonation"
    SUSPICIOUS_REQUEST = "suspicious_request"


class PaymentMethod(StrEnum):
    UPI = "upi"
    CARD = "card"
    NET_BANKING = "net_banking"
    WALLET = "wallet"
    CASH_OR_OTHER = "cash_or_other"
    UNKNOWN = "unknown"


class Language(StrEnum):
    EN = "en"
    HI = "hi"


class Provenance(StrEnum):
    """Where a prefilled or typed value came from. Computed by the server, never client-claimed."""

    CUSTOMER_ENTERED = "customer_entered"
    PREFILLED_FROM_ANALYSIS = "prefilled_from_analysis"  # AI-extracted, not verified
    PREFILLED_FROM_ASSESSMENT = "prefilled_from_assessment"  # the Phase 2 expected amount
    PROPOSED_PAYMENT = "proposed_payment"  # an amount entered in the simulated payment screen


class ConcernBasis(StrEnum):
    CUSTOMER_REPORTED = "customer_reported"
    RULE_INFERRED_FROM_CUSTOMER_FACTS = "rule_inferred_from_customer_facts"
    RULE_INFERRED_FROM_ANALYSIS = "rule_inferred_from_analysis"


class PrimarySource(StrEnum):
    CUSTOMER_SELECTED = "customer_selected"
    CUSTOMER_ACCEPTED_SUGGESTION = "customer_accepted_suggestion"
    SUGGESTED = "suggested"


class OtherReason(StrEnum):
    """Why the suggested category is ``other``."""

    INSUFFICIENT_INFORMATION = "insufficient_information"
    NO_RULE_MATCHED = "no_rule_matched"


class NeedsInfo(StrEnum):
    PAYMENT_STATUS = "payment_status"
    SENSITIVE_INFO_SHARED = "sensitive_info_shared"
    REPORTED_AMOUNT = "reported_amount"
    INTENDED_AMOUNT = "intended_amount"
    INCIDENT_DATE = "incident_date"
    PAYMENT_METHOD = "payment_method"


class ActionPriority(StrEnum):
    IMMEDIATE = "immediate"
    FOLLOW_UP = "follow_up"


class ActionBasis(StrEnum):
    """``official_guidance`` actions cite at least one verified resource. The rest are general."""

    OFFICIAL_GUIDANCE = "official_guidance"
    GENERAL_PRACTICE = "general_practice"


class Verification(StrEnum):
    VERIFIED = "verified"
    VERIFIED_EXCERPT = "verified_excerpt"
    PENDING = "pending"
    SUPERSEDED = "superseded"


class ResourceKind(StrEnum):
    HELPLINE_AND_PORTAL = "helpline_and_portal"
    PORTAL = "portal"
    IN_APP_PROCESS = "in_app_process"
    DIRECTORY = "directory"


class NextStep(StrEnum):
    PROVIDE_MORE_INFORMATION = "provide_more_information"
    CREATE_INCIDENT = "create_incident"
    PREPARE_COMPLAINT_DRAFT = "prepare_complaint_draft"


class LimitationCode(StrEnum):
    GUIDANCE_IS_GENERAL = "guidance_is_general"
    NOT_LEGAL_OR_FINANCIAL_ADVICE = "not_legal_or_financial_advice"
    DEMO_NO_COMPLAINT_SUBMITTED = "demo_no_complaint_submitted"
    SOME_OFFICIAL_CHANNELS_NOT_VERIFIED = "some_official_channels_not_verified"


class IncidentStatus(StrEnum):
    GUIDANCE_AVAILABLE = "guidance_available"
    DRAFT_PREPARED = "draft_prepared"
    CUSTOMER_REVIEWED = "customer_reviewed"
    CUSTOMER_REPORTED_EXTERNAL_SUBMISSION = "customer_reported_external_submission"
    CLOSED_BY_CUSTOMER = "closed_by_customer"


class TimelineCode(StrEnum):
    INCIDENT_CREATED = "incident_created"
    FACTS_UPDATED = "facts_updated"
    DRAFT_GENERATED = "draft_generated"
    DRAFT_REVIEWED = "draft_reviewed"
    EXTERNAL_SUBMISSION_REPORTED = "external_submission_reported"
    INCIDENT_CLOSED = "incident_closed"


class DraftMode(StrEnum):
    AI = "ai"
    TEMPLATE = "template"


class DraftExecution(StrEnum):
    """How the wording was produced. Never silently substituted for another."""

    TEMPLATE = "template"  # deterministic catalogue, no AI
    MOCK = "mock"  # offline mock provider (development and tests)
    LIVE = "live"  # a live provider such as Gemini


class DraftKind(StrEnum):
    PAYMENT_COMPLAINT = "payment_complaint"  # the customer says a payment was made
    REQUEST_ENQUIRY = "request_enquiry"  # the customer says no payment was made
    INCIDENT_SUMMARY = "incident_summary"  # payment status unknown


class Placeholder(StrEnum):
    """The only tokens a narrative may use, written ``[[name]]``. Python substitutes each value."""

    REPORTED_AMOUNT = "reported_amount"
    INTENDED_AMOUNT = "intended_amount"
    DIFFERENCE = "difference"
    INCIDENT_DATE = "incident_date"
    PAYMENT_METHOD = "payment_method"


PLACEHOLDER_PATTERN = r"\[\[[^\[\]]*\]\]"


class DraftLimitation(StrEnum):
    DRAFT_FOR_YOUR_REVIEW = "draft_for_your_review"
    NOT_SUBMITTED = "not_submitted"
    NO_COMPLAINT_NUMBER = "no_complaint_number"
    NOT_LEGAL_OR_FINANCIAL_ADVICE = "not_legal_or_financial_advice"


# ---- customer facts ----------------------------------------------------------------------------


def _unique(values: list[Any], label: str) -> list[Any]:
    if len(set(values)) != len(values):
        raise ValueError(f"{label} must not contain duplicates")
    return values


class CustomerFacts(BaseModel):
    """What the customer states. Every field has a default so a partial plan request is valid.

    Contradictory combinations are rejected here. Date window and description length depend on
    the clock and on settings, so they are checked by ``app.services.incidents.facts``.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    primary_category: IncidentCategory | None = None
    payment_status: PaymentStatus = PaymentStatus.UNKNOWN
    sensitive_info_shared: SensitiveSharing = SensitiveSharing.UNSURE
    shared_info_types: list[SharedInfoType] = Field(default_factory=list, max_length=5)
    reported_problems: list[CustomerProblem] = Field(default_factory=list, max_length=6)
    reported_amount: MoneyString | None = None
    intended_amount: MoneyString | None = None
    currency: Literal["INR"] = SUPPORTED_CURRENCY
    payment_method: PaymentMethod = PaymentMethod.UNKNOWN
    incident_date: date | None = None
    description: str | None = Field(default=None, max_length=MAX_DESCRIPTION_HARD_CAP)
    analysis_id: UUID | None = None
    assessment_id: UUID | None = None
    language: Language = Language.EN

    @field_validator("reported_amount", "intended_amount", mode="before")
    @classmethod
    def _amount(cls, value: Any) -> Any:
        return None if value is None else parse_payment_amount(value)

    @field_validator("shared_info_types")
    @classmethod
    def _types_unique(cls, value: list[SharedInfoType]) -> list[SharedInfoType]:
        return _unique(value, "shared_info_types")

    @field_validator("reported_problems")
    @classmethod
    def _problems_unique(cls, value: list[CustomerProblem]) -> list[CustomerProblem]:
        return _unique(value, "reported_problems")

    @model_validator(mode="after")
    def _no_contradictions(self) -> "CustomerFacts":
        made = self.payment_status in {
            PaymentStatus.MADE_BY_CUSTOMER,
            PaymentStatus.MADE_WITHOUT_CUSTOMER_AUTHORISATION,
        }
        if not made and self.reported_amount is not None:
            raise ValueError("reported_amount needs a payment_status that says a payment was made")
        problems = set(self.reported_problems)
        needs_own_payment = {
            CustomerProblem.WRONG_AMOUNT,
            CustomerProblem.WRONG_RECIPIENT,
            CustomerProblem.DUPLICATE_PAYMENT,
        }
        if problems & needs_own_payment and self.payment_status != PaymentStatus.MADE_BY_CUSTOMER:
            raise ValueError("this problem needs payment_status made_by_customer")
        if (
            CustomerProblem.UNRECOGNISED_TRANSACTION in problems
            and self.payment_status != PaymentStatus.MADE_WITHOUT_CUSTOMER_AUTHORISATION
        ):
            raise ValueError(
                "unrecognised_transaction needs payment_status made_without_customer_authorisation"
            )
        if self.shared_info_types and self.sensitive_info_shared != SensitiveSharing.YES:
            raise ValueError("shared_info_types needs sensitive_info_shared yes")
        if self.assessment_id is not None and self.analysis_id is None:
            raise ValueError("assessment_id needs analysis_id")
        return self


class PlanRequest(CustomerFacts):
    """A protection plan request. Nothing is stored and no customer confirmation is needed."""


class CreateIncidentRequest(CustomerFacts):
    """Creating an incident needs the three key answers and the customer's confirmation."""

    primary_category: IncidentCategory  # type: ignore[assignment]
    payment_status: PaymentStatus  # type: ignore[assignment]
    sensitive_info_shared: SensitiveSharing  # type: ignore[assignment]
    customer_confirmed: StrictBool

    @field_validator("customer_confirmed")
    @classmethod
    def _confirmed(cls, value: bool) -> bool:
        if value is not True:
            raise ValueError("customer_confirmed must be true")
        return value


class UpdateFactsAction(BaseModel):
    """Replaces the complete set of facts. It is not a partial merge."""

    model_config = ConfigDict(extra="forbid")

    action: Literal["update_facts"]
    facts: CustomerFacts
    customer_confirmed: StrictBool

    @field_validator("customer_confirmed")
    @classmethod
    def _confirmed(cls, value: bool) -> bool:
        if value is not True:
            raise ValueError("customer_confirmed must be true")
        return value


class MarkReviewedAction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["mark_reviewed"]


class ReportExternalSubmissionAction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["report_external_submission"]
    channel: Literal[
        "bank", "payment_app", "cybercrime_portal", "police", "rbi_complaint_portal", "other"
    ]


class CloseAction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["close"]


PatchRequest = Annotated[
    UpdateFactsAction | MarkReviewedAction | ReportExternalSubmissionAction | CloseAction,
    Field(discriminator="action"),
]


class DraftRequest(BaseModel):
    """Asking for a complaint draft. External AI is used only with the customer's consent."""

    model_config = ConfigDict(extra="forbid")

    mode: DraftMode = DraftMode.TEMPLATE
    language: Language = Language.EN
    consent_external_ai: StrictBool = False

    @model_validator(mode="after")
    def _consent(self) -> "DraftRequest":
        if self.mode == DraftMode.AI and not self.consent_external_ai:
            raise ValueError("mode ai needs consent_external_ai true")
        return self


# ---- classification ----------------------------------------------------------------------------


class Concern(BaseModel):
    """One applicable category with the reason it applies."""

    model_config = ConfigDict(frozen=True)

    category: IncidentCategory
    basis: ConcernBasis
    reason_code: str


class Observation(BaseModel):
    """A fact from the proposed (not made) payment. It never changes the concerns."""

    model_config = ConfigDict(frozen=True)

    code: str
    applies_to: Literal["proposed_payment_only"] = "proposed_payment_only"


class Discrepancy(BaseModel):
    """The difference between what the customer says they paid and what they meant to pay."""

    model_config = ConfigDict(frozen=True)

    difference: MoneyString
    direction: Literal["over", "under", "equal"]
    basis: Literal["customer_reported"] = "customer_reported"
    currency: Literal["INR"] = SUPPORTED_CURRENCY


class Classification(BaseModel):
    model_config = ConfigDict(frozen=True)

    primary_category: IncidentCategory
    primary_source: PrimarySource
    suggested_primary: IncidentCategory
    other_reason: OtherReason | None = None
    additional_concerns: list[Concern] = Field(default_factory=list)
    concerns: list[Concern] = Field(default_factory=list)
    observations: list[Observation] = Field(default_factory=list)
    complete: bool = True


# ---- context from earlier phases ---------------------------------------------------------------


class PrefilledAmount(BaseModel):
    model_config = ConfigDict(frozen=True)

    amount: MoneyString
    currency: Literal["INR"] = SUPPORTED_CURRENCY
    provenance: Provenance
    source: str | None = None  # the Phase 2 amount source, when the value came from an assessment


class IncidentContext(BaseModel):
    """Read-only context taken from a stored analysis or assessment. Never raw message text."""

    model_config = ConfigDict(frozen=True)

    analysis_available: bool = False
    assessment_available: bool = False
    financial_intent: str | None = None
    message_category: str | None = None
    urgency_present: bool = False
    prefilled_intended_amount: PrefilledAmount | None = None
    proposed_amount: PrefilledAmount | None = None
    assessment_outcome: str | None = None
    assessment_signals: list[str] = Field(default_factory=list)
    recipient_signal: str | None = None


# ---- plan --------------------------------------------------------------------------------------


class Situation(BaseModel):
    model_config = ConfigDict(frozen=True)

    key: str
    headline: str
    summary: str
    note: str | None = None


class ResourceView(BaseModel):
    """A verified official resource. Only fully ``verified`` entries are ever returned."""

    model_config = ConfigDict(frozen=True)

    id: str
    organisation: str
    kind: ResourceKind
    title: str
    url: str | None = None
    phone: str | None = None
    scope: str
    limitations: str
    verification: Literal[Verification.VERIFIED] = Verification.VERIFIED
    source_url: str
    last_checked: date


class ActionView(BaseModel):
    model_config = ConfigDict(frozen=True)

    code: str
    priority: ActionPriority
    basis: ActionBasis
    text: str
    resource_ids: list[str] = Field(default_factory=list)


class LimitationView(BaseModel):
    model_config = ConfigDict(frozen=True)

    code: LimitationCode
    text: str


class PlanMeta(BaseModel):
    model_config = ConfigDict(frozen=True)

    guidance_version: str
    resources_version: str
    schema_version: str = INCIDENT_SCHEMA_VERSION
    ai_used: Literal[False] = False
    language: Language
    translation_note: str | None = None


class ProtectionPlan(BaseModel):
    model_config = ConfigDict(frozen=True)

    language: Language
    classification: Classification
    situation: Situation
    discrepancy: Discrepancy | None = None
    context: IncidentContext
    actions: list[ActionView]
    resources: list[ResourceView]
    needs_more_information: list[NeedsInfo]
    next_steps: list[NextStep]
    limitations: list[LimitationView]
    meta: PlanMeta


# ---- source, timeline and draft metadata (shared by later milestones) --------------------------


class SourceInfo(BaseModel):
    """The linked analysis or assessment, if any. A source that expires also ends the incident
    (it then returns ``incident_not_found``), so ``removed_early`` only means the source record was
    removed before its expiry (for example evicted from a full in-memory store)."""

    model_config = ConfigDict(frozen=True)

    source_state: Literal["not_linked", "available", "removed_early"]
    source_available: bool
    source_expires_at: datetime | None = None


class TimelineEvent(BaseModel):
    model_config = ConfigDict(frozen=True)

    code: TimelineCode
    at: datetime
    actor: Literal["system", "customer"]
    channel: str | None = None
    mode: DraftMode | None = None


class DraftGeneration(BaseModel):
    """How a draft was produced. Records the mode only, never the content sent to a provider."""

    model_config = ConfigDict(frozen=True)

    mode: DraftMode
    execution: DraftExecution
    ai_used: bool
    provider: str | None = None  # "mock" or "gemini", null for the template
    model: str | None = None
    prompt_version: str | None = None
    template_version: str | None = None
    consent_external_ai: StrictBool = False

    @model_validator(mode="after")
    def _consistent(self) -> "DraftGeneration":
        template = self.mode is DraftMode.TEMPLATE
        if template != (self.execution is DraftExecution.TEMPLATE):
            raise ValueError("mode and execution disagree")
        if template and (self.ai_used or self.provider or self.model or self.prompt_version):
            raise ValueError("a template draft carries no AI metadata")
        if not template and not self.ai_used:
            raise ValueError("an ai draft must say ai_used")
        if self.execution is DraftExecution.LIVE and not self.consent_external_ai:
            raise ValueError("a live draft needs the customer's consent")
        return self


class DetailRow(BaseModel):
    """One customer-confirmed detail. Amount rows carry the provenance of the value."""

    model_config = ConfigDict(frozen=True)

    code: str
    label: str
    value: str
    amount: MoneyString | None = None
    currency: Literal["INR"] | None = None
    provenance: Provenance | None = None
    provenance_note: str | None = None


class DraftDiscrepancy(BaseModel):
    model_config = ConfigDict(frozen=True)

    intended_amount: MoneyString
    reported_amount: MoneyString
    difference: MoneyString
    direction: Literal["over", "under"]
    currency: Literal["INR"] = SUPPORTED_CURRENCY
    basis: Literal["customer_reported"] = "customer_reported"
    direction_text: str
    text: str


class DraftLimitationView(BaseModel):
    model_config = ConfigDict(frozen=True)

    code: DraftLimitation
    text: str


class DraftView(BaseModel):
    """The customer-reviewable complaint draft. Every fact comes from Python, not from a model."""

    model_config = ConfigDict(frozen=True)

    language: Language
    draft_kind: DraftKind
    subject: str
    summary: str
    confirmed_details: list[DetailRow]
    discrepancy: DraftDiscrepancy | None = None
    requested_assistance: str
    evidence_checklist: list[str]
    missing_information: list[NeedsInfo]
    missing_information_text: list[str]
    copy_text: str
    review_notice: str
    generation_notice: str
    limitations: list[DraftLimitationView]
    generation: DraftGeneration
    facts_digest: str
    generated_at: datetime


# ---- incident response (Milestone 3.4) ---------------------------------------------------------

DEMO_NOTICE = (
    "Demo only. Nothing is submitted, no bank, company or authority is contacted, "
    "and no payment is made."
)
MAX_AI_DRAFTS_DEFAULT = 3


class DraftState(StrEnum):
    """What the client may show. A stale draft is never returned as current content."""

    NONE = "none"
    CURRENT = "current"
    STALE = "stale"  # facts changed after generation. ``draft`` is null until a new one is made


class DraftQuota(BaseModel):
    """AI drafting operations for this incident. Template drafts are not counted."""

    model_config = ConfigDict(frozen=True)

    used: int
    limit: int
    remaining: int


class ExternalSubmissionView(BaseModel):
    """What the customer says they did elsewhere. Kavach has not verified it."""

    model_config = ConfigDict(frozen=True)

    channel: str
    reported_at: datetime
    reported_by: Literal["customer"] = "customer"
    verified: Literal[False] = False
    note: str


class IncidentMeta(BaseModel):
    model_config = ConfigDict(frozen=True)

    request_id: str
    persistence: Persistence
    schema_version: str = INCIDENT_SCHEMA_VERSION
    demo_only: Literal[True] = True
    notice: str = DEMO_NOTICE
    complaint_submitted: Literal[False] = False
    payment_executed: Literal[False] = False


class IncidentResponse(BaseModel):
    model_config = ConfigDict(frozen=True)

    incident_id: UUID
    demo_reference: str
    status: IncidentStatus
    revision: int
    language: Language
    facts: CustomerFacts
    intended_amount_provenance: Provenance | None = None
    plan: ProtectionPlan
    draft_state: DraftState
    draft: DraftView | None = None
    stale_draft_notice: str | None = None
    ai_drafts: DraftQuota
    external_submission: ExternalSubmissionView | None = None
    timeline: list[TimelineEvent]
    source: SourceInfo
    warnings: list[str] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime
    expires_at: datetime
    meta: IncidentMeta
