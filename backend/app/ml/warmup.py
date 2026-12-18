"""Train the local text models once, ahead of the first customer request."""

from __future__ import annotations


def warm_up_local_models() -> None:
    """Train the scam classifier and build the semantic index (each once per process).

    Synchronous CPU work: call it in a worker thread. Isolation Forest models are fitted lazily
    per synthetic history and cached (``app.ml.anomaly_detector``).
    """
    from app.ml.scam_detector import detect
    from app.ml.semantic_matcher import match_semantic_patterns

    detect("warm-up")
    match_semantic_patterns("warm-up")
