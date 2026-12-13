"""Small text helpers shared by services and providers (no application imports)."""

import re
import unicodedata

_DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
_WHITESPACE = re.compile(r"\s+")


def ascii_digits(text: str) -> str:
    """Map Devanagari digits to ASCII digits. Used only for matching, never for stored text."""
    return text.translate(_DEVANAGARI_DIGITS)


def match_key(text: str) -> str:
    """NFC, case-folded, whitespace-collapsed key for exact matching and verbatim checks."""
    return _WHITESPACE.sub(" ", unicodedata.normalize("NFC", text)).strip().casefold()
