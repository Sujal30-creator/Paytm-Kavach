"""Typed application errors and the registry of stable error codes."""

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ErrorSpec:
    status: int
    message: str
    retry_after: int | None = None


# Messages are fixed, plain-language strings. They never contain provider text or user input.
ERROR_SPECS: dict[str, ErrorSpec] = {
    "validation_error": ErrorSpec(422, "The request is not valid."),
    "invalid_session": ErrorSpec(
        422, "A valid X-Demo-Session-Id header (a UUID) is required for this request."
    ),
    "analysis_not_found": ErrorSpec(404, "No analysis was found with this identifier."),
    "not_found": ErrorSpec(404, "The requested resource was not found."),
    "method_not_allowed": ErrorSpec(405, "This method is not allowed for this resource."),
    "unsupported_media_type": ErrorSpec(415, "Only JPEG, PNG and WebP images are accepted."),
    "payload_too_large": ErrorSpec(413, "The request is too large."),
    "invalid_image": ErrorSpec(422, "The image could not be read or exceeds the allowed limits."),
    "database_unavailable": ErrorSpec(
        503, "The storage service is temporarily unavailable. Please try again.", 5
    ),
    "rate_limit_exceeded": ErrorSpec(429, "Too many requests. Please try again shortly."),
    "service_busy": ErrorSpec(503, "The service is busy. Please try again shortly.", 5),
    "ai_timeout": ErrorSpec(504, "The AI service did not answer in time. Please try again."),
    "ai_rate_limited": ErrorSpec(429, "The AI service is busy. Please try again shortly."),
    "ai_provider_unavailable": ErrorSpec(
        503, "The AI service is temporarily unavailable. Please try again.", 5
    ),
    "ai_provider_misconfigured": ErrorSpec(
        503,
        "The AI service is unavailable because of a server configuration problem. "
        "Please contact the operator.",
    ),
    "ai_input_rejected": ErrorSpec(422, "The AI service could not process this input."),
    "ai_output_invalid": ErrorSpec(
        502, "The AI service returned an unusable result. Please try again."
    ),
    "ai_provider_error": ErrorSpec(502, "The AI service failed. Please try again."),
    # Phase 2: payment verification
    "confirmation_not_applicable": ErrorSpec(
        422, "This analysis does not contain a payment amount that can be confirmed."
    ),
    "invalid_candidate": ErrorSpec(
        422, "The selected amount is not one of the amounts found in this analysis."
    ),
    "unsupported_currency": ErrorSpec(422, "Only INR amounts are supported."),
    "stale_confirmation": ErrorSpec(
        409, "That confirmation has been replaced. Please confirm the amount again."
    ),
    "assessment_not_found": ErrorSpec(404, "No assessment was found with this identifier."),
    # Phase 3: incident assistance
    "incident_not_found": ErrorSpec(404, "No incident was found with this identifier."),
    "incident_closed": ErrorSpec(409, "This incident is closed and can no longer be changed."),
    "invalid_transition": ErrorSpec(409, "This change is not allowed for the incident's state."),
    "draft_limit_reached": ErrorSpec(
        409, "The limit of AI-assisted drafts for this incident has been reached."
    ),
    "internal_error": ErrorSpec(500, "An unexpected error occurred."),
}


class AppError(Exception):
    """An error that maps to a standard error envelope."""

    def __init__(
        self,
        code: str,
        *,
        message: str | None = None,
        status: int | None = None,
        details: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        retry_after: int | None = None,
    ) -> None:
        spec = ERROR_SPECS[code]
        self.code = code
        self.status = status if status is not None else spec.status
        self.message = message if message is not None else spec.message
        self.details = details
        merged = dict(headers or {})
        seconds = retry_after if retry_after is not None else spec.retry_after
        if seconds is not None:
            merged.setdefault("Retry-After", str(seconds))
        self.headers = merged
        super().__init__(code)
