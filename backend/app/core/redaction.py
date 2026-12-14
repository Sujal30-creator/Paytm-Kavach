"""Redaction of sensitive values from model-written text and log messages.

The patterns are heuristics, not a guarantee. They run on every model-written string before it
is stored or returned. Amounts (at most eight digits) are never touched.
"""

import json
import re
from functools import lru_cache
from pathlib import Path

REDACTED = "[REDACTED]"

_CUE = r"(?<![A-Za-z])(?:otp|pin|cvv|cvc|passcode|password)(?![A-Za-z])|ओटीपी|पिन|सीवीवी|पासवर्ड"
_CUE_THEN_DIGITS = re.compile(rf"((?:{_CUE})[^\d\n]{{0,15}})(\d{{3,8}})(?!\d)", re.IGNORECASE)
_DIGITS_THEN_CUE = re.compile(
    rf"(?<!\d)(\d{{4,8}})(?!\d)(?=\s+(?:is|as)\s+(?:your\s+|the\s+)?(?:{_CUE}))", re.IGNORECASE
)
_PAN = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")
_AADHAAR_SPACED = re.compile(r"(?<!\d)\d{4}[ -]\d{4}[ -]\d{4}(?!\d)")
_CARD = re.compile(r"(?<!\d)\d(?:[ -]?\d){12,18}(?!\d)")
_LONG_DIGITS = re.compile(r"(?<!\d)\d{9,}(?!\d)")
_HANDLE = re.compile(
    r"(?<![\w.\-])([A-Za-z0-9][A-Za-z0-9._\-]*)@([A-Za-z][A-Za-z0-9\-]*(?:\.[A-Za-z0-9\-]+)*)"
)
_HANDLES_FILE = Path(__file__).with_name("synthetic_handles.json")
_MERCHANTS_FILE = Path(__file__).with_name("synthetic_merchants.json")


@lru_cache
def synthetic_handles() -> frozenset[str]:
    """Documented synthetic handles that are kept as written: the Phase 1 fixture handles and the
    handles of the synthetic merchant directory. The directory file is the only source for its own
    handles, so the two lists cannot contradict each other."""
    handles = set(json.loads(_HANDLES_FILE.read_text(encoding="utf-8"))["handles"])
    directory = json.loads(_MERCHANTS_FILE.read_text(encoding="utf-8"))
    handles.update(m["synthetic_payment_handle"] for m in directory["merchants"])
    return frozenset(handle.lower() for handle in handles)


def _mask_tail(digits: str) -> str:
    return "*" * (len(digits) - 4) + digits[-4:]


def _mask_card(match: re.Match[str]) -> str:
    digits = re.sub(r"\D", "", match.group(0))
    return _mask_tail(digits)


def _mask_handle(match: re.Match[str]) -> str:
    local, domain = match.group(1), match.group(2)
    if f"{local}@{domain}".lower() in synthetic_handles():
        return match.group(0)
    return f"{local[:2]}***@{domain}"


def redact_text(text: str) -> str:
    """Redact OTP/PIN/CVV values, card, account and government identifiers, and payment handles."""
    text = _CUE_THEN_DIGITS.sub(lambda m: m.group(1) + REDACTED, text)
    text = _DIGITS_THEN_CUE.sub(REDACTED, text)
    text = _PAN.sub(REDACTED, text)
    text = _CARD.sub(_mask_card, text)  # before the 12-digit Aadhaar pattern
    text = _AADHAAR_SPACED.sub(REDACTED, text)
    text = _LONG_DIGITS.sub(lambda m: _mask_tail(m.group(0)), text)
    return _HANDLE.sub(_mask_handle, text)
