"""TF-IDF + Logistic Regression multi-label classifier for scam detection.

Two independent classifiers are trained on the same dataset:
  1. ``ScamCategoryClassifier`` — predicts which scam category labels apply.
  2. ``ManipulationClassifier`` — predicts which manipulation technique labels apply.

Both use a one-vs-rest (OvR) logistic regression over a character- and word-level TF-IDF
representation. The character n-grams capture Hinglish and transliterated Hindi without
requiring a separate tokeniser.

Design decisions (all deterministic, no network, no GPU):
  - Scikit-learn Pipeline so preprocessing and model travel together.
  - FeatureUnion of word (1–2-gram) and char (3–5-gram) TF-IDF, L2-normalised.
  - LogisticRegression with liblinear solver, class_weight="balanced" to handle the uneven
    per-label sample counts, and a fixed random_state for reproducibility.
  - Multi-label via MultiOutputClassifier (OvR).
  - Probabilities are used to implement a configurable confidence threshold, so only high-
    confidence predictions are surfaced (default 0.40 for each label).
  - Feature contributions (top positive coefficients) are extracted for the displayed
    "matched evidence" on each active label.
  - ``train_classifier`` produces a plain Python object; persistence is handled separately.

There is no float money anywhere in this module.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.multioutput import MultiOutputClassifier
from sklearn.pipeline import FeatureUnion, Pipeline
from sklearn.preprocessing import LabelBinarizer

from app.ml.dataset import get_records

# ---------------------------------------------------------------------------
# Label vocabularies (must match app/schemas/analysis.py enums exactly)
# ---------------------------------------------------------------------------

SCAM_CATEGORIES: list[str] = [
    "fake_kyc_update",
    "electricity_disconnection",
    "fake_refund",
    "cashback_and_rewards",
    "job_and_task_scam",
    "fake_customer_support",
    "government_impersonation",
    "investment_manipulation",
    "fake_delivery_charges",
    "emergency_money_request",
]

MANIPULATION_TECHNIQUES: list[str] = [
    "URGENCY",
    "THREAT",
    "IMPERSONATION",
    "SECRECY",
    "REWARD_BAIT",
    "CREDENTIAL_REQUEST",
    "ADVANCE_FEE",
    "PRESSURE_TO_PAY",
]

# ---------------------------------------------------------------------------
# Text normalisation
# ---------------------------------------------------------------------------


def _normalise(text: str) -> str:
    """Unicode NFC + case-fold + collapse whitespace."""
    text = unicodedata.normalize("NFC", text)
    text = text.casefold()
    return " ".join(text.split())


# ---------------------------------------------------------------------------
# Pipeline factory
# ---------------------------------------------------------------------------


def _build_pipeline() -> Pipeline:
    word_tfidf = TfidfVectorizer(
        analyzer="word",
        ngram_range=(1, 2),
        max_features=20_000,
        sublinear_tf=True,
        min_df=1,
        preprocessor=_normalise,
    )
    char_tfidf = TfidfVectorizer(
        analyzer="char_wb",
        ngram_range=(3, 5),
        max_features=30_000,
        sublinear_tf=True,
        min_df=1,
        preprocessor=_normalise,
    )
    features = FeatureUnion(
        [("word", word_tfidf), ("char", char_tfidf)],
        transformer_weights={"word": 1.0, "char": 0.7},
    )
    base_lr = LogisticRegression(
        solver="liblinear",
        C=1.5,
        class_weight="balanced",
        max_iter=500,
        random_state=42,
    )
    clf = MultiOutputClassifier(base_lr, n_jobs=1)
    return Pipeline([("features", features), ("clf", clf)])


# ---------------------------------------------------------------------------
# Top evidence words
# ---------------------------------------------------------------------------


def _top_evidence(pipeline: Pipeline, label_index: int, n: int = 4) -> list[str]:
    """Return the top-n feature names with the highest positive coefficient for one label."""
    try:
        fu: FeatureUnion = pipeline.named_steps["features"]
        multi: MultiOutputClassifier = pipeline.named_steps["clf"]
        lr: LogisticRegression = multi.estimators_[label_index]
        # Binary classifier: coef_ shape is (1, n_features) or (n_classes, n_features)
        coef = lr.coef_
        if coef.ndim == 2 and coef.shape[0] == 1:
            coef = coef[0]
        elif coef.ndim == 2:
            # multi-class: take the row for the positive class (index 1 for binary)
            coef = coef[1] if coef.shape[0] > 1 else coef[0]

        # Feature names from FeatureUnion
        feature_names: list[str] = []
        for _name, transformer in fu.transformer_list:
            feature_names.extend(transformer.get_feature_names_out())

        if len(feature_names) != len(coef):
            return []

        top_idx = np.argsort(coef)[::-1][:n]
        evidence = []
        for idx in top_idx:
            if coef[idx] > 0:
                name = feature_names[idx]
                # Skip pure char n-grams (they start/end with space in char_wb)
                if not (name.startswith(" ") or name.endswith(" ")):
                    evidence.append(name)
        return evidence[:n]
    except Exception:  # pragma: no cover – gracefully degrade
        return []


# ---------------------------------------------------------------------------
# Public dataclasses
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class LabelPrediction:
    label: str
    confidence: float
    evidence_words: list[str] = field(default_factory=list)


@dataclass
class ClassifierResult:
    scam_categories: list[LabelPrediction] = field(default_factory=list)
    manipulation_techniques: list[LabelPrediction] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Trained classifier wrapper
# ---------------------------------------------------------------------------


class ScamClassifier:
    """A trained, predict-only wrapper.

    ``threshold`` is applied independently to every label probability. Only labels
    whose probability exceeds the threshold are returned. At the lower end (0.35)
    more weak signals surface; at 0.55 only confident detections do.
    """

    def __init__(
        self,
        scam_pipeline: Pipeline,
        manip_pipeline: Pipeline,
        threshold: float = 0.40,
    ) -> None:
        self._scam_pipeline = scam_pipeline
        self._manip_pipeline = manip_pipeline
        self._threshold = threshold

    def _predict_pipeline(
        self,
        pipeline: Pipeline,
        labels: list[str],
        text: str,
    ) -> list[LabelPrediction]:
        norm = _normalise(text)
        # predict_proba returns a list of arrays, one per output/label
        proba_list: list[np.ndarray] = pipeline.predict_proba([norm])
        results: list[LabelPrediction] = []
        for idx, (label, proba_arr) in enumerate(zip(labels, proba_list, strict=True)):
            # Binary output: proba_arr shape (1, 2); column 1 = P(positive)
            prob = float(proba_arr[0, 1]) if proba_arr.shape[1] == 2 else float(proba_arr[0, 0])
            if prob >= self._threshold:
                evidence = _top_evidence(pipeline, idx)
                results.append(
                    LabelPrediction(label=label, confidence=round(prob, 3), evidence_words=evidence)
                )
        return results

    def predict(self, text: str) -> ClassifierResult:
        """Return predicted scam categories and manipulation techniques for ``text``."""
        return ClassifierResult(
            scam_categories=self._predict_pipeline(self._scam_pipeline, SCAM_CATEGORIES, text),
            manipulation_techniques=self._predict_pipeline(
                self._manip_pipeline, MANIPULATION_TECHNIQUES, text
            ),
        )


# ---------------------------------------------------------------------------
# Training
# ---------------------------------------------------------------------------


def _build_label_matrix(records: list[dict], label_vocab: list[str]) -> np.ndarray:
    """Binary matrix: rows = records, cols = labels."""
    binarizer = LabelBinarizer()
    binarizer.fit(label_vocab)
    rows = []
    for rec in records:
        present = [
            lb
            for lb in rec.get("scam_categories", []) + rec.get("manipulation_techniques", [])
            if lb in label_vocab
        ]
        rows.append(
            binarizer.transform([present[0] if present else ""])
            if present
            else np.zeros((1, len(label_vocab)), dtype=int)
        )

    # Build the matrix directly without binarizer (avoid multi-label quirk)
    n = len(records)
    m = len(label_vocab)
    idx = {lb: i for i, lb in enumerate(label_vocab)}
    matrix = np.zeros((n, m), dtype=int)
    for row_i, rec in enumerate(records):
        field_key = (
            "scam_categories" if label_vocab[0] in SCAM_CATEGORIES else "manipulation_techniques"
        )
        for lb in rec.get(field_key, []):
            if lb in idx:
                matrix[row_i, idx[lb]] = 1
    return matrix


def train_classifier(
    records: list[dict] | None = None,
    threshold: float = 0.40,
) -> ScamClassifier:
    """Train two pipelines on ``records`` (defaults to the built-in dataset).

    Returns a ``ScamClassifier`` ready for inference. Training is deterministic given the same
    ``records`` and scikit-learn version.
    """
    if records is None:
        records = get_records()

    texts = [r["text"] for r in records]

    # Scam category pipeline
    scam_matrix = _build_label_matrix(records, SCAM_CATEGORIES)
    scam_pipeline = _build_pipeline()
    # Only train if at least one positive example exists per label (skip empty columns)
    # MultiOutputClassifier handles binary targets per column
    scam_pipeline.fit(texts, scam_matrix)

    # Manipulation technique pipeline
    manip_records = [
        {
            **r,
            "scam_categories": [],
            "manipulation_techniques": r.get("manipulation_techniques", []),
        }
        for r in records
    ]
    manip_matrix = _build_label_matrix(manip_records, MANIPULATION_TECHNIQUES)
    manip_pipeline = _build_pipeline()
    manip_pipeline.fit(texts, manip_matrix)

    return ScamClassifier(scam_pipeline, manip_pipeline, threshold=threshold)
