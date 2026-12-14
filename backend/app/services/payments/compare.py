"""Exact amount comparison and related-amount matching. ``Decimal`` only, no ``float``.

Significance (demonstration heuristic, not a validated fraud threshold)::

    significant  =  not exact_match
                    and  abs_diff * 100 >= percent * expected      # no division, no rounding
                    and  abs_diff >= min_amount

Only the displayed ``relative_percent`` is rounded (two decimals, half up). It is for display and
never decides anything: a value that displays as 10.00 may still be below the threshold.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Context, Decimal, localcontext

from app.schemas.analysis import (
    MAX_SCHEMA_AMOUNT,
    TWO_PLACES,
    AmountRole,
    ExtractedAmount,
    Grounding,
)
from app.schemas.payment import Direction, RelatedAmount, RelatedAmountReason

PERCENT_PLACES = Decimal("0.01")
_CONTEXT = Context(prec=34)  # fixed, so results never depend on a global decimal context

# Roles that may explain a mismatch. `unclear` and `other` are never used as established facts.
RELATED_ROLES: dict[AmountRole, RelatedAmountReason] = {
    AmountRole.TOTAL_DUE: RelatedAmountReason.TOTAL_DUE,
    AmountRole.ALREADY_PAID: RelatedAmountReason.ALREADY_PAID,
    AmountRole.MINIMUM_DUE: RelatedAmountReason.MINIMUM_DUE,
    AmountRole.LATE_FEE: RelatedAmountReason.LATE_FEE,
    AmountRole.DISCOUNT: RelatedAmountReason.DISCOUNT,
    AmountRole.REFERENCE: RelatedAmountReason.REFERENCE,
    AmountRole.REQUESTED: RelatedAmountReason.OTHER_REQUESTED,
}


class InvalidAmount(ValueError):
    """An amount cannot be compared. ``reason`` is a short, safe code."""

    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)


@dataclass(frozen=True)
class AmountComparison:
    expected: Decimal
    proposed: Decimal
    difference: Decimal  # absolute and exact
    direction: Direction
    exact_match: bool
    relative_percent: Decimal  # relative to the expected amount, two decimals, half up (display)
    significant: bool


def require_valid_amount(value: object, *, max_amount: Decimal, reason: str) -> Decimal:
    """Return ``value`` if it is a usable amount, else raise ``InvalidAmount(reason)``.

    Usable: a ``Decimal`` (never a bool, float or int), finite, greater than zero, at most
    ``max_amount`` and exactly representable with two decimal places.
    """
    if not isinstance(value, Decimal):
        raise InvalidAmount(reason)
    if not value.is_finite() or value <= 0 or value > max_amount:
        raise InvalidAmount(reason)
    with localcontext(_CONTEXT):
        quantised = value.quantize(TWO_PLACES)
    if value != quantised:
        raise InvalidAmount(reason)
    return quantised


def compare_amounts(
    expected: Decimal,
    proposed: Decimal,
    *,
    percent: Decimal,
    min_amount: Decimal,
    max_amount: Decimal = MAX_SCHEMA_AMOUNT,
) -> AmountComparison:
    """Compare a proposed payment with the expected amount. Pure and deterministic.

    Raises ``InvalidAmount("invalid_expected_amount")`` for an expected amount of zero or any
    unusable value (so division by zero cannot happen), and
    ``InvalidAmount("invalid_proposed_amount")`` for an unusable proposed amount.
    """
    expected = require_valid_amount(
        expected, max_amount=max_amount, reason="invalid_expected_amount"
    )
    proposed = require_valid_amount(
        proposed, max_amount=max_amount, reason="invalid_proposed_amount"
    )
    with localcontext(_CONTEXT):
        difference = abs(proposed - expected)
        if proposed > expected:
            direction = Direction.OVER
        elif proposed < expected:
            direction = Direction.UNDER
        else:
            direction = Direction.EQUAL
        exact_match = direction is Direction.EQUAL
        relative_percent = (difference * 100 / expected).quantize(
            PERCENT_PLACES, rounding=ROUND_HALF_UP
        )
        significant = (
            not exact_match and difference * 100 >= percent * expected and difference >= min_amount
        )
        difference = difference.quantize(TWO_PLACES)
    return AmountComparison(
        expected=expected,
        proposed=proposed,
        difference=difference,
        direction=direction,
        exact_match=exact_match,
        relative_percent=relative_percent,
        significant=significant,
    )


def _compatible(amount: ExtractedAmount, currency: str) -> bool:
    """An unstated currency is compatible. ``other`` and any different currency are not."""
    return amount.currency is None or amount.currency.value == currency


def _usable(amount: ExtractedAmount, currency: str) -> bool:
    return amount.grounding is not Grounding.NOT_GROUNDED and _compatible(amount, currency)


def find_related_amounts(
    amounts: Sequence[ExtractedAmount],
    *,
    proposed: Decimal,
    proposed_currency: str,
) -> RelatedAmount | None:
    """Report whether ``proposed`` equals another amount stored in the analysis.

    Uses only the structured ``amounts`` list. It never reads the original text, never changes the
    expected amount and never computes a balance. One matching role gives a specific reason.
    Several distinct roles give ``proposed_matches_multiple_amounts`` with no unique explanation.
    Call it only when the proposed amount differs from the expected amount.
    """
    matches = [
        a
        for a in amounts
        if a.role in RELATED_ROLES and _usable(a, proposed_currency) and a.amount == proposed
    ]
    if not matches:
        return None
    roles = sorted({a.role for a in matches}, key=lambda r: r.value)
    uncertain = any(a.grounding is Grounding.NOT_CHECKABLE for a in matches)
    reason = RELATED_ROLES[roles[0]] if len(roles) == 1 else RelatedAmountReason.MULTIPLE

    paid_amount: Decimal | None = None
    if roles == [AmountRole.TOTAL_DUE]:
        paid = [
            a
            for a in amounts
            if a.role is AmountRole.ALREADY_PAID and _usable(a, proposed_currency)
        ]
        if len({a.amount for a in paid}) == 1:  # a single stated value: quote it, never compute
            paid_amount = paid[0].amount
            uncertain = uncertain or any(a.grounding is Grounding.NOT_CHECKABLE for a in paid)

    currency = matches[0].currency.value if matches[0].currency else None
    return RelatedAmount(
        reason=reason,
        roles=roles,
        amount=proposed,
        currency=currency,
        uncertain=uncertain,
        paid_amount=paid_amount,
    )
