"""Unit tests for the 6E.AI.2 corrections: message context, grounded evidence, anomaly history
separation and caching, and the bounded compute gate."""

import threading
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import anyio
import pytest

from app.core.compute import LocalComputeGate
from app.core.errors import AppError
from app.core.limits import SlidingWindowRateLimiter
from app.ml import anomaly_detector as ad
from app.ml.context import assess_context
from app.ml.personas import HistoricalTransaction, get_persona
from app.ml.scam_detector import detect

# ---- message context ----------------


@pytest.mark.parametrize(
    ("text", "advisory", "informational", "demand"),
    [
        ("We will never ask for your OTP. Do not share it.", True, False, False),
        ("Scammers say 'pay Rs 25 now to release your parcel'. Ignore them.", True, False, False),
        ("Share the OTP with our executive now.", False, False, True),
        ("Your OTP is 482913. Do not share it with anyone.", False, True, False),
        ("Refund of Rs 300 has been credited to your account.", False, True, False),
        ("Report such calls on 1930.", True, False, False),
        ("Send 6000 to this UPI right now.", False, False, True),
        ("अभी 5000 रुपये इस नंबर पर भेजें।", False, False, True),
        ("ओटीपी किसी को न बताएं।", False, False, False),
    ],
)
def test_message_context(text, advisory, informational, demand):
    ctx = assess_context(text)
    assert (ctx.advisory, ctx.informational, ctx.risky_demand) == (advisory, informational, demand)


def test_the_danda_ends_a_hindi_word():
    assert assess_context("बैंक कभी भी पिन नहीं माँगता।").advisory


# ---- grounded evidence ----------------


def test_evidence_is_specific_to_the_message_not_global_keywords():
    kyc = detect("URGENT: Your KYC expires today. Share the OTP or your account will be blocked.")
    power = detect("Your power will be cut tonight. Pay Rs 1,650 now to avoid disconnection.")
    for result, text in ((kyc, "kyc"), (power, "power")):
        assert result.signals, text
    kyc_cues = {c.casefold() for s in kyc.signals for c in s.matched_evidence}
    power_cues = {c.casefold() for s in power.signals for c in s.matched_evidence}
    assert not any("kyc" in c for c in power_cues)
    assert not any("power" in c for c in kyc_cues)


def test_evidence_spans_stay_inside_one_sentence():
    text = "Your electricity bill of Rs. 499 is overdue. Pay today or your power will be cut."
    for signal in detect(text).signals:
        for cue in signal.matched_evidence:
            assert "." not in cue and len(cue) <= 40


# ---- anomaly history separation and cache ----------------


def _household():
    persona = get_persona("household_customer")
    assert persona is not None
    return persona


def test_the_billing_example_is_preserved():
    result = ad.detect_payment_anomaly(
        _household(),
        amount=Decimal("12000.00"),
        category="electricity",
        merchant_id="mch_sunrise_power",
    )
    assert result.baseline.median_amount == Decimal("510.00")
    assert result.baseline.mad_amount == Decimal("15.00")
    assert result.baseline.ratio_to_median == Decimal("23.53")
    assert result.concern_level == "HIGH"


def test_training_rows_use_only_strictly_earlier_transactions():
    history = tuple(_household().transactions)
    matrix = ad._build_training_matrix(history)
    assert matrix.shape == (len(history) - ad.MIN_PRIOR_FOR_TRAINING_ROW, len(ad.FEATURE_NAMES))


def test_future_transactions_never_enter_the_baseline():
    persona = _household()
    electricity = sorted(
        (t for t in persona.transactions if t.category == "electricity"),
        key=lambda t: t.occurred_at,
    )
    cutoff = electricity[2].occurred_at + timedelta(minutes=1)  # only the first three are past
    result = ad.detect_payment_anomaly(
        persona,
        amount=Decimal("500.00"),
        category="electricity",
        merchant_id="mch_sunrise_power",
        occurred_at=cutoff,
    )
    assert result.baseline.sample_count == 3
    past = sorted(t.amount for t in electricity[:3])
    assert result.baseline.median_amount == past[1].quantize(Decimal("0.01"))


def test_a_naive_timestamp_is_treated_as_utc():
    naive = datetime(2026, 12, 16, 10, 0)
    aware = naive.replace(tzinfo=UTC)
    persona = _household()
    a = ad.detect_payment_anomaly(
        persona, amount=Decimal("600"), category="electricity", occurred_at=naive
    )
    b = ad.detect_payment_anomaly(
        persona, amount=Decimal("600"), category="electricity", occurred_at=aware
    )
    assert a == b


def test_the_forest_is_reused_for_an_unchanged_history_and_refit_for_a_changed_one():
    ad._fitted_forest.cache_clear()
    persona = _household()
    for _ in range(3):
        ad.detect_payment_anomaly(
            persona,
            amount=Decimal("12000"),
            category="electricity",
            merchant_id="mch_sunrise_power",
        )
    info = ad._fitted_forest.cache_info()
    assert info.misses == 1 and info.hits == 2
    extra = HistoricalTransaction(
        transaction_id="tx_extra",
        occurred_at=max(t.occurred_at for t in persona.transactions) + timedelta(hours=1),
        amount=Decimal("505.00"),
        currency="INR",
        category="electricity",
        merchant_id="mch_sunrise_power",
        recipient_label="Sunrise Power Ltd",
    )
    changed = replace(persona, transactions=(*persona.transactions, extra))
    ad.detect_payment_anomaly(
        changed, amount=Decimal("12000"), category="electricity", merchant_id="mch_sunrise_power"
    )
    assert ad._fitted_forest.cache_info().misses == 2
    assert ad._fitted_forest.cache_info().maxsize == ad.FOREST_CACHE_SIZE


def test_a_large_payment_without_comparable_history_is_a_prompt_to_check_not_high():
    persona = get_persona("salaried_professional")
    result = ad.detect_payment_anomaly(persona, amount=Decimal("45000"), category="education")
    assert result.baseline.scope == "overall"
    assert result.concern_level == "MEDIUM"
    assert "no_comparable_history" in {i.code for i in result.indicators}


def test_a_tiny_payment_is_not_reported_as_unusually_large():
    persona = get_persona("senior_citizen")
    result = ad.detect_payment_anomaly(persona, amount=Decimal("0.01"))
    assert result.concern_level == "NONE"


# ---- bounded compute gate ----------------


def _gate(**overrides):
    values = {"max_concurrency": 1, "max_pending": 0, "rate_limit_per_minute": 0}
    values.update(overrides)
    return LocalComputeGate(**values)


async def test_the_gate_runs_work_off_the_event_loop_thread():
    gate = _gate()
    loop_thread = threading.get_ident()
    worker_thread = await gate.run(threading.get_ident)
    assert worker_thread != loop_thread


async def test_the_gate_fails_fast_when_full():
    gate = _gate(max_concurrency=1, max_pending=0)
    started, release = threading.Event(), threading.Event()

    def blocking():
        started.set()
        release.wait(5)
        return "done"

    async with anyio.create_task_group() as tg:
        results: list[str] = []

        async def first():
            results.append(await gate.run(blocking))

        tg.start_soon(first)
        await anyio.to_thread.run_sync(started.wait, 5)
        with pytest.raises(AppError) as busy:
            await gate.run(lambda: "second")
        assert busy.value.code == "service_busy"
        release.set()
    assert results == ["done"] and gate.in_flight == 0


async def test_the_gate_rate_limit_returns_retry_after():
    now = [0.0]
    gate = _gate(rate_limiter=SlidingWindowRateLimiter(2, monotonic=lambda: now[0]))
    assert await gate.run(lambda: 1) == 1
    assert await gate.run(lambda: 2) == 2
    with pytest.raises(AppError) as limited:
        await gate.run(lambda: 3)
    assert limited.value.code == "rate_limit_exceeded"
    now[0] = 61.0
    assert await gate.run(lambda: 4) == 4
