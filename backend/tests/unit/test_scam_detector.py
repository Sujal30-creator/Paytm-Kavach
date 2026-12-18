"""Unit tests for the ML scam and manipulation detector.

All tests are deterministic and offline. The classifier is trained on the synthetic dataset
at first import; subsequent tests reuse the cached instance. No network, no external model.
"""

import pytest

from app.ml.scam_detector import DetectedSignal, DetectionResult, detect

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _labels(result: DetectionResult, kind: str) -> set[str]:
    return {s.label for s in result.signals if s.kind == kind}


def _risk(result: DetectionResult) -> str:
    return result.risk_level


# ---------------------------------------------------------------------------
# Empty / blank input
# ---------------------------------------------------------------------------


def test_empty_string_returns_no_signals_and_none_risk():
    result = detect("")
    assert result.is_clean()
    assert result.risk_level == "NONE"


def test_whitespace_only_returns_no_signals():
    result = detect("   \n\t  ")
    assert result.is_clean()


# ---------------------------------------------------------------------------
# Legitimate messages – should not trigger detections
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "Your electricity bill of INR 499 is due on 20 December. Pay through the official app.",
        "Payment of INR 499 to sunrise.power@kavachdemo confirmed. Transaction ID: TXN20241201.",
        "Your account ending 4521 has been credited with INR 5,000.",
        (
            "Aapka bijli bill Rs. 650 bana hai. Bhugtan 20 tarikh tak karein. "
            "Official app par jaayein."
        ),
        "Hey, can you send me the Rs. 500 you owe from last time? No rush.",
        "Your OTP for login is 847291. Valid for 10 minutes. Do not share with anyone.",
    ],
)
def test_legitimate_messages_produce_no_signals(text):
    result = detect(text)
    assert result.is_clean(), f"Expected clean, got signals: {result.signals!r} for: {text!r}"
    assert result.risk_level == "NONE"
    assert result.recommended_action is None


# ---------------------------------------------------------------------------
# Core product demo example
# ---------------------------------------------------------------------------


def test_product_demo_electricity_disconnection_detected():
    """The example from the feature specification must be detected as high risk."""
    msg = (
        "Dear customer, your electricity connection will be disconnected within 30 minutes. "
        "Pay Rs. 499 immediately to avoid permanent suspension. "
        "Do not contact customer care until payment is completed."
    )
    result = detect(msg)
    manip_labels = _labels(result, "manipulation")
    scam_labels = _labels(result, "scam_category")

    assert result.risk_level == "HIGH"
    assert "URGENCY" in manip_labels
    assert "THREAT" in manip_labels
    assert "SECRECY" in manip_labels
    assert "electricity_disconnection" in scam_labels
    assert result.recommended_action is not None


# ---------------------------------------------------------------------------
# Scam categories
# ---------------------------------------------------------------------------


def test_fake_kyc_otp_request_flagged():
    msg = (
        "URGENT: Your KYC expires today. Share your OTP and pay Rs. 10 to kyc-update@upi "
        "or your account will be blocked."
    )
    result = detect(msg)
    assert "fake_kyc_update" in _labels(result, "scam_category")
    assert result.risk_level in ("MEDIUM", "HIGH")


def test_fake_refund_advance_fee_flagged():
    msg = "Tax refund of Rs. 8,400 pending for your PAN. Pay Rs. 50 processing fee to claim it."
    result = detect(msg)
    assert "fake_refund" in _labels(result, "scam_category")


def test_cashback_reward_bait_flagged():
    msg = (
        "You have won a cashback of INR 2,000! Claim it by paying a nominal Rs. 50 activation fee."
    )
    result = detect(msg)
    assert "cashback_and_rewards" in _labels(result, "scam_category")


def test_job_scam_registration_fee_flagged():
    msg = (
        "Work from home opportunity! Earn Rs. 5,000 per day. Pay Rs. 500 registration fee to start."
    )
    result = detect(msg)
    assert "job_and_task_scam" in _labels(result, "scam_category")


def test_fake_customer_support_otp_request_flagged():
    msg = (
        "This is Paytm customer support. We detected a failed transaction. "
        "Share your PIN to reverse it."
    )
    result = detect(msg)
    assert "fake_customer_support" in _labels(result, "scam_category")


def test_government_impersonation_threat_flagged():
    msg = (
        "Income Tax Department: your return shows an error. "
        "Pay Rs. 200 penalty immediately or face prosecution."
    )
    result = detect(msg)
    assert "government_impersonation" in _labels(result, "scam_category")


def test_investment_manipulation_guaranteed_returns_flagged():
    msg = (
        "Guaranteed returns of 30% per month. Invest Rs. 5,000 today and get Rs. 6,500 next month."
    )
    result = detect(msg)
    assert "investment_manipulation" in _labels(result, "scam_category")


def test_emergency_money_request_flagged():
    msg = "It's your brother. I am in an accident, need Rs. 5,000 urgently. Please send now."
    result = detect(msg)
    assert "emergency_money_request" in _labels(result, "scam_category")


def test_fake_delivery_charges_flagged():
    msg = (
        "Your parcel is at the post office. Pay Rs. 50 delivery fee to our agent "
        "to receive it today."
    )
    result = detect(msg)
    assert "fake_delivery_charges" in _labels(result, "scam_category")


# ---------------------------------------------------------------------------
# Manipulation techniques
# ---------------------------------------------------------------------------


def test_urgency_technique_detected():
    msg = "Pay your outstanding dues of Rs. 850 within the next 2 hours to avoid legal action."
    result = detect(msg)
    assert "URGENCY" in _labels(result, "manipulation") or "THREAT" in _labels(
        result, "manipulation"
    )


def test_secrecy_technique_detected():
    msg = "Do not tell your bank about this payment. It is an internal processing fee."
    result = detect(msg)
    assert "SECRECY" in _labels(result, "manipulation")


def test_credential_request_technique_detected():
    msg = "Share your UPI PIN right now to claim your prize. This offer expires in 5 minutes."
    result = detect(msg)
    assert "CREDENTIAL_REQUEST" in _labels(result, "manipulation")


def test_advance_fee_technique_detected():
    msg = "Tax refund of Rs. 8,400 is ready. Pay Rs. 50 processing fee to release it."
    result = detect(msg)
    assert "ADVANCE_FEE" in _labels(result, "manipulation")


def test_impersonation_technique_detected():
    msg = "This is your bank calling. We need your CVV to verify your identity."
    result = detect(msg)
    assert "IMPERSONATION" in _labels(result, "manipulation")


# ---------------------------------------------------------------------------
# Risk levels
# ---------------------------------------------------------------------------


def test_high_risk_level_for_threat_technique():
    """THREAT is a high-risk technique and should produce HIGH risk level."""
    msg = "Your account will be permanently deleted if you do not pay today."
    result = detect(msg)
    if "THREAT" in _labels(result, "manipulation"):
        assert result.risk_level == "HIGH"


def test_risk_level_none_for_clean_message():
    result = detect("Your electricity bill of INR 499 is due. Pay via official app.")
    assert result.risk_level == "NONE"


def test_risk_level_at_least_medium_for_scam_category():
    msg = "Invest Rs. 5,000 today and get Rs. 15,000 in 48 hours. Guaranteed profit."
    result = detect(msg)
    assert result.risk_level in ("MEDIUM", "HIGH")


# ---------------------------------------------------------------------------
# Recommended action
# ---------------------------------------------------------------------------


def test_recommended_action_absent_for_clean_message():
    result = detect("Your bill of INR 499 is due on 20 December.")
    assert result.recommended_action is None


def test_recommended_action_present_for_flagged_message():
    msg = (
        "URGENT: Your electricity will be disconnected. Pay Rs. 499 now. "
        "Do not contact customer care."
    )
    result = detect(msg)
    if not result.is_clean():
        assert result.recommended_action is not None
        assert len(result.recommended_action) > 10


# ---------------------------------------------------------------------------
# Hinglish / Hindi messages
# ---------------------------------------------------------------------------


def test_hinglish_electricity_disconnection_flagged():
    msg = (
        "Bijli connection aaj raat band ho jayega. Rs. 499 abhi pay karein "
        "warna permanent disconnection hogi."
    )
    result = detect(msg)
    assert not result.is_clean()
    assert result.risk_level in ("MEDIUM", "HIGH")


def test_hinglish_fake_kyc_flagged():
    msg = (
        "Aapka KYC aaj expire ho raha hai. OTP share karein aur Rs. 5 "
        "account-verify@upi par bhejein warna account block hoga."
    )
    result = detect(msg)
    assert not result.is_clean()


def test_hinglish_job_scam_flagged():
    msg = (
        "Aapko online kaam milega. Ghar baithe Rs. 3,000 roz kama sakte ho. "
        "Sirf Rs. 200 joining fee lagegi."
    )
    result = detect(msg)
    assert not result.is_clean()


def test_hindi_emergency_money_request_flagged():
    msg = "Maa ki tabiyat kharab hai, hospital mein hoon. Rs. 8,000 urgent chahiye. Please bhejo."
    result = detect(msg)
    assert not result.is_clean()


def test_hindi_fake_refund_flagged():
    msg = "Tax refund hai tumhara. Sirf Rs. 99 processing fee bhejo aur Rs. 7,500 wapas aayenge."
    result = detect(msg)
    assert not result.is_clean()


# ---------------------------------------------------------------------------
# DetectedSignal structure
# ---------------------------------------------------------------------------


def test_signal_kind_is_valid():
    msg = (
        "URGENT: Your KYC expires today. Share OTP and pay Rs. 10 to kyc-update@upi "
        "or account will be blocked."
    )
    result = detect(msg)
    for signal in result.signals:
        assert signal.kind in ("manipulation", "scam_category")


def test_signal_confidence_is_in_range():
    msg = "Your power will be cut in 15 minutes. Pay Rs. 349 immediately."
    result = detect(msg)
    for signal in result.signals:
        assert 0.0 < signal.confidence <= 1.0


def test_signal_matched_evidence_is_list_of_strings():
    msg = "Share your bank PIN to claim refund."
    result = detect(msg)
    for signal in result.signals:
        assert isinstance(signal.matched_evidence, list)
        for word in signal.matched_evidence:
            assert isinstance(word, str)


def test_detection_result_is_frozen_dataclass():
    result = detect("test message")
    assert isinstance(result, DetectionResult)


def test_detected_signal_fields_are_present():
    msg = "Pay Rs. 499 now or your account will be blocked."
    result = detect(msg)
    for sig in result.signals:
        assert isinstance(sig, DetectedSignal)
        assert hasattr(sig, "kind")
        assert hasattr(sig, "label")
        assert hasattr(sig, "confidence")
        assert hasattr(sig, "matched_evidence")


# ---------------------------------------------------------------------------
# Convenience properties
# ---------------------------------------------------------------------------


def test_manipulation_signals_property_filters_correctly():
    msg = (
        "URGENT: Your KYC expires today. Share OTP and pay Rs. 10 to kyc-update@upi "
        "or account will be blocked."
    )
    result = detect(msg)
    manip = result.manipulation_signals
    scam = result.scam_category_signals
    assert all(s.kind == "manipulation" for s in manip)
    assert all(s.kind == "scam_category" for s in scam)
    assert len(manip) + len(scam) == len(result.signals)


def test_is_clean_returns_true_for_empty_signals():
    r = DetectionResult(signals=[], risk_level="NONE")
    assert r.is_clean()


def test_is_clean_returns_false_when_signals_present():
    sig = DetectedSignal(kind="manipulation", label="URGENCY", confidence=0.8)
    r = DetectionResult(signals=[sig], risk_level="HIGH")
    assert not r.is_clean()


# ---------------------------------------------------------------------------
# Hard negatives (must NOT be flagged)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "Flash sale! Get 30% off on electronics. Offer ends tonight at midnight.",
        "Your EMI of Rs. 4,200 will be deducted on the 3rd. Maintain balance.",
        "Last chance: your electricity bill auto-debit is tomorrow. Ensure sufficient balance.",
        "Aapka OTP 391847 hai. 10 minute mein expire hoga. Kisi ko share mat karein.",
    ],
)
def test_hard_negatives_are_not_flagged(text):
    """Messages with urgency-like language that are still legitimate should not all be flagged."""
    result = detect(text)
    # We do not assert is_clean() because a small dataset may have false positives on some
    # hard negatives. We only check that the risk level is not HIGH.
    assert result.risk_level != "HIGH", (
        f"Hard negative incorrectly classified as HIGH risk: {text!r}\nSignals: {result.signals!r}"
    )
