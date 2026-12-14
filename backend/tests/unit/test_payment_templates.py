"""Warning templates: wording rules, formatting and consistency with the structured fields."""

import re
from decimal import Decimal

import pytest

from app.schemas.analysis import AmountRole
from app.schemas.payment import (
    AmountSource,
    AmountsView,
    ExpectedAmountView,
    ProposedAmountView,
    RecipientStatus,
    RelatedAmount,
    RelatedAmountReason,
)
from app.services.payments import templates
from app.services.payments.assess import assess_payment
from tests.payment_helpers import confirmation, context_for, mock_image, mock_text
from tests.unit.test_payment_assess import recipient, text_context

FORBIDDEN = re.compile(
    r"\b(safe|safely|verified|authenticated|genuine|guaranteed|scam|fraud|blocked|cancelled|canceled"
    r"|approved|legitimate|trusted)\b",
    re.IGNORECASE,
)


@pytest.mark.parametrize(
    ("amount", "shown"),
    [
        ("0.50", "₹0.50"),
        ("5", "₹5"),
        ("499", "₹499"),
        ("999", "₹999"),
        ("4999", "₹4,999"),
        ("10800", "₹10,800"),
        ("100000", "₹1,00,000"),
        ("1234567.89", "₹12,34,567.89"),
        ("1250.50", "₹1,250.50"),
        ("99999999.99", "₹9,99,99,999.99"),
    ],
)
def test_amounts_use_indian_grouping_without_pointless_decimals(amount, shown):
    assert templates.format_inr(Decimal(amount)) == shown


def test_the_demonstration_warning_is_exact():
    detail = assess_payment(
        text_context("499.00"), proposed_amount=Decimal("4999.00"), proposed_currency="INR"
    )
    assert detail.warning.headline == "The amount is different from the one in your message"
    assert detail.warning.body == (
        "Your message mentions ₹499, but you are about to pay ₹4,999. You may be paying ₹4,500 "
        "extra. Review the amount before continuing. The recipient could not be confirmed from the "
        "message. This check uses only the details provided. It does not verify the recipient or "
        "approve or block any payment."
    )
    assert detail.warning.language == "en" and detail.warning.template_version == "1"


def test_unsupported_languages_are_refused_until_they_are_added():
    detail = assess_payment(
        text_context("499.00"), proposed_amount=Decimal("4999.00"), proposed_currency="INR"
    )
    with pytest.raises(ValueError):
        templates.render_warning(
            outcome=detail.outcome,
            signals=detail.signals,
            context=text_context("499.00"),
            amounts=detail.amounts,
            recipient=detail.recipient,
            language="hi",
        )


def all_rendered_texts():
    """Every kind of output the engine can produce for the demonstration analyses."""
    outputs = []
    analyses = [
        mock_text("urgent_electricity_bill_499"),
        mock_text("multiple_amounts_unambiguous"),
        mock_text("multiple_amounts_ambiguous"),
        mock_text("words_only_amount"),
        mock_text("not_financial"),
        mock_text("missing_amount"),
        mock_image("hi_electricity_1200"),
        mock_image("payment_confirmation"),
        mock_image("unreadable_obscured"),
        mock_image("multi_amount_bill"),
    ]
    views = [
        None,
        recipient(
            RecipientStatus.MISMATCH, "identifier_conflict", expected="Sunrise", proposed="Water"
        ),
        recipient(RecipientStatus.MISMATCH, "name_conflict", expected="Sunrise", proposed="Water"),
        recipient(
            RecipientStatus.IDENTIFIER_MATCH,
            "directory_identifier_match",
            expected="a",
            proposed="a",
        ),
        recipient(RecipientStatus.NAME_ONLY_MATCH, "name_only_match", expected="a", proposed="a"),
        recipient(RecipientStatus.NOT_COMPARABLE, "proposed_missing"),
        recipient(RecipientStatus.UNKNOWN, "proposed_unlisted"),
    ]
    for analysis in analyses:
        for trusted in (None, confirmation("500.00")):
            for view in views:
                for proposed in ("1.00", "500.00", "1500.00", "1000.00", "4500.00", "123456.78"):
                    detail = assess_payment(
                        context_for(analysis, trusted),
                        proposed_amount=Decimal(proposed),
                        proposed_currency="INR",
                        recipient=view,
                    )
                    outputs.append(detail)
    return outputs


OUTPUTS = all_rendered_texts()


def test_no_rendered_text_makes_a_forbidden_claim():
    assert len(OUTPUTS) > 500
    for detail in OUTPUTS:
        text = f"{detail.warning.headline} {detail.warning.body}"
        assert not FORBIDDEN.search(text), text


def test_every_template_constant_is_free_of_forbidden_wording():
    constants = [
        templates.CLOSING,
        templates.NO_MISMATCH_HEADLINE,
        *templates.HEADLINES.values(),
        *templates.INSUFFICIENT_SENTENCES.values(),
        *templates.ROLE_LABELS.values(),
    ]
    for text in constants:
        assert not FORBIDDEN.search(text), text


def test_every_amount_in_the_text_comes_from_the_structured_fields():
    for detail in OUTPUTS:
        allowed = {detail.amounts.proposed.amount}
        if detail.amounts.expected:
            allowed.add(detail.amounts.expected.amount)
        if detail.amounts.comparison:
            allowed.add(detail.amounts.comparison.difference)
            related = detail.amounts.comparison.related_amount
            if related:
                allowed.add(related.amount)
                if related.paid_amount:
                    allowed.add(related.paid_amount)
        shown = {templates.format_inr(value) for value in allowed}
        for found in re.findall(r"₹\d[\d,]*(?:\.\d\d)?", detail.warning.body):
            found = found.rstrip(",")
            assert found in shown, (found, detail.warning.body)


def test_the_closing_sentence_is_always_present_and_says_nothing_was_verified_or_decided():
    for detail in OUTPUTS:
        assert detail.warning.body.endswith(templates.CLOSING)
        assert (
            "does not verify the recipient or approve or block any payment" in detail.warning.body
        )


@pytest.mark.parametrize("reason", list(RelatedAmountReason))
def test_each_related_amount_reason_has_a_sentence_that_names_no_unique_cause_when_unsure(reason):
    context = text_context("500.00")
    roles = (
        [AmountRole.TOTAL_DUE]
        if reason is not RelatedAmountReason.MULTIPLE
        else [AmountRole.REFERENCE, AmountRole.TOTAL_DUE]
    )
    single = {
        RelatedAmountReason.TOTAL_DUE: AmountRole.TOTAL_DUE,
        RelatedAmountReason.ALREADY_PAID: AmountRole.ALREADY_PAID,
        RelatedAmountReason.MINIMUM_DUE: AmountRole.MINIMUM_DUE,
        RelatedAmountReason.LATE_FEE: AmountRole.LATE_FEE,
        RelatedAmountReason.DISCOUNT: AmountRole.DISCOUNT,
        RelatedAmountReason.REFERENCE: AmountRole.REFERENCE,
        RelatedAmountReason.OTHER_REQUESTED: AmountRole.REQUESTED,
    }
    if reason in single:
        roles = [single[reason]]
    related = RelatedAmount(reason=reason, roles=roles, amount=Decimal("1500.00"), currency="INR")
    amounts = AmountsView(
        expected=ExpectedAmountView(
            amount=Decimal("500.00"), currency="INR", source=AmountSource.GROUNDED_TEXT
        ),
        proposed=ProposedAmountView(amount=Decimal("1500.00"), currency="INR"),
    )
    sentence = templates._related_sentence(related, context, amounts)
    assert not FORBIDDEN.search(sentence)
    if reason is RelatedAmountReason.MULTIPLE:
        assert "cannot be determined" in sentence and "appear to have entered" not in sentence
