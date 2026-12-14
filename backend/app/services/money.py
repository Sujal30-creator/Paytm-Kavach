"""Decimal-safe amount parsing, text grounding and currency checks.

Amounts are ``Decimal`` throughout. No ``float`` is used anywhere in this module.
"""

import re
from decimal import Decimal, InvalidOperation

from app.core.textutil import ascii_digits, match_key
from app.schemas.analysis import TWO_PLACES, Currency, Grounding, InputType

_PREFIX = re.compile(r"^(?:₹|rs\.?|inr|rupees?|रु\.?|रुपये|रुपए|रुपया)\s*", re.IGNORECASE)
_SUFFIX = re.compile(r"\s*(?:/-|rs\.?|inr|rupees?|रुपये|रुपए|रुपया)$", re.IGNORECASE)
_NUMBER = re.compile(r"^\d+(?:\.\d+)?$")
# A number may follow a letter and a dot ("Rs.499") but not a digit or "digit." (a fraction part).
_TOKEN = re.compile(r"(?<!\d)(?<!\d\.)\d+(?:\.\d+)?")
# Commas are thousands separators only in valid Western ("1,500", "123,456") or Indian
# ("1,50,000", "12,34,567") grouping. "4,99" is not grouping, so it is never read as 499.
_GROUPED = re.compile(
    r"(?<!\d)(?<!\d,)(?:\d{1,2}(?:,\d{2})*,\d{3}|\d{1,3}(?:,\d{3})+)(?!\d)(?!,\d)"
)
_INR_MARKER = re.compile(
    r"₹|(?<![a-z])rs(?![a-z])\.?|(?<![a-z])inr(?![a-z])|rupee|रुपये|रुपए|रुपया|रु\b|रू",
    re.IGNORECASE,
)


class AmountError(ValueError):
    """An amount string could not be accepted. ``reason`` is a short, safe tag."""

    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)


def _strip_grouping(text: str) -> str:
    return _GROUPED.sub(lambda match: match.group(0).replace(",", ""), text)


def parse_amount(raw: str, *, max_amount: Decimal) -> Decimal:
    """Parse a model-supplied amount string into a ``Decimal`` quantised to two places."""
    if not isinstance(raw, str) or not raw.strip():
        raise AmountError("empty")
    text = ascii_digits(raw.strip())
    text = _PREFIX.sub("", text, count=1)
    text = _SUFFIX.sub("", text, count=1).strip().rstrip(".,;").strip()
    if text.startswith("-"):
        raise AmountError("negative")
    text = _strip_grouping(text)
    if not _NUMBER.match(text):
        raise AmountError("unparseable")
    try:
        value = Decimal(text)
    except InvalidOperation:  # pragma: no cover - the pattern already guarantees a number
        raise AmountError("unparseable") from None
    if value.as_tuple().exponent < -2:  # type: ignore[operator]
        raise AmountError("too_many_decimals")
    if value > max_amount:
        raise AmountError("too_large")
    return value.quantize(TWO_PLACES)


def numeric_token_list(text: str) -> list[Decimal]:
    """Every number in the text, in order and with repeats (Devanagari digits, grouping)."""
    cleaned = _strip_grouping(ascii_digits(text))
    return [Decimal(match) for match in _TOKEN.findall(cleaned)]


def numeric_tokens(text: str) -> set[Decimal]:
    """All distinct numbers in the text as ``Decimal`` (Devanagari digits, thousands separators)."""
    return set(numeric_token_list(text))


def count_amount_mentions(text: str, amount: Decimal) -> int:
    """How many times this number appears in the text. Used to count original mentions."""
    return sum(1 for token in numeric_token_list(text) if token == amount)


def ground_amount(
    amount: Decimal,
    *,
    evidence_text: str | None,
    source_text: str | None,
    input_type: InputType,
) -> Grounding:
    """Deterministic grounding of an extracted amount.

    * image input: always ``not_checkable`` (no independent source text)
    * the number appears in the submitted text: ``grounded``
    * the supporting snippet is a verbatim excerpt that contains no digit (amount written in
      words): ``not_checkable``
    * otherwise: ``not_grounded``
    """
    if input_type == InputType.IMAGE or source_text is None:
        return Grounding.NOT_CHECKABLE
    if amount in numeric_tokens(source_text):
        return Grounding.GROUNDED
    snippet = (evidence_text or "").strip()
    if snippet and not re.search(r"\d", ascii_digits(snippet)):
        if match_key(snippet) in match_key(source_text):
            return Grounding.NOT_CHECKABLE
    return Grounding.NOT_GROUNDED


def has_inr_marker(text: str) -> bool:
    return bool(_INR_MARKER.search(text))


def check_currency(
    declared: Currency | None, *, source_text: str | None, input_type: InputType
) -> Currency | None:
    """An ``INR`` claim needs an INR marker in the text. Otherwise the currency stays unknown."""
    if (
        declared == Currency.INR
        and input_type == InputType.TEXT
        and source_text is not None
        and not has_inr_marker(source_text)
    ):
        return None
    return declared
