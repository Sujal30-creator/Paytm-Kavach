"""The synthetic merchant directory: eight fictional merchants for the demonstration.

Nothing here represents Paytm or any real merchant, and a match is never verification. The data
lives in ``app/core/synthetic_merchants.json``. That file is also the only source of the directory's
payment handles for the Phase 1 redaction allow-list, so the two cannot contradict each other.

Matching is exact and deterministic. A **handle** is compared after ``strip().lower()``. A **name**
or alias is compared after ``match_key`` (Unicode NFC, case-folded, whitespace collapsed). There is
no substring, prefix, phonetic or fuzzy matching, and punctuation is not removed. A directory in
which two merchants could match the same name is rejected when it is loaded, so a lookup never has
to choose "the first" of several candidates.
"""

import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from types import MappingProxyType

from app.core.textutil import match_key

DIRECTORY_FILE = Path(__file__).resolve().parents[2] / "core" / "synthetic_merchants.json"
SUPPORTED_VERSIONS = frozenset({"1"})
CATEGORIES = frozenset({"electricity", "broadband", "gas", "water", "education", "local_retail"})
SYNTHETIC_DOMAIN = "kavachdemo"
MIN_MERCHANTS, MAX_MERCHANTS = 6, 10

_ID = re.compile(r"^mch_[a-z0-9_]{2,40}$")
_HANDLE = re.compile(rf"^[a-z0-9][a-z0-9.\-]{{1,40}}@{SYNTHETIC_DOMAIN}$")
_DOCUMENT_KEYS = {"directory_version", "synthetic", "notice", "merchants"}
_MERCHANT_KEYS = {"merchant_id", "display_name", "category", "synthetic_payment_handle", "aliases"}


class DirectoryError(ValueError):
    """The directory file is invalid. Raised at load time, never during a request."""


@dataclass(frozen=True)
class Merchant:
    merchant_id: str
    display_name: str
    category: str
    synthetic_payment_handle: str
    aliases: tuple[str, ...] = ()


@dataclass(frozen=True)
class MerchantDirectory:
    version: str
    notice: str
    merchants: tuple[Merchant, ...]
    _by_id: "MappingProxyType[str, Merchant]" = field(repr=False, compare=False)
    _by_handle: "MappingProxyType[str, Merchant]" = field(repr=False, compare=False)
    _by_name: "MappingProxyType[str, Merchant]" = field(repr=False, compare=False)

    synthetic: bool = True

    def get(self, merchant_id: str) -> Merchant | None:
        return self._by_id.get(merchant_id)

    def find_by_handle(self, handle: str) -> Merchant | None:
        return self._by_handle.get(handle.strip().lower())

    def find_by_name(self, name: str) -> Merchant | None:
        key = match_key(name)
        return self._by_name.get(key) if key else None


def _text(value: object, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise DirectoryError(f"{label} must be a non-empty string")
    return value


def build_directory(document: object) -> MerchantDirectory:
    """Validate a directory document and return an immutable directory."""
    if not isinstance(document, dict) or set(document) != _DOCUMENT_KEYS:
        raise DirectoryError("directory has missing or unexpected top-level fields")
    if document["directory_version"] not in SUPPORTED_VERSIONS:
        raise DirectoryError("unsupported directory version")
    if document["synthetic"] is not True:
        raise DirectoryError("the directory must be labelled synthetic")
    notice = _text(document["notice"], "notice")
    items = document["merchants"]
    if not isinstance(items, list) or not MIN_MERCHANTS <= len(items) <= MAX_MERCHANTS:
        raise DirectoryError(f"directory must hold {MIN_MERCHANTS} to {MAX_MERCHANTS} merchants")

    merchants: list[Merchant] = []
    by_id: dict[str, Merchant] = {}
    by_handle: dict[str, Merchant] = {}
    by_name: dict[str, Merchant] = {}
    for item in items:
        if not isinstance(item, dict) or set(item) != _MERCHANT_KEYS:
            raise DirectoryError("a merchant has missing or unexpected fields")
        merchant_id = _text(item["merchant_id"], "merchant_id")
        if not _ID.match(merchant_id):
            raise DirectoryError("merchant_id must look like mch_<lowercase words>")
        handle = _text(item["synthetic_payment_handle"], "synthetic_payment_handle")
        if not _HANDLE.match(handle):
            raise DirectoryError(f"handles must be lowercase and end in @{SYNTHETIC_DOMAIN}")
        category = _text(item["category"], "category")
        if category not in CATEGORIES:
            raise DirectoryError("unknown merchant category")
        display_name = _text(item["display_name"], "display_name")
        aliases = item["aliases"]
        if not isinstance(aliases, list):
            raise DirectoryError("aliases must be a list")
        names = [display_name, *(_text(a, "alias") for a in aliases)]

        merchant = Merchant(merchant_id, display_name, category, handle, tuple(aliases))
        if merchant_id in by_id:
            raise DirectoryError("duplicate merchant_id")
        if handle in by_handle:
            raise DirectoryError("duplicate payment handle")
        keys = [match_key(n) for n in names]
        if len(set(keys)) != len(keys):
            raise DirectoryError("a merchant repeats a name or alias after normalisation")
        for key in keys:
            if key in by_name:
                raise DirectoryError("two merchants share a name or alias (ambiguous match)")
            by_name[key] = merchant
        by_id[merchant_id] = merchant
        by_handle[handle] = merchant
        merchants.append(merchant)

    return MerchantDirectory(
        version=document["directory_version"],
        notice=notice,
        merchants=tuple(merchants),
        _by_id=MappingProxyType(by_id),
        _by_handle=MappingProxyType(by_handle),
        _by_name=MappingProxyType(by_name),
    )


@lru_cache
def load_directory() -> MerchantDirectory:
    """Load and validate the committed directory once. Fails fast if the file is wrong."""
    return build_directory(json.loads(DIRECTORY_FILE.read_text(encoding="utf-8")))
