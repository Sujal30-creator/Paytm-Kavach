"""Public interface for scam and manipulation detection.

The classifier is prepared once per process (``app.ml.local_models``): loaded from the
artifacts built at deploy time, or, in local development without artifacts, trained in-process.
This happens at application startup (``warm_up``) or, if that is disabled, on the first call.
It is guarded by a lock so concurrent first calls prepare it once, and needs no network.

The detector runs synchronously (pure CPU). It is called from the deterministic
post-processing layer, never from the AI provider path.

Output contract:
  - Every ``DetectedSignal`` has a ``technique`` or ``category`` that maps to an enum member
    in ``app.schemas.analysis``.
  - ``confidence`` is a float in (0, 1]; it is NOT shown to users as a probability.
  - ``matched_evidence`` lists short spans copied from the message whose features pushed the
    label up (input-specific contributions). It is empty when no word of the message supports
    the label. It is evidence for the user, not an authoritative explanation.
  - Advisory or informational messages (scam warnings, completed refunds, "nothing to pay")
    that make no risky demand return no signals (``app.ml.context``).
  - ``risk_level`` is HIGH only when a high-risk technique is detected with at least medium
    strength; weaker detections stay MEDIUM.
  - ``is_clean()`` is True when no signals were found (legitimate message).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from app.ml.context import assess_context

if TYPE_CHECKING:
    from app.ml.classifier import ScamClassifier


def _get_classifier() -> ScamClassifier:
    """The process-wide classifier: loaded from build-time artifacts or trained once.

    Thread-safe and loaded at most once per process; see ``app.ml.local_models``.
    """
    from app.ml.local_models import get_local_models

    return get_local_models().classifier


@dataclass(frozen=True)
class DetectedSignal:
    """One detected manipulation technique or scam category.

    ``kind`` is either ``"manipulation"`` or ``"scam_category"``.
    ``label`` is the raw string matching the enum value in ``app.schemas.analysis``.
    ``confidence`` is a float in (0, 1]; do not display raw probabilities to users.
    ``matched_evidence`` lists words the model found most indicative.
    """

    kind: str  # "manipulation" | "scam_category"
    label: str
    confidence: float
    matched_evidence: list[str] = field(default_factory=list)

    @property
    def strength(self) -> str:
        """Map internal probability to a qualitative band (low, medium, high)."""
        if self.confidence >= 0.75:
            return "high"
        if self.confidence >= 0.55:
            return "medium"
        return "low"


@dataclass(frozen=True)
class DetectionResult:
    """The full output of one classification run.

    ``risk_level`` is HIGH when any technique is detected, MEDIUM when only scam categories
    are detected, and NONE when nothing is found. These levels are computed deterministically
    in Python, not by the ML model.
    """

    signals: list[DetectedSignal] = field(default_factory=list)
    risk_level: str = "NONE"  # "NONE" | "MEDIUM" | "HIGH"
    recommended_action: str | None = None

    def is_clean(self) -> bool:
        return len(self.signals) == 0

    @property
    def manipulation_signals(self) -> list[DetectedSignal]:
        return [s for s in self.signals if s.kind == "manipulation"]

    @property
    def scam_category_signals(self) -> list[DetectedSignal]:
        return [s for s in self.signals if s.kind == "scam_category"]


# Recommended actions per high-priority technique (deterministic Python rule)
_HIGH_RISK_TECHNIQUES = frozenset(
    {"THREAT", "SECRECY", "CREDENTIAL_REQUEST", "ADVANCE_FEE", "IMPERSONATION"}
)
_RECOMMENDED_ACTIONS: dict[str, str] = {
    "CREDENTIAL_REQUEST": (
        "Do not share OTPs, PINs, CVVs or passwords with anyone asking for payment."
    ),
    "SECRECY": ("Be cautious of any request to keep a payment secret or avoid official channels."),
    "IMPERSONATION": (
        "Verify the sender's identity through the official website or app before proceeding."
    ),
    "THREAT": (
        "Check the status of your account or service through the official provider's app "
        "or helpline before making any payment."
    ),
    "ADVANCE_FEE": (
        "Legitimate services do not charge fees upfront to release refunds or winnings."
    ),
    "URGENCY": ("Take a moment to verify the request through official channels before paying."),
    "REWARD_BAIT": (
        "Verify any prize or cashback claim through the official service's website or helpline."
    ),
    "PRESSURE_TO_PAY": (
        "Do not make a payment under pressure. Verify first through official channels."
    ),
}


def _risk_level(signals: list[DetectedSignal]) -> str:
    """HIGH needs a high-risk technique detected with at least medium strength.

    A weak (low-strength) detection is uncertain, so it is reported as MEDIUM, never HIGH.
    """
    strong_high_risk = {
        s.label for s in signals if s.kind == "manipulation" and s.strength in ("medium", "high")
    }
    if strong_high_risk & _HIGH_RISK_TECHNIQUES:
        return "HIGH"
    if signals:
        return "MEDIUM"
    return "NONE"


def _recommended_action(signals: list[DetectedSignal]) -> str | None:
    """Pick the most actionable recommendation for the highest-priority detected technique."""
    priority = list(_RECOMMENDED_ACTIONS)  # ordered by priority
    detected_techniques = {s.label for s in signals if s.kind == "manipulation"}
    for technique in priority:
        if technique in detected_techniques:
            return _RECOMMENDED_ACTIONS[technique]
    return None


def detect(text: str) -> DetectionResult:
    """Run scam and manipulation detection on ``text``.

    Returns a ``DetectionResult`` with zero or more signals. This function is synchronous,
    pure-Python after the first call, and raises no exceptions for invalid input (it returns
    an empty result for blank text).

    ``text`` is treated as untrusted data: it is used as a classifier feature but never
    executed or stored verbatim here.
    """
    if not text or not text.strip():
        return DetectionResult(signals=[], risk_level="NONE")
    return detect_with(_get_classifier(), text)


def detect_with(clf: ScamClassifier, text: str) -> DetectionResult:
    """``detect`` with an explicit classifier (used by the offline evaluation)."""
    if not text or not text.strip():
        return DetectionResult(signals=[], risk_level="NONE")
    if assess_context(text).suppress_scam_signals:
        return DetectionResult(signals=[], risk_level="NONE")
    result = clf.predict(text)

    signals: list[DetectedSignal] = []
    for pred in result.scam_categories:
        signals.append(
            DetectedSignal(
                kind="scam_category",
                label=pred.label,
                confidence=pred.confidence,
                matched_evidence=list(pred.evidence_words),
            )
        )
    for pred in result.manipulation_techniques:
        signals.append(
            DetectedSignal(
                kind="manipulation",
                label=pred.label,
                confidence=pred.confidence,
                matched_evidence=list(pred.evidence_words),
            )
        )

    risk = _risk_level(signals)
    action = _recommended_action(signals)
    return DetectionResult(signals=signals, risk_level=risk, recommended_action=action)
