"""The process-wide static text models (scam classifier and semantic index) and how they load.

Policies (``ML_ARTIFACT_POLICY``; the default is ``required`` when ``APP_ENV=production`` and
``auto`` otherwise, see ``Settings.effective_ml_artifact_policy``):

- ``required``: load the build-time artifacts (``app.ml.artifacts``) or fail. Nothing is ever
  fitted. At application startup a failure stops the process with a logged reason code, so a
  deployment without valid artifacts never serves requests (the previous deployment keeps
  serving on Render) and never retrains silently or reports a check as clear.
- ``auto``: load valid artifacts when present; otherwise fit the models in-process (local
  development, tests). A rejected artifact is reported in ``LocalModels.rejected_reason``.
- ``train``: always fit in-process and ignore artifacts (offline evaluation, and the explicit
  rollback switch that restores the previous behaviour without a code change).

The models are loaded at most once per process under a lock and then only read, so concurrent
requests share one copy. Isolation Forest models are not handled here (fitted per request
history and cached in ``app.ml.anomaly_detector``).
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from app.ml.classifier import ScamClassifier
    from app.ml.semantic_matcher import SemanticPatternIndex

ArtifactPolicy = Literal["auto", "required", "train"]
POLICIES: tuple[ArtifactPolicy, ...] = ("auto", "required", "train")


@dataclass(frozen=True)
class LocalModels:
    classifier: ScamClassifier
    semantic_index: SemanticPatternIndex
    source: Literal["artifacts", "trained"]
    policy: ArtifactPolicy
    duration_ms: int
    #: Why artifacts were not used under ``auto`` (``None`` when loaded or never looked for).
    rejected_reason: str | None = None


class ModelLoadError(RuntimeError):
    """The required artifacts could not be used. ``reason`` is a stable code (no paths)."""

    def __init__(self, reason: str, message: str) -> None:
        super().__init__(message)
        self.reason = reason


_lock = threading.Lock()
_models: LocalModels | None = None


def _train(policy: ArtifactPolicy, started: float, rejected: str | None) -> LocalModels:
    from app.ml.classifier import train_classifier
    from app.ml.semantic_matcher import build_index

    return LocalModels(
        classifier=train_classifier(),
        semantic_index=build_index(),
        source="trained",
        policy=policy,
        duration_ms=round((time.perf_counter() - started) * 1000),
        rejected_reason=rejected,
    )


def _prepare(policy: ArtifactPolicy) -> LocalModels:
    if policy not in POLICIES:
        raise ValueError(f"unknown ML artifact policy {policy!r}")
    started = time.perf_counter()
    if policy == "train":
        return _train(policy, started, None)
    from app.ml.artifacts import ArtifactError, load_artifacts

    try:
        loaded = load_artifacts()
    except ArtifactError as exc:
        if policy == "required":
            raise ModelLoadError(exc.reason, str(exc)) from None
        return _train(policy, started, exc.reason)
    return LocalModels(
        classifier=loaded.classifier,
        semantic_index=loaded.semantic_index,
        source="artifacts",
        policy=policy,
        duration_ms=round((time.perf_counter() - started) * 1000),
    )


def prepare_local_models(policy: ArtifactPolicy = "auto") -> LocalModels:
    """Load (or, if the policy allows, fit) the models once. Later calls return the same models.

    Under ``required``, models that were fitted earlier in this process are refused: production
    must use the build-time artifacts.
    """
    global _models
    with _lock:
        if _models is None:
            _models = _prepare(policy)
        elif policy == "required" and _models.source != "artifacts":
            raise ModelLoadError(
                "trained_in_required_mode", "Local models were not loaded from artifacts."
            )
        return _models


def get_local_models() -> LocalModels:
    """The models for inference. Prepared with ``auto`` if startup did not prepare them."""
    current = _models
    return current if current is not None else prepare_local_models("auto")


def reset_local_models_for_tests() -> None:
    """Forget the loaded models (tests only)."""
    global _models
    with _lock:
        _models = None
