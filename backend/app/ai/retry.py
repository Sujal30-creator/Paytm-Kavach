"""Request-level retry orchestration under one shared time budget.

Retries happen in exactly one place: here. The Gemini SDK is configured for a single attempt
(see ``app.ai.gemini``) so SDK retries never multiply with these.

Rules
* One deadline for the whole request: ``total_timeout``. Every attempt gets
  ``min(attempt_timeout, remaining)`` and a retry only starts if the backoff delay plus a
  minimum attempt time still fits in what is left.
* At most ``max_retries`` additional attempts. Malformed or schema-invalid output
  (``ProviderOutputInvalid``) may use at most one of them.
* Only typed retryable errors are retried: timeout, rate limit, temporary unavailability and
  malformed output. Misconfiguration, rejected input, unknown provider errors and every
  non-provider exception are raised at once.
* A provider ``Retry-After`` hint replaces the computed backoff and is honoured only if it
  fits in the remaining budget. It is never silently clamped.
* Backoff is bounded exponential with jitter. Cancellation is never swallowed.
"""

import asyncio
import random
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import TypeVar

from app.ai.errors import ProviderError, ProviderOutputInvalid, ProviderRateLimited, ProviderTimeout
from app.core.logging import get_logger, log_event

T = TypeVar("T")

MIN_ATTEMPT_SECONDS = 1.0
MAX_BACKOFF_SECONDS = 10.0
GUARD_GRACE_SECONDS = 1.0  # last-resort guard so a provider that ignores its timeout cannot hang

logger = get_logger("retry")


@dataclass(frozen=True)
class RetryPolicy:
    total_timeout: float
    attempt_timeout: float
    max_retries: int
    backoff_base: float
    min_attempt_seconds: float = MIN_ATTEMPT_SECONDS
    max_backoff: float = MAX_BACKOFF_SECONDS

    @classmethod
    def from_settings(cls, settings) -> "RetryPolicy":  # noqa: ANN001 - avoids a settings import cycle
        return cls(
            total_timeout=settings.ai_request_timeout_seconds,
            attempt_timeout=settings.ai_attempt_timeout_seconds,
            max_retries=settings.ai_max_retries,
            backoff_base=settings.ai_retry_backoff_seconds,
        )


@dataclass
class RetryRuntime:
    """Injectable time, sleep and randomness so tests never wait for real time."""

    monotonic: Callable[[], float] = time.monotonic
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep
    uniform: Callable[[float, float], float] = random.uniform


async def call_with_budget(
    operation: Callable[[float], Awaitable[T]],
    policy: RetryPolicy,
    *,
    monotonic: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    uniform: Callable[[float, float], float] = random.uniform,
    provider: str | None = None,
) -> T:
    """Run ``operation(timeout_seconds)`` until it succeeds or the shared budget is spent."""
    deadline = monotonic() + policy.total_timeout
    attempt = 0
    retries_used = 0
    invalid_output_retries = 0

    while True:
        remaining = deadline - monotonic()
        if remaining <= 0:
            raise ProviderTimeout("budget_exhausted")
        attempt += 1
        timeout = min(policy.attempt_timeout, remaining)
        try:
            return await asyncio.wait_for(operation(timeout), timeout=timeout + GUARD_GRACE_SECONDS)
        except TimeoutError:
            error: ProviderError = ProviderTimeout("attempt_guard")
        except ProviderError as exc:
            error = exc
        # Anything else (including cancellation and programming errors) propagates untouched.

        log_event(
            logger,
            "ai.attempt_failed",
            attempt=attempt,
            error_code=error.app_code,
            provider=provider,
        )
        if not error.retryable or retries_used >= policy.max_retries:
            raise error
        if isinstance(error, ProviderOutputInvalid) and invalid_output_retries >= 1:
            raise error

        if isinstance(error, ProviderRateLimited) and error.retry_after is not None:
            delay = error.retry_after
        else:
            exponential = min(policy.backoff_base * (2**retries_used), policy.max_backoff)
            delay = min(exponential + uniform(0, policy.backoff_base), policy.max_backoff)
        remaining = deadline - monotonic()
        if delay + policy.min_attempt_seconds > remaining:
            raise error  # the retry cannot fit in the budget: report the real failure

        await sleep(delay)
        retries_used += 1
        if isinstance(error, ProviderOutputInvalid):
            invalid_output_retries += 1
