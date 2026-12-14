"""Privacy-conscious diagnostics for the opt-in live Gemini tests.

When an amount-related live assertion fails, the failure message needs to show how the amounts
were read, otherwise a bare ``None != {...}`` cannot tell a wrong role from a missing amount.
This helper builds a compact summary from structured, non-sensitive fields only.

It deliberately never includes: the submitted message, evidence quotes, explanations, claimed
organisation or recipient, raw model output, request payloads, headers, credentials or any
environment value. Amounts and enumerations come from a controlled synthetic test.
``evaluation_header`` is separate: it records the provider, prompt version and model identifier
of a live run on purpose, and nothing else.
"""

import re
from typing import Any

_ENUM = re.compile(r"^[a-z_]{1,40}$")
_AMOUNT = re.compile(r"^\d{1,12}(\.\d{1,2})?$")
_CURRENCY = re.compile(r"^(INR|other)$")
_VERSION = re.compile(r"^[A-Za-z0-9._-]{1,32}$")
_MODEL = re.compile(r"^[A-Za-z0-9._:/-]{1,100}$")
_UNSAFE = "<unexpected>"


def _safe(value: Any, pattern: re.Pattern[str]) -> str:
    if value is None:
        return "None"
    text = str(value)
    return text if pattern.match(text) else _UNSAFE


def _money(value: Any) -> str:
    if value is None:
        return "None"
    if not isinstance(value, dict):
        return _UNSAFE
    return f"{_safe(value.get('amount'), _AMOUNT)} {_safe(value.get('currency'), _CURRENCY)}"


def amount_diagnostic(body: Any) -> str:
    """Summarise how an analysis response read the amounts. Safe to print in a test failure."""
    try:
        result = body["result"]
        amounts = result["amounts"]
        lines = [
            "amount diagnostic (synthetic live test): "
            f"status={_safe(body.get('status'), _ENUM)} "
            f"language={_safe(result.get('detected_language'), _ENUM)} "
            f"intent={_safe(result.get('financial_intent'), _ENUM)} "
            f"category={_safe(result.get('message_category'), _ENUM)} "
            f"prompt_version={_safe((body.get('meta') or {}).get('prompt_version'), _VERSION)}",
            f"extracted amounts ({len(amounts)}):",
        ]
        for index, item in enumerate(amounts, start=1):
            lines.append(
                f"  {index}. value={_safe(item.get('amount'), _AMOUNT)}"
                f" currency={_safe(item.get('currency'), _CURRENCY)}"
                f" role={_safe(item.get('role'), _ENUM)}"
                f" grounding={_safe(item.get('grounding'), _ENUM)}"
            )
        if not amounts:
            lines.append("  (none: the model returned no amounts, or they were cleared)")
        indicators = ", ".join(_safe(i, _ENUM) for i in result.get("ambiguity_indicators", []))
        lines += [
            f"derived requested_amount={_money(result.get('requested_amount'))}"
            f" grounding={_safe(result.get('requested_amount_grounding'), _ENUM)}"
            f" amount_ambiguity={result.get('amount_ambiguity')!r}",
            f"ambiguity_indicators=[{indicators}]",
        ]
        return "\n".join(lines)
    except (KeyError, TypeError, AttributeError):
        return "amount diagnostic unavailable: the response did not have the expected shape"


def evaluation_header(settings: Any) -> str:
    """One line recording what a live run evaluated, for the model decision record.

    Provider, prompt version and model identifier only. Never the key or any other setting.
    """
    return (
        "live evaluation: "
        f"provider={_safe(settings.ai_provider, _ENUM)} "
        f"prompt_version={_safe(settings.prompt_version, _VERSION)} "
        f"model={_safe(settings.gemini_model, _MODEL)}"
    )
