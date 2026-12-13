"""Redaction tests, including false-positive checks on amounts and dates."""

import pytest

from app.core.redaction import redact_text


@pytest.mark.parametrize(
    ("text", "forbidden"),
    [
        ("Your OTP is 482913, do not share", "482913"),
        ("OTP: 482913", "482913"),
        ("482913 is your OTP", "482913"),
        ("Enter PIN 1234 to continue", "1234"),
        ("CVV 123 on the back", "123"),
        ("passcode=998877", "998877"),
        ("password is 12345678", "12345678"),
        ("ओटीपी 482913 साझा न करें", "482913"),
        ("पिन 4321", "4321"),
    ],
)
def test_cue_values_are_redacted(text, forbidden):
    assert forbidden not in redact_text(text)
    assert "[REDACTED]" in redact_text(text)


def test_card_numbers_keep_at_most_the_last_four_digits():
    for text in ("card 4111 1111 1111 1111", "card 4111-1111-1111-1111", "card 4111111111111111"):
        out = redact_text(text)
        assert out.endswith("************1111")
        assert "4111 1111" not in out and "4111111111" not in out


def test_long_digit_runs_keep_only_the_last_four():
    assert redact_text("account 123456789012") == "account ********9012"
    assert redact_text("call 9876543210") == "call ******3210"


def test_spaced_aadhaar_and_pan_are_fully_masked():
    assert "1234 5678 9012" not in redact_text("id 1234 5678 9012")
    assert "ABCDE1234F" not in redact_text("PAN ABCDE1234F")


@pytest.mark.parametrize(
    "text",
    [
        "Rs. 499",
        "₹ 1,200 due",
        "pay INR 10000000 now",
        "99999999",
        "due on 13/12/2026",
        "Order 12345 shipped",
        "५००",
        "Pay Rs. 10 to the merchant",
        "Your bill of Rs. 499 is due by 20 Dec.",
    ],
)
def test_amounts_dates_and_short_numbers_are_not_touched(text):
    assert redact_text(text) == text


def test_arbitrary_payment_handles_are_masked():
    assert redact_text("send to rahul.sharma@okaxis now") == "send to ra***@okaxis now"
    assert redact_text("mail a.b@example.com.") == "mail a.***@example.com."


def test_documented_synthetic_handles_are_kept_as_written():
    text = "pay Rs. 10 to kyc-update@upi or Demo.Shop@UPI."
    assert redact_text(text) == text


def test_redaction_is_idempotent():
    once = redact_text("OTP 482913 acct 123456789012 rahul.sharma@okaxis")
    assert redact_text(once) == once
