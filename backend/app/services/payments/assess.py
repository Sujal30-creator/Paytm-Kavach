"""The assessment engine: named signals, outcome precedence, actions and limitations.

Pure and deterministic. No model, no database, no web framework. The same inputs and configuration
always give the same output. There is no score or probability and no "safe" or "verified" result.

Outcome precedence (highest wins), over the deduplicated signals:
1. any ``strong`` signal                                  -> ``strong_warning``
2. ``amount_confirmation_required`` / ``ambiguous_requested_amount`` -> ``confirmation_required``
3. any ``review`` signal                                  -> ``review_required``
4. ``insufficient_payment_context``                       -> ``insufficient_information``
5. otherwise                                              -> ``no_detected_mismatch``
A strong signal is therefore never hidden, and an info signal (urgency, unknown or not comparable
recipient) never raises the outcome. Missing information never produces a match.
"""

from dataclasses import dataclass
from decimal import Decimal

from app.core.config import Settings
from app.schemas.analysis import MAX_SCHEMA_AMOUNT, AmountRole
from app.schemas.payment import (
    SUPPORTED_CURRENCY,
    AmountSource,
    AmountsView,
    AssessmentDetail,
    AssessmentOutcome,
    ComparisonView,
    ConfirmationState,
    ConfirmationView,
    ProposedAmountView,
    RecipientStatus,
    RecipientView,
    RecommendedAction,
    Signal,
    SignalCode,
    SignalSeverity,
)
from app.services.payments.compare import (
    AmountComparison,
    compare_amounts,
    find_related_amounts,
    require_valid_amount,
)
from app.services.payments.context import ContextKind, PaymentContext
from app.services.payments.templates import render_warning

SEVERITY_RANK = {SignalSeverity.STRONG: 0, SignalSeverity.REVIEW: 1, SignalSeverity.INFO: 2}
CODE_ORDER = {code: index for index, code in enumerate(SignalCode)}

LIMITATION_ORDER = (
    "recipient_not_verified",
    "directory_is_synthetic",
    "thresholds_not_validated",
    "amount_read_from_image",
    "customer_corrected_amount",
    "expected_currency_unstated",
    "paid_amount_not_verified",
)
# not_comparable reasons that give the customer something to do about the payee
_RECIPIENT_ACTION_REASONS = frozenset({"proposed_missing", "name_only_match"})
_RECIPIENT_INFO = frozenset({SignalCode.RECIPIENT_UNKNOWN, SignalCode.RECIPIENT_NOT_COMPARABLE})


@dataclass(frozen=True)
class AssessConfig:
    """Demonstration thresholds. Heuristics, not validated fraud indicators."""

    significant_percent: Decimal = Decimal("10")
    significant_min_amount: Decimal = Decimal("10.00")
    max_amount: Decimal = MAX_SCHEMA_AMOUNT

    @classmethod
    def from_settings(cls, settings: Settings) -> "AssessConfig":
        return cls(
            significant_percent=settings.payment_significant_percent,
            significant_min_amount=settings.payment_significant_min_amount,
            max_amount=settings.max_money_amount,
        )


def recipient_signal(view: RecipientView, *, comparison_expected: bool = False) -> Signal | None:
    """The signal a recipient comparison raises. Name-only or missing data is never a match.

    ``comparison_expected`` is true when the context is an eligible payment with a resolved
    expected amount and the customer actually proposed a payee. Then an unknown or not-comparable
    recipient is a review-level signal (the check is incomplete), not just information. Otherwise
    it stays informational, so an unrelated, insufficient or still-unconfirmed analysis never gets
    a blanket
    recipient review.
    """
    status = view.status
    if status is RecipientStatus.IDENTIFIER_MATCH:
        return None
    details: dict[str, str | list[str]] = {}
    if view.expected and view.expected.merchant_id:
        details["expected_merchant_id"] = view.expected.merchant_id
    if view.proposed and view.proposed.merchant_id:
        details["proposed_merchant_id"] = view.proposed.merchant_id
    if status is RecipientStatus.MISMATCH:
        severity = (
            SignalSeverity.STRONG if view.reason == "identifier_conflict" else SignalSeverity.REVIEW
        )
        return Signal(
            code=SignalCode.RECIPIENT_MISMATCH,
            severity=severity,
            reason=view.reason,
            details=details,
        )
    incomplete = (
        SignalSeverity.REVIEW
        if comparison_expected and view.proposed is not None
        else SignalSeverity.INFO
    )
    code = (
        SignalCode.RECIPIENT_UNKNOWN
        if status is RecipientStatus.UNKNOWN
        else SignalCode.RECIPIENT_NOT_COMPARABLE
    )
    return Signal(code=code, severity=incomplete, reason=view.reason, details=details)


def _merge(signals: dict[SignalCode, Signal], new: Signal) -> None:
    """One entry per code. The highest severity wins and details are merged."""
    old = signals.get(new.code)
    if old is None:
        signals[new.code] = new
        return
    keep = new if SEVERITY_RANK[new.severity] < SEVERITY_RANK[old.severity] else old
    signals[new.code] = keep.model_copy(update={"details": {**old.details, **new.details}})


def sort_signals(signals: dict[SignalCode, Signal]) -> list[Signal]:
    return sorted(signals.values(), key=lambda s: (SEVERITY_RANK[s.severity], CODE_ORDER[s.code]))


def outcome_for(signals: list[Signal]) -> AssessmentOutcome:
    severities = {s.severity for s in signals}
    codes = {s.code for s in signals}
    if SignalSeverity.STRONG in severities:
        return AssessmentOutcome.STRONG_WARNING
    if codes & {SignalCode.AMOUNT_CONFIRMATION_REQUIRED, SignalCode.AMBIGUOUS_REQUESTED_AMOUNT}:
        return AssessmentOutcome.CONFIRMATION_REQUIRED
    if SignalSeverity.REVIEW in severities:
        return AssessmentOutcome.REVIEW_REQUIRED
    if SignalCode.INSUFFICIENT_PAYMENT_CONTEXT in codes:
        return AssessmentOutcome.INSUFFICIENT_INFORMATION
    return AssessmentOutcome.NO_DETECTED_MISMATCH


def actions_for(outcome: AssessmentOutcome, signals: list[Signal]) -> list[RecommendedAction]:
    """Suggestions for the UI. They are labels, never actions that were performed."""
    codes = {s.code for s in signals}
    wanted: set[RecommendedAction] = set()
    if codes & {
        SignalCode.AMOUNT_MISMATCH,
        SignalCode.SIGNIFICANT_OVERPAYMENT,
        SignalCode.SIGNIFICANT_UNDERPAYMENT,
        SignalCode.SIGNIFICANT_CUSTOMER_CORRECTION,
        SignalCode.COMPLETED_PAYMENT_CONTEXT,
        SignalCode.CURRENCY_MISMATCH,
    }:
        wanted.add(RecommendedAction.REVIEW_AMOUNT)
    for signal in signals:
        if (
            signal.code is SignalCode.RECIPIENT_MISMATCH
            or (signal.code in _RECIPIENT_INFO and signal.severity is SignalSeverity.REVIEW)
            or signal.code is SignalCode.RECIPIENT_UNKNOWN
            or (
                signal.code is SignalCode.RECIPIENT_NOT_COMPARABLE
                and signal.reason in _RECIPIENT_ACTION_REASONS
            )
        ):
            wanted.add(RecommendedAction.REVIEW_RECIPIENT)
    if codes & {SignalCode.AMOUNT_CONFIRMATION_REQUIRED, SignalCode.AMBIGUOUS_REQUESTED_AMOUNT}:
        wanted.add(RecommendedAction.CONFIRM_AMOUNT)
    recipient_note = codes & {SignalCode.RECIPIENT_UNKNOWN, SignalCode.RECIPIENT_NOT_COMPARABLE}
    if outcome is not AssessmentOutcome.NO_DETECTED_MISMATCH or recipient_note:
        wanted.add(RecommendedAction.CHECK_OFFICIAL_SOURCE)
    if outcome is AssessmentOutcome.STRONG_WARNING:
        wanted.add(RecommendedAction.CANCEL_PAYMENT)
    return [action for action in RecommendedAction if action in wanted]


def _amount_signals(comparison: AmountComparison, related_reason: str | None) -> list[Signal]:
    if comparison.exact_match:
        return []
    details: dict[str, str | list[str]] = {
        "expected": str(comparison.expected),
        "proposed": str(comparison.proposed),
        "difference": str(comparison.difference),
        "direction": comparison.direction.value,
    }
    if related_reason:
        details["related_amount_reason"] = related_reason
    signals = [
        Signal(
            code=SignalCode.AMOUNT_MISMATCH,
            severity=SignalSeverity.REVIEW,
            reason="amounts_differ",
            details=details,
        )
    ]
    if comparison.significant:
        over = comparison.direction.value == "over"
        signals.append(
            Signal(
                code=(
                    SignalCode.SIGNIFICANT_OVERPAYMENT
                    if over
                    else SignalCode.SIGNIFICANT_UNDERPAYMENT
                ),
                severity=SignalSeverity.STRONG if over else SignalSeverity.REVIEW,
                reason="over_threshold" if over else "under_threshold",
                details={
                    "difference": str(comparison.difference),
                    "relative_percent": str(comparison.relative_percent),
                },
            )
        )
    return signals


def _correction_signal(context: PaymentContext, config: "AssessConfig") -> Signal | None:
    """A large customer correction stays visible as its own review-level signal.

    Applies only when the customer corrected the amount and a single original reading exists (the
    context never picks one candidate among several). It reuses the payment thresholds: both the
    relative and the absolute difference must be reached, with exact ``Decimal`` arithmetic. The
    correction stays the comparison baseline. This signal never raises the outcome above review.
    """
    expected = context.expected
    if (
        expected is None
        or expected.source is not AmountSource.CUSTOMER_CORRECTED
        or expected.original_extracted_amount is None
        or expected.currency not in (None, SUPPORTED_CURRENCY)
    ):
        return None
    change = compare_amounts(
        expected.original_extracted_amount,
        expected.amount,
        percent=config.significant_percent,
        min_amount=config.significant_min_amount,
        max_amount=config.max_amount,
    )
    if not change.significant:
        return None
    return Signal(
        code=SignalCode.SIGNIFICANT_CUSTOMER_CORRECTION,
        severity=SignalSeverity.REVIEW,
        reason="correction_over_threshold",
        details={
            "original_extracted_amount": str(change.expected),
            "corrected_amount": str(change.proposed),
            "difference": str(change.difference),
            "direction": change.direction.value,
            "relative_percent": str(change.relative_percent),
        },
    )


def assess_payment(
    context: PaymentContext,
    *,
    proposed_amount: Decimal,
    proposed_currency: str,
    recipient: RecipientView | None = None,
    config: AssessConfig | None = None,
    language: str = "en",
) -> AssessmentDetail:
    """Compare a proposed payment with a resolved payment context.

    Raises ``InvalidAmount`` for an unusable proposed amount. Every other situation, including a
    missing expected amount, produces an assessment.
    """
    config = config or AssessConfig()
    proposed = require_valid_amount(
        proposed_amount, max_amount=config.max_amount, reason="invalid_proposed_amount"
    )
    signals: dict[SignalCode, Signal] = {}
    limitations = set(context.limitations)
    comparison_view: ComparisonView | None = None
    related = None

    if context.kind is ContextKind.INSUFFICIENT:
        _merge(
            signals,
            Signal(
                code=SignalCode.INSUFFICIENT_PAYMENT_CONTEXT,
                severity=SignalSeverity.INFO,
                reason=context.reason,
            ),
        )
    elif context.kind is ContextKind.COMPLETED_PAYMENT:
        _merge(
            signals,
            Signal(
                code=SignalCode.COMPLETED_PAYMENT_CONTEXT,
                severity=SignalSeverity.REVIEW,
                reason=context.reason,
            ),
        )
    elif context.expected is None:  # payable, but the customer must confirm an amount first
        code = (
            SignalCode.AMBIGUOUS_REQUESTED_AMOUNT
            if context.competing_requested
            else SignalCode.AMOUNT_CONFIRMATION_REQUIRED
        )
        _merge(
            signals,
            Signal(code=code, severity=SignalSeverity.REVIEW, reason=context.reason),
        )
    else:
        expected = context.expected
        correction = _correction_signal(context, config)
        if correction is not None:
            _merge(signals, correction)
        if proposed_currency != SUPPORTED_CURRENCY or expected.currency not in (
            None,
            SUPPORTED_CURRENCY,
        ):
            unsupported_proposed = proposed_currency != SUPPORTED_CURRENCY
            _merge(
                signals,
                Signal(
                    code=SignalCode.CURRENCY_MISMATCH,
                    severity=SignalSeverity.REVIEW,
                    reason=(
                        "proposed_currency_unsupported"
                        if unsupported_proposed
                        else "expected_currency_unsupported"
                    ),
                    details={
                        "expected_currency": expected.currency or "unstated",
                        "proposed_currency": proposed_currency,
                    },
                ),
            )
        else:
            if expected.currency is None:
                limitations.add("expected_currency_unstated")
            comparison = compare_amounts(
                expected.amount,
                proposed,
                percent=config.significant_percent,
                min_amount=config.significant_min_amount,
                max_amount=config.max_amount,
            )
            if not comparison.exact_match:
                related = find_related_amounts(
                    context.amounts, proposed=proposed, proposed_currency=proposed_currency
                )
            comparison_view = ComparisonView(
                difference=comparison.difference,
                direction=comparison.direction,
                relative_percent=comparison.relative_percent,
                exact_match=comparison.exact_match,
                significant=comparison.significant,
                related_amount=related,
            )
            limitations.add("thresholds_not_validated")
            for signal in _amount_signals(comparison, related.reason.value if related else None):
                _merge(signals, signal)
            if related is not None and (
                AmountRole.ALREADY_PAID in related.roles or related.paid_amount is not None
            ):
                limitations.add("paid_amount_not_verified")

    recipient_view = recipient or RecipientView(
        status=RecipientStatus.NOT_COMPARABLE, reason="not_evaluated"
    )
    recipient_raised = recipient_signal(
        recipient_view,
        comparison_expected=context.kind is ContextKind.PAYABLE and context.expected is not None,
    )
    if recipient_raised is not None:
        _merge(signals, recipient_raised)
    if context.urgency_present:
        _merge(
            signals,
            Signal(
                code=SignalCode.URGENCY_PRESENT,
                severity=SignalSeverity.INFO,
                reason="urgency_wording_present",
            ),
        )

    ordered = sort_signals(signals)
    outcome = outcome_for(ordered)
    amounts = AmountsView(
        expected=context.expected,
        proposed=ProposedAmountView(amount=proposed, currency=proposed_currency),
        comparison=comparison_view,
    )
    confirmation = ConfirmationView(
        state=context.confirmation_state,
        confirmation_id=context.confirmation.confirmation_id if context.confirmation else None,
        revision=context.confirmation.revision if context.confirmation else None,
        candidates=(
            list(context.candidates)
            if context.confirmation_state is ConfirmationState.REQUIRED
            else []
        ),
    )
    limitations.update({"recipient_not_verified", "directory_is_synthetic"})
    actions = actions_for(outcome, ordered)
    limitation_list = [item for item in LIMITATION_ORDER if item in limitations]
    return AssessmentDetail(
        outcome=outcome,
        analysis=context.summary,
        amounts=amounts,
        recipient=recipient_view,
        confirmation=confirmation,
        signals=ordered,
        warning=render_warning(
            outcome=outcome,
            signals=ordered,
            context=context,
            amounts=amounts,
            recipient=recipient_view,
            language=language,
            limitations=limitation_list,
            actions=actions,
        ),
        recommended_actions=actions,
        limitations=limitation_list,
    )
