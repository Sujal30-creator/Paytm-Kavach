"""Hindi warning templates: same structure and numbers as English, no forbidden claims.

These tests check consistency and wording rules. They do not and cannot check that the Hindi reads
naturally to native speakers, which has not been independently reviewed.
"""

import re
import string
import unicodedata
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest

from app.schemas.payment import ConfirmRequest, RecipientInput
from app.services.payments import templates
from app.services.payments.assess import assess_payment
from app.services.payments.confirmation import apply_confirmation, trusted_confirmation
from app.services.payments.context import build_context
from app.services.payments.recipient import compare_recipient
from tests.payment_helpers import mock_image, mock_text

T0 = datetime(2026, 12, 14, 10, 0, tzinfo=UTC)
ANALYSIS = uuid4()

FORBIDDEN_HI = re.compile("सुरक्षित|सत्यापित|प्रमाणित|असली|वैध|भरोसेमंद|घोटाला|धोखाधड़ी|धोखा|गारंटी")
RUPEES = re.compile(r"₹\d[\d,]*(?:\.\d\d)?")
LATIN = re.compile(r"[A-Za-z]")


def fields(template: str) -> set[str]:
    return {name for _, name, _, _ in string.Formatter().parse(template) if name}


def merchant(mid):
    return RecipientInput(merchant_id=mid)


def trusted(analysis, body):
    result, status, input_type = analysis
    record = apply_confirmation(
        result,
        input_type=input_type,
        status=status,
        analysis_id=ANALYSIS,
        session_key="k",
        analysis_expires_at=T0 + timedelta(hours=24),
        request=ConfirmRequest(**body),
        current=None,
        now=T0,
        max_amount=Decimal("10000000"),
        new_id=lambda: UUID(int=1),
    )
    return trusted_confirmation(record, analysis_id=ANALYSIS, now=T0)


def detail_for(analysis, proposed, recipient=None, confirm=None, language="en"):
    result, status, input_type = analysis
    context = build_context(
        result,
        input_type=input_type,
        status=status,
        confirmation=trusted(analysis, confirm) if confirm else None,
    )
    return assess_payment(
        context,
        proposed_amount=Decimal(proposed),
        proposed_currency="INR",
        recipient=compare_recipient(result, recipient),
        language=language,
    )


C1 = {"action": "confirm", "candidate_id": "c1"}
SCENARIOS = {
    "1_no_detected_mismatch": lambda: (
        "pay_electricity_499_pending",
        "499.00",
        "mch_sunrise_power",
        None,
    ),
    "2_ordinary_overpayment": lambda: (
        "pay_electricity_499_pending",
        "505.00",
        "mch_sunrise_power",
        None,
    ),
    "3_significant_overpayment": lambda: (
        "pay_electricity_499_pending",
        "4999.00",
        "mch_sunrise_power",
        None,
    ),
    "4_underpayment": lambda: ("pay_electricity_499_pending", "200.00", "mch_sunrise_power", None),
    "5_recipient_mismatch": lambda: (
        "pay_gas_799_to_handle",
        "799.00",
        "mch_greenfield_water",
        None,
    ),
    "6_unknown_recipient": lambda: (
        "pay_electricity_499_pending",
        "499.00",
        RecipientInput(handle="x@upi"),
        None,
    ),
    "7_incomplete_recipient": lambda: ("pay_electricity_499_pending", "499.00", None, None),
    "8_confirmation_required": lambda: (
        "IMG:hi_electricity_1200",
        "12000.00",
        "mch_ujala_vidyut",
        None,
    ),
    "9_competing_amounts": lambda: ("multiple_amounts_ambiguous", "500.00", None, None),
    "10_insufficient": lambda: ("not_financial", "100.00", None, None),
    "10b_unreadable_image": lambda: ("IMG:unreadable_obscured", "100.00", None, None),
    "11_completed_payment": lambda: (
        "pay_confirmation_water",
        "1250.00",
        "mch_greenfield_water",
        None,
    ),
    "12_significant_correction": lambda: (
        "IMG:hi_electricity_1200",
        "12000.00",
        "mch_ujala_vidyut",
        {"action": "correct", "amount": "12000.00", "currency": "INR"},
    ),
    "12b_confirmed_amount": lambda: ("IMG:hi_electricity_1200", "12000.00", "mch_ujala_vidyut", C1),
    "13_total_due": lambda: ("multiple_amounts_unambiguous", "1500.00", None, None),
    "14_already_paid": lambda: ("multiple_amounts_unambiguous", "1000.00", None, None),
    "15_combined": lambda: ("pay_electricity_499_pending", "4999.00", "mch_greenfield_water", None),
    "16_name_only_match": lambda: ("IMG:hi_electricity_1200", "1200.00", "mch_ujala_vidyut", C1),
}


def build(name):
    source, proposed, recipient, confirm = SCENARIOS[name]()
    analysis = mock_image(source[4:]) if source.startswith("IMG:") else mock_text(source)
    if isinstance(recipient, str):
        recipient = merchant(recipient)
    return analysis, proposed, recipient, confirm


def numbers(text: str) -> list[str]:
    return [m.rstrip(",") for m in RUPEES.findall(text)]  # a sentence comma is not part of it


def test_both_catalogues_have_the_same_keys_and_placeholders():
    assert set(templates.EN) == set(templates.HI)
    for key in templates.EN:
        assert fields(templates.EN[key]) == fields(templates.HI[key]), key


def test_hindi_catalogue_is_nfc_normalised_and_free_of_forbidden_claims():
    for key, text in templates.HI.items():
        assert unicodedata.normalize("NFC", text) == text, key
        assert not FORBIDDEN_HI.search(text), (key, text)
        assert "�" not in text


@pytest.mark.parametrize("name", sorted(SCENARIOS))
def test_hindi_changes_only_the_wording(name):
    analysis, proposed, recipient, confirm = build(name)
    en = detail_for(analysis, proposed, recipient, confirm, "en")
    hi = detail_for(analysis, proposed, recipient, confirm, "hi")
    # everything that is not customer wording is identical
    assert en.model_dump(exclude={"warning"}) == hi.model_dump(exclude={"warning"})
    assert en.outcome is hi.outcome and en.signals == hi.signals
    assert [a.value for a in en.recommended_actions] == [a.value for a in hi.recommended_actions]
    assert hi.warning.language == "hi" and en.warning.language == "en"
    assert hi.warning.template_version == en.warning.template_version
    # the same amounts appear in the same order
    assert numbers(hi.warning.body) == numbers(en.warning.body)
    # the limitation and action notes cover the same codes in the same order
    assert [n.code for n in hi.warning.limitation_notes] == [
        n.code for n in en.warning.limitation_notes
    ]
    assert [n.code for n in hi.warning.limitation_notes] == en.limitations
    assert [n.code for n in hi.warning.action_labels] == [a.value for a in hi.recommended_actions]
    assert hi.warning.headline != en.warning.headline and hi.warning.body != en.warning.body


@pytest.mark.parametrize("name", sorted(SCENARIOS))
def test_hindi_text_makes_no_forbidden_claim_and_keeps_the_closing(name):
    hi = detail_for(*build(name), language="hi")
    texts = [hi.warning.headline, hi.warning.body] + [
        n.text for n in hi.warning.limitation_notes + hi.warning.action_labels
    ]
    for text in texts:
        assert not FORBIDDEN_HI.search(text), text
        assert unicodedata.normalize("NFC", text) == text
    assert hi.warning.body.endswith(templates.HI["closing"])
    if hi.recipient.status.value not in ("mismatch",):
        # no English words leak into the Hindi text (merchant names only appear on a mismatch)
        assert not LATIN.search(hi.warning.headline + hi.warning.body), hi.warning.body


def test_the_demonstration_warning_in_hindi_is_exact():
    analysis = mock_text("pay_electricity_499_pending")
    hi = detail_for(analysis, "4999.00", None, None, "hi")
    assert hi.warning.headline == "यह राशि आपके संदेश में बताई गई राशि से अलग है"
    assert hi.warning.body.startswith(
        "आपके संदेश में ₹499 का उल्लेख है, लेकिन आप ₹4,999 का भुगतान करने वाले हैं। "
        "आप ₹4,500 अतिरिक्त भुगतान कर सकते हैं।"
    )


def test_a_screenshot_reading_stays_uncertain_and_a_correction_names_the_original():
    analysis = mock_image("hi_electricity_1200")
    corrected = detail_for(
        analysis,
        "12000.00",
        merchant("mch_ujala_vidyut"),
        {"action": "correct", "amount": "12000.00", "currency": "INR"},
        "hi",
    )
    body = corrected.warning.body
    assert "आपने राशि ₹1,200 (इस स्क्रीनशॉट से पढ़ी गई) से बदलकर ₹12,000 कर दी है।" in body
    assert "मूल स्क्रीनशॉट या बिल से मिला लें" in body
    assert [s.code.value for s in corrected.signals].count("significant_customer_correction") == 1
    assert "amount_read_from_image" in corrected.limitations
    note = next(n for n in corrected.warning.limitation_notes if n.code == "amount_read_from_image")
    assert "गलती हो सकती है" in note.text


def test_the_synthetic_merchant_names_are_never_translated():
    analysis = mock_text("pay_gas_799_to_handle")
    hi = detail_for(analysis, "799.00", merchant("mch_greenfield_water"), None, "hi")
    assert "Nilgiri Gas Services" in hi.warning.body and "Greenfield Water Board" in hi.warning.body
    assert hi.recipient.expected.merchant_id == "mch_nilgiri_gas"


def test_the_english_default_is_unchanged():
    analysis = mock_text("pay_electricity_499_pending")
    default = assess_payment(
        build_context(*analysis[:1], input_type=analysis[2], status=analysis[1]),
        proposed_amount=Decimal("4999.00"),
        proposed_currency="INR",
    )
    assert default.warning.language == "en"
    assert default.warning.headline == "The amount is different from the one in your message"


@pytest.mark.parametrize("amount", ["499.00", "4999.00", "100000.00", "1234567.89"])
def test_money_formatting_is_identical_in_both_languages(amount):
    assert templates.format_inr(Decimal(amount)) in templates.format_inr(Decimal(amount))
    analysis = mock_text("pay_electricity_499_pending")
    en = detail_for(analysis, amount, None, None, "en")
    hi = detail_for(analysis, amount, None, None, "hi")
    assert numbers(en.warning.body) == numbers(hi.warning.body)
    assert templates.format_inr(Decimal(amount)) in hi.warning.body
