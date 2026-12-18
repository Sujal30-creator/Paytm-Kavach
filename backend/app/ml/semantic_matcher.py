"""Semantic scam pattern intelligence using multilingual embeddings and NumPy cosine search.

Architecture:
  Customer Payment Message -> Text Normalisation & Semantic Concept Expansion
  -> Dense vector (TF-IDF + TruncatedSVD latent semantic analysis, L2-normalised; this is a
     lightweight statistical embedding, not a transformer or a pretrained model)
  -> Cosine Similarity Search (NumPy) against Precomputed Pattern Embeddings
  -> Similarity Threshold & Evidence Checks -> Explainable Pattern Warning

Runs 100% offline with scikit-learn + NumPy (zero network downloads, no vector DB).
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np
from sklearn.decomposition import TruncatedSVD
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.pipeline import FeatureUnion, Pipeline
from sklearn.preprocessing import Normalizer

from app.ml.context import assess_context

PATTERNS_FILE = Path(__file__).resolve().parent / "scam_patterns.json"

SIMILARITY_THRESHOLD = 0.50
MAX_MATCHES = 2

# Cross-lingual semantic concept bridges (EN + HI + Hinglish -> canonical concept token + label).
# Helps cosine similarity bridge paraphrased wording across languages without external weights.
_CONCEPT_RULES: tuple[tuple[str, str, re.Pattern[str]], ...] = (
    (
        "__c_kyc",
        "KYC / account verification",
        re.compile(
            r"\b(kyc|re-?kyc|verification|verify|verified|satyapan|pan)\b|केवाईसी|सत्यापन",
            re.IGNORECASE,
        ),
    ),
    (
        "__c_suspend",
        "account suspension threat",
        re.compile(
            r"\b(block|blocked|suspend|suspended|freeze|frozen|deactivate|deactivated|band)\b"
            r"|बंद|ब्लॉक|सस्पेंड",
            re.IGNORECASE,
        ),
    ),
    (
        "__c_account",
        "bank or wallet account",
        re.compile(r"\b(account|wallet|bank|khata|a/c)\b|खाता|बैंक", re.IGNORECASE),
    ),
    (
        "__c_urgency",
        "immediate urgency",
        re.compile(
            r"\b(immediately|urgent|urgently|abhi|turant|right now|within \d+|tonight|today|aaj)\b"
            r"|तुरंत|अभी|आज",
            re.IGNORECASE,
        ),
    ),
    (
        "__c_electricity",
        "electricity utility",
        re.compile(r"\b(electricity|power|bijli|meter|discom)\b|बिजली|मीटर", re.IGNORECASE),
    ),
    (
        "__c_disconnect",
        "disconnection threat",
        re.compile(
            r"\b(disconnect|disconnected|disconnection|cut|kat|kaat|discontinued|switched off|"
            r"switch off|cut off)\b|काट|कटेगा",
            re.IGNORECASE,
        ),
    ),
    (
        "__c_refund_reward",
        "refund or reward lure",
        re.compile(
            r"\b(refund|cashback|prize|reward|lottery|scratch|won|winner|claim|jeeta)\b"
            r"|रिफंड|इनाम|बधाई|कैशबैक",
            re.IGNORECASE,
        ),
    ),
    (
        "__c_credential",
        "OTP / PIN / credential request",
        re.compile(r"\b(otp|pin|mpin|cvv|password|passcode)\b|ओटीपी|पिन", re.IGNORECASE),
    ),
    (
        "__c_advance_fee",
        "upfront fee request",
        re.compile(
            r"\b(fee|fees|processing|registration|activation|joining|deposit|charge|charges|shulk)\b"
            r"|शुल्क",
            re.IGNORECASE,
        ),
    ),
    (
        "__c_support",
        "customer support / remote access",
        re.compile(
            r"\b(customer support|customer care|helpline|executive|"
            r"anydesk|teamviewer|quicksupport)\b"
            r"|कस्टमर सपोर्ट|हेल्पलाइन",
            re.IGNORECASE,
        ),
    ),
    (
        "__c_govt",
        "government or legal authority",
        re.compile(
            r"\b(income tax|tax department|police|cyber|court|legal|"
            r"prosecution|warrant|rbi|arrest)\b"
            r"|आयकर|पुलिस|कानूनी",
            re.IGNORECASE,
        ),
    ),
    (
        "__c_job",
        "job or online task income",
        re.compile(
            r"\b(work from home|part[- ]time|job|task|tasks|earn|kama|kaam|daily)\b|नौकरी|कमाएँ",
            re.IGNORECASE,
        ),
    ),
    (
        "__c_invest",
        "investment / guaranteed returns",
        re.compile(
            r"\b(invest|investment|guaranteed|returns|profit|double|munafa|crypto|trading|vip)\b"
            r"|निवेश|मुनाफा",
            re.IGNORECASE,
        ),
    ),
    (
        "__c_delivery",
        "parcel or delivery hold",
        re.compile(
            r"\b(parcel|package|courier|delivery|redelivery|post office|customs)\b|पार्सल|डिलीवरी",
            re.IGNORECASE,
        ),
    ),
    (
        "__c_emergency",
        "urgent personal emergency",
        re.compile(
            r"\b(accident|hospital|emergency|brother|bhai|friend|broken phone)\b|अस्पताल|इमरजेंसी",
            re.IGNORECASE,
        ),
    ),
    (
        "__c_secrecy",
        "discouraging independent check",
        re.compile(
            r"\b(do not contact|don't contact|do not call|cannot take calls|secret)\b",
            re.IGNORECASE,
        ),
    ),
)

# A match must beat the most similar legitimate anchor by at least this cosine margin.
_BENIGN_MARGIN = 0.03

# With a risky demand but no high-signal concept, a match needs at least this similarity.
_MIN_SIM_WITH_DEMAND = 0.55

# Minimum number of semantic concepts or high cosine similarity needed to pass evidence check.
_MIN_HIGH_SIM_WITHOUT_CONCEPT = 0.72

# Concepts that are purely routine on their own (e.g. "account" + "urgency" in a benign OTP SMS)
_HIGH_SIGNAL_CONCEPTS = frozenset(
    {
        "__c_kyc",
        "__c_suspend",
        "__c_disconnect",
        "__c_refund_reward",
        "__c_advance_fee",
        "__c_support",
        "__c_govt",
        "__c_job",
        "__c_invest",
        "__c_delivery",
        "__c_emergency",
        "__c_secrecy",
    }
)


@dataclass(frozen=True)
class ScamPattern:
    pattern_id: str
    pattern_title: str
    pattern_title_hi: str
    category: str
    common_characteristics: tuple[str, ...]
    common_characteristics_hi: tuple[str, ...]
    guidance: str
    guidance_hi: str
    references: tuple[str, ...]


@dataclass(frozen=True)
class SemanticMatch:
    pattern: ScamPattern
    similarity: float
    strength: str  # "low" | "medium" | "high"
    matched_cues: tuple[str, ...]


def _normalise(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).casefold().split())


def _extract_concepts(text: str) -> tuple[list[str], list[str]]:
    """Return (canonical_tokens, readable_cues) matched in ``text``."""
    tokens: list[str] = []
    cues: list[str] = []
    for token, cue, pattern in _CONCEPT_RULES:
        if pattern.search(text):
            tokens.append(token)
            cues.append(cue)
    return tokens, cues


def _semantic_document(text: str) -> str:
    norm = _normalise(text)
    tokens, _ = _extract_concepts(norm)
    if not tokens:
        return norm
    # Repeat canonical bridge tokens so cross-language paraphrases share dense embedding geometry.
    bridge = " ".join(tokens * 2)
    return f"{norm} {bridge}"


def semantic_components(n_docs: int) -> int:
    """Number of latent dimensions for a fit corpus of ``n_docs`` documents."""
    return min(36, max(2, n_docs - 1))


def build_semantic_embedder(n_components: int) -> Pipeline:
    """The unfitted embedder: word + character TF-IDF, TruncatedSVD, L2 normalisation."""
    word_tfidf = TfidfVectorizer(
        analyzer="word",
        ngram_range=(1, 2),
        sublinear_tf=True,
        min_df=1,
        token_pattern=r"(?u)\b\w+\b",
    )
    char_tfidf = TfidfVectorizer(
        analyzer="char_wb",
        ngram_range=(3, 5),
        sublinear_tf=True,
        min_df=1,
    )
    union = FeatureUnion(
        [("word", word_tfidf), ("char", char_tfidf)],
        transformer_weights={"word": 1.2, "char": 0.5},
    )
    return Pipeline(
        [
            ("features", union),
            ("svd", TruncatedSVD(n_components=n_components, random_state=42)),
            ("norm", Normalizer(norm="l2")),
        ]
    )


def _strength_for(similarity: float) -> str:
    if similarity >= 0.72:
        return "high"
    if similarity >= 0.58:
        return "medium"
    return "low"


class SemanticPatternIndex:
    """In-memory multilingual embedding + NumPy cosine similarity index."""

    def __init__(
        self,
        patterns: list[ScamPattern],
        benign_anchors: list[str],
    ) -> None:
        """Fit the embedder on the pattern references and benign anchors (training path)."""
        ref_docs = self._set_layout(patterns)
        benign_docs = [_semantic_document(a) for a in benign_anchors]
        fit_corpus = ref_docs + benign_docs
        n_components = semantic_components(len(fit_corpus))
        self._embedder = build_semantic_embedder(n_components)
        self._embedder.fit(fit_corpus)
        self._ref_embeddings: np.ndarray = self._embedder.transform(ref_docs)
        self._benign_embeddings: np.ndarray = (
            self._embedder.transform(benign_docs)
            if benign_anchors
            else np.empty((0, n_components), dtype=np.float64)
        )

    @classmethod
    def from_fitted(
        cls,
        patterns: list[ScamPattern],
        embedder: Pipeline,
        ref_embeddings: np.ndarray,
        benign_embeddings: np.ndarray,
    ) -> SemanticPatternIndex:
        """An index from an already fitted embedder (build-time artifacts, ``app.ml.artifacts``).

        Nothing is fitted here. The reference layout is derived from ``patterns`` exactly as in
        ``__init__``, so the embedding rows line up with the same references.
        """
        index = cls.__new__(cls)
        ref_docs = index._set_layout(patterns)
        if ref_embeddings.shape[0] != len(ref_docs):
            raise ValueError("reference embeddings do not match the pattern library")
        index._embedder = embedder
        index._ref_embeddings = ref_embeddings
        index._benign_embeddings = benign_embeddings
        return index

    def _set_layout(self, patterns: list[ScamPattern]) -> list[str]:
        """Record which pattern each reference belongs to; return the reference documents."""
        self._patterns = list(patterns)
        ref_docs: list[str] = []
        ref_pattern_idx: list[int] = []
        ref_concept_sets: list[frozenset[str]] = []
        for p_idx, pattern in enumerate(self._patterns):
            for ref in pattern.references:
                ref_docs.append(_semantic_document(ref))
                ref_pattern_idx.append(p_idx)
                tokens, _ = _extract_concepts(ref)
                ref_concept_sets.append(frozenset(tokens))
        self._ref_pattern_idx = ref_pattern_idx
        self._ref_concept_sets = ref_concept_sets
        return ref_docs

    def embed(self, text: str) -> np.ndarray:
        """Return a 1-D L2-normalised semantic embedding vector for ``text``."""
        return self._embedder.transform([_semantic_document(text)])[0]

    def search(
        self,
        text: str,
        *,
        threshold: float = SIMILARITY_THRESHOLD,
        top_k: int = MAX_MATCHES,
    ) -> list[SemanticMatch]:
        """Return top matching catalogued scam patterns passing threshold and evidence checks."""
        if not text or not text.strip():
            return []

        # Advisory or informational messages that ask for nothing risky are never forced into
        # a scam pattern (shared rule with the classifier, app.ml.context).
        context = assess_context(text)
        if context.suppress_scam_signals:
            return []

        norm = _normalise(text)
        query_tokens, query_cues = _extract_concepts(norm)
        query_set = frozenset(query_tokens)

        # Benign messages with zero high-signal scam concepts and low benign margin are filtered.
        has_high_signal = bool(query_set & _HIGH_SIGNAL_CONCEPTS)

        query_vec = self.embed(text)
        sims: np.ndarray = self._ref_embeddings @ query_vec

        max_benign_sim = (
            float(np.max(self._benign_embeddings @ query_vec))
            if self._benign_embeddings.shape[0] > 0
            else 0.0
        )

        # Aggregate best similarity per pattern
        best_per_pattern: dict[int, tuple[float, int]] = {}
        for ref_i, sim in enumerate(sims):
            p_idx = self._ref_pattern_idx[ref_i]
            sim_f = float(sim)
            if p_idx not in best_per_pattern or sim_f > best_per_pattern[p_idx][0]:
                best_per_pattern[p_idx] = (sim_f, ref_i)

        ranked = sorted(best_per_pattern.items(), key=lambda item: item[1][0], reverse=True)
        matches: list[SemanticMatch] = []
        for p_idx, (sim_f, ref_i) in ranked:
            if sim_f < threshold:
                continue
            # Every match must be closer to the scam reference than to the nearest legitimate
            # anchor (refund credited, cashback added, delivery notice, SIP confirmation...).
            if sim_f <= max_benign_sim + _BENIGN_MARGIN:
                continue
            shared_tokens = query_set & self._ref_concept_sets[ref_i]
            # Evidence check: a high-signal semantic concept, or a risky demand in the message
            # (pay, share a code, install an app...) with a solid similarity, or a strict
            # similarity that clearly beats the benign anchors.
            demand_supported = context.risky_demand and sim_f >= _MIN_SIM_WITH_DEMAND
            if (
                not has_high_signal
                and not demand_supported
                and (sim_f < _MIN_HIGH_SIM_WITHOUT_CONCEPT or sim_f <= max_benign_sim + 0.05)
            ):
                continue
            if not shared_tokens and not demand_supported and sim_f < _MIN_HIGH_SIM_WITHOUT_CONCEPT:
                continue
            # Also require beating benign anchor similarity when similarity is borderline
            if (
                sim_f < 0.65
                and max_benign_sim > sim_f + 0.05
                and not (shared_tokens & _HIGH_SIGNAL_CONCEPTS)
            ):
                continue

            pattern = self._patterns[p_idx]
            shared_cues = [
                cue for token, cue, _ in _CONCEPT_RULES if token in shared_tokens
            ] or query_cues[:4]
            matches.append(
                SemanticMatch(
                    pattern=pattern,
                    similarity=round(sim_f, 4),
                    strength=_strength_for(sim_f),
                    matched_cues=tuple(shared_cues[:5]),
                )
            )
            if len(matches) >= top_k:
                break
        return matches


@lru_cache(maxsize=1)
def load_pattern_library(path: Path = PATTERNS_FILE) -> tuple[list[ScamPattern], list[str]]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    patterns = [
        ScamPattern(
            pattern_id=p["pattern_id"],
            pattern_title=p["pattern_title"],
            pattern_title_hi=p["pattern_title_hi"],
            category=p["category"],
            common_characteristics=tuple(p["common_characteristics"]),
            common_characteristics_hi=tuple(p["common_characteristics_hi"]),
            guidance=p["guidance"],
            guidance_hi=p["guidance_hi"],
            references=tuple(p["references"]),
        )
        for p in raw["patterns"]
    ]
    return patterns, list(raw.get("benign_anchors", []))


def build_index() -> SemanticPatternIndex:
    """Fit a new index on the committed pattern library (training path)."""
    patterns, benign = load_pattern_library()
    return SemanticPatternIndex(patterns, benign)


def _get_index() -> SemanticPatternIndex:
    """The process-wide index: loaded from build-time artifacts or fitted once (thread-safe).

    See ``app.ml.local_models`` for the loading policy.
    """
    from app.ml.local_models import get_local_models

    return get_local_models().semantic_index


def match_semantic_patterns(
    text: str,
    *,
    threshold: float = SIMILARITY_THRESHOLD,
    top_k: int = MAX_MATCHES,
) -> list[SemanticMatch]:
    """Match an incoming payment message against the curated scam pattern library."""
    return _get_index().search(text, threshold=threshold, top_k=top_k)
