"""Typed provider errors.

These carry a stable code and a safe message only. They never contain vendor error text,
request payloads or credentials. ``reason`` is a short internal tag for logs and tests.
"""

from app.core.errors import AppError

# ---- complaint-draft rejection diagnostics -------------------------------------------------------
# Finite, allow-listed values only. They describe WHERE and WHY a narrative was rejected, never WHAT
# the model wrote: no rejected text, no word, no unknown key name and no Pydantic input value.

REJECTION_STAGES = frozenset(
    {"response", "json_parse", "structure", "schema", "semantic_validation", "service_recheck"}
)
DRAFT_FIELDS = frozenset({"summary", "discrepancy_description", "requested_assistance"})
REJECTION_REASONS = frozenset(
    {
        # response stage (shared with analysis)
        "unreadable_response",
        "empty_response",
        "truncated_response",
        # json_parse and structure stages
        "not_json",
        "not_object",
        "unknown_fields",
        "missing_fields",
        # schema stage (Pydantic error types, mapped through an allow-list)
        "string_too_long",
        "string_too_short",
        "string_type",
        "missing",
        "schema_other",
        # semantic_validation stage (``app.ai.draft_validation.DraftRejected`` codes)
        "address_like_text",
        "blank_value",
        "category_inconsistent_word",
        "control_or_space_character",
        "contact_detail_words",
        "currency_symbol",
        "currency_word",
        "date_or_time_word",
        "disallowed_character",
        "discrepancy_placeholders_required",
        "discrepancy_text_without_discrepancy",
        "discrepancy_wording_without_discrepancy",
        "missing_field",
        "number_word",
        "numeral_character",
        "past_or_perfect_tense",
        "past_tense_or_participle",
        "payment_claim_without_confirmed_payment",
        "placeholder_not_allowed_here",
        "proper_noun",
        "repeated_placeholder",
        "script_mismatch",
        "sentence_count",
        "sentence_opener_not_approved",
        "unavailable_placeholder",
        "unbalanced_placeholder",
        "unknown_or_malformed_placeholder",
        "unsupported_claim_word",
    }
)
UNRECOGNISED = "unrecognised"


class ProviderError(Exception):
    """Base class. Also used for unknown provider failures."""

    app_code = "ai_provider_error"
    retryable = False

    def __init__(self, reason: str | None = None) -> None:
        self.reason = reason
        super().__init__(self.app_code)

    def diagnostic(self) -> dict[str, object]:
        """Log-safe structured detail. Empty unless a subclass records allow-listed values."""
        return {}

    def to_app_error(self, **kwargs: object) -> AppError:
        return AppError(self.app_code, **kwargs)  # type: ignore[arg-type]


class ProviderTimeout(ProviderError):
    app_code = "ai_timeout"
    retryable = True


class ProviderRateLimited(ProviderError):
    app_code = "ai_rate_limited"
    retryable = True

    def __init__(self, reason: str | None = None, retry_after: float | None = None) -> None:
        super().__init__(reason)
        self.retry_after = retry_after

    def to_app_error(self, **kwargs: object) -> AppError:
        if self.retry_after is not None and "retry_after" not in kwargs:
            kwargs["retry_after"] = max(1, round(self.retry_after))
        return super().to_app_error(**kwargs)


class ProviderUnavailable(ProviderError):
    app_code = "ai_provider_unavailable"
    retryable = True


class ProviderOutputInvalid(ProviderError):
    """Malformed or schema-invalid output. Retried at most once.

    ``stage``, ``field``, ``rejection`` and ``error_count`` are optional structured diagnostics.
    Each is checked against a fixed allow-list here, so a value that is not allow-listed can never
    reach a log line, whatever the caller passes.
    """

    app_code = "ai_output_invalid"
    retryable = True

    def __init__(
        self,
        reason: str | None = None,
        *,
        stage: str | None = None,
        field: str | None = None,
        rejection: str | None = None,
        error_count: int | None = None,
    ) -> None:
        super().__init__(reason)
        self.stage = stage if stage in REJECTION_STAGES else None
        self.field = field if field in DRAFT_FIELDS else None
        if rejection is None:
            self.rejection = None
        else:
            self.rejection = rejection if rejection in REJECTION_REASONS else UNRECOGNISED
        self.error_count = (
            error_count
            if isinstance(error_count, int) and not isinstance(error_count, bool)
            else None
        )

    def diagnostic(self) -> dict[str, object]:
        values = {
            "stage": self.stage,
            "field": self.field,
            "reason": self.rejection,
            "error_count": self.error_count,
        }
        return {k: v for k, v in values.items() if v is not None}


class ProviderMisconfigured(ProviderError):
    app_code = "ai_provider_misconfigured"


class ProviderInputRejected(ProviderError):
    app_code = "ai_input_rejected"
