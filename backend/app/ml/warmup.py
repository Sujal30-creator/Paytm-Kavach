"""Prepare the local text models once, ahead of the first customer request."""

from __future__ import annotations

from app.ml.local_models import ArtifactPolicy, LocalModels


def warm_up_local_models(policy: ArtifactPolicy = "auto") -> LocalModels:
    """Load the scam classifier and the semantic index (or fit them, if the policy allows).

    Synchronous CPU work: call it in a worker thread. It also runs one inference through each
    model and computes the feature names used for grounded evidence, so the first customer
    request does not pay for them. Isolation Forest models are fitted lazily per synthetic
    history and cached (``app.ml.anomaly_detector``).
    """
    from app.ml.classifier import _feature_names
    from app.ml.local_models import prepare_local_models
    from app.ml.scam_detector import detect
    from app.ml.semantic_matcher import match_semantic_patterns

    models = prepare_local_models(policy)
    detect("warm-up")
    match_semantic_patterns("warm-up")
    _feature_names(models.classifier._scam_pipeline)
    _feature_names(models.classifier._manip_pipeline)
    return models
