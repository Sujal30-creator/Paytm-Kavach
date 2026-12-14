"""Retry helper tests: fake clock and scripted failures, no real sleeping."""

import asyncio

import pytest

from app.ai.errors import (
    ProviderError,
    ProviderInputRejected,
    ProviderMisconfigured,
    ProviderOutputInvalid,
    ProviderRateLimited,
    ProviderTimeout,
    ProviderUnavailable,
)
from app.ai.retry import RetryPolicy, call_with_budget


class FakeTime:
    def __init__(self) -> None:
        self.now = 1000.0
        self.sleeps: list[float] = []

    def monotonic(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


class Script:
    """An operation that plays back results or raises exceptions, recording each call."""

    def __init__(self, clock: FakeTime, steps, cost: float = 0.0) -> None:
        self.clock, self.steps, self.cost = clock, list(steps), cost
        self.timeouts: list[float] = []

    async def __call__(self, seconds: float):
        self.timeouts.append(seconds)
        self.clock.now += self.cost
        step = self.steps.pop(0)
        if isinstance(step, BaseException):
            raise step
        return step


POLICY = RetryPolicy(total_timeout=45, attempt_timeout=25, max_retries=1, backoff_base=1.0)


def run(operation, policy=POLICY, clock=None, uniform=lambda a, b: b):
    clock = clock or operation.clock
    return call_with_budget(
        operation, policy, monotonic=clock.monotonic, sleep=clock.sleep, uniform=uniform
    )


async def test_success_on_the_first_attempt_uses_no_retry_or_sleep():
    clock = FakeTime()
    op = Script(clock, ["ok"])
    assert await run(op) == "ok"
    assert clock.sleeps == [] and op.timeouts == [25]


@pytest.mark.parametrize("error", [ProviderTimeout, ProviderUnavailable, ProviderRateLimited])
async def test_transient_errors_are_retried_once_then_raised(error):
    clock = FakeTime()
    op = Script(clock, [error(), error()])
    with pytest.raises(error):
        await run(op)
    assert len(op.timeouts) == 2  # 1 attempt + 1 retry, never more
    assert len(clock.sleeps) == 1


async def test_a_transient_error_followed_by_success_returns_the_result():
    clock = FakeTime()
    op = Script(clock, [ProviderUnavailable(), "recovered"])
    assert await run(op) == "recovered"
    assert len(op.timeouts) == 2


@pytest.mark.parametrize("error", [ProviderMisconfigured, ProviderInputRejected, ProviderError])
async def test_non_retryable_errors_are_raised_immediately(error):
    clock = FakeTime()
    op = Script(clock, [error(), "never reached"])
    with pytest.raises(error):
        await run(op)
    assert len(op.timeouts) == 1 and clock.sleeps == []


async def test_non_provider_exceptions_are_not_retried():
    clock = FakeTime()
    op = Script(clock, [RuntimeError("bug"), "never reached"])
    with pytest.raises(RuntimeError):
        await run(op)
    assert len(op.timeouts) == 1


async def test_malformed_output_gets_exactly_one_retry():
    clock = FakeTime()
    op = Script(clock, [ProviderOutputInvalid("x"), ProviderOutputInvalid("y")])
    with pytest.raises(ProviderOutputInvalid):
        await run(op, RetryPolicy(45, 25, 2, 1.0))  # even with 2 retries allowed
    assert len(op.timeouts) == 2


async def test_malformed_output_retry_shares_the_retry_allowance():
    clock = FakeTime()
    op = Script(clock, [ProviderUnavailable(), ProviderOutputInvalid("x"), "never reached"])
    with pytest.raises(ProviderOutputInvalid):
        await run(op, RetryPolicy(45, 25, 1, 1.0))  # the only retry was used by the outage
    assert len(op.timeouts) == 2


async def test_malformed_output_then_transient_error_respects_the_total_allowance():
    clock = FakeTime()
    op = Script(clock, [ProviderOutputInvalid("x"), ProviderUnavailable(), "never reached"])
    with pytest.raises(ProviderUnavailable):
        await run(op, RetryPolicy(45, 25, 1, 1.0))
    assert len(op.timeouts) == 2


async def test_zero_retries_means_one_attempt():
    clock = FakeTime()
    op = Script(clock, [ProviderUnavailable(), "never reached"])
    with pytest.raises(ProviderUnavailable):
        await run(op, RetryPolicy(45, 25, 0, 1.0))
    assert len(op.timeouts) == 1


async def test_backoff_is_exponential_jittered_and_bounded():
    clock = FakeTime()
    policy = RetryPolicy(total_timeout=1000, attempt_timeout=25, max_retries=2, backoff_base=2.0)
    op = Script(clock, [ProviderUnavailable()] * 3)
    with pytest.raises(ProviderUnavailable):
        await run(op, policy, uniform=lambda low, high: high)  # maximum jitter
    assert clock.sleeps == [2.0 + 2.0, 4.0 + 2.0]
    clock2 = FakeTime()
    op2 = Script(clock2, [ProviderUnavailable()] * 3)
    with pytest.raises(ProviderUnavailable):
        await run(op2, policy, uniform=lambda low, high: low)  # no jitter
    assert clock2.sleeps == [2.0, 4.0]


async def test_backoff_never_exceeds_the_maximum():
    clock = FakeTime()
    policy = RetryPolicy(1000, 25, 2, backoff_base=8.0, max_backoff=10.0)
    op = Script(clock, [ProviderUnavailable()] * 3)
    with pytest.raises(ProviderUnavailable):
        await run(op, policy, uniform=lambda low, high: high)
    assert all(delay <= 10.0 for delay in clock.sleeps)


async def test_attempt_timeout_is_capped_by_the_remaining_budget():
    clock = FakeTime()
    policy = RetryPolicy(total_timeout=30, attempt_timeout=25, max_retries=1, backoff_base=1.0)
    op = Script(clock, [ProviderUnavailable(), "ok"], cost=20)
    assert await run(op, policy, uniform=lambda low, high: low) == "ok"
    assert op.timeouts[0] == 25
    assert op.timeouts[1] == pytest.approx(30 - 20 - 1.0)  # 20s used, 1s backoff


async def test_a_retry_that_cannot_fit_in_the_budget_is_not_started():
    clock = FakeTime()
    policy = RetryPolicy(total_timeout=30, attempt_timeout=25, max_retries=1, backoff_base=1.0)
    op = Script(clock, [ProviderTimeout(), "never reached"], cost=29.5)
    with pytest.raises(ProviderTimeout):
        await run(op, policy)
    assert len(op.timeouts) == 1 and clock.sleeps == []


async def test_total_time_never_exceeds_the_shared_budget():
    clock = FakeTime()
    op = Script(clock, [ProviderUnavailable()] * 5, cost=10)
    start = clock.now
    with pytest.raises(ProviderUnavailable):
        await run(op, RetryPolicy(45, 25, 2, 1.0))
    assert clock.now - start <= 45


async def test_retry_after_hint_is_honoured_when_it_fits():
    clock = FakeTime()
    op = Script(clock, [ProviderRateLimited(retry_after=7.0), "ok"])
    assert await run(op) == "ok"
    assert clock.sleeps == [7.0]


async def test_retry_after_hint_that_does_not_fit_is_not_clamped():
    clock = FakeTime()
    op = Script(clock, [ProviderRateLimited(retry_after=60.0), "never reached"])
    with pytest.raises(ProviderRateLimited):
        await run(op)
    assert len(op.timeouts) == 1 and clock.sleeps == []


async def test_a_hung_operation_is_cut_off_by_the_guard_and_reported_as_a_timeout(monkeypatch):
    monkeypatch.setattr("app.ai.retry.GUARD_GRACE_SECONDS", 0.05)

    async def hang(seconds: float):
        await asyncio.sleep(10)

    policy = RetryPolicy(total_timeout=5, attempt_timeout=0.05, max_retries=0, backoff_base=1.0)
    with pytest.raises(ProviderTimeout):
        await asyncio.wait_for(call_with_budget(hang, policy), timeout=3)


async def test_cancellation_propagates_and_stops_retrying():
    started = asyncio.Event()

    async def slow(seconds: float):
        started.set()
        await asyncio.sleep(30)

    task = asyncio.create_task(call_with_budget(slow, POLICY))
    await started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


def test_policy_is_built_from_settings(make_settings):
    policy = RetryPolicy.from_settings(
        make_settings(
            ai_request_timeout_seconds=40,
            ai_attempt_timeout_seconds=20,
            ai_max_retries=2,
            ai_retry_backoff_seconds=0.5,
        )
    )
    assert (policy.total_timeout, policy.attempt_timeout, policy.max_retries) == (40, 20, 2)
    assert policy.backoff_base == 0.5
    defaults = RetryPolicy.from_settings(make_settings())
    assert (defaults.total_timeout, defaults.attempt_timeout, defaults.max_retries) == (45, 25, 1)
