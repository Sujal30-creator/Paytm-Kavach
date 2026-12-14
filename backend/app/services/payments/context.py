"""Payment context: what a stored analysis allows us to compare, and what needs the customer.

Pure functions over the stored ``AnalysisResult``. Nothing here calls a model or a database, and the
analysis is never modified. A confirmation is accepted only as ``TrustedConfirmation``, which the
server-side confirmation service builds from its own stored record. The client cannot supply one.

Context kinds (first match wins):
1. ``insufficient``: the analysis status is ``insufficient_input``.
2. ``completed_payment``: no requested or unclear amount, an already-paid amount exists, and the
   intent is not a payment request (a receipt). Never an invitation to pay again.
3. ``insufficient``: the intent is not a payment request, or no candidate amount exists.
4. ``payable``: otherwise.
"""

from dataclasses import dataclass, field
from decimal import Decimal
from enum import StrEnum
from uuid import UUID

from app.schemas.analysis import (
    AmountRole,
    AnalysisResult,
    AnalysisStatus,
    ExtractedAmount,
    FinancialIntent,
    Grounding,
    InputType,
)
from app.schemas.payment import (
    AmountSource,
    AnalysisSummary,
    Candidate,
    ConfirmationState,
    ExpectedAmountView,
)

CANDIDATE_ROLES = frozenset({AmountRole.REQUESTED, AmountRole.UNCLEAR})


class ContextKind(StrEnum):
    PAYABLE = "payable"
    COMPLETED_PAYMENT = "completed_payment"
    INSUFFICIENT = "insufficient"


@dataclass(frozen=True)
class TrustedConfirmation:
    """A customer confirmation as stored by the server. Built only by the confirmation service."""

    confirmation_id: UUID
    kind: ConfirmationState  # CUSTOMER_CONFIRMED or CUSTOMER_CORRECTED
    amount: Decimal
    currency: str
    revision: int = 1
    differs_from_extracted: bool = False
    extracted_amount: Decimal | None = None  # the original reading, for a customer correction


@dataclass(frozen=True)
class PaymentContext:
    kind: ContextKind
    reason: str  # machine-readable: why this kind, or why confirmation is required
    input_type: InputType
    confirmation_state: ConfirmationState
    summary: AnalysisSummary
    expected: ExpectedAmountView | None = None
    candidates: tuple[Candidate, ...] = ()
    confirmation: TrustedConfirmation | None = None
    competing_requested: bool = False
    amounts: tuple[ExtractedAmount, ...] = ()  # structured amounts, for related-amount matching
    urgency_present: bool = False
    limitations: tuple[str, ...] = field(default_factory=tuple)


def _candidate_source(amount: ExtractedAmount) -> AmountSource:
    grounded = amount.grounding is Grounding.GROUNDED
    return AmountSource.GROUNDED_TEXT if grounded else AmountSource.AI_EXTRACTED


def is_selectable(amount: ExtractedAmount) -> bool:
    """Whether an extracted amount may be offered to the customer as a candidate.

    Eligibility (the single rule for candidates, confirmation and corrections):
    * role ``requested`` or ``unclear``;
    * grounding ``grounded`` (found in the text), or ``not_checkable`` (read from an image or
      written in words, so it cannot be checked but is supported by the input);
    * never ``not_grounded``: a value the model produced that the text does not support is not a
      candidate and is never promoted to a comparison baseline. The customer cannot confirm it.
    """
    return amount.role in CANDIDATE_ROLES and amount.grounding is not Grounding.NOT_GROUNDED


def candidates_of(result: AnalysisResult) -> tuple[Candidate, ...]:
    """Server-made candidates, in stored order. Ids (``c1``, ``c2``) are stable because the stored
    analysis is immutable. Unsupported (``not_grounded``) amounts are skipped and take no id."""
    found: list[Candidate] = []
    for amount in result.amounts:
        if is_selectable(amount):
            found.append(
                Candidate(
                    candidate_id=f"c{len(found) + 1}",
                    amount=amount.amount,
                    currency=amount.currency.value if amount.currency else None,
                    role=amount.role,
                    source=_candidate_source(amount),
                )
            )
    return tuple(found)


def _confirmation_required_reason(result: AnalysisResult, input_type: InputType) -> str:
    if result.amount_ambiguity:
        return "competing_requested_amounts"
    if result.requested_amount is None:
        return "no_requested_amount"
    if input_type is InputType.IMAGE:
        return "image_amount"
    if result.requested_amount_grounding is Grounding.NOT_CHECKABLE:
        return "words_only_amount"
    return "amount_not_grounded"


def build_context(
    result: AnalysisResult,
    *,
    input_type: InputType,
    status: AnalysisStatus,
    confirmation: TrustedConfirmation | None = None,
) -> PaymentContext:
    """Classify a stored analysis and resolve the expected amount and its provenance."""
    base = {
        "input_type": input_type,
        "summary": AnalysisSummary(
            input_type=input_type,
            financial_intent=result.financial_intent.value,
            message_category=result.message_category.value,
            claimed_organisation=result.claimed_organisation,
            deadlines=list(result.deadlines),
        ),
        "amounts": tuple(result.amounts),
        "urgency_present": bool(result.urgency_indicators),
    }
    if status is AnalysisStatus.INSUFFICIENT_INPUT:
        return PaymentContext(
            kind=ContextKind.INSUFFICIENT,
            reason="unreadable_or_insufficient",
            confirmation_state=ConfirmationState.NOT_APPLICABLE,
            **base,
        )

    candidates = candidates_of(result)
    is_payment_request = result.financial_intent is FinancialIntent.PAYMENT_REQUEST
    paid_exists = any(a.role is AmountRole.ALREADY_PAID for a in result.amounts)

    unsupported_only = not candidates and any(
        a.role in CANDIDATE_ROLES and a.grounding is Grounding.NOT_GROUNDED for a in result.amounts
    )
    if not candidates and paid_exists and not is_payment_request:
        return PaymentContext(
            kind=ContextKind.COMPLETED_PAYMENT,
            reason="payment_already_received",
            confirmation_state=ConfirmationState.NOT_APPLICABLE,
            **base,
        )
    if not is_payment_request or not candidates:
        return PaymentContext(
            kind=ContextKind.INSUFFICIENT,
            reason=(
                "no_payment_request"
                if not is_payment_request
                else "unsupported_amount_only"
                if unsupported_only
                else "no_amount_stated"
            ),
            confirmation_state=ConfirmationState.NOT_APPLICABLE,
            **base,
        )

    limitations: list[str] = []
    if input_type is InputType.IMAGE:
        limitations.append("amount_read_from_image")

    if confirmation is not None:
        expected = ExpectedAmountView(
            amount=confirmation.amount,
            currency=confirmation.currency,
            source=(
                AmountSource.CUSTOMER_CORRECTED
                if confirmation.kind is ConfirmationState.CUSTOMER_CORRECTED
                else AmountSource.CUSTOMER_CONFIRMED
            ),
            original_extracted_amount=(
                confirmation.extracted_amount
                if confirmation.kind is ConfirmationState.CUSTOMER_CORRECTED
                else None
            ),
        )
        if confirmation.kind is ConfirmationState.CUSTOMER_CORRECTED:
            limitations.append("customer_corrected_amount")
        return PaymentContext(
            kind=ContextKind.PAYABLE,
            reason="customer_confirmation",
            confirmation_state=confirmation.kind,
            expected=expected,
            candidates=candidates,
            confirmation=confirmation,
            limitations=tuple(limitations),
            **base,
        )

    requested = result.requested_amount
    usable_directly = (
        input_type is InputType.TEXT
        and requested is not None
        and result.requested_amount_grounding is Grounding.GROUNDED
        and not result.amount_ambiguity
    )
    if usable_directly:
        assert requested is not None
        return PaymentContext(
            kind=ContextKind.PAYABLE,
            reason="grounded_text_amount",
            confirmation_state=ConfirmationState.NOT_NEEDED,
            expected=ExpectedAmountView(
                amount=requested.amount,
                currency=requested.currency.value if requested.currency else None,
                source=AmountSource.GROUNDED_TEXT,
            ),
            candidates=candidates,
            limitations=tuple(limitations),
            **base,
        )

    # Confirmation is required. Nothing is selected, compared or guessed.
    return PaymentContext(
        kind=ContextKind.PAYABLE,
        reason=_confirmation_required_reason(result, input_type),
        confirmation_state=ConfirmationState.REQUIRED,
        candidates=candidates,
        competing_requested=result.amount_ambiguity,
        limitations=tuple(limitations),
        **base,
    )
