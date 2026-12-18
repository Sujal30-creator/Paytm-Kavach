"""Unit tests for Feature 3 — Semantic Scam Pattern Intelligence."""

from decimal import Decimal

import numpy as np
import pytest

from app.ai.wire import ModelExtraction
from app.ml.semantic_matcher import load_pattern_library, match_semantic_patterns
from app.schemas.analysis import InputType, SignalStrength
from app.services.extraction_postprocess import postprocess


def test_pattern_library_has_rich_multilingual_entries():
    patterns, benign = load_pattern_library()
    assert len(patterns) >= 9
    assert len(benign) >= 6
    ids = {p.pattern_id for p in patterns}
    assert {
        "fake_kyc_verification",
        "electricity_disconnection_scare",
        "fake_refund_or_reward",
        "fake_customer_support",
        "government_legal_impersonation",
        "job_task_advance_fee",
        "investment_high_returns",
        "fake_parcel_delivery_fee",
        "emergency_impersonation_request",
    } <= ids
    for p in patterns:
        assert p.pattern_title and p.pattern_title_hi
        assert len(p.common_characteristics) >= 2
        assert len(p.common_characteristics_hi) >= 2
        assert p.guidance and p.guidance_hi
        assert len(p.references) >= 4


def test_pdf_hinglish_kyc_paraphrase_matches_fake_kyc_verification():
    msg = "Aapka account suspend hone wala hai. Verification abhi complete karein."
    matches = match_semantic_patterns(msg)
    assert len(matches) >= 1
    top = matches[0]
    assert top.pattern.pattern_id == "fake_kyc_verification"
    assert top.pattern.pattern_title == "Fake KYC verification"
    assert top.strength == "high"
    assert 0.50 <= top.similarity <= 1.0001
    assert "Threat of account suspension." in top.pattern.common_characteristics
    assert "bank's official channels" in top.pattern.guidance


@pytest.mark.parametrize(
    ("text", "expected_pattern_id"),
    [
        (
            "Alert: your bank profile may get deactivated unless you finish "
            "re-KYC verification right now.",
            "fake_kyc_verification",
        ),
        (
            "Aapka savings khata block hone wala hai, turant verification karein.",
            "fake_kyc_verification",
        ),
        (
            "Your power meter will be cut tonight if dues are unpaid.",
            "electricity_disconnection_scare",
        ),
        (
            "Congratulations! Your Rs. 2,000 refund is approved, enter UPI PIN to claim it.",
            "fake_refund_or_reward",
        ),
        (
            "Customer care executive calling: install AnyDesk and share OTP "
            "for your stuck transfer.",
            "fake_customer_support",
        ),
        (
            "Cyber police warning: pay Rs. 500 fine today or an arrest warrant will be issued.",
            "government_legal_impersonation",
        ),
        (
            "Work from home part-time job: earn Rs. 3,000 daily after paying "
            "Rs. 200 registration fee.",
            "job_task_advance_fee",
        ),
        (
            "VIP crypto trading group: invest Rs. 5,000 for 30% guaranteed monthly profit.",
            "investment_high_returns",
        ),
        (
            "Your courier parcel is held at customs, pay Rs. 99 redelivery charge immediately.",
            "fake_parcel_delivery_fee",
        ),
        (
            "Bhai hospital mein accident ho gaya, jaldi Rs. 4,000 bhejna naye number par.",
            "emergency_impersonation_request",
        ),
    ],
)
def test_unseen_multilingual_paraphrases_match_expected_pattern(text, expected_pattern_id):
    matches = match_semantic_patterns(text)
    ids = [m.pattern.pattern_id for m in matches]
    assert expected_pattern_id in ids, f"Expected {expected_pattern_id} in {ids} for: {text!r}"


@pytest.mark.parametrize(
    "text",
    [
        "",
        "   ",
        "Your electricity bill of INR 499 is due on 20 December. Pay through the official app.",
        "Payment of INR 499 to sunrise.power@kavachdemo confirmed. Transaction ID: TXN20241201.",
        "Your OTP for login is 847291. Valid for 10 minutes. Do not share with anyone.",
        "Flash sale! Get 30% off on electronics. Offer ends tonight at midnight.",
        "Hey, can you send me the Rs. 500 you owe from last time? No rush.",
    ],
)
def test_benign_and_blank_messages_do_not_trigger_false_matches(text):
    assert match_semantic_patterns(text) == []


def test_matching_is_deterministic_and_cosine_normalised():
    text = "Aapka account suspend hone wala hai. Verification abhi complete karein."
    assert match_semantic_patterns(text) == match_semantic_patterns(text)
    from app.ml.semantic_matcher import _get_index

    vec = _get_index().embed(text)
    assert np.isclose(np.linalg.norm(vec), 1.0, atol=1e-5)


def test_postprocess_attaches_semantic_patterns_for_text_and_skips_images():
    wire = ModelExtraction(
        sufficient_input=True,
        detected_language="hinglish",
        financial_intent="account_verification_request",
        message_category="kyc_or_account_update",
        explanation="Analysed.",
        amounts=[],
        evidence=[],
    )
    text = "Aapka account suspend hone wala hai. Verification abhi complete karein."
    result, _ = postprocess(
        wire,
        input_type=InputType.TEXT,
        source_text=text,
        max_money_amount=Decimal("10000000"),
    )
    assert len(result.semantic_patterns) >= 1
    assert result.semantic_patterns[0].pattern_id == "fake_kyc_verification"
    assert result.semantic_patterns[0].match_strength == SignalStrength.HIGH

    img_result, _ = postprocess(
        wire,
        input_type=InputType.IMAGE,
        source_text=None,
        max_money_amount=Decimal("10000000"),
    )
    assert img_result.semantic_patterns == []
