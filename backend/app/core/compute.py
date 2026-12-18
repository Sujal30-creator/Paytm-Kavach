"""Bounded off-loop execution for local, CPU-bound ML checks.

The local classifiers, the semantic index and Isolation Forest are synchronous NumPy and
scikit-learn code. Running them directly inside an ``async def`` handler blocks the event loop,
so health checks and every other request wait behind them. ``LocalComputeGate`` runs them in
AnyIO's worker threads with three bounds:

- at most ``max_concurrency`` checks run at once (a shared ``CapacityLimiter``, not one thread
  per request);
- at most ``max_pending`` checks may wait for a slot; beyond that the request fails fast with
  ``service_busy`` (503) instead of queueing without limit;
- an optional process-local rolling 60 second rate limit (``rate_limit_exceeded``, 429).

Like the live AI limits these are global to the process and never keyed on the client-controlled
demo-session id, so changing that id cannot bypass them.
"""

from collections.abc import Callable
from functools import partial
from typing import Any, TypeVar

import anyio
import anyio.to_thread

from app.core.errors import AppError
from app.core.limits import SlidingWindowRateLimiter

T = TypeVar("T")


class LocalComputeGate:
    def __init__(
        self,
        *,
        max_concurrency: int,
        max_pending: int,
        rate_limit_per_minute: int,
        rate_limiter: SlidingWindowRateLimiter | None = None,
    ) -> None:
        self._max_concurrency = max_concurrency
        self._max_pending = max_pending
        self._limiter: anyio.CapacityLimiter | None = None  # created inside the event loop
        self._rate = rate_limiter or SlidingWindowRateLimiter(rate_limit_per_minute)
        self._in_flight = 0

    @property
    def in_flight(self) -> int:
        return self._in_flight

    def _capacity(self) -> anyio.CapacityLimiter:
        if self._limiter is None:
            self._limiter = anyio.CapacityLimiter(self._max_concurrency)
        return self._limiter

    async def run(self, func: Callable[..., T], *args: Any, **kwargs: Any) -> T:
        """Run ``func(*args, **kwargs)`` in a bounded worker thread and return its result."""
        if self._in_flight >= self._max_concurrency + self._max_pending:
            raise AppError("service_busy")
        retry_after = self._rate.try_acquire()
        if retry_after is not None:
            raise AppError("rate_limit_exceeded", retry_after=retry_after)
        self._in_flight += 1
        try:
            return await anyio.to_thread.run_sync(
                partial(func, *args, **kwargs), limiter=self._capacity()
            )
        finally:
            self._in_flight -= 1
