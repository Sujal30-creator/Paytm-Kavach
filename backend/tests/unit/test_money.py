"""Money parsing, grounding and currency tests."""

import inspect
from decimal import Decimal

import pytest

from app.schemas.analysis import Currency, Grounding, InputType
from app.services import money
from app.services.money import (
    AmountError,
    check_currency,
    ground_amount,
    numeric_tokens,
    parse_amount,
)

MAX = Decimal("10000000")


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("499", "499.00"),
        ("499.00", "499.00"),
        ("1500.0", "1500.00"),
        ("₹ 1,200", "1200.00"),
        ("₹1,200", "1200.00"),
        ("Rs. 499", "499.00"),
        ("Rs.499", "499.00"),
        ("INR 1500", "1500.00"),
        ("499/-", "499.00"),
        ("1,00,000", "100000.00"),
        ("१२००", "1200.00"),
        ("₹ १,२००", "1200.00"),
        ("0", "0.00"),
        ("10000000", "10000000.00"),
        ("0.5", "0.50"),
        ("INR 1,500", "1500.00"),
        ("1500.00", "1500.00"),
        ("1,50,000.50", "150000.50"),
        ("Rs. 1,500/-", "1500.00"),
        ("₹ १,५००", "1500.00"),
    ],
)
def test_parse_amount_accepts_common_notations(raw, expected):
    value = parse_amount(raw, max_amount=MAX)
    assert isinstance(value, Decimal) and str(value) == expected


@pytest.mark.parametrize(
    ("raw", "reason"),
    [
        ("", "empty"),
        ("   ", "empty"),
        ("-5", "negative"),
        ("Rs. -5", "negative"),
        ("abc", "unparseable"),
        ("NaN", "unparseable"),
        ("Infinity", "unparseable"),
        ("1e5", "unparseable"),
        ("1.5.3", "unparseable"),
        ("five hundred", "unparseable"),
        ("499.999", "too_many_decimals"),
        ("1500.000", "too_many_decimals"),
        ("10000000.01", "too_large"),
        ("99999999999", "too_large"),
    ],
)
def test_parse_amount_rejects_bad_values_with_a_safe_reason(raw, reason):
    with pytest.raises(AmountError) as info:
        parse_amount(raw, max_amount=MAX)
    assert info.value.reason == reason


def test_the_money_module_never_uses_float():
    source = inspect.getsource(money)
    assert "float(" not in source and ": float" not in source


TEXT = "Your bill is Rs. 499. Earlier you paid ₹ 1,200 and 1,00,000 in total. Ref 9876500."


@pytest.mark.parametrize(
    "amount",
    ["499", "499.00", "1200", "100000"],
)
def test_amounts_present_in_the_text_are_grounded(amount):
    g = ground_amount(
        Decimal(amount), evidence_text=None, source_text=TEXT, input_type=InputType.TEXT
    )
    assert g == Grounding.GROUNDED


@pytest.mark.parametrize(
    ("text", "amount"),
    [
        ("Pay Rs.499 today", "499"),
        ("Pay Rs.1,500 today", "1500"),
        ("Pay Rs. 499. Thanks", "499"),
        ("Pay Rs 499.50 today", "499.50"),
        ("Pay (INR 1500)", "1500"),
        ("amount:499", "499"),
    ],
)
def test_common_notations_without_spaces_are_grounded(text, amount):
    g = ground_amount(
        Decimal(amount), evidence_text=None, source_text=text, input_type=InputType.TEXT
    )
    assert g == Grounding.GROUNDED


def test_the_fraction_part_of_a_decimal_is_not_a_separate_number():
    assert numeric_tokens("Pay 499.50 today") == {Decimal("499.50")}


def test_devanagari_digits_in_the_text_ground_ascii_amounts():
    text = "आपका बिजली बिल ₹ १,२०० बकाया है।"
    g = ground_amount(
        Decimal("1200"), evidence_text=None, source_text=text, input_type=InputType.TEXT
    )
    assert g == Grounding.GROUNDED


def test_amount_absent_from_the_text_is_not_grounded():
    g = ground_amount(
        Decimal("5000"), evidence_text="pay Rs. 5000", source_text=TEXT, input_type=InputType.TEXT
    )
    assert g == Grounding.NOT_GROUNDED


def test_a_number_inside_a_longer_token_is_not_matched():
    # 9876500 contains 500 but is a different number
    g = ground_amount(
        Decimal("500"),
        evidence_text=None,
        source_text="Ref 9876500 only",
        input_type=InputType.TEXT,
    )
    assert g == Grounding.NOT_GROUNDED


def test_amount_written_only_in_words_is_not_checkable_and_stays_unverified():
    text = "Please pay five hundred rupees today."
    g = ground_amount(
        Decimal("500"),
        evidence_text="five hundred rupees",
        source_text=text,
        input_type=InputType.TEXT,
    )
    assert g == Grounding.NOT_CHECKABLE


def test_words_only_snippet_must_be_a_verbatim_excerpt():
    text = "Please pay five hundred rupees today."
    g = ground_amount(
        Decimal("500"),
        evidence_text="pay seven hundred",
        source_text=text,
        input_type=InputType.TEXT,
    )
    assert g == Grounding.NOT_GROUNDED


def test_image_amounts_are_always_not_checkable():
    g = ground_amount(
        Decimal("499"), evidence_text="Rs. 499", source_text=None, input_type=InputType.IMAGE
    )
    assert g == Grounding.NOT_CHECKABLE
    g = ground_amount(
        Decimal("499"), evidence_text="Rs. 499", source_text="Rs. 499", input_type=InputType.IMAGE
    )
    assert g == Grounding.NOT_CHECKABLE


@pytest.mark.parametrize(
    "text",
    [
        "Pay ₹499",
        "Pay Rs. 499",
        "Pay Rs499",
        "Pay INR 499",
        "pay 500 rupees",
        "₹ 1,200 बकाया",
        "500 रुपये दें",
    ],
)
def test_inr_markers_are_recognised(text):
    assert check_currency(Currency.INR, source_text=text, input_type=InputType.TEXT) == Currency.INR


@pytest.mark.parametrize("text", ["Pay 499 now", "Transfer 500 or 1000", "Order 12 shirts"])
def test_inr_without_a_marker_becomes_unknown_for_text(text):
    assert check_currency(Currency.INR, source_text=text, input_type=InputType.TEXT) is None


def test_other_and_unknown_currencies_are_kept_and_images_are_not_rechecked():
    assert (
        check_currency(Currency.OTHER, source_text="pay 5 dollars", input_type=InputType.TEXT)
        == Currency.OTHER
    )
    assert check_currency(None, source_text="Rs 5", input_type=InputType.TEXT) is None
    assert (
        check_currency(Currency.INR, source_text=None, input_type=InputType.IMAGE) == Currency.INR
    )


# ---- digit grouping: only valid thousands grouping is stripped (regression) ------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("1,500", "1500.00"),
        ("12,345", "12345.00"),
        ("123,456", "123456.00"),
        ("1,234,567", "1234567.00"),
        ("1,00,000", "100000.00"),
        ("12,34,567", "1234567.00"),
        ("1,50,000.50", "150000.50"),
        ("Rs. 499.", "499.00"),
        ("₹ 1,500.", "1500.00"),
        ("INR 1,500,", "1500.00"),
    ],
)
def test_valid_grouping_and_trailing_punctuation_are_accepted(raw, expected):
    assert str(parse_amount(raw, max_amount=MAX)) == expected


@pytest.mark.parametrize("raw", ["4,99", "1,2345", "12,3", "1,5000", "1,23,45", "1,,500", ",500"])
def test_comma_that_is_not_thousands_grouping_is_never_read_as_one(raw):
    """ "4,99" must not silently become 499: it could be 4.99 and is not valid grouping."""
    with pytest.raises(AmountError) as info:
        parse_amount(raw, max_amount=MAX)
    assert info.value.reason == "unparseable"


def test_text_grounding_does_not_match_a_number_made_by_joining_across_a_comma():
    text = "Rs 4,99 only"
    assert numeric_tokens(text) == {Decimal("4"), Decimal("99")}
    g = ground_amount(
        Decimal("499"), evidence_text=None, source_text=text, input_type=InputType.TEXT
    )
    assert g == Grounding.NOT_GROUNDED


@pytest.mark.parametrize(
    ("text", "amount"),
    [
        ("Pay Rs. 1,500, then relax", "1500"),
        ("Items 1,2,3 and Rs. 500", "500"),
        ("Total 1,23,456.75 due", "123456.75"),
        ("बकाया ₹ १,२००, कृपया दें", "1200"),
    ],
)
def test_grouped_numbers_in_running_text_are_still_grounded(text, amount):
    g = ground_amount(
        Decimal(amount), evidence_text=None, source_text=text, input_type=InputType.TEXT
    )
    assert g == Grounding.GROUNDED


def test_a_list_of_small_numbers_is_not_read_as_grouped_thousands():
    assert numeric_tokens("Items 1,2,3") == {Decimal("1"), Decimal("2"), Decimal("3")}
