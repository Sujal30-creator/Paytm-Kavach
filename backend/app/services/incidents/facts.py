"""Customer facts: sanitising, context from earlier phases, amounts and what is still missing.

Pure functions. The clock and the description limit are passed in, never read from globals, and
nothing here calls a model, a database or the network. Phase 2 comparison code is reused.
"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from app.core.redaction import redact_text
from app.repositories.base import AnalysisRecord
from app.repositories.payments import AssessmentRecord
from app.schemas.analysis import MAX_SCHEMA_AMOUNT, Currency
from app.schemas.incident import (
    CustomerFacts,
    CustomerProblem,
    Discrepancy,
    IncidentCategory,
    IncidentContext,
    NeedsInfo,
    PaymentMethod,
    PaymentStatus,
    PrefilledAmount,
    Provenance,
    SensitiveSharing,
)
from app.schemas.payment import SUPPORTED_CURRENCY
from app.services.payments.compare import InvalidAmount, compare_amounts
from app.services.text_input import normalise_text

MAX_INCIDENT_AGE_DAYS = 366
COMPARE_PERCENT = Decimal("10")
COMPARE_MIN_AMOUNT = Decimal("10")
MADE = frozenset(
    {PaymentStatus.MADE_BY_CUSTOMER, PaymentStatus.MADE_WITHOUT_CUSTOMER_AUTHORISATION}
)
# Phase 2 signal codes that are about the proposed (not yet made) payment.
OBSERVED_SIGNALS = frozenset(
    {
        "amount_mismatch",
        "significant_overpayment",
        "significant_underpayment",
        "recipient_mismatch",
        "recipient_unknown",
        "recipient_not_comparable",
    }
)


class FactsError(ValueError):
    """A fact that is invalid for the current date. ``code`` is a stable machine-readable value."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class SanitisedDescription:
    text: str | None
    warnings: tuple[str, ...]


def sanitise_description(raw: str | None, *, max_chars: int) -> SanitisedDescription:
    """Normalise, redact secrets and identifiers, then cap the length. Never echoes the original.

    Warning codes: ``sensitive_value_removed`` (something was redacted) and
    ``description_truncated``.
    """
    if raw is None:
        return SanitisedDescription(None, ())
    text = normalise_text(raw)
    warnings: list[str] = []
    redacted = redact_text(text)
    if redacted != text:
        warnings.append("sensitive_value_removed")
    if len(redacted) > max_chars:
        redacted = redacted[:max_chars].rstrip()
        warnings.append("description_truncated")
    return SanitisedDescription(redacted or None, tuple(warnings))


# The customer's calendar. Kavach serves customers in India (INR only, English and Hindi), so
# "today" for an incident date is the India Standard Time date. IST has a fixed offset and no
# daylight saving. The UTC date rejected "today" for 5.5 hours after midnight in India.
CUSTOMER_UTC_OFFSET = timedelta(hours=5, minutes=30)


def customer_today(now: datetime) -> date:
    """The calendar date in India for an aware server time (the injected clock is always aware)."""
    if now.tzinfo is None:
        raise ValueError("an aware datetime is required")
    return now.astimezone(timezone(CUSTOMER_UTC_OFFSET)).date()


def check_incident_date(value: date | None, *, today: date) -> date | None:
    """The incident date must not be in the future and must be within the last 366 days."""
    if value is None:
        return None
    if value > today:
        raise FactsError("incident_date_in_future")
    if value < today - timedelta(days=MAX_INCIDENT_AGE_DAYS):
        raise FactsError("incident_date_too_old")
    return value


# ---- context from a stored analysis and assessment ---------------------------------------------


def _inr_amount(money, provenance: Provenance, source: str | None = None):
    if money is None or money.amount is None:
        return None
    currency = getattr(money, "currency", None)
    currency = getattr(currency, "value", currency)
    if currency not in (None, Currency.INR.value, SUPPORTED_CURRENCY):
        return None  # only INR, or an unstated currency, is ever prefilled
    return PrefilledAmount(amount=money.amount, provenance=provenance, source=source)


def build_context(
    analysis: AnalysisRecord | None, assessment: AssessmentRecord | None
) -> IncidentContext:
    """Read-only context. Takes structured fields only and never re-reads message text."""
    fields: dict = {
        "analysis_available": analysis is not None,
        "assessment_available": assessment is not None,
    }
    prefilled: PrefilledAmount | None = None
    if analysis is not None:
        result = analysis.result
        fields["financial_intent"] = result.financial_intent.value
        fields["message_category"] = result.message_category.value
        fields["urgency_present"] = bool(result.urgency_indicators)
        prefilled = _inr_amount(result.requested_amount, Provenance.PREFILLED_FROM_ANALYSIS)
    if assessment is not None:
        detail = assessment.snapshot.detail
        fields["assessment_outcome"] = detail.outcome.value
        fields["assessment_signals"] = [s.code.value for s in detail.signals]
        fields["recipient_signal"] = detail.recipient.status.value
        expected = detail.amounts.expected
        if expected is not None and expected.currency in (None, SUPPORTED_CURRENCY):
            prefilled = PrefilledAmount(
                amount=expected.amount,
                provenance=Provenance.PREFILLED_FROM_ASSESSMENT,
                source=expected.source.value,
            )
        proposed = detail.amounts.proposed
        if proposed.currency == SUPPORTED_CURRENCY:
            fields["proposed_amount"] = PrefilledAmount(
                amount=proposed.amount, provenance=Provenance.PROPOSED_PAYMENT
            )
    fields["prefilled_intended_amount"] = prefilled
    return IncidentContext(**fields)


# ---- financial facts ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ResolvedFacts:
    reported_amount: Decimal | None
    intended_amount: Decimal | None
    intended_provenance: Provenance | None
    discrepancy: Discrepancy | None


def intended_provenance(amount: Decimal | None, context: IncidentContext) -> Provenance | None:
    """Computed here by value equality with the server's own prefill, never claimed by a client."""
    if amount is None:
        return None
    prefill = context.prefilled_intended_amount
    if prefill is not None and prefill.amount == amount:
        return prefill.provenance
    return Provenance.CUSTOMER_ENTERED


def compute_discrepancy(
    status: PaymentStatus, reported: Decimal | None, intended: Decimal | None
) -> Discrepancy | None:
    """Only when a payment was made and both amounts exist. Uses the Phase 2 comparison."""
    if status not in MADE or reported is None or intended is None:
        return None
    try:
        comparison = compare_amounts(
            expected=intended,
            proposed=reported,
            percent=COMPARE_PERCENT,
            min_amount=COMPARE_MIN_AMOUNT,
            max_amount=MAX_SCHEMA_AMOUNT,
        )
    except InvalidAmount:
        return None
    return Discrepancy(difference=comparison.difference, direction=comparison.direction.value)


def resolve_financial_facts(facts: CustomerFacts, context: IncidentContext) -> ResolvedFacts:
    return ResolvedFacts(
        reported_amount=facts.reported_amount,
        intended_amount=facts.intended_amount,
        intended_provenance=intended_provenance(facts.intended_amount, context),
        discrepancy=compute_discrepancy(
            facts.payment_status, facts.reported_amount, facts.intended_amount
        ),
    )


def missing_information(facts: CustomerFacts) -> list[NeedsInfo]:
    """What would make the guidance more specific. Never a reason to refuse guidance."""
    needs: list[NeedsInfo] = []
    if facts.payment_status is PaymentStatus.UNKNOWN:
        needs.append(NeedsInfo.PAYMENT_STATUS)
    if facts.sensitive_info_shared is SensitiveSharing.UNSURE:
        needs.append(NeedsInfo.SENSITIVE_INFO_SHARED)
    if facts.payment_status in MADE:
        if facts.reported_amount is None:
            needs.append(NeedsInfo.REPORTED_AMOUNT)
        if (
            facts.payment_status is PaymentStatus.MADE_BY_CUSTOMER
            and facts.intended_amount is None
            and _amount_relevant(facts)
        ):
            needs.append(NeedsInfo.INTENDED_AMOUNT)
        if facts.incident_date is None:
            needs.append(NeedsInfo.INCIDENT_DATE)
        if facts.payment_method is PaymentMethod.UNKNOWN:
            needs.append(NeedsInfo.PAYMENT_METHOD)
    return needs


def _amount_relevant(facts: CustomerFacts) -> bool:
    return (
        facts.primary_category is IncidentCategory.INCORRECT_AMOUNT
        or CustomerProblem.WRONG_AMOUNT in facts.reported_problems
    )


COMPLETENESS_BLOCKERS = frozenset(
    {
        NeedsInfo.PAYMENT_STATUS,
        NeedsInfo.SENSITIVE_INFO_SHARED,
        NeedsInfo.REPORTED_AMOUNT,
        NeedsInfo.INTENDED_AMOUNT,
    }
)
