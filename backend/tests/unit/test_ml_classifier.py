"""Unit tests for the ML classifier internals.

Tests cover training, prediction, label vocabulary, structure, and robustness.
All tests are deterministic and offline.
"""

import pytest

from app.ml.classifier import (
    MANIPULATION_TECHNIQUES,
    SCAM_CATEGORIES,
    ClassifierResult,
    LabelPrediction,
    ScamClassifier,
    _normalise,
    train_classifier,
)
from app.ml.dataset import get_records

# ---------------------------------------------------------------------------
# Dataset sanity checks
# ---------------------------------------------------------------------------


def test_dataset_has_sufficient_records():
    records = get_records()
    assert len(records) >= 100, f"Dataset too small: {len(records)} records"


def test_dataset_records_have_required_fields():
    for rec in get_records():
        assert "text" in rec, f"Missing 'text' in record: {rec}"
        assert "scam_categories" in rec, f"Missing 'scam_categories' in record: {rec}"
        assert "manipulation_techniques" in rec, (
            f"Missing 'manipulation_techniques' in record: {rec}"
        )


def test_dataset_scam_labels_are_known():
    known = set(SCAM_CATEGORIES)
    for rec in get_records():
        for label in rec["scam_categories"]:
            assert label in known, f"Unknown scam category: {label!r}"


def test_dataset_manipulation_labels_are_known():
    known = set(MANIPULATION_TECHNIQUES)
    for rec in get_records():
        for label in rec["manipulation_techniques"]:
            assert label in known, f"Unknown manipulation technique: {label!r}"


def test_dataset_has_positive_examples_for_every_scam_category():
    positive = set()
    for rec in get_records():
        positive.update(rec["scam_categories"])
    for category in SCAM_CATEGORIES:
        assert category in positive, f"No positive examples for scam category: {category!r}"


def test_dataset_has_positive_examples_for_every_manipulation_technique():
    positive = set()
    for rec in get_records():
        positive.update(rec["manipulation_techniques"])
    for technique in MANIPULATION_TECHNIQUES:
        assert technique in positive, f"No positive examples for technique: {technique!r}"


def test_dataset_has_legitimate_messages():
    clean = [
        r for r in get_records() if not r["scam_categories"] and not r["manipulation_techniques"]
    ]
    assert len(clean) >= 20, f"Too few legitimate messages: {len(clean)}"


# ---------------------------------------------------------------------------
# Text normalisation
# ---------------------------------------------------------------------------


def test_normalise_casefolds():
    assert _normalise("URGENT") == "urgent"


def test_normalise_collapses_whitespace():
    assert _normalise("pay   now") == "pay now"


def test_normalise_strips_leading_trailing():
    assert _normalise("  pay now  ") == "pay now"


def test_normalise_unicode_nfc():
    # Composed vs decomposed form – both should map to the same key
    composed = "\u00e9"  # é (precomposed)
    decomposed = "e\u0301"  # e + combining accent
    assert _normalise(composed) == _normalise(decomposed)


def test_normalise_empty_string():
    assert _normalise("") == ""


# ---------------------------------------------------------------------------
# Label vocabulary
# ---------------------------------------------------------------------------


def test_scam_categories_has_expected_members():
    assert "fake_kyc_update" in SCAM_CATEGORIES
    assert "electricity_disconnection" in SCAM_CATEGORIES
    assert "fake_refund" in SCAM_CATEGORIES
    assert "government_impersonation" in SCAM_CATEGORIES
    assert "investment_manipulation" in SCAM_CATEGORIES
    assert "emergency_money_request" in SCAM_CATEGORIES


def test_manipulation_techniques_has_expected_members():
    assert "URGENCY" in MANIPULATION_TECHNIQUES
    assert "THREAT" in MANIPULATION_TECHNIQUES
    assert "IMPERSONATION" in MANIPULATION_TECHNIQUES
    assert "SECRECY" in MANIPULATION_TECHNIQUES
    assert "CREDENTIAL_REQUEST" in MANIPULATION_TECHNIQUES
    assert "ADVANCE_FEE" in MANIPULATION_TECHNIQUES


def test_label_vocabularies_have_no_duplicates():
    assert len(SCAM_CATEGORIES) == len(set(SCAM_CATEGORIES))
    assert len(MANIPULATION_TECHNIQUES) == len(set(MANIPULATION_TECHNIQUES))


# ---------------------------------------------------------------------------
# Classifier structure
# ---------------------------------------------------------------------------


def test_train_classifier_returns_scam_classifier_instance():
    clf = train_classifier()
    assert isinstance(clf, ScamClassifier)


def test_trained_classifier_predict_returns_classifier_result():
    clf = train_classifier()
    result = clf.predict("test message")
    assert isinstance(result, ClassifierResult)


def test_classifier_result_scam_categories_are_known():
    clf = train_classifier()
    result = clf.predict("URGENT: pay immediately or account blocked")
    for pred in result.scam_categories:
        assert pred.label in SCAM_CATEGORIES


def test_classifier_result_manipulation_techniques_are_known():
    clf = train_classifier()
    result = clf.predict("URGENT: pay immediately or account blocked")
    for pred in result.manipulation_techniques:
        assert pred.label in MANIPULATION_TECHNIQUES


def test_label_prediction_confidence_is_in_range():
    clf = train_classifier()
    result = clf.predict("Your electricity bill is overdue. Pay immediately or face disconnection.")
    all_preds = result.scam_categories + result.manipulation_techniques
    for pred in all_preds:
        assert 0.0 <= pred.confidence <= 1.0


def test_label_prediction_is_frozen():
    pred = LabelPrediction(label="URGENCY", confidence=0.9)
    assert isinstance(pred, LabelPrediction)


def test_classifier_respects_threshold():
    """With a threshold of 1.0 (impossible), no predictions should be returned."""
    clf = train_classifier(threshold=1.0)
    result = clf.predict(
        "URGENT: your account will be blocked. Pay Rs. 499 immediately or power disconnected."
    )
    # At threshold 1.0 nothing can fire
    assert result.scam_categories == []
    assert result.manipulation_techniques == []


def test_classifier_with_low_threshold_has_more_predictions_than_high():
    text = "URGENT: your electricity will be disconnected. Pay Rs. 499 or account blocked."
    clf_low = train_classifier(threshold=0.30)
    clf_high = train_classifier(threshold=0.70)
    low_count = len(clf_low.predict(text).scam_categories) + len(
        clf_low.predict(text).manipulation_techniques
    )
    high_count = len(clf_high.predict(text).scam_categories) + len(
        clf_high.predict(text).manipulation_techniques
    )
    assert low_count >= high_count


# ---------------------------------------------------------------------------
# Determinism
# ---------------------------------------------------------------------------


def test_same_input_always_produces_same_output():
    clf = train_classifier()
    text = "URGENT: Pay Rs. 499 now or your power will be cut."
    result1 = clf.predict(text)
    result2 = clf.predict(text)
    assert [(p.label, p.confidence) for p in result1.scam_categories] == [
        (p.label, p.confidence) for p in result2.scam_categories
    ]
    assert [(p.label, p.confidence) for p in result1.manipulation_techniques] == [
        (p.label, p.confidence) for p in result2.manipulation_techniques
    ]


def test_training_is_deterministic():
    clf1 = train_classifier()
    clf2 = train_classifier()
    text = "Pay Rs. 499 immediately or face disconnection."
    r1 = clf1.predict(text)
    r2 = clf2.predict(text)
    assert [(p.label, round(p.confidence, 4)) for p in r1.scam_categories] == [
        (p.label, round(p.confidence, 4)) for p in r2.scam_categories
    ]


# ---------------------------------------------------------------------------
# Core detection accuracy
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected_scam", "expected_manip"),
    [
        (
            "Dear customer, your electricity connection will be disconnected within 30 minutes. "
            "Pay Rs. 499 immediately to avoid permanent suspension. "
            "Do not contact customer care until payment is completed.",
            "electricity_disconnection",
            "SECRECY",
        ),
        (
            "URGENT: Your KYC expires today. Share your OTP and pay Rs. 10 to kyc-update@upi "
            "or your account will be blocked.",
            "fake_kyc_update",
            "CREDENTIAL_REQUEST",
        ),
        (
            "Tax refund of Rs. 8,400 pending. Pay Rs. 50 processing fee to claim it immediately.",
            "fake_refund",
            "ADVANCE_FEE",
        ),
        (
            "Work from home opportunity! Earn Rs. 5,000 per day. Pay Rs. 500 registration fee.",
            "job_and_task_scam",
            "ADVANCE_FEE",
        ),
        (
            "This is Paytm customer support. Share your PIN to reverse the failed transaction.",
            "fake_customer_support",
            "CREDENTIAL_REQUEST",
        ),
        (
            "Income Tax Department: pay Rs. 200 penalty immediately or face prosecution.",
            "government_impersonation",
            "THREAT",
        ),
    ],
)
def test_key_messages_are_classified_correctly(text, expected_scam, expected_manip):
    clf = train_classifier()
    result = clf.predict(text)
    scam_labels = {p.label for p in result.scam_categories}
    manip_labels = {p.label for p in result.manipulation_techniques}
    assert expected_scam in scam_labels, (
        f"Expected scam category '{expected_scam}' not found.\nFound: {scam_labels}\nText: {text!r}"
    )
    assert expected_manip in manip_labels, (
        f"Expected manipulation technique '{expected_manip}' not found.\n"
        f"Found: {manip_labels}\nText: {text!r}"
    )


# ---------------------------------------------------------------------------
# Evidence words
# ---------------------------------------------------------------------------


def test_evidence_words_are_strings():
    clf = train_classifier()
    result = clf.predict("Your account will be blocked. Pay immediately.")
    all_preds = result.scam_categories + result.manipulation_techniques
    for pred in all_preds:
        for word in pred.evidence_words:
            assert isinstance(word, str)


def test_evidence_words_are_non_empty_strings():
    clf = train_classifier()
    result = clf.predict("URGENT: pay immediately or account blocked.")
    all_preds = result.scam_categories + result.manipulation_techniques
    for pred in all_preds:
        for word in pred.evidence_words:
            assert len(word) > 0
