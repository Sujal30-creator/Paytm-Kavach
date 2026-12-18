"""TF-IDF + Logistic Regression multi-label classifier for scam detection.

Two independent classifiers are trained on the same dataset:
  1. scam categories (10 labels);
  2. manipulation techniques (8 labels).
Both are one-vs-rest logistic regressions over a FeatureUnion of word (1–2-gram) and
character (char_wb 3–5-gram) TF-IDF. Character n-grams cover Hinglish spelling variation; the
word tokenizer keeps Devanagari vowel signs inside words, so Hindi words stay whole.

Design decisions (all deterministic, no network, no GPU):
  - LogisticRegression (liblinear), class_weight="balanced", fixed random_state.
  - A per-label probability threshold (default 0.40). Probabilities are internal and are only
    mapped to low/medium/high strength bands; they are never shown as percentages.
  - Matched evidence is **grounded in the input**: for each detected label the classifier
    computes the contribution (TF-IDF value × coefficient) of every feature present in this
    message, adds the contributions to the words of the message they came from, and returns the
    highest-scoring words as readable spans copied from the message itself. Global training
    keywords are never shown. If no word of the message supports the label, the list is empty.
There is no money arithmetic in this module.
"""

from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass, field

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.multioutput import MultiOutputClassifier
from sklearn.pipeline import FeatureUnion, Pipeline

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
        token_pattern=WORD_TOKEN_PATTERN,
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
# Grounded evidence
# ---------------------------------------------------------------------------

# Words of two or more characters. Devanagari letters and vowel signs stay inside a word; the
# danda punctuation marks (U+0964, U+0965) end it.
WORD_TOKEN_PATTERN = r"(?u)[\w\u0900-\u0963\u0966-\u097f]{2,}"
_TOKEN_RE = re.compile(r"[\w\u0900-\u0963\u0966-\u097f]+(?:['\u2019][a-z]+)?", re.IGNORECASE)
_SPAN_BREAK = re.compile(r"[.!?,;:\u0964\u0965\n]")
MAX_EVIDENCE_SPANS = 4
MAX_EVIDENCE_SPAN_CHARS = 40
_MIN_SHARE_OF_TOP = 0.2
# Function words carry no evidence on their own, even when a model weight is positive.
_STOPWORDS = frozenset(
    "a an the and or of to in on at by for from with is are was were be been this that these "
    "those it its your you our we us my me i he she they them their as if so do does not no "
    "will shall can could would should may might has have had than then there here into "
    "hai hain ka ki ke ko se aur ho hoga hogi kar ne bhi to ye yeh woh wo par mein me tak "
    "है हैं का की के को से और हो में पर तक भी यह वह ने".split()
)


def _is_evidence_token(token: str) -> bool:
    if token in _STOPWORDS or token.isdigit():
        return False
    if re.search(r"[\u0900-\u097f]", token):
        return len(token) >= 2
    return len(token) >= 3


def _feature_names(pipeline: Pipeline) -> np.ndarray:
    cached = getattr(pipeline, "_kavach_feature_names", None)
    if cached is None:
        cached = pipeline.named_steps["features"].get_feature_names_out()
        pipeline._kavach_feature_names = cached  # type: ignore[attr-defined]
    return cached


def grounded_evidence(
    pipeline: Pipeline,
    label_index: int,
    text: str,
    features=None,
    *,
    limit: int = MAX_EVIDENCE_SPANS,
) -> list[str]:
    """Return up to ``limit`` readable spans of ``text`` that push this label's score up.

    Every returned span is a contiguous slice of ``text`` itself (after Unicode NFC
    normalisation), so it can always be found in the customer's message.
    """
    original = unicodedata.normalize("NFC", text)
    tokens = [(m.start(), m.end(), m.group().casefold()) for m in _TOKEN_RE.finditer(original)]
    if not tokens:
        return []
    if features is None:
        features = pipeline.named_steps["features"].transform([_normalise(text)])
    row = features.tocsr()
    estimator: LogisticRegression = pipeline.named_steps["clf"].estimators_[label_index]
    coef = estimator.coef_[0]
    names = _feature_names(pipeline)

    scores: dict[int, float] = defaultdict(float)
    by_word: dict[str, list[int]] = defaultdict(list)
    for i, (_, _, tok) in enumerate(tokens):
        by_word[tok].append(i)
    for idx, value in zip(row.indices, row.data, strict=True):
        contribution = float(value) * float(coef[idx])
        if contribution == 0.0:
            continue
        kind, _, gram = names[idx].partition("__")
        if kind == "word":
            parts = gram.split(" ")
            if len(parts) == 1:
                hits = by_word.get(parts[0], [])
            else:  # a bigram: credit the consecutive token pairs that form it
                hits = [
                    j
                    for i in by_word.get(parts[0], [])
                    for j in (i, i + 1)
                    if i + 1 < len(tokens) and tokens[i + 1][2] == parts[1]
                ]
        else:
            piece = gram.strip()
            if len(piece) < 2:
                continue
            hits = [i for i, (_, _, tok) in enumerate(tokens) if piece in tok]
        if hits:
            share = contribution / len(hits)
            for i in hits:
                scores[i] += share

    candidates = [i for i, sc in scores.items() if sc > 0 and _is_evidence_token(tokens[i][2])]
    if not candidates:
        return []
    top = max(scores[i] for i in candidates)
    chosen = sorted(i for i in candidates if scores[i] >= top * _MIN_SHARE_OF_TOP)

    spans: list[tuple[float, int, int]] = []
    run: list[int] = []
    for i in chosen + [None]:  # type: ignore[list-item]
        # Neighbouring words form one span only within a sentence or clause.
        breaks = (
            i is None
            or (run and i != run[-1] + 1)
            or (run and _SPAN_BREAK.search(original[tokens[run[-1]][1] : tokens[i][0]]))
        )
        if run and breaks:
            start, end = tokens[run[0]][0], tokens[run[-1]][1]
            if end - start > MAX_EVIDENCE_SPAN_CHARS:  # keep spans short and readable
                best = max(run, key=lambda k: scores[k])
                start, end = tokens[best][0], tokens[best][1]
            spans.append((sum(scores[k] for k in run), start, end))
            run = []
        if i is not None:
            run.append(i)
    spans.sort(key=lambda s: (-s[0], s[1]))
    seen: set[str] = set()
    out: list[str] = []
    for _, start, end in spans:
        span = original[start:end]
        key = span.casefold()
        if key not in seen:
            seen.add(key)
            out.append(span)
        if len(out) >= limit:
            break
    return out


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
        features = pipeline.named_steps["features"].transform([norm])
        estimators = pipeline.named_steps["clf"].estimators_
        results: list[LabelPrediction] = []
        for idx, label in enumerate(labels):
            proba = estimators[idx].predict_proba(features)
            prob = float(proba[0, 1]) if proba.shape[1] == 2 else 0.0
            if prob >= self._threshold:
                evidence = grounded_evidence(pipeline, idx, text, features)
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


def _build_label_matrix(records: list[dict], label_vocab: list[str], field_key: str) -> np.ndarray:
    """Binary matrix: rows = records, cols = labels."""
    idx = {lb: i for i, lb in enumerate(label_vocab)}
    matrix = np.zeros((len(records), len(label_vocab)), dtype=int)
    for row_i, rec in enumerate(records):
        for lb in rec.get(field_key, []):
            if lb in idx:
                matrix[row_i, idx[lb]] = 1
    return matrix


def train_classifier(
    records: list[dict] | None = None,
    threshold: float = 0.40,
) -> ScamClassifier:
    """Train two pipelines on ``records`` (defaults to the whole built-in dataset).

    Returns a ``ScamClassifier`` ready for inference. Training is deterministic given the same
    ``records`` and scikit-learn version.
    """
    if records is None:
        records = get_records()
    texts = [r["text"] for r in records]

    scam_pipeline = _build_pipeline()
    scam_pipeline.fit(texts, _build_label_matrix(records, SCAM_CATEGORIES, "scam_categories"))

    manip_pipeline = _build_pipeline()
    manip_pipeline.fit(
        texts, _build_label_matrix(records, MANIPULATION_TECHNIQUES, "manipulation_techniques")
    )
    return ScamClassifier(scam_pipeline, manip_pipeline, threshold=threshold)
