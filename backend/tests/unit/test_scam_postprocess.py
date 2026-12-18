"""Integration tests: scam detection wired into the extraction postprocessor.

Verifies that ``postprocess`` attaches a ``ScamAnalysis`` for text input and skips it for
image input, and that all schema constraints hold on the returned result.
"""

from decimal import Decimal

import pytest

from app.ai.wire import ModelExtraction
from app.schemas.analysis import (
    AnalysisStatus,
    InputType,
    ScamConcernLevel,
    SignalStrength,
)
from app.services.extraction_postprocess import postprocess

MAX_AMOUNT = Decimal("10000000")


def _wire(**overrides) -> ModelExtraction:
    base = dict(
        sufficient_input=True,
        detected_language="en",
        financial_intent="payment_request",
        message_category="utility_bill",
        explanation="Analysed.",
        amounts=[
            {"value": "499", "role": "requested", "currency": "INR", "evidence_text": "Rs. 499"}
        ],
        evidence=["Rs. 499"],
        urgency_indicators=["immediately"],
    )
    return ModelExtraction(**{**base, **overrides})


# ---------------------------------------------------------------------------
# Scam detection attached for text input
# ---------------------------------------------------------------------------


def test_scam_analysis_attached_for_suspicious_text():
    """The product demo example must trigger scam detection and return a ScamAnalysis."""
    text = (
        "Dear customer, your electricity connection will be disconnected within 30 minutes. "
        "Pay Rs. 499 immediately to avoid permanent suspension. "
        "Do not contact customer care until payment is completed."
    )
    result, status = postprocess(
        _wire(),
        input_type=InputType.TEXT,
        source_text=text,
        max_money_amount=MAX_AMOUNT,
    )
    assert status == AnalysisStatus.COMPLETED
    assert result.scam_analysis is not None
    assert result.scam_analysis.concern_level == ScamConcernLevel.HIGH
    assert len(result.scam_analysis.signals) > 0


def test_scam_analysis_risk_level_none_for_clean_text():
    text = "Your electricity bill of INR 499 is due on 20 December. Pay through the official app."
    result, _ = postprocess(
        _wire(),
        input_type=InputType.TEXT,
        source_text=text,
        max_money_amount=MAX_AMOUNT,
    )
    assert result.scam_analysis is not None
    assert result.scam_analysis.concern_level == ScamConcernLevel.NONE
    assert result.scam_analysis.signals == []


def test_scam_analysis_is_none_for_image_input():
    """Image analysis never runs the text classifier."""
    result, _ = postprocess(
        _wire(),
        input_type=InputType.IMAGE,
        source_text=None,
        max_money_amount=MAX_AMOUNT,
    )
    assert result.scam_analysis is None


def test_scam_analysis_is_none_for_insufficient_input():
    """Insufficient input skips scam detection."""
    wire = _wire(sufficient_input=False)
    result, status = postprocess(
        wire,
        input_type=InputType.TEXT,
        source_text="...",
        max_money_amount=MAX_AMOUNT,
    )
    assert status == AnalysisStatus.INSUFFICIENT_INPUT
    assert result.scam_analysis is None


# ---------------------------------------------------------------------------
# Schema validation of attached ScamAnalysis
# ---------------------------------------------------------------------------


def test_scam_analysis_concern_level_is_valid_enum():
    text = "URGENT: pay Rs. 499 now or disconnection."
    result, _ = postprocess(
        _wire(),
        input_type=InputType.TEXT,
        source_text=text,
        max_money_amount=MAX_AMOUNT,
    )
    assert result.scam_analysis is not None
    assert result.scam_analysis.concern_level in list(ScamConcernLevel)


def test_scam_analysis_signals_kind_is_valid():
    text = "URGENT: pay Rs. 499 now or disconnection. Do not call customer care."
    result, _ = postprocess(
        _wire(),
        input_type=InputType.TEXT,
        source_text=text,
        max_money_amount=MAX_AMOUNT,
    )
    assert result.scam_analysis is not None
    for sig in result.scam_analysis.signals:
        assert sig.kind in ("manipulation", "scam_category")


def test_scam_analysis_signal_strength_is_valid_enum():
    text = "Tax refund of Rs. 8,400 is ready. Pay Rs. 50 processing fee to claim it immediately."
    result, _ = postprocess(
        _wire(financial_intent="refund_or_reward_offer"),
        input_type=InputType.TEXT,
        source_text=text,
        max_money_amount=MAX_AMOUNT,
    )
    assert result.scam_analysis is not None
    for sig in result.scam_analysis.signals:
        assert sig.strength in list(SignalStrength)


def test_scam_analysis_recommended_action_absent_when_concern_none():
    text = "Payment of INR 499 confirmed. Transaction ID: TXN20241201."
    result, _ = postprocess(
        _wire(),
        input_type=InputType.TEXT,
        source_text=text,
        max_money_amount=MAX_AMOUNT,
    )
    assert result.scam_analysis is not None
    if result.scam_analysis.concern_level == ScamConcernLevel.NONE:
        assert result.scam_analysis.recommended_action is None


def test_scam_analysis_recommended_action_present_when_high_concern():
    text = (
        "Dear customer, your electricity connection will be disconnected within 30 minutes. "
        "Pay Rs. 499 immediately. Do not contact customer care."
    )
    result, _ = postprocess(
        _wire(),
        input_type=InputType.TEXT,
        source_text=text,
        max_money_amount=MAX_AMOUNT,
    )
    assert result.scam_analysis is not None
    if result.scam_analysis.concern_level == ScamConcernLevel.HIGH:
        assert result.scam_analysis.recommended_action is not None


# ---------------------------------------------------------------------------
# Scam category enum coverage
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected_category"),
    [
        (
            "URGENT: Your KYC expires today. Share OTP and pay Rs. 10 or account will be blocked.",
            "fake_kyc_update",
        ),
        (
            "Tax refund of Rs. 8,400 pending. Pay Rs. 50 processing fee to claim.",
            "fake_refund",
        ),
        (
            "Work from home! Earn Rs. 5,000/day. Pay Rs. 500 registration fee.",
            "job_and_task_scam",
        ),
        (
            "This is Paytm support. Share your PIN to reverse a failed transaction.",
            "fake_customer_support",
        ),
        (
            "Income Tax Dept: pay Rs. 200 immediately or face prosecution.",
            "government_impersonation",
        ),
        (
            "Guaranteed 30% monthly returns. Invest Rs. 5,000 today.",
            "investment_manipulation",
        ),
    ],
)
def test_scam_category_detected_in_postprocess(text, expected_category):
    result, _ = postprocess(
        _wire(),
        input_type=InputType.TEXT,
        source_text=text,
        max_money_amount=MAX_AMOUNT,
    )
    assert result.scam_analysis is not None
    detected_cats = {s.label for s in result.scam_analysis.signals if s.kind == "scam_category"}
    assert expected_category in detected_cats, (
        f"Expected '{expected_category}' in {detected_cats!r}\nText: {text!r}"
    )


# ---------------------------------------------------------------------------
# Serialisation
# ---------------------------------------------------------------------------


def test_scam_analysis_serialises_to_json():
    text = "URGENT: pay Rs. 499 or account blocked. Do not call helpline."
    result, _ = postprocess(
        _wire(),
        input_type=InputType.TEXT,
        source_text=text,
        max_money_amount=MAX_AMOUNT,
    )
    assert result.scam_analysis is not None
    json_str = result.model_dump_json()
    assert "scam_analysis" in json_str
    assert "concern_level" in json_str


def test_serialised_scam_analysis_has_no_private_data(monkeypatch):
    """The serialised result must not contain any submitted message text."""
    text = "SENTINEL-PRIVATE-TEXT pay Rs. 499 immediately or disconnection."
    result, _ = postprocess(
        _wire(),
        input_type=InputType.TEXT,
        source_text=text,
        max_money_amount=MAX_AMOUNT,
    )
    assert result.scam_analysis is not None
    json_str = result.model_dump_json()
    assert "SENTINEL-PRIVATE-TEXT" not in json_str
