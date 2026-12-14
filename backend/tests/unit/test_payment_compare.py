"""Exact comparison and related-amount matching."""

from decimal import Decimal, localcontext

import pytest

from app.schemas.analysis import ExtractedAmount
from app.schemas.payment import Direction, RelatedAmountReason
from app.services.payments.compare import (
    InvalidAmount,
    compare_amounts,
    find_related_amounts,
    require_valid_amount,
)

D = Decimal
PCT, MIN = D("10"), D("10.00")


def compare(expected, proposed, **kw):
    return compare_amounts(
        D(expected),
        D(proposed),
        percent=kw.pop("percent", PCT),
        min_amount=kw.pop("min_amount", MIN),
        **kw,
    )


@pytest.mark.parametrize(
    ("expected", "proposed", "difference", "direction", "significant", "percent"),
    [
        ("499.00", "499.00", "0.00", "equal", False, "0.00"),  # 1 exact match
        ("499.00", "4999.00", "4500.00", "over", True, "901.80"),  # 2
        ("499.00", "500.00", "1.00", "over", False, "0.20"),  # 3 ordinary overpayment
        ("1200.00", "900.00", "300.00", "under", True, "25.00"),  # 4
        ("100.00", "110.00", "10.00", "over", True, "10.00"),  # 5 exactly on both thresholds
        ("100.00", "109.99", "9.99", "over", False, "9.99"),  # 6 just below, shown as 9.99
        ("50.00", "56.00", "6.00", "over", False, "12.00"),  # 7 percent met, minimum not
        ("5000.00", "5400.00", "400.00", "over", False, "8.00"),  # 8 minimum met, percent not
        ("0.01", "0.01", "0.00", "equal", False, "0.00"),  # 11 very small
        ("0.01", "0.02", "0.01", "over", False, "100.00"),  # 11 very small, large percent
        ("1000.00", "1000.01", "0.01", "over", False, "0.00"),  # 12 one paisa
        ("1000.01", "1000.00", "0.01", "under", False, "0.00"),  # 12 one paisa under
        ("99999998.00", "99999999.99", "1.99", "over", False, "0.00"),  # 13 near the maximum
        ("50000000.00", "99999999.99", "49999999.99", "over", True, "100.00"),  # 13
    ],
)
def test_comparison_table(expected, proposed, difference, direction, significant, percent):
    result = compare(expected, proposed)
    assert str(result.difference) == difference
    assert result.direction is Direction(direction)
    assert result.exact_match is (direction == "equal")
    assert result.significant is significant
    assert str(result.relative_percent) == percent


def test_significance_uses_exact_values_not_the_rounded_percentage():
    below = compare("1000.00", "1099.99")  # 9.999 percent still displays as 10.00
    assert str(below.relative_percent) == "10.00" and below.significant is False
    assert (
        str(compare("100.00", "109.99").relative_percent) == "9.99"
    )  # two decimals avoid the trap
    assert compare("1000.00", "1100.00").significant is True


@pytest.mark.parametrize(
    ("percent", "minimum", "expected", "proposed", "significant"),
    [
        ("5", "1.00", "1000.00", "1050.00", True),  # exactly 5 percent
        ("5", "1.00", "1000.00", "1049.99", False),  # one paisa below 5 percent
        ("0.1", "20.00", "10000.00", "10020.00", True),  # exactly the minimum
        ("0.1", "20.00", "10000.00", "10019.99", False),  # one paisa below the minimum
        ("10", "0", "100.00", "100.01", False),  # percent unmet even with a zero minimum
        ("100", "0", "100.00", "200.00", True),
        ("10", "0.00", "100.00", "100.00", False),  # an exact match is never significant
    ],
)
def test_custom_thresholds_at_the_exact_boundaries(
    percent, minimum, expected, proposed, significant
):
    result = compare(expected, proposed, percent=D(percent), min_amount=D(minimum))
    assert result.significant is significant


@pytest.mark.parametrize(
    "bad",
    [
        D("0"),
        D("-1"),
        D("NaN"),
        D("Infinity"),
        D("1.234"),
        499.0,
        5,
        True,
        "499.00",
        None,
        D("100000000.00"),
    ],
)
def test_unusable_expected_amounts_never_reach_the_arithmetic(bad):
    with pytest.raises(InvalidAmount) as info:
        compare_amounts(bad, D("10.00"), percent=PCT, min_amount=MIN)
    assert info.value.reason == "invalid_expected_amount"


@pytest.mark.parametrize(
    "bad",
    [
        D("0"),
        D("-1"),
        D("NaN"),
        D("-Infinity"),
        D("1.234"),
        10.0,
        10,
        False,
        "10.00",
        D("100000000.00"),
    ],
)
def test_unusable_proposed_amounts_are_rejected(bad):
    with pytest.raises(InvalidAmount) as info:
        compare_amounts(D("10.00"), bad, percent=PCT, min_amount=MIN)
    assert info.value.reason == "invalid_proposed_amount"


def test_the_configured_maximum_is_enforced_for_both_amounts():
    limit = D("1000.00")
    assert require_valid_amount(D("1000.00"), max_amount=limit, reason="x") == D("1000.00")
    with pytest.raises(InvalidAmount):
        compare_amounts(D("10.00"), D("1000.01"), percent=PCT, min_amount=MIN, max_amount=limit)


def test_results_do_not_depend_on_the_global_decimal_context():
    baseline = compare("499.00", "4999.00")
    with localcontext() as ctx:
        ctx.prec = 3
        ctx.rounding = "ROUND_DOWN"
        assert compare("499.00", "4999.00") == baseline


def test_over_and_under_have_the_same_exact_difference():
    up, down = compare("700.00", "1234.56"), compare("1234.56", "700.00")
    assert up.difference == down.difference == D("534.56")
    assert (up.direction, down.direction) == (Direction.OVER, Direction.UNDER)


# ---- related amounts ---------------------------------------------------------------------------


def amounts(*items):
    return [
        ExtractedAmount.model_validate(
            {"amount": v, "role": role, "currency": cur, "grounding": grounding}
        )
        for v, role, cur, grounding in items
    ]


def a(value, role, cur="INR", grounding="grounded"):
    return (value, role, cur, grounding)


STORED = amounts(a("1500.00", "total_due"), a("1000.00", "already_paid"), a("500.00", "requested"))


def related(stored, proposed, currency="INR"):
    return find_related_amounts(stored, proposed=D(proposed), proposed_currency=currency)


def test_proposed_equal_to_the_total_due_is_found_with_the_quoted_paid_amount():
    found = related(STORED, "1500.00")  # scenario 9
    assert found.reason is RelatedAmountReason.TOTAL_DUE
    assert [r.value for r in found.roles] == ["total_due"]
    assert found.paid_amount == D("1000.00") and found.uncertain is False


def test_proposed_equal_to_the_paid_amount_is_found_without_treating_it_as_verified():
    found = related(STORED, "1000.00")  # scenario 10
    assert found.reason is RelatedAmountReason.ALREADY_PAID and found.paid_amount is None


def test_no_balance_is_computed_and_nothing_is_found_for_derived_values():
    stored = amounts(a("1500.00", "total_due"), a("500.00", "requested"))  # paid amount not stated
    assert related(stored, "1500.00").paid_amount is None
    assert related(STORED, "500.00") is not None  # the requested amount itself, see below
    assert related(STORED, "2500.00") is None  # 1500 + 1000 is not a stored amount
    assert related(STORED, "499.99") is None


def test_several_roles_with_the_same_value_give_no_unique_explanation():
    stored = amounts(a("1500.00", "total_due"), a("1500.00", "reference"), a("500.00", "requested"))
    found = related(stored, "1500.00")  # scenario 22
    assert found.reason is RelatedAmountReason.MULTIPLE
    assert [r.value for r in found.roles] == ["reference", "total_due"]
    assert found.paid_amount is None


def test_the_same_role_listed_twice_counts_once():
    stored = amounts(a("1500.00", "total_due"), a("1500.00", "total_due"))
    assert related(stored, "1500.00").reason is RelatedAmountReason.TOTAL_DUE


@pytest.mark.parametrize("role", ["unclear", "other"])
def test_unclear_and_other_roles_are_never_used(role):  # scenario 23
    assert related(amounts(a("1500.00", role)), "1500.00") is None


def test_ungrounded_amounts_are_ignored_and_image_amounts_are_uncertain():
    assert related(amounts(a("1500.00", "total_due", grounding="not_grounded")), "1500.00") is None
    found = related(amounts(a("1500.00", "total_due", grounding="not_checkable")), "1500.00")
    assert found.uncertain is True


def test_an_uncertain_paid_amount_makes_the_whole_finding_uncertain():
    stored = amounts(
        a("1500.00", "total_due"), a("1000.00", "already_paid", grounding="not_checkable")
    )
    assert related(stored, "1500.00").uncertain is True


def test_two_different_paid_amounts_are_not_guessed_between():
    stored = amounts(
        a("1500.00", "total_due"), a("400.00", "already_paid"), a("600.00", "already_paid")
    )
    assert related(stored, "1500.00").paid_amount is None


def test_an_alternative_requested_amount_is_reported():
    stored = amounts(a("500.00", "requested"), a("1000.00", "requested"))
    assert related(stored, "1000.00").reason is RelatedAmountReason.OTHER_REQUESTED


@pytest.mark.parametrize(
    ("stored_currency", "proposed_currency", "found"),
    [("INR", "INR", True), (None, "INR", True), ("other", "INR", False), ("INR", "USD", False)],
)
def test_only_compatible_currencies_are_compared(stored_currency, proposed_currency, found):
    stored = amounts(a("1500.00", "total_due", cur=stored_currency))
    assert (related(stored, "1500.00", proposed_currency) is not None) is found


def test_related_matching_does_not_modify_its_inputs():
    before = [x.model_copy(deep=True) for x in STORED]
    related(STORED, "1500.00")
    assert STORED == before
