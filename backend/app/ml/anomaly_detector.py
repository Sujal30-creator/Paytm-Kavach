"""Personalised payment anomaly detection using Isolation Forest + Median/MAD baseline.

Deterministic, offline, and purely Python/NumPy/scikit-learn. Operates only on synthetic
customer personas. Exact monetary baselines (min, max, median, MAD, ratio) use ``Decimal``.
``float`` is confined strictly to the internal NumPy / Isolation Forest feature matrix.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from functools import lru_cache
from threading import Lock

import numpy as np
from sklearn.ensemble import IsolationForest

from app.ml.personas import CustomerPersona, HistoricalTransaction

FEATURE_NAMES: tuple[str, ...] = (
    "transaction_amount",
    "amount_to_category_median_ratio",
    "amount_to_recipient_median_ratio",
    "recipient_payment_count",
    "days_since_last_payment",
    "transaction_hour",
    "recent_transaction_frequency",
    "is_new_recipient",
    "category_frequency",
)

MIN_HISTORY_FOR_BASELINE = 3
MIN_HISTORY_FOR_ISOLATION_FOREST = 15
MIN_GROUP_FOR_ISOLATION_FOREST = 3
# A training row is built only from transactions strictly before it, and only once at least
# this many earlier transactions exist. Earlier rows have no honest history and are skipped.
MIN_PRIOR_FOR_TRAINING_ROW = 3
# Fitted forests are reused for an unchanged synthetic history (bounded, deterministic).
FOREST_CACHE_SIZE = 32
RECENT_WINDOW_DAYS = 14
TWO_PLACES = Decimal("0.01")
RATIO_PLACES = Decimal("0.01")

_CATEGORY_LABELS_EN: dict[str, str] = {
    "electricity": "electricity",
    "broadband": "broadband",
    "gas": "gas",
    "water": "water",
    "education": "education",
    "local_retail": "grocery and retail",
}

_CATEGORY_LABELS_HI: dict[str, str] = {
    "electricity": "बिजली",
    "broadband": "ब्रॉडबैंड",
    "gas": "गैस",
    "water": "पानी",
    "education": "शिक्षा",
    "local_retail": "किराना और खुदरा",
}


@dataclass(frozen=True)
class DeviationIndicator:
    """One explainable behavioural deviation observed against the customer's history."""

    code: str
    severity: str  # "info" | "medium" | "high"
    label: str
    label_hi: str
    detail: str
    detail_hi: str


@dataclass(frozen=True)
class AnomalyBaseline:
    """Exact Decimal summary of the comparable historical transactions."""

    scope: str  # "category_and_recipient" | "category" | "recipient" | "overall" | "none"
    sample_count: int
    min_amount: Decimal | None
    max_amount: Decimal | None
    median_amount: Decimal | None
    mad_amount: Decimal | None
    ratio_to_median: Decimal | None


@dataclass(frozen=True)
class AnomalyDetectionResult:
    """Full explainable output of one personalised payment anomaly evaluation."""

    status: str  # "evaluated" | "insufficient_history"
    concern_level: str  # "NONE" | "MEDIUM" | "HIGH"
    method: str  # "isolation_forest_and_baseline" | "statistical_baseline" | "insufficient_history"
    isolation_forest_used: bool
    baseline: AnomalyBaseline
    indicators: tuple[DeviationIndicator, ...]
    feature_names: tuple[str, ...]
    headline: str
    headline_hi: str
    body: str
    body_hi: str
    guidance: str
    guidance_hi: str


def _decimal_median(values: list[Decimal]) -> Decimal:
    ordered = sorted(values)
    n = len(ordered)
    mid = n // 2
    if n % 2 == 1:
        return ordered[mid].quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    return ((ordered[mid - 1] + ordered[mid]) / Decimal("2")).quantize(
        TWO_PLACES, rounding=ROUND_HALF_UP
    )


def _decimal_mad(values: list[Decimal], median: Decimal) -> Decimal:
    deviations = [abs(v - median) for v in values]
    return _decimal_median(deviations)


def _format_inr(amount: Decimal) -> str:
    quantised = amount.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    _, frac = f"{quantised:.2f}".split(".")
    if frac == "00":
        return f"₹{_indian_commas(int(quantised))}"
    return f"₹{_indian_commas(int(quantised))}.{frac}"


def _indian_commas(n: int) -> str:
    s = str(n)
    if len(s) <= 3:
        return s
    last3 = s[-3:]
    rest = s[:-3]
    groups = []
    while len(rest) > 2:
        groups.append(rest[-2:])
        rest = rest[:-2]
    if rest:
        groups.append(rest)
    return ",".join(reversed(groups)) + "," + last3


def _recipient_matches(tx: HistoricalTransaction, merchant_id: str | None) -> bool:
    return bool(merchant_id and tx.merchant_id == merchant_id)


def _build_feature_row(
    *,
    amount: Decimal,
    occurred_at: datetime,
    category: str | None,
    merchant_id: str | None,
    prior: list[HistoricalTransaction],
) -> np.ndarray:
    """Engineer the 9 behavioural features for one transaction given strictly prior history."""
    overall_amounts = [t.amount for t in prior]
    overall_med = _decimal_median(overall_amounts) if overall_amounts else amount

    cat_amounts = [t.amount for t in prior if category and t.category == category]
    cat_med = _decimal_median(cat_amounts) if cat_amounts else overall_med

    rec_txs = [t for t in prior if _recipient_matches(t, merchant_id)]
    rec_amounts = [t.amount for t in rec_txs]
    rec_med = _decimal_median(rec_amounts) if rec_amounts else cat_med

    recipient_count = len(rec_txs)
    is_new_recipient = 1.0 if recipient_count == 0 else 0.0
    category_freq = len(cat_amounts)

    if prior:
        last_ts = max(t.occurred_at for t in prior)
        days_since = max(0.0, (occurred_at - last_ts).total_seconds() / 86400.0)
    else:
        days_since = 30.0

    cutoff = occurred_at - timedelta(days=RECENT_WINDOW_DAYS)
    recent_freq = sum(1 for t in prior if cutoff <= t.occurred_at <= occurred_at)

    amt_f = float(amount)
    cat_ratio = float(amount / cat_med) if cat_med > 0 else 1.0
    rec_ratio = float(amount / rec_med) if rec_med > 0 else 1.0

    return np.array(
        [
            amt_f,
            cat_ratio,
            rec_ratio,
            float(recipient_count),
            days_since,
            float(occurred_at.hour),
            float(recent_freq),
            is_new_recipient,
            float(category_freq),
        ],
        dtype=np.float64,
    )


def _build_training_matrix(history: tuple[HistoricalTransaction, ...]) -> np.ndarray:
    """Build feature vectors across the persona's own chronological history.

    Each row uses only transactions strictly earlier than itself (no future rows, and never the
    row itself). Rows with fewer than ``MIN_PRIOR_FOR_TRAINING_ROW`` earlier transactions are
    skipped instead of being given the whole history as a stand-in.
    """
    ordered = sorted(history, key=lambda t: (t.occurred_at, t.transaction_id))
    rows: list[np.ndarray] = []
    for idx, tx in enumerate(ordered):
        prior = [t for t in ordered[:idx] if t.occurred_at < tx.occurred_at]
        if len(prior) < MIN_PRIOR_FOR_TRAINING_ROW:
            continue
        rows.append(
            _build_feature_row(
                amount=tx.amount,
                occurred_at=tx.occurred_at,
                category=tx.category,
                merchant_id=tx.merchant_id,
                prior=prior,
            )
        )
    if not rows:
        return np.empty((0, len(FEATURE_NAMES)), dtype=np.float64)
    return np.vstack(rows)


def _select_baseline(
    history: list[HistoricalTransaction],
    *,
    category: str | None,
    merchant_id: str | None,
    proposed_amount: Decimal,
) -> tuple[AnomalyBaseline, list[HistoricalTransaction]]:
    cat_rec = [
        t
        for t in history
        if category and t.category == category and _recipient_matches(t, merchant_id)
    ]
    cat_only = [t for t in history if category and t.category == category]
    rec_only = [t for t in history if _recipient_matches(t, merchant_id)]

    if len(cat_rec) >= MIN_HISTORY_FOR_BASELINE:
        scope, group = "category_and_recipient", cat_rec
    elif len(cat_only) >= MIN_HISTORY_FOR_BASELINE:
        scope, group = "category", cat_only
    elif len(rec_only) >= MIN_HISTORY_FOR_BASELINE:
        scope, group = "recipient", rec_only
    else:
        scope, group = "overall", history

    amounts = [t.amount for t in group]
    med = _decimal_median(amounts)
    mad = _decimal_mad(amounts, med)
    ratio = (
        (proposed_amount / med).quantize(RATIO_PLACES, rounding=ROUND_HALF_UP) if med > 0 else None
    )
    return (
        AnomalyBaseline(
            scope=scope,
            sample_count=len(group),
            min_amount=min(amounts).quantize(TWO_PLACES),
            max_amount=max(amounts).quantize(TWO_PLACES),
            median_amount=med,
            mad_amount=mad,
            ratio_to_median=ratio,
        ),
        group,
    )


def _mad_outlier_strength(amount: Decimal, baseline: AnomalyBaseline) -> tuple[bool, bool]:
    """Return (is_strong_spike, is_moderate_spike) using Median + MAD and ratio rules."""
    if baseline.median_amount is None or baseline.ratio_to_median is None:
        return False, False
    med = baseline.median_amount
    mad = baseline.mad_amount or Decimal("0")
    ratio = baseline.ratio_to_median
    diff = abs(amount - med)
    # Robust modified Z-score threshold: |0.6745 * (x - median) / MAD| >= 3.5 (strong) or >= 2.5
    if mad > Decimal("0"):
        mod_z = (Decimal("0.6745") * diff) / mad
        strong = (mod_z >= Decimal("5.0") and ratio >= Decimal("2.5")) or ratio >= Decimal("4.0")
        moderate = mod_z >= Decimal("2.5") and ratio >= Decimal("1.8")
        return strong, moderate
    # Constant baseline (MAD == 0, e.g. fixed monthly broadband INR 799)
    strong = ratio >= Decimal("3.0") and diff >= Decimal("500.00")
    moderate = ratio >= Decimal("1.8") and diff >= Decimal("200.00")
    return strong, moderate


_FOREST_LOCK = Lock()


@lru_cache(maxsize=FOREST_CACHE_SIZE)
def _fitted_forest(history: tuple[HistoricalTransaction, ...]) -> IsolationForest | None:
    """Fit (once per distinct history) a deterministic Isolation Forest, or None if too short.

    The key is the immutable history itself, so a changed history can never reuse a stale model.
    The cache is bounded and holds one small model per synthetic profile and cut-off time.
    """
    matrix = _build_training_matrix(history)
    if matrix.shape[0] < MIN_HISTORY_FOR_ISOLATION_FOREST - MIN_PRIOR_FOR_TRAINING_ROW:
        return None
    model = IsolationForest(n_estimators=100, contamination=0.05, random_state=42)
    model.fit(matrix)
    return model


def _run_isolation_forest(
    history: tuple[HistoricalTransaction, ...],
    candidate_row: np.ndarray,
) -> bool | None:
    """Flag strong multi-feature outliers. Returns None when no model could be fitted."""
    with _FOREST_LOCK:  # one fit at a time; concurrent requests then share the cached model
        model = _fitted_forest(history)
    if model is None:
        return None
    pred = int(model.predict(candidate_row.reshape(1, -1))[0])
    return pred == -1


def detect_payment_anomaly(
    persona: CustomerPersona,
    *,
    amount: Decimal,
    category: str | None = None,
    merchant_id: str | None = None,
    occurred_at: datetime | None = None,
) -> AnomalyDetectionResult:
    """Evaluate a proposed payment against a synthetic customer persona's history."""
    all_history = sorted(persona.transactions, key=lambda t: (t.occurred_at, t.transaction_id))
    if occurred_at is not None and occurred_at.tzinfo is None:
        occurred_at = occurred_at.replace(tzinfo=UTC)  # synthetic histories are in UTC
    # By default the proposed payment happens one minute after the latest recorded transaction.
    when = occurred_at or (
        all_history[-1].occurred_at + timedelta(minutes=1) if all_history else datetime.now(UTC)
    )
    # Only transactions strictly before the proposed payment form its history. Later ("future")
    # transactions never enter the baseline or the model, and the proposal is never in its own.
    history = [t for t in all_history if t.occurred_at < when]

    if len(history) < MIN_HISTORY_FOR_BASELINE:
        return AnomalyDetectionResult(
            status="insufficient_history",
            concern_level="NONE",
            method="insufficient_history",
            isolation_forest_used=False,
            baseline=AnomalyBaseline(
                scope="none",
                sample_count=len(history),
                min_amount=None,
                max_amount=None,
                median_amount=None,
                mad_amount=None,
                ratio_to_median=None,
            ),
            indicators=(),
            feature_names=FEATURE_NAMES,
            headline="Not enough payment history for a personalised check",
            headline_hi="व्यक्तिगत जाँच के लिए पर्याप्त भुगतान इतिहास उपलब्ध नहीं है",
            body=(
                f"This synthetic profile has only {len(history)} recorded transaction(s). "
                "Kavach needs at least 3 historical payments to build a baseline."
            ),
            body_hi=(
                f"इस सिंथेटिक प्रोफ़ाइल में केवल {len(history)} पिछले भुगतान दर्ज हैं। "
                "आधार रेखा बनाने के लिए कम से कम 3 भुगतान आवश्यक हैं।"
            ),
            guidance=(
                "Review the payment details carefully using the standard amount "
                "and recipient checks."
            ),
            guidance_hi="मानक राशि और प्राप्तकर्ता जाँच का उपयोग करके भुगतान विवरण सावधानी से देखें।",
        )

    baseline, _group = _select_baseline(
        history, category=category, merchant_id=merchant_id, proposed_amount=amount
    )
    cat_count = sum(1 for t in history if category and t.category == category)
    rec_count = sum(1 for t in history if _recipient_matches(t, merchant_id))

    use_iforest = len(history) >= MIN_HISTORY_FOR_ISOLATION_FOREST and (
        cat_count >= MIN_GROUP_FOR_ISOLATION_FOREST or rec_count >= MIN_GROUP_FOR_ISOLATION_FOREST
    )
    candidate_row = _build_feature_row(
        amount=amount,
        occurred_at=when,
        category=category,
        merchant_id=merchant_id,
        prior=history,
    )
    iforest_outlier = False
    if use_iforest:
        forest_result = _run_isolation_forest(tuple(history), candidate_row)
        if forest_result is None:
            use_iforest = False
        else:
            iforest_outlier = forest_result
    assert baseline.median_amount is not None
    # This check is about unusually LARGE payments. A multi-feature outlier at or below the usual
    # median (for example a ₹0.01 test payment) is not reported as an unusual amount.
    if amount <= baseline.median_amount:
        iforest_outlier = False
    strong_spike, moderate_spike = _mad_outlier_strength(amount, baseline)
    # Without comparable history (no matching category or recipient) the baseline is the whole
    # profile, which says little about a legitimate large payment in a new category such as
    # tuition. The amount signal is then capped at "moderate": a prompt to check, not HIGH.
    weak_baseline = baseline.scope == "overall"
    if weak_baseline and strong_spike:
        strong_spike, moderate_spike = False, True

    indicators: list[DeviationIndicator] = []
    assert baseline.min_amount is not None and baseline.max_amount is not None
    assert baseline.median_amount is not None and baseline.ratio_to_median is not None

    cat_en = _CATEGORY_LABELS_EN.get(category or "", "similar")
    cat_hi = _CATEGORY_LABELS_HI.get(category or "", "समान")
    min_str = _format_inr(baseline.min_amount)
    max_str = _format_inr(baseline.max_amount)
    med_str = _format_inr(baseline.median_amount)
    amt_str = _format_inr(amount)
    ratio_str = f"{baseline.ratio_to_median}×"

    if strong_spike or moderate_spike:
        sev = "high" if strong_spike else "medium"
        indicators.append(
            DeviationIndicator(
                code="amount_above_baseline",
                severity=sev,
                label="Unusually high amount for your history",
                label_hi="आपके इतिहास की तुलना में असामान्य रूप से बड़ी राशि",
                detail=(
                    f"Today's {amt_str} is {ratio_str} the median ({med_str}) across "
                    f"{baseline.sample_count} recent {cat_en} payment(s) ({min_str}–{max_str})."
                ),
                detail_hi=(
                    f"आज की {amt_str} राशि आपके पिछले {baseline.sample_count} {cat_hi} भुगतानों "
                    f"({min_str}–{max_str}, माध्यिका {med_str}) की तुलना में {ratio_str} है।"
                ),
            )
        )

    if rec_count == 0:
        indicators.append(
            DeviationIndicator(
                code="new_recipient",
                severity="medium" if (strong_spike or moderate_spike) else "info",
                label="First payment to this recipient in profile history",
                label_hi="इस प्रोफ़ाइल इतिहास में इस प्राप्तकर्ता को पहला भुगतान",
                detail="No earlier transactions to this recipient appear in the synthetic profile.",
                detail_hi="इस सिंथेटिक प्रोफ़ाइल में इस प्राप्तकर्ता को कोई पिछला भुगतान नहीं मिला।",
            )
        )

    # Flag unusual late-night hour when persona normally transacts during daytime
    hours = [t.occurred_at.hour for t in history]
    nighttime = when.hour < 6 or when.hour >= 23
    if nighttime and all(6 <= h < 23 for h in hours):
        indicators.append(
            DeviationIndicator(
                code="unusual_hour",
                severity="medium",
                label="Unusual payment hour for this profile",
                label_hi="इस प्रोफ़ाइल के लिए असामान्य भुगतान समय",
                detail=(
                    f"Submitted at {when.hour:02d}:00, outside the profile's usual "
                    "06:00–22:59 window."
                ),
                detail_hi=f"{when.hour:02d}:00 बजे का समय इस प्रोफ़ाइल के सामान्य समय से बाहर है।",
            )
        )

    if iforest_outlier:
        indicators.append(
            DeviationIndicator(
                code="isolation_forest_outlier",
                severity="high" if strong_spike else "medium",
                label="Multi-feature behavioural outlier (Isolation Forest)",
                label_hi="बहु-विशेषता व्यवहार विचलन (Isolation Forest)",
                detail=(
                    "Combined amount, frequency, and recipient features fall outside "
                    "the profile's normal pattern."
                ),
                detail_hi="राशि, आवृत्ति और प्राप्तकर्ता का संयुक्त पैटर्न सामान्य व्यवहार से अलग है।",
            )
        )

    if weak_baseline and (moderate_spike or iforest_outlier):
        indicators.append(
            DeviationIndicator(
                code="no_comparable_history",
                severity="info",
                label="No comparable payments in this profile",
                label_hi="इस प्रोफ़ाइल में तुलना योग्य भुगतान नहीं",
                detail=(
                    "This profile has no earlier payments in this category or to this recipient, "
                    "so it is compared with all recorded payments. A large, legitimate payment "
                    "such as fees can look unusual on this basis."
                ),
                detail_hi=(
                    "इस प्रोफ़ाइल में इस श्रेणी या प्राप्तकर्ता को पहले कोई भुगतान नहीं है, इसलिए "
                    "तुलना सभी भुगतानों से की गई है। शुल्क जैसा बड़ा वैध भुगतान भी असामान्य दिख सकता है।"
                ),
            )
        )

    # Deterministic aggregation
    if strong_spike or (iforest_outlier and moderate_spike):
        concern_level = "HIGH"
    elif moderate_spike or iforest_outlier or any(i.severity == "medium" for i in indicators):
        concern_level = "MEDIUM"
    else:
        concern_level = "NONE"
    if weak_baseline and concern_level == "HIGH":
        concern_level = "MEDIUM"

    method = "isolation_forest_and_baseline" if use_iforest else "statistical_baseline"

    if concern_level in ("HIGH", "MEDIUM"):
        headline = "This payment is unusual for you"
        headline_hi = "यह भुगतान आपके सामान्य पैटर्न से अलग है"
        if baseline.scope in ("category_and_recipient", "category") and category:
            body = (
                f"Your recent {cat_en} payments have ranged from {min_str} to {max_str}. "
                f"Today's payment is {amt_str}. Approximately {ratio_str} your usual payment "
                f"(median {med_str})."
            )
            body_hi = (
                f"आपके हाल के {cat_hi} भुगतान {min_str} से {max_str} के बीच रहे हैं। "
                f"आज का भुगतान {amt_str} है — आपके सामान्य भुगतान "
                f"(माध्यिका {med_str}) से लगभग {ratio_str}।"
            )
        else:
            body = (
                f"Your comparable recent payments have ranged from {min_str} to {max_str} "
                f"(median {med_str}). Today's payment is {amt_str} ({ratio_str} the median)."
            )
            body_hi = (
                f"आपके पिछले समान भुगतान {min_str} से {max_str} (माध्यिका {med_str}) के बीच रहे हैं। "
                f"आज का भुगतान {amt_str} ({ratio_str}) है।"
            )
        guidance = (
            "Check whether this bill includes outstanding dues or an incorrect amount "
            "before continuing."
        )
        guidance_hi = "आगे बढ़ने से पहले जाँचें कि क्या इस बिल में बकाया राशि या गलत रकम शामिल है।"
    else:
        headline = "Within your usual payment pattern"
        headline_hi = "आपके सामान्य भुगतान पैटर्न के अनुरूप"
        body = (
            f"Today's payment of {amt_str} is consistent with your recent range of "
            f"{min_str} to {max_str} (median {med_str})."
        )
        body_hi = (
            f"आज का {amt_str} का भुगतान आपकी हाल की {min_str} से {max_str} की सीमा "
            f"(माध्यिका {med_str}) के अनुरूप है।"
        )
        guidance = (
            "No behavioural anomaly detected against this synthetic profile. "
            "Still verify recipient and bill details."
        )
        guidance_hi = "इस सिंथेटिक प्रोफ़ाइल में कोई असामान्य पैटर्न नहीं मिला। फिर भी विवरण जाँचें।"

    return AnomalyDetectionResult(
        status="evaluated",
        concern_level=concern_level,
        method=method,
        isolation_forest_used=use_iforest,
        baseline=baseline,
        indicators=tuple(indicators),
        feature_names=FEATURE_NAMES,
        headline=headline,
        headline_hi=headline_hi,
        body=body,
        body_hi=body_hi,
        guidance=guidance,
        guidance_hi=guidance_hi,
    )
