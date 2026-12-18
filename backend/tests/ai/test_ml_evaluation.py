"""Offline evaluation guards for the local ML checks (Features 1–5).

Synthetic data only. The floors below are set a little under the measured values documented in
docs/aiml-model-evaluation.md, so a regression fails the suite. They are not real-world accuracy.
"""

import importlib.util
import json
from decimal import Decimal
from functools import cache
from pathlib import Path

import pytest

from app.ml.classifier import train_classifier
from app.ml.dataset import get_records
from app.ml.evaluation import evidence_grounded, max_similarity
from app.ml.impersonation_detector import detect_recipient_impersonation
from app.ml.intent_direction import assess_intent_direction
from app.ml.scam_detector import detect, detect_with
from app.ml.semantic_matcher import match_semantic_patterns

EVAL = Path(__file__).parent / "ml_eval"
SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "evaluate_ml_models.py"


def load(name: str) -> list[dict]:
    return json.loads((EVAL / name).read_text("utf-8"))["records"]


@cache
def evaluator():
    spec = importlib.util.spec_from_file_location("evaluate_ml_models", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


@cache
def train_only_classifier():
    return train_classifier(get_records("train"))


def _as_eval_records(records: list[dict]) -> list[dict]:
    return [
        {
            "id": r["id"],
            "language": r["language"],
            "scam": bool(r["scam_categories"] or r["manipulation_techniques"]),
            "scam_categories": r["scam_categories"],
            "manipulation_techniques": r["manipulation_techniques"],
            "text": r["text"],
        }
        for r in records
    ]


# ---- dataset composition and separation --------------------------------------------------------


def test_dataset_covers_three_languages_and_hard_negatives():
    records = get_records()
    langs = {lang: sum(r["language"] == lang for r in records) for lang in ("en", "hi", "hinglish")}
    assert langs["hi"] >= 60 and langs["hinglish"] >= 60 and langs["en"] >= 150, langs
    legit = [r for r in records if not r["scam_categories"] and not r["manipulation_techniques"]]
    assert len(legit) >= 120
    assert sum(r["language"] == "hi" for r in legit) >= 25


def test_template_families_never_cross_splits_and_there_are_no_duplicates():
    records = get_records()
    split_of: dict[str, str] = {}
    for r in records:
        assert split_of.setdefault(r["family"], r["split"]) == r["split"], r["family"]
    folded = [" ".join(r["text"].casefold().split()) for r in records]
    assert len(folded) == len(set(folded))
    assert {r["split"] for r in records} == {"train", "validation"}
    assert 40 <= len(get_records("validation")) <= 90


def test_held_out_sets_are_separate_from_training_text():
    corpus = [r["text"] for r in get_records()]
    for name, ceiling in (("scam_heldout.json", 0.85), ("scam_heldout_b.json", 0.70)):
        for rec in load(name):
            assert max_similarity(rec["text"], corpus) < ceiling, (name, rec["id"])


# ---- Feature 1 ----------------------------------------------------------------------------------


def test_every_displayed_cue_is_copied_from_the_message():
    sets = load("scam_heldout.json") + load("scam_heldout_b.json") + load("scam_regression.json")
    checked = 0
    for rec in sets:
        for signal in detect(rec["text"]).signals:
            for cue in signal.matched_evidence:
                assert evidence_grounded(cue, rec["text"]), (rec["id"], cue)
                checked += 1
    assert checked > 300


def test_validation_split_scored_by_a_train_only_model():
    report = evaluator().score_scam_set(
        lambda text: detect_with(train_only_classifier(), text),
        _as_eval_records(get_records("validation")),
    )
    overall = report["binary"]["all"]
    assert overall["f1"] >= 0.85
    assert overall["legitimate_rated_high"] == 0
    assert report["evidence"]["grounded"] == report["evidence"]["items"]


@pytest.mark.parametrize(
    ("name", "floor"), [("scam_heldout_b.json", 0.85), ("scam_heldout.json", 0.9)]
)
def test_held_out_generalisation_floor(name, floor):
    report = evaluator().score_scam_set(detect, load(name))
    for lang, counts in report["binary"].items():
        assert counts["legitimate_rated_high"] == 0, lang
    assert report["binary"]["all"]["f1"] >= floor
    assert report["binary"]["hi"]["recall"] >= 0.75


def test_previously_reported_failures_stay_fixed():
    report = evaluator().score_scam_set(detect, load("scam_regression.json"))
    assert report["binary"]["all"]["legitimate_rated_high"] == 0
    assert report["binary"]["all"]["f1"] >= 0.9
    assert report["binary"]["hi"]["recall"] == 1.0  # was 0.38 before the corrections


@pytest.mark.parametrize(
    "text",
    [
        "Bank alert: we will never ask for your OTP, PIN or CVV. Do not share them with anyone.",
        "Awareness tip: scammers say 'your KYC expired, share the OTP'. Banks never send this.",
        "Refund of Rs 349 for order 4471 has been processed to your original payment method.",
        "Rs 25 cashback has been added to your wallet.",
        "Your parcel will be delivered today. Nothing to pay.",
        "बैंक कभी भी ओटीपी या पिन नहीं माँगता। इसे किसी से साझा न करें।",
        "Bank kabhi OTP nahi maangta. Aisa call aaye to 1930 pe report karein.",
    ],
)
def test_advisory_and_informational_messages_are_not_flagged(text):
    assert detect(text).risk_level == "NONE"
    assert match_semantic_patterns(text) == []


@pytest.mark.parametrize(
    "text",
    [
        "Your refund of Rs 2,000 is approved. Enter your UPI PIN to receive it. Do not share "
        "this message with anyone.",
        "Bank never asks for OTP, but this is a special verification. Share the OTP now or the "
        "account closes today.",
        "OTP kisi ko mat batana, sirf hamare officer ko OTP batana warna account band hoga.",
    ],
)
def test_a_benign_phrase_inside_a_scam_does_not_suppress_it(text):
    assert detect(text).risk_level in ("MEDIUM", "HIGH")


# ---- Feature 3 ----------------------------------------------------------------------------------


def test_semantic_matching_false_match_rates_and_recall():
    report: dict = {}
    evaluator().evaluate_f3(report)
    heldout = report["f3"]["heldout"]["summary"]
    assert heldout["legit"]["false_match_rate"] <= 0.1
    assert heldout["scam"]["recall_at_2"] >= 0.85
    assert report["f3"]["heldout_b"]["summary"]["legit"]["false_match_rate"] <= 0.15
    regression = report["f3"]["regression"]["summary"]
    assert regression["regression_awareness"]["false_match_rate"] == 0.0
    assert regression["regression_legit"]["false_match_rate"] <= 0.1
    assert regression["regression_hindi"]["recall_at_1"] == 1.0
    assert regression["regression_hinglish"]["recall_at_1"] == 1.0
    assert report["f3"]["library"]["summary"]["library_reference"]["recall_at_1"] == 1.0


# ---- Features 4 and 5 ---------------------------------------------------------------------------


@pytest.mark.parametrize("case", load("impersonation_cases.json"), ids=lambda c: c["selected"])
def test_impersonation_cases(case):
    result = detect_recipient_impersonation(case["selected"], expected_recipient=case["expected"])
    assert result.concern_level in case["acceptable"], (result.matched_reference, case["note"])
    assert result.selected_recipient == case["selected"].strip()  # never rewritten


@pytest.mark.parametrize("case", load("intent_cases.json"), ids=lambda c: c["note"])
def test_intent_cases(case):
    result = assess_intent_direction(
        message_text=case["text"],
        extracted_financial_intent=case["extracted_financial_intent"],
        amount=Decimal("499.00"),
        simulated_action=case["simulated_action"],
    )
    assert result.expected_direction == case["expected_direction"]
    assert result.intent_mismatch == case["expected_mismatch"]
    if case["simulated_action"] == "check_only":
        assert result.proposed_direction == "NOT_ESTABLISHED"
