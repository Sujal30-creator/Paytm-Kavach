"""Pure metric helpers for the offline evaluation of the local ML checks.

No data, no model and no I/O here: the evaluation script (``scripts/evaluate_ml_models.py``)
and the evaluation tests pass labelled records and predictions in. Results describe synthetic
evaluation sets only and are not real-world accuracy.
"""

from __future__ import annotations

import difflib
import unicodedata
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class BinaryCounts:
    n: int
    tp: int
    fp: int
    fn: int
    tn: int

    @property
    def precision(self) -> float | None:
        return self.tp / (self.tp + self.fp) if self.tp + self.fp else None

    @property
    def recall(self) -> float | None:
        return self.tp / (self.tp + self.fn) if self.tp + self.fn else None

    @property
    def f1(self) -> float | None:
        p, r = self.precision, self.recall
        if p is None or r is None:
            return None
        return 0.0 if p + r == 0 else 2 * p * r / (p + r)

    def as_dict(self) -> dict:
        data = asdict(self)
        data.update(precision=self.precision, recall=self.recall, f1=self.f1)
        return data


def binary_counts(truth: Sequence[bool], predicted: Sequence[bool]) -> BinaryCounts:
    if len(truth) != len(predicted):
        raise ValueError("truth and predictions differ in length")
    tp = sum(t and p for t, p in zip(truth, predicted, strict=True))
    fp = sum((not t) and p for t, p in zip(truth, predicted, strict=True))
    fn = sum(t and not p for t, p in zip(truth, predicted, strict=True))
    tn = sum((not t) and not p for t, p in zip(truth, predicted, strict=True))
    return BinaryCounts(len(truth), tp, fp, fn, tn)


def per_label_counts(
    labels: Iterable[str],
    truth: Sequence[set[str]],
    predicted: Sequence[set[str]],
) -> dict[str, BinaryCounts]:
    return {
        label: binary_counts([label in t for t in truth], [label in p for p in predicted])
        for label in labels
    }


def macro_f1(counts: dict[str, BinaryCounts], *, only_supported: bool = True) -> float | None:
    """Mean F1 over labels. Labels with no positive example are skipped when ``only_supported``."""
    values = [c.f1 or 0.0 for c in counts.values() if not only_supported or (c.tp + c.fn) > 0]
    return sum(values) / len(values) if values else None


def _fold(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).casefold().split())


def max_similarity(text: str, corpus: Sequence[str]) -> float:
    """Highest difflib ratio between ``text`` and any corpus text (leakage check)."""
    folded = _fold(text)
    best = 0.0
    for other in corpus:
        matcher = difflib.SequenceMatcher(None, folded, _fold(other), autojunk=False)
        if matcher.real_quick_ratio() <= best or matcher.quick_ratio() <= best:
            continue
        best = max(best, matcher.ratio())
    return best


def evidence_grounded(evidence: str, text: str) -> bool:
    """True when an evidence span occurs in the message (case and Unicode form folded)."""
    return bool(evidence.strip()) and _fold(evidence) in _fold(text)
