"""Typed provider errors.

These carry a stable code and a safe message only. They never contain vendor error text,
request payloads or credentials. ``reason`` is a short internal tag for logs and tests.
"""

from app.core.errors import AppError


class ProviderError(Exception):
    """Base class. Also used for unknown provider failures."""

    app_code = "ai_provider_error"
    retryable = False

    def __init__(self, reason: str | None = None) -> None:
        self.reason = reason
        super().__init__(self.app_code)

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
    """Malformed or schema-invalid output. Retried at most once."""

    app_code = "ai_output_invalid"
    retryable = True


class ProviderMisconfigured(ProviderError):
    app_code = "ai_provider_misconfigured"


class ProviderInputRejected(ProviderError):
    app_code = "ai_input_rejected"
