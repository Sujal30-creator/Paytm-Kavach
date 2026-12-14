"""Process-local admission controls for the billable live AI path.

State lives in this process only. With several processes or instances each has its own
counters, so these limits bound spend per process. They are not a guaranteed spending cap.
Both limits are global. They are never keyed on the client-controlled demo-session id, so
changing that id cannot bypass them.

Accounting: the rate limiter counts incoming *analysis requests* that are about to use the
live provider, one token per request. Retries and individual provider attempts do not take
extra tokens (the retry budget bounds them). Requests rejected by validation, by a full
concurrency cap, or served by the mock provider consume no tokens.
"""

import math
import time
from collections import deque
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager

from app.core.errors import AppError

WINDOW_SECONDS = 60.0


class SlidingWindowRateLimiter:
    """At most ``limit`` acquisitions in any rolling 60 second window. ``0`` disables it."""

    def __init__(self, limit_per_minute: int, *, monotonic: Callable[[], float] = time.monotonic):
        self._limit = limit_per_minute
        self._monotonic = monotonic
        self._stamps: deque[float] = deque()

    @property
    def enabled(self) -> bool:
        return self._limit > 0

    def try_acquire(self) -> int | None:
        """Return ``None`` if allowed, otherwise the whole seconds to wait."""
        if not self.enabled:
            return None
        now = self._monotonic()
        while self._stamps and now - self._stamps[0] >= WINDOW_SECONDS:
            self._stamps.popleft()
        if len(self._stamps) >= self._limit:
            return max(1, math.ceil(self._stamps[0] + WINDOW_SECONDS - now))
        self._stamps.append(now)
        return None


class ConcurrencyGuard:
    """Fail-fast cap on concurrent live requests."""

    def __init__(self, max_concurrency: int) -> None:
        self._max = max_concurrency
        self._active = 0

    @property
    def active(self) -> int:
        return self._active

    def acquire(self) -> None:
        if self._active >= self._max:
            raise AppError("service_busy")
        self._active += 1

    def release(self) -> None:
        self._active = max(0, self._active - 1)


class LiveAdmission:
    """Admission control wrapped around one live analysis request."""

    def __init__(self, rate_limiter: SlidingWindowRateLimiter, guard: ConcurrencyGuard) -> None:
        self._rate_limiter = rate_limiter
        self._guard = guard

    @asynccontextmanager
    async def admit(self) -> AsyncIterator[None]:
        """Take a concurrency slot, then a rate-limit token. The slot is always released.

        The slot comes first so a request that is turned away as busy never consumes quota.
        If the rate limit rejects the request, the slot is given back immediately.
        """
        self._guard.acquire()
        try:
            retry_after = self._rate_limiter.try_acquire()
            if retry_after is not None:
                raise AppError("rate_limit_exceeded", retry_after=retry_after)
            yield
        finally:
            self._guard.release()
