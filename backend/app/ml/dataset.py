"""Synthetic labelled dataset for scam and manipulation detection (Feature 1).

The records live in ``app/ml/data/scam_dataset.json``. Each record has:
  - ``text``: the message (English, Devanagari Hindi or Hinglish).
  - ``language``: ``en`` | ``hi`` | ``hinglish``.
  - ``family``: the template family. Variants of one template and any near-duplicates share a
    family, and a family is entirely in one split, so a template never leaks across splits.
  - ``split``: ``train`` | ``validation``. The production model is trained on both; the offline
    evaluation trains on ``train`` alone to score ``validation``. The held-out set is a separate
    file under ``tests/ai/ml_eval/`` and is never trained on.
  - ``scam_categories`` / ``manipulation_techniques``: zero or more labels. Legitimate messages
    (including hard negatives such as bank anti-scam warnings, completed refunds and cashback,
    delivery notices, maintenance notices and awareness tips that quote scam wording) have none.

Everything is synthetic. Exact duplicates are rejected when the file is loaded.
"""

from __future__ import annotations

import json
import unicodedata
from functools import lru_cache
from pathlib import Path

DATASET_FILE = Path(__file__).resolve().parent / "data" / "scam_dataset.json"
LANGUAGES = frozenset({"en", "hi", "hinglish"})
SPLITS = frozenset({"train", "validation"})


class DatasetError(ValueError):
    """The committed dataset file is malformed."""


def _fold(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).casefold().split())


@lru_cache(maxsize=1)
def _load() -> tuple[dict, ...]:
    raw = json.loads(DATASET_FILE.read_text(encoding="utf-8"))
    records = raw["records"]
    seen: set[str] = set()
    families: dict[str, str] = {}
    for rec in records:
        text = rec.get("text")
        if not isinstance(text, str) or not text.strip():
            raise DatasetError(f"record {rec.get('id')} has no text")
        if rec.get("language") not in LANGUAGES or rec.get("split") not in SPLITS:
            raise DatasetError(f"record {rec.get('id')} has an invalid language or split")
        key = _fold(text)
        if key in seen:
            raise DatasetError(f"duplicate text in record {rec.get('id')}")
        seen.add(key)
        family = rec["family"]
        if families.setdefault(family, rec["split"]) != rec["split"]:
            raise DatasetError(f"family {family} spans more than one split")
    return tuple(records)


def get_records(split: str | None = None) -> list[dict]:
    """Return dataset records (copies), optionally only one split."""
    if split is not None and split not in SPLITS:
        raise ValueError(f"unknown split {split!r}")
    return [
        {
            **r,
            "scam_categories": list(r["scam_categories"]),
            "manipulation_techniques": list(r["manipulation_techniques"]),
        }
        for r in _load()
        if split is None or r["split"] == split
    ]
