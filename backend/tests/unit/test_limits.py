"""Admission control tests: rate limiter, concurrency guard and the combined wrapper."""

import asyncio

import pytest

from app.core.errors import AppError
from app.core.limits import ConcurrencyGuard, LiveAdmission, SlidingWindowRateLimiter


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def test_rate_limiter_allows_up_to_the_limit_then_reports_retry_after():
    clock = Clock()
    limiter = SlidingWindowRateLimiter(3, monotonic=clock)
    assert [limiter.try_acquire() for _ in range(3)] == [None, None, None]
    clock.now = 10
    assert limiter.try_acquire() == 50  # the oldest token frees 60 seconds after it was taken


def test_rate_limit_window_rolls_over():
    clock = Clock()
    limiter = SlidingWindowRateLimiter(2, monotonic=clock)
    limiter.try_acquire()
    clock.now = 30
    limiter.try_acquire()
    assert limiter.try_acquire() is not None
    clock.now = 60  # the first token has aged out
    assert limiter.try_acquire() is None
    assert limiter.try_acquire() is not None


def test_a_limit_of_zero_disables_the_limiter():
    limiter = SlidingWindowRateLimiter(0)
    assert limiter.enabled is False
    assert all(limiter.try_acquire() is None for _ in range(1000))


def test_retry_after_is_at_least_one_second():
    clock = Clock()
    limiter = SlidingWindowRateLimiter(1, monotonic=clock)
    limiter.try_acquire()
    clock.now = 59.9
    assert limiter.try_acquire() == 1


def test_concurrency_guard_fails_fast_and_releases():
    guard = ConcurrencyGuard(2)
    guard.acquire()
    guard.acquire()
    with pytest.raises(AppError) as info:
        guard.acquire()
    assert info.value.code == "service_busy" and info.value.headers["Retry-After"] == "5"
    guard.release()
    guard.acquire()
    assert guard.active == 2
    guard.release()
    guard.release()
    guard.release()  # extra release never goes negative
    assert guard.active == 0


def admission(limit=100, concurrency=2, clock=None):
    guard = ConcurrencyGuard(concurrency)
    limiter = SlidingWindowRateLimiter(limit, monotonic=clock or Clock())
    return LiveAdmission(limiter, guard), guard, limiter


async def test_admission_holds_a_slot_only_while_the_request_runs():
    adm, guard, _ = admission()
    async with adm.admit():
        assert guard.active == 1
    assert guard.active == 0


async def test_slot_is_released_when_the_request_fails():
    adm, guard, _ = admission()
    with pytest.raises(RuntimeError):
        async with adm.admit():
            raise RuntimeError("boom")
    assert guard.active == 0


async def test_slot_is_released_when_the_request_is_cancelled():
    adm, guard, _ = admission()
    started = asyncio.Event()

    async def work():
        async with adm.admit():
            started.set()
            await asyncio.sleep(30)

    task = asyncio.create_task(work())
    await started.wait()
    assert guard.active == 1
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert guard.active == 0


async def test_concurrency_cap_under_parallel_requests():
    adm, guard, _ = admission(concurrency=2)
    release = asyncio.Event()
    entered = 0

    async def request():
        nonlocal entered
        async with adm.admit():
            entered += 1
            await release.wait()

    tasks = [asyncio.create_task(request()) for _ in range(5)]
    await asyncio.sleep(0)
    await asyncio.sleep(0)
    results_busy = sum(1 for t in tasks if t.done() and isinstance(t.exception(), AppError))
    assert entered == 2 and results_busy == 3 and guard.active == 2
    release.set()
    await asyncio.gather(*tasks, return_exceptions=True)
    assert guard.active == 0


async def test_rate_limit_rejection_returns_the_slot_and_reports_retry_after():
    clock = Clock()
    adm, guard, _ = admission(limit=1, concurrency=3, clock=clock)
    async with adm.admit():
        pass
    with pytest.raises(AppError) as info:
        async with adm.admit():
            pytest.fail("must not run")
    assert info.value.code == "rate_limit_exceeded"
    assert int(info.value.headers["Retry-After"]) >= 1
    assert guard.active == 0


async def test_a_busy_rejection_consumes_no_rate_limit_token():
    clock = Clock()
    adm, guard, limiter = admission(limit=2, concurrency=1, clock=clock)
    guard.acquire()  # the only slot is taken elsewhere
    for _ in range(5):
        with pytest.raises(AppError) as info:
            async with adm.admit():
                pytest.fail("must not run")
        assert info.value.code == "service_busy"
    guard.release()
    async with adm.admit():
        pass
    async with adm.admit():
        pass  # both tokens are still available
    with pytest.raises(AppError):
        async with adm.admit():
            pass


async def test_the_limiter_takes_no_session_identifier():
    # The limiter has no parameter for a client-controlled key, so rotating the demo-session
    # UUID cannot create a fresh allowance.
    import inspect

    assert list(inspect.signature(SlidingWindowRateLimiter.try_acquire).parameters) == ["self"]
    assert list(inspect.signature(LiveAdmission.admit).parameters) == ["self"]
