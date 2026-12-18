"""Build-time ML artifacts: equivalence with runtime training, integrity checks, loading policy.

Everything is offline. Artifacts are built into temporary directories; the application's own
``app/ml/model_artifacts`` directory is never written by these tests.
"""

from __future__ import annotations

import io
import json
import shutil
import threading
from pathlib import Path

import numpy as np
import pytest

from app.core.config import ConfigurationError
from app.main import create_app
from app.ml import artifacts as A
from app.ml import dataset as dataset_module
from app.ml import local_models as L
from app.ml import semantic_matcher as semantic_module
from app.ml.classifier import train_classifier
from app.ml.semantic_matcher import build_index

EVAL_DIR = Path(__file__).resolve().parents[1] / "ai" / "ml_eval"


@pytest.fixture(scope="module")
def trained():
    """The original runtime-trained implementation (same code path as before artifacts)."""
    return train_classifier(), build_index()


@pytest.fixture(scope="module")
def built(trained, tmp_path_factory) -> Path:
    directory = tmp_path_factory.mktemp("ml") / "artifacts"
    A.write_artifacts(*trained, directory)
    return directory


@pytest.fixture
def copy_of(built, tmp_path):
    def make() -> Path:
        target = tmp_path / "artifacts"
        shutil.copytree(built, target)
        return target

    return make


@pytest.fixture(autouse=True)
def fresh_models(monkeypatch):
    """Each test starts with no models loaded and restores that state afterwards."""
    L.reset_local_models_for_tests()
    yield
    L.reset_local_models_for_tests()


def _rewrite_manifest(directory: Path, change) -> None:
    path = directory / A.MANIFEST
    manifest = json.loads(path.read_text())
    change(manifest)
    path.write_text(json.dumps(manifest))


def _replace_npz(directory: Path, name: str, arrays: dict, *, allow_pickle_save=True) -> None:
    buffer = io.BytesIO()
    np.savez(buffer, **arrays, allow_pickle=allow_pickle_save)
    (directory / name).write_bytes(buffer.getvalue())

    def fix(manifest):
        manifest["files"][name] = A._sha256_bytes(buffer.getvalue())

    _rewrite_manifest(directory, fix)


def _npz(directory: Path, name: str) -> dict:
    with np.load(directory / name, allow_pickle=False) as archive:
        return {k: archive[k] for k in archive.files}


def _reason(directory: Path) -> str:
    with pytest.raises(A.ArtifactError) as info:
        A.load_artifacts(directory)
    assert str(directory) not in str(info.value), "no filesystem path in the message"
    return info.value.reason


# ---- equivalence --------------------------------------------------------------------------------


def test_loaded_artifacts_behave_bit_for_bit_like_runtime_training(trained, built):
    loaded = A.load_artifacts(built)
    texts = A.equivalence_texts()
    assert A.compare_models(trained, (loaded.classifier, loaded.semantic_index), texts) == []


def test_build_time_checks_pass_for_identical_models(trained, built):
    loaded = A.load_artifacts(built)
    pair = (loaded.classifier, loaded.semantic_index)
    assert A.compare_state(trained, pair) == []
    assert A.compare_batch(trained, pair, A.equivalence_texts()) == []
    assert A.compare_models(trained, pair, A.output_check_texts()) == []


def test_build_time_checks_detect_a_changed_weight(built):
    """The build gate is not vacuous: one perturbed coefficient is caught by every check."""
    reference = A.load_artifacts(built)
    changed = A.load_artifacts(built)
    estimator = changed.classifier._scam_pipeline.named_steps["clf"].estimators_[1]
    estimator.coef_ = estimator.coef_ * 1.5
    a = (reference.classifier, reference.semantic_index)
    b = (changed.classifier, changed.semantic_index)
    assert A.compare_state(a, b)
    assert A.compare_batch(a, b, A.equivalence_texts())
    assert A.compare_models(a, b, A.equivalence_texts())


def test_build_time_checks_detect_a_changed_embedding(built):
    reference = A.load_artifacts(built)
    changed = A.load_artifacts(built)
    svd = changed.semantic_index._embedder.named_steps["svd"]
    svd.components_ = svd.components_[::-1].copy()
    a = (reference.classifier, reference.semantic_index)
    b = (changed.classifier, changed.semantic_index)
    assert A.compare_batch(a, b, A.equivalence_texts()) == ["semantic embeddings differ"]


def test_build_script_writes_verified_artifacts(tmp_path, monkeypatch, capsys):
    import scripts.build_ml_artifacts as script

    target = tmp_path / "model_artifacts"
    monkeypatch.setattr(script, "ARTIFACT_DIR", target)
    assert script.main() == 0
    report = json.loads(capsys.readouterr().out)
    assert report["equivalent"] is True and report["bytes"] > 0
    assert A.load_artifacts(target).manifest["fingerprints"] == A.current_fingerprints()


def test_equivalence_covers_every_split_set_and_language():
    texts = set(A.equivalence_texts())
    records = dataset_module.get_records()
    assert {r["text"] for r in records} <= texts
    assert {r["language"] for r in records} == {"en", "hi", "hinglish"}
    assert {"train", "validation"} == {r["split"] for r in records}
    for name in (
        "scam_heldout",
        "scam_heldout_b",
        "scam_regression",
        "semantic_regression",
        "semantic_heldout_extra",
    ):
        cases = json.loads((EVAL_DIR / f"{name}.json").read_text())["records"]
        assert {c["text"] for c in cases} <= texts, name
    patterns, benign = semantic_module.load_pattern_library()
    assert {ref for p in patterns for ref in p.references} <= texts
    assert set(benign) <= texts


def test_held_out_metrics_are_unchanged(trained, built):
    """Same labels, risk levels and grounded evidence on every held-out and regression case."""
    from app.ml.scam_detector import detect_with

    loaded = A.load_artifacts(built)
    for name in ("scam_heldout", "scam_heldout_b", "scam_regression"):
        for case in json.loads((EVAL_DIR / f"{name}.json").read_text())["records"]:
            before = detect_with(trained[0], case["text"])
            after = detect_with(loaded.classifier, case["text"])
            assert after == before, case["id"]
            for signal in after.signals:
                for span in signal.matched_evidence:
                    assert span.casefold() in case["text"].casefold()


def test_semantic_regression_matches_are_unchanged(trained, built):
    loaded = A.load_artifacts(built)
    cases = json.loads((EVAL_DIR / "semantic_regression.json").read_text())["records"]
    for case in cases:
        assert loaded.semantic_index.search(case["text"]) == trained[1].search(case["text"])


def test_building_twice_gives_identical_files(trained, tmp_path):
    one = A.write_artifacts(*trained, tmp_path / "one")
    two = A.write_artifacts(*trained, tmp_path / "two")
    assert one["files"] == two["files"]


def test_writing_replaces_atomically_and_leaves_no_staging(trained, tmp_path):
    target = tmp_path / "artifacts"
    target.mkdir()
    (target / "old.txt").write_text("old")
    A.write_artifacts(*trained, target)
    assert sorted(p.name for p in target.iterdir()) == sorted((*A.DATA_FILES, A.MANIFEST))
    assert [p.name for p in tmp_path.iterdir()] == ["artifacts"]


def test_manifest_records_versions_and_fingerprints(built):
    manifest = json.loads((built / A.MANIFEST).read_text())
    assert manifest["format_version"] == A.FORMAT_VERSION
    assert set(manifest["runtime"]) == {"python", "sklearn", "numpy", "scipy"}
    assert set(manifest["fingerprints"]) == {
        "dataset",
        "pattern_library",
        "model_config",
        "implementation",
    }
    assert manifest["fingerprints"] == A.current_fingerprints()


# ---- integrity ----------------------------------------------------------------------------------


def test_missing_directory(tmp_path):
    assert _reason(tmp_path / "nothing") == "missing"


def test_missing_data_file(copy_of):
    directory = copy_of()
    (directory / "semantic.npz").unlink()
    assert _reason(directory) == "missing"


def test_corrupted_file_is_rejected_by_checksum(copy_of):
    directory = copy_of()
    data = bytearray((directory / "classifier.npz").read_bytes())
    data[len(data) // 2] ^= 0xFF
    (directory / "classifier.npz").write_bytes(bytes(data))
    assert _reason(directory) == "checksum_mismatch"


def test_unreadable_manifest(copy_of):
    directory = copy_of()
    (directory / A.MANIFEST).write_text("{not json")
    assert _reason(directory) == "invalid_manifest"
    (directory / A.MANIFEST).write_text("[]")
    assert _reason(directory) == "invalid_manifest"


def test_other_format_version(copy_of):
    directory = copy_of()
    _rewrite_manifest(directory, lambda m: m.update(format_version=999))
    assert _reason(directory) == "incompatible_format"


@pytest.mark.parametrize("package", ["sklearn", "numpy", "scipy"])
def test_dependency_version_mismatch(copy_of, package):
    directory = copy_of()
    _rewrite_manifest(directory, lambda m: m["runtime"].update({package: "0.0.1"}))
    assert _reason(directory) == "incompatible_versions"


def test_python_minor_version_mismatch(copy_of):
    directory = copy_of()
    _rewrite_manifest(directory, lambda m: m["runtime"].update(python="3.10.0"))
    assert _reason(directory) == "incompatible_versions"


def test_changed_training_dataset_makes_artifacts_stale(copy_of, tmp_path, monkeypatch):
    directory = copy_of()
    changed = tmp_path / "scam_dataset.json"
    changed.write_bytes(dataset_module.DATASET_FILE.read_bytes() + b"\n")
    monkeypatch.setattr(dataset_module, "DATASET_FILE", changed)
    assert _reason(directory) == "stale_dataset"


def test_changed_pattern_library_makes_artifacts_stale(copy_of, tmp_path, monkeypatch):
    directory = copy_of()
    changed = tmp_path / "scam_patterns.json"
    changed.write_bytes(semantic_module.PATTERNS_FILE.read_bytes() + b"\n")
    monkeypatch.setattr(semantic_module, "PATTERNS_FILE", changed)
    assert _reason(directory) == "stale_pattern_library"


def test_changed_model_configuration_makes_artifacts_stale(copy_of, monkeypatch):
    directory = copy_of()
    original = A._model_config
    monkeypatch.setattr(A, "_model_config", lambda: {**original(), "extra": 1})
    assert _reason(directory) == "stale_model_config"


def test_changed_implementation_makes_artifacts_stale(copy_of):
    directory = copy_of()
    _rewrite_manifest(directory, lambda m: m["fingerprints"].update(implementation="0" * 64))
    assert _reason(directory) == "stale_implementation"


def test_pickled_objects_are_never_loaded_even_with_a_matching_checksum(copy_of):
    """The array format is read with allow_pickle=False: an object array cannot run code."""
    executed: list[str] = []

    class Payload:
        def __reduce__(self):
            return (executed.append, ("payload ran",))

    directory = copy_of()
    arrays = _npz(directory, "semantic.npz")
    arrays["ref_embeddings"] = np.array([Payload()], dtype=object)
    _replace_npz(directory, "semantic.npz", arrays)
    assert _reason(directory) == "invalid_arrays"
    assert executed == []


def test_wrong_shapes_are_rejected(copy_of):
    directory = copy_of()
    arrays = _npz(directory, "classifier.npz")
    arrays["scam.coef"] = arrays["scam.coef"][:, :-1]
    _replace_npz(directory, "classifier.npz", arrays)
    assert _reason(directory) == "invalid_arrays"


def test_non_finite_weights_are_rejected(copy_of):
    directory = copy_of()
    arrays = _npz(directory, "semantic.npz")
    arrays["svd.components_"] = arrays["svd.components_"].copy()
    arrays["svd.components_"][0, 0] = np.nan
    _replace_npz(directory, "semantic.npz", arrays)
    assert _reason(directory) == "invalid_arrays"


def test_label_lists_must_match_the_code(copy_of):
    directory = copy_of()
    doc = json.loads((directory / "classifier.json").read_text())
    doc["labels"]["scam"] = doc["labels"]["scam"][::-1]
    data = json.dumps(doc).encode()
    (directory / "classifier.json").write_bytes(data)
    _rewrite_manifest(
        directory, lambda m: m["files"].update({"classifier.json": A._sha256_bytes(data)})
    )
    assert _reason(directory) == "invalid_json"


def test_duplicate_vocabulary_terms_are_rejected(copy_of):
    directory = copy_of()
    doc = json.loads((directory / "semantic.json").read_text())
    doc["vocabulary"]["word"][1] = doc["vocabulary"]["word"][0]
    data = json.dumps(doc).encode()
    (directory / "semantic.json").write_bytes(data)
    _rewrite_manifest(
        directory, lambda m: m["files"].update({"semantic.json": A._sha256_bytes(data)})
    )
    assert _reason(directory) == "invalid_json"


# ---- loading policy -----------------------------------------------------------------------------


def _forbid_fitting(monkeypatch):
    from sklearn.decomposition import TruncatedSVD
    from sklearn.pipeline import Pipeline

    def refuse(*_args, **_kwargs):
        raise AssertionError("a model was fitted")

    monkeypatch.setattr(Pipeline, "fit", refuse)
    monkeypatch.setattr(TruncatedSVD, "fit", refuse)
    monkeypatch.setattr(TruncatedSVD, "fit_transform", refuse)
    monkeypatch.setattr("app.ml.classifier.train_classifier", refuse)
    monkeypatch.setattr("app.ml.semantic_matcher.build_index", refuse)


def test_required_loads_artifacts_without_fitting(built, monkeypatch):
    monkeypatch.setattr(A, "ARTIFACT_DIR", built)
    _forbid_fitting(monkeypatch)
    models = L.prepare_local_models("required")
    assert models.source == "artifacts" and models.rejected_reason is None
    from app.ml.scam_detector import detect
    from app.ml.semantic_matcher import match_semantic_patterns

    text = "URGENT: your electricity will be disconnected tonight. Pay ₹2,000 now."
    assert detect(text).risk_level == "HIGH"
    assert match_semantic_patterns(text)


@pytest.mark.parametrize("damage", ["missing", "corrupted"])
def test_required_never_trains_when_artifacts_are_unusable(copy_of, tmp_path, monkeypatch, damage):
    if damage == "missing":
        directory = tmp_path / "absent"
    else:
        directory = copy_of()
        (directory / "classifier.json").write_text("{}")
    monkeypatch.setattr(A, "ARTIFACT_DIR", directory)
    _forbid_fitting(monkeypatch)
    with pytest.raises(L.ModelLoadError) as info:
        L.prepare_local_models("required")
    assert info.value.reason == ("missing" if damage == "missing" else "checksum_mismatch")
    assert L._models is None


def test_auto_trains_locally_when_artifacts_are_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(A, "ARTIFACT_DIR", tmp_path / "absent")
    models = L.prepare_local_models("auto")
    assert models.source == "trained" and models.rejected_reason == "missing"


def test_auto_reports_and_replaces_a_corrupted_artifact(copy_of, monkeypatch):
    directory = copy_of()
    (directory / "semantic.npz").write_bytes(b"broken")
    monkeypatch.setattr(A, "ARTIFACT_DIR", directory)
    models = L.prepare_local_models("auto")
    assert models.source == "trained" and models.rejected_reason == "checksum_mismatch"


def test_auto_uses_valid_artifacts(built, monkeypatch):
    monkeypatch.setattr(A, "ARTIFACT_DIR", built)
    assert L.prepare_local_models("auto").source == "artifacts"


def test_train_ignores_artifacts(built, monkeypatch):
    monkeypatch.setattr(A, "ARTIFACT_DIR", built)
    models = L.prepare_local_models("train")
    assert models.source == "trained" and models.rejected_reason is None


def test_required_refuses_models_trained_earlier_in_the_process(tmp_path, monkeypatch):
    monkeypatch.setattr(A, "ARTIFACT_DIR", tmp_path / "absent")
    L.prepare_local_models("auto")
    with pytest.raises(L.ModelLoadError) as info:
        L.prepare_local_models("required")
    assert info.value.reason == "trained_in_required_mode"


def test_unknown_policy_is_rejected():
    with pytest.raises(ValueError):
        L.prepare_local_models("sometimes")  # type: ignore[arg-type]


def test_models_are_loaded_once_and_shared_across_threads(built, monkeypatch):
    monkeypatch.setattr(A, "ARTIFACT_DIR", built)
    calls = []
    real = A.load_artifacts
    monkeypatch.setattr(A, "load_artifacts", lambda *a, **k: calls.append(1) or real(*a, **k))
    seen = []
    threads = [threading.Thread(target=lambda: seen.append(L.get_local_models())) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    from app.ml.scam_detector import _get_classifier
    from app.ml.semantic_matcher import _get_index

    assert len(calls) == 1
    assert len({id(m) for m in seen}) == 1
    assert _get_classifier() is seen[0].classifier and _get_index() is seen[0].semantic_index


# ---- settings and application startup -----------------------------------------------------------


def test_default_policy_follows_the_environment(make_settings):
    assert make_settings().effective_ml_artifact_policy == "auto"
    assert make_settings(app_env="test").effective_ml_artifact_policy == "auto"
    assert make_settings(app_env="production").effective_ml_artifact_policy == "required"
    assert make_settings(app_env="staging").effective_ml_artifact_policy == "auto"
    explicit = make_settings(app_env="production", ml_artifact_policy=" Train ")
    assert explicit.effective_ml_artifact_policy == "train"
    assert make_settings(ml_artifact_policy="").effective_ml_artifact_policy == "auto"


def test_invalid_policy_is_a_configuration_error(make_settings):
    with pytest.raises((ConfigurationError, ValueError)):
        make_settings(ml_artifact_policy="download")


def _app(make_settings, stream, **overrides):
    settings = make_settings(app_env="production", **overrides)
    return create_app(settings, log_stream=stream)


def _events(stream) -> list[dict]:
    return [json.loads(line) for line in stream.getvalue().splitlines() if line.startswith("{")]


async def test_production_startup_loads_artifacts(built, make_settings, monkeypatch):
    monkeypatch.setattr(A, "ARTIFACT_DIR", built)
    _forbid_fitting(monkeypatch)
    stream = io.StringIO()
    app = _app(make_settings, stream)
    async with app.router.lifespan_context(app):
        pass
    done = [e for e in _events(stream) if e.get("event") == "ml.warmup_completed"]
    assert done and done[0]["source"] == "artifacts" and done[0]["policy"] == "required"


async def test_production_startup_fails_without_artifacts(tmp_path, make_settings, monkeypatch):
    monkeypatch.setattr(A, "ARTIFACT_DIR", tmp_path / "absent")
    _forbid_fitting(monkeypatch)
    stream = io.StringIO()
    app = _app(make_settings, stream, ml_warmup_on_startup=False)
    with pytest.raises(L.ModelLoadError):
        async with app.router.lifespan_context(app):
            pass
    failed = [e for e in _events(stream) if e.get("event") == "ml.artifacts_unavailable"]
    assert failed and failed[0]["reason"] == "missing" and failed[0]["level"] == "ERROR"
    assert str(tmp_path) not in stream.getvalue()


async def test_rollback_switch_trains_at_startup_in_production(
    tmp_path, make_settings, monkeypatch
):
    monkeypatch.setattr(A, "ARTIFACT_DIR", tmp_path / "absent")
    stream = io.StringIO()
    app = _app(make_settings, stream, ml_artifact_policy="train")
    async with app.router.lifespan_context(app):
        pass
    done = [e for e in _events(stream) if e.get("event") == "ml.warmup_completed"]
    assert done and done[0]["source"] == "trained"


async def test_local_startup_reports_rejected_artifacts(copy_of, make_settings, monkeypatch):
    directory = copy_of()
    (directory / "classifier.npz").write_bytes(b"x")
    monkeypatch.setattr(A, "ARTIFACT_DIR", directory)
    stream = io.StringIO()
    app = create_app(make_settings(), log_stream=stream)
    async with app.router.lifespan_context(app):
        pass
    events = {e.get("event"): e for e in _events(stream)}
    assert events["ml.artifacts_rejected"]["reason"] == "checksum_mismatch"
    assert events["ml.warmup_completed"]["source"] == "trained"
