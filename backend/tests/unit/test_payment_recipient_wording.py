"""Regression: a warning never mentions "the payee you chose" when no payee was entered.

Found during the bilingual demo (scenario 6): a competing-amounts message with no recipient on
either side was described as "the payee you chose could not be compared". The structured
result (outcome, signals, reason codes, amounts) is unchanged. Only the sentence differs.
"""

import pytest

from app.schemas.payment import RecipientInput, RecipientStatus
from tests.payment_helpers import mock_image, mock_text
from tests.unit.test_payment_templates_hi import detail_for, merchant

EN_CHOSEN = ("payee you chose", "payee you entered")
HI_CHOSEN = ("चुने हुए", "चुना हुआ", "दर्ज किए गए")


def body(analysis, proposed, recipient, language, confirm=None):
    return detail_for(analysis, proposed, recipient, confirm, language)


def test_competing_amounts_without_any_recipient_do_not_mention_a_chosen_payee():
    analysis = mock_text("multiple_amounts_ambiguous")
    en = body(analysis, "1000.00", None, "en", {"action": "confirm", "candidate_id": "c2"})
    hi = body(analysis, "1000.00", None, "hi", {"action": "confirm", "candidate_id": "c2"})
    assert en.outcome.value == "no_detected_mismatch"  # approved outcome rules are unchanged
    assert en.recipient.status is RecipientStatus.NOT_COMPARABLE
    assert en.recipient.reason == "expected_missing"  # the machine-readable reason is unchanged
    assert (
        "does not name a recipient and no payee was entered, so the recipient could not be compared"
        in en.warning.body
    )
    assert not any(phrase in en.warning.body for phrase in EN_CHOSEN)
    assert not any(phrase in hi.warning.body for phrase in HI_CHOSEN)
    assert "कोई प्राप्तकर्ता दर्ज भी नहीं किया गया" in hi.warning.body
    assert hi.recipient == en.recipient and hi.outcome is en.outcome and hi.signals == en.signals


@pytest.mark.parametrize("language", ["en", "hi"])
def test_no_payee_is_never_described_as_chosen_for_any_analysis(language):
    analyses = [
        mock_text(name)
        for name in (
            "multiple_amounts_ambiguous",
            "multiple_amounts_unambiguous",
            "pay_confirmation_water",
            "not_financial",
            "missing_amount",
        )
    ] + [mock_image("hi_electricity_1200"), mock_image("unreadable_obscured")]
    phrases = EN_CHOSEN if language == "en" else HI_CHOSEN
    for analysis in analyses:
        detail = body(analysis, "100.00", None, language)
        assert detail.recipient.proposed is None
        assert not any(phrase in detail.warning.body for phrase in phrases), detail.warning.body


def test_an_expected_recipient_with_no_proposed_payee_says_no_payee_was_entered():
    analysis = mock_text("pay_electricity_499_pending")
    en = body(analysis, "499.00", None, "en")
    hi = body(analysis, "499.00", None, "hi")
    assert en.recipient.reason == "proposed_missing"
    assert "No payee was entered, so the recipient could not be compared." in en.warning.body
    assert "कोई प्राप्तकर्ता दर्ज नहीं किया गया, इसलिए तुलना नहीं हो सकी।" in hi.warning.body


def test_an_unavailable_expected_recipient_with_a_proposed_payee_still_refers_to_it():
    analysis = mock_text("multiple_amounts_unambiguous")  # names no recipient
    en = body(analysis, "500.00", merchant("mch_sunrise_power"), "en")
    hi = body(analysis, "500.00", merchant("mch_sunrise_power"), "hi")
    assert en.recipient.reason == "expected_missing" and en.recipient.proposed is not None
    assert (
        "does not name a recipient, so the payee you chose could not be compared" in en.warning.body
    )
    assert "आपके चुने हुए प्राप्तकर्ता से तुलना नहीं हो सकी" in hi.warning.body


def test_a_proposed_recipient_that_cannot_be_compared_is_described_as_such():
    analysis = mock_text("pay_electricity_499_pending")
    unlisted = body(analysis, "499.00", RecipientInput(handle="someone@example"), "en")
    assert unlisted.recipient.reason == "proposed_unlisted"
    assert "payee you chose is not in the synthetic demo directory" in unlisted.warning.body
    masked = body(analysis, "499.00", RecipientInput(handle="som****@example"), "en")
    assert masked.recipient.reason == "proposed_masked"
    assert "payee you entered is only partly shown" in masked.warning.body
    hi = body(analysis, "499.00", RecipientInput(handle="someone@example"), "hi")
    assert "आपका चुना हुआ प्राप्तकर्ता सिंथेटिक डेमो निर्देशिका में नहीं है" in hi.warning.body


def test_the_three_situations_use_three_different_sentences():
    one = body(
        mock_text("multiple_amounts_ambiguous"),
        "1000.00",
        None,
        "en",
        {"action": "confirm", "candidate_id": "c2"},
    )
    two = body(mock_text("pay_electricity_499_pending"), "499.00", None, "en")
    three = body(
        mock_text("pay_electricity_499_pending"), "499.00", RecipientInput(handle="x@y"), "en"
    )
    sentences = {one.recipient.reason, two.recipient.reason, three.recipient.reason}
    assert sentences == {"expected_missing", "proposed_missing", "proposed_unlisted"}
    assert len({one.warning.body, two.warning.body, three.warning.body}) == 3


def test_amounts_and_comparison_are_not_affected():
    analysis = mock_text("multiple_amounts_ambiguous")
    detail = body(analysis, "1000.00", None, "en", {"action": "confirm", "candidate_id": "c2"})
    assert str(detail.amounts.comparison.difference) == "0.00"
    assert detail.amounts.comparison.exact_match is True
    assert "₹1,000" in detail.warning.body
