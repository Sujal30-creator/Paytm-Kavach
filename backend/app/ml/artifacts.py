"""Build-time artifacts for the static local text models (scam classifier, semantic index).

Why: fitting the models at every process start was the slowest part of a cold start on the
hosted demo (docs/ml-cold-start-optimisation.md). The fitted state is now produced once by the
deployment build (``scripts/build_ml_artifacts.py``) and loaded at startup without any fitting.

Format (non-executable, no pickle):
  - ``manifest.json``: format version, runtime versions, fingerprints, file checksums.
  - ``classifier.json`` / ``semantic.json``: vocabularies (terms in index order) and label lists.
  - ``classifier.npz`` / ``semantic.npz``: float/int arrays, read with ``allow_pickle=False``.
  The loader rebuilds the unfitted scikit-learn objects from the same code that trains them
  (same hyperparameters, preprocessing and tokenisation) and sets only their fitted state.
  A malformed or hostile file can therefore at worst be rejected; it cannot run code.

Integrity policy:
  - Artifacts are written only by the trusted build from repository code and data, into the
    fixed directory ``app/ml/model_artifacts`` (git-ignored, never committed, never downloaded).
    There is no setting, header or request field that selects another path.
  - Before anything is parsed, every file's SHA-256 must match the manifest. That detects a
    truncated or corrupted file. It is not proof of authenticity on its own: authenticity
    comes from the build producing the files inside the deployed filesystem.
  - The manifest must match this process: format version, Python minor version and the exact
    scikit-learn, NumPy and SciPy versions; and the fingerprints of the training dataset, the
    pattern library, the model hyperparameters and the implementation files. Any difference
    means the artifacts are stale or incompatible.
  - Shapes, dtypes, label lists and finiteness are validated before the state is installed.
  Errors carry a short reason code and a generic message, never a filesystem path.

Only the static models are stored. Isolation Forest models are fitted per synthetic history
at request time and cached as before (``app.ml.anomaly_detector``).
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import shutil
import tempfile
from dataclasses import dataclass
from importlib.metadata import version as package_version
from pathlib import Path
from typing import Any

import numpy as np
import sklearn
from sklearn.base import clone
from sklearn.pipeline import Pipeline

from app.ml import classifier as classifier_module
from app.ml import dataset as dataset_module
from app.ml import semantic_matcher as semantic_module
from app.ml.classifier import MANIPULATION_TECHNIQUES, SCAM_CATEGORIES, ScamClassifier
from app.ml.semantic_matcher import SemanticPatternIndex

FORMAT_VERSION = 1
ARTIFACT_DIR = Path(__file__).resolve().parent / "model_artifacts"
MANIFEST = "manifest.json"
DATA_FILES = ("classifier.json", "classifier.npz", "semantic.json", "semantic.npz")
_PIPELINES = (("scam", SCAM_CATEGORIES), ("manip", MANIPULATION_TECHNIQUES))
_FEATURES = ("word", "char")
# Source files whose content defines the fitted models or how they are stored.
_IMPLEMENTATION_FILES = (
    Path(classifier_module.__file__),
    Path(semantic_module.__file__),
    Path(__file__),
)


class ArtifactError(RuntimeError):
    """Artifacts are missing, corrupted, stale or incompatible. ``reason`` is a stable code."""

    def __init__(self, reason: str, message: str) -> None:
        super().__init__(message)
        self.reason = reason


@dataclass(frozen=True)
class LoadedArtifacts:
    classifier: ScamClassifier
    semantic_index: SemanticPatternIndex
    manifest: dict[str, Any]


# ---- fingerprints -------------------------------------------------------------------------------


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    return _sha256_bytes(path.read_bytes())


def _canonical(value: Any) -> Any:
    """A deterministic, JSON-safe description of estimator parameters (no memory addresses)."""
    if callable(value) and not hasattr(value, "get_params"):
        return f"{value.__module__}.{value.__qualname__}"
    if hasattr(value, "get_params"):
        return type(value).__qualname__
    if isinstance(value, dict):
        return {str(k): _canonical(v) for k, v in sorted(value.items(), key=lambda kv: str(kv[0]))}
    if isinstance(value, list | tuple):
        return [_canonical(v) for v in value]
    if isinstance(value, float | int | str | bool) or value is None:
        return value
    return repr(value)


def _model_config() -> dict[str, Any]:
    return {
        "classifier": _canonical(classifier_module._build_pipeline().get_params(deep=True)),
        "semantic": _canonical(semantic_module.build_semantic_embedder(2).get_params(deep=True)),
    }


def runtime_versions() -> dict[str, str]:
    return {
        "python": platform.python_version(),
        "sklearn": sklearn.__version__,
        "numpy": np.__version__,
        "scipy": package_version("scipy"),  # transitive (scikit-learn); not imported here
    }


def current_fingerprints() -> dict[str, str]:
    """Fingerprints of everything the fitted state depends on, from the files in this build."""
    implementation = hashlib.sha256()
    for path in _IMPLEMENTATION_FILES:
        implementation.update(path.name.encode())
        implementation.update(path.read_bytes())
    return {
        "dataset": _sha256_file(dataset_module.DATASET_FILE),
        "pattern_library": _sha256_file(semantic_module.PATTERNS_FILE),
        "model_config": _sha256_bytes(json.dumps(_model_config(), sort_keys=True).encode()),
        "implementation": implementation.hexdigest(),
    }


# ---- export -------------------------------------------------------------------------------------


def _vectorizer_state(vec) -> tuple[list[str], np.ndarray]:
    terms = [""] * len(vec.vocabulary_)
    for term, index in vec.vocabulary_.items():
        terms[int(index)] = term
    return terms, np.asarray(vec.idf_, dtype=np.float64)


def _export(clf: ScamClassifier, index: SemanticPatternIndex) -> tuple[dict, dict, dict, dict]:
    cls_json: dict[str, Any] = {"labels": {}, "vocabulary": {}}
    cls_arrays: dict[str, np.ndarray] = {}
    for name, labels in _PIPELINES:
        pipeline: Pipeline = getattr(clf, f"_{name}_pipeline")
        cls_json["labels"][name] = list(labels)
        for feature, vec in pipeline.named_steps["features"].transformer_list:
            terms, idf = _vectorizer_state(vec)
            cls_json["vocabulary"][f"{name}.{feature}"] = terms
            cls_arrays[f"{name}.{feature}.idf"] = idf
        estimators = pipeline.named_steps["clf"].estimators_
        cls_arrays[f"{name}.coef"] = np.vstack([e.coef_ for e in estimators]).astype(np.float64)
        cls_arrays[f"{name}.intercept"] = np.concatenate([e.intercept_ for e in estimators])
        cls_arrays[f"{name}.classes"] = np.vstack([e.classes_ for e in estimators]).astype(np.int64)
        cls_arrays[f"{name}.n_iter"] = np.concatenate([e.n_iter_ for e in estimators]).astype(
            np.int64
        )
    cls_json["threshold"] = clf._threshold

    embedder = index._embedder
    sem_json: dict[str, Any] = {"vocabulary": {}}
    sem_arrays: dict[str, np.ndarray] = {}
    for feature, vec in embedder.named_steps["features"].transformer_list:
        terms, idf = _vectorizer_state(vec)
        sem_json["vocabulary"][feature] = terms
        sem_arrays[f"{feature}.idf"] = idf
    svd = embedder.named_steps["svd"]
    for attr in ("components_", "explained_variance_", "explained_variance_ratio_"):
        sem_arrays[f"svd.{attr}"] = np.asarray(getattr(svd, attr), dtype=np.float64)
    sem_arrays["svd.singular_values_"] = np.asarray(svd.singular_values_, dtype=np.float64)
    sem_arrays["ref_embeddings"] = np.asarray(index._ref_embeddings, dtype=np.float64)
    sem_arrays["benign_embeddings"] = np.asarray(index._benign_embeddings, dtype=np.float64)
    sem_json["pattern_ids"] = [p.pattern_id for p in index._patterns]
    return cls_json, cls_arrays, sem_json, sem_arrays


def _write_npz(path: Path, arrays: dict[str, np.ndarray]) -> None:
    with path.open("wb") as handle:
        np.savez(handle, **arrays)


def write_artifacts(
    clf: ScamClassifier, index: SemanticPatternIndex, directory: Path | None = None
) -> dict[str, Any]:
    """Write the fitted models atomically to ``directory`` and return the manifest."""
    directory = directory or ARTIFACT_DIR
    cls_json, cls_arrays, sem_json, sem_arrays = _export(clf, index)
    directory.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".ml-artifacts-", dir=directory.parent))
    try:
        (staging / "classifier.json").write_text(
            json.dumps(cls_json, ensure_ascii=False, sort_keys=True), encoding="utf-8"
        )
        _write_npz(staging / "classifier.npz", cls_arrays)
        (staging / "semantic.json").write_text(
            json.dumps(sem_json, ensure_ascii=False, sort_keys=True), encoding="utf-8"
        )
        _write_npz(staging / "semantic.npz", sem_arrays)
        manifest = {
            "format_version": FORMAT_VERSION,
            "runtime": runtime_versions(),
            "fingerprints": current_fingerprints(),
            "files": {name: _sha256_file(staging / name) for name in DATA_FILES},
        }
        (staging / MANIFEST).write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
        os.chmod(staging, 0o755)
        if directory.exists():
            shutil.rmtree(directory)
        staging.rename(directory)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    return manifest


# ---- load ---------------------------------------------------------------------------------------


def _fail(reason: str, message: str) -> ArtifactError:
    return ArtifactError(reason, f"Local model artifacts are not usable: {message}.")


def read_manifest(directory: Path | None = None) -> dict[str, Any]:
    directory = directory or ARTIFACT_DIR
    path = directory / MANIFEST
    if not directory.is_dir() or not path.is_file():
        raise _fail("missing", "no artifacts were built")
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        raise _fail("invalid_manifest", "the manifest cannot be read") from None
    if not isinstance(manifest, dict) or not all(
        isinstance(manifest.get(k), dict) for k in ("runtime", "fingerprints", "files")
    ):
        raise _fail("invalid_manifest", "the manifest is incomplete")
    return manifest


def check_manifest(manifest: dict[str, Any]) -> None:
    """Raise unless the manifest matches this process and the files of this build."""
    if manifest.get("format_version") != FORMAT_VERSION:
        raise _fail("incompatible_format", "the artifact format version differs")
    built, now = manifest["runtime"], runtime_versions()
    for key in ("sklearn", "numpy", "scipy"):
        if built.get(key) != now[key]:
            raise _fail("incompatible_versions", f"built with {key} {built.get(key)}")
    if str(built.get("python", "")).split(".")[:2] != now["python"].split(".")[:2]:
        raise _fail("incompatible_versions", f"built with Python {built.get('python')}")
    current = current_fingerprints()
    for key, value in current.items():
        if manifest["fingerprints"].get(key) != value:
            raise _fail(f"stale_{key}", f"the {key.replace('_', ' ')} changed since the build")
    if sorted(manifest["files"]) != sorted(DATA_FILES):
        raise _fail("invalid_manifest", "the manifest lists unexpected files")


def _read_verified(directory: Path, name: str, manifest: dict[str, Any]) -> bytes:
    try:
        data = (directory / name).read_bytes()
    except OSError:
        raise _fail("missing", "an artifact file is missing") from None
    if _sha256_bytes(data) != manifest["files"][name]:
        raise _fail("checksum_mismatch", "an artifact file is corrupted")
    return data


def _load_npz(data: bytes) -> dict[str, np.ndarray]:
    import io

    try:
        with np.load(io.BytesIO(data), allow_pickle=False) as archive:
            return {key: archive[key] for key in archive.files}
    except (ValueError, OSError, EOFError) as exc:
        raise _fail("invalid_arrays", "an array file cannot be read safely") from exc


def _load_json(data: bytes) -> dict[str, Any]:
    try:
        value = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise _fail("invalid_json", "a vocabulary file cannot be read") from None
    if not isinstance(value, dict):
        raise _fail("invalid_json", "a vocabulary file has the wrong structure")
    return value


def _array(arrays: dict[str, np.ndarray], key: str, *, ndim: int, dtype=np.float64) -> np.ndarray:
    value = arrays.get(key)
    if not isinstance(value, np.ndarray) or value.ndim != ndim or value.dtype != dtype:
        raise _fail("invalid_arrays", "an array has the wrong shape or type")
    if value.dtype.kind == "f" and not np.all(np.isfinite(value)):
        raise _fail("invalid_arrays", "an array contains non-finite values")
    return value


def _terms(value: Any) -> list[str]:
    if (
        not isinstance(value, list)
        or not value
        or not all(isinstance(t, str) and t for t in value)
        or len(set(value)) != len(value)
    ):
        raise _fail("invalid_json", "a vocabulary is malformed")
    return value


def _restore_vectorizer(vec, terms: list[str], idf: np.ndarray) -> int:
    if idf.shape != (len(terms),):
        raise _fail("invalid_arrays", "a vocabulary and its weights differ in length")
    vec.vocabulary_ = {term: i for i, term in enumerate(terms)}
    vec.fixed_vocabulary_ = False
    vec.idf_ = idf  # public setter: creates the fitted TfidfTransformer
    vec._tfidf.n_features_in_ = len(terms)
    return len(terms)


def _restore_classifier(doc: dict[str, Any], arrays: dict[str, np.ndarray]) -> ScamClassifier:
    labels = doc.get("labels", {})
    vocab = doc.get("vocabulary", {})
    pipelines: dict[str, Pipeline] = {}
    for name, expected in _PIPELINES:
        if labels.get(name) != expected:
            raise _fail("invalid_json", "the label list differs from this version")
        pipeline = classifier_module._build_pipeline()
        n_features = 0
        for feature, vec in pipeline.named_steps["features"].transformer_list:
            n_features += _restore_vectorizer(
                vec,
                _terms(vocab.get(f"{name}.{feature}")),
                _array(arrays, f"{name}.{feature}.idf", ndim=1),
            )
        coef = _array(arrays, f"{name}.coef", ndim=2)
        intercept = _array(arrays, f"{name}.intercept", ndim=1)
        classes = _array(arrays, f"{name}.classes", ndim=2, dtype=np.int64)
        n_iter = _array(arrays, f"{name}.n_iter", ndim=1, dtype=np.int64)
        n_labels = len(expected)
        if (
            coef.shape != (n_labels, n_features)
            or intercept.shape != (n_labels,)
            or classes.shape != (n_labels, 2)
            or n_iter.shape != (n_labels,)
        ):
            raise _fail("invalid_arrays", "the classifier weights have the wrong shape")
        moc = pipeline.named_steps["clf"]
        estimators = []
        for i in range(n_labels):
            lr = clone(moc.estimator)
            lr.coef_ = np.ascontiguousarray(coef[i : i + 1])
            lr.intercept_ = intercept[i : i + 1].copy()
            lr.classes_ = classes[i].copy()
            lr.n_features_in_ = n_features
            lr.n_iter_ = n_iter[i : i + 1].astype(np.int32)
            estimators.append(lr)
        moc.estimators_ = estimators
        moc.classes_ = [e.classes_ for e in estimators]
        moc.n_features_in_ = n_features
        pipelines[name] = pipeline
    threshold = doc.get("threshold")
    if not isinstance(threshold, float) or not 0 < threshold <= 1:
        raise _fail("invalid_json", "the classifier threshold is invalid")
    return ScamClassifier(pipelines["scam"], pipelines["manip"], threshold=threshold)


def _restore_index(doc: dict[str, Any], arrays: dict[str, np.ndarray]) -> SemanticPatternIndex:
    patterns, _ = semantic_module.load_pattern_library()
    if doc.get("pattern_ids") != [p.pattern_id for p in patterns]:
        raise _fail("stale_pattern_library", "the pattern library changed since the build")
    components = _array(arrays, "svd.components_", ndim=2)
    n_components, n_features = components.shape
    embedder = semantic_module.build_semantic_embedder(n_components)
    total = 0
    for feature, vec in embedder.named_steps["features"].transformer_list:
        total += _restore_vectorizer(
            vec,
            _terms(doc.get("vocabulary", {}).get(feature)),
            _array(arrays, f"{feature}.idf", ndim=1),
        )
    if total != n_features:
        raise _fail("invalid_arrays", "the semantic weights have the wrong shape")
    svd = embedder.named_steps["svd"]
    svd.components_ = components
    for attr in ("explained_variance_", "explained_variance_ratio_", "singular_values_"):
        value = _array(arrays, f"svd.{attr}", ndim=1)
        if value.shape != (n_components,):
            raise _fail("invalid_arrays", "the semantic weights have the wrong shape")
        setattr(svd, attr, value)
    svd.n_features_in_ = n_features
    embedder.named_steps["norm"].n_features_in_ = n_components
    ref = _array(arrays, "ref_embeddings", ndim=2)
    benign = _array(arrays, "benign_embeddings", ndim=2)
    if ref.shape[1] != n_components or benign.shape[1] != n_components:
        raise _fail("invalid_arrays", "the semantic embeddings have the wrong shape")
    try:
        return SemanticPatternIndex.from_fitted(patterns, embedder, ref, benign)
    except ValueError:
        raise _fail("invalid_arrays", "the semantic embeddings do not match the patterns") from None


def equivalence_texts() -> list[str]:
    """Texts used to prove that loaded artifacts behave exactly like the freshly fitted models.

    The dataset (train and validation), the pattern references and benign anchors, and the
    offline evaluation sets when present (they are only *predicted* here, never fitted on).
    """
    texts = [r["text"] for r in dataset_module.get_records()]
    patterns, benign = semantic_module.load_pattern_library()
    texts += [ref for p in patterns for ref in p.references] + list(benign)
    eval_dir = Path(__file__).resolve().parents[2] / "tests" / "ai" / "ml_eval"
    for path in sorted(eval_dir.glob("*.json")) if eval_dir.is_dir() else []:
        records = json.loads(path.read_text(encoding="utf-8")).get("records", [])
        texts += [r["text"] for r in records if isinstance(r.get("text"), str)]
    texts += ["", "   ", "warm-up", "नमस्ते", "Pay ₹499 now or your bijli kat jayegi aaj"]
    return list(dict.fromkeys(texts))


def output_check_texts() -> list[str]:
    """The smaller set whose full public outputs the build compares: the held-out, regression
    and intent evaluation sets (English, Hindi, Hinglish; scams and legitimate messages)."""
    texts: list[str] = []
    eval_dir = Path(__file__).resolve().parents[2] / "tests" / "ai" / "ml_eval"
    for path in sorted(eval_dir.glob("*.json")) if eval_dir.is_dir() else []:
        records = json.loads(path.read_text(encoding="utf-8")).get("records", [])
        texts += [r["text"] for r in records if isinstance(r.get("text"), str)]
    return list(dict.fromkeys(texts))


def compare_state(
    expected: tuple[ScamClassifier, SemanticPatternIndex],
    actual: tuple[ScamClassifier, SemanticPatternIndex],
) -> list[str]:
    """Differences in the fitted state itself: vocabularies, weights, components, embeddings."""
    exp = _export(*expected)
    act = _export(*actual)
    problems = []
    for part, (a, b) in enumerate(zip(exp, act, strict=True)):
        if part % 2 == 0:  # JSON documents
            if a != b:
                problems.append(f"fitted state part {part} differs")
        elif sorted(a) != sorted(b) or any(not np.array_equal(a[k], b[k]) for k in a):
            problems.append(f"fitted arrays part {part} differ")
    return problems


def compare_batch(
    expected: tuple[ScamClassifier, SemanticPatternIndex],
    actual: tuple[ScamClassifier, SemanticPatternIndex],
    texts: list[str],
) -> list[str]:
    """Bit-for-bit comparison of every label probability and embedding, all texts at once."""
    from app.ml.classifier import _normalise
    from app.ml.semantic_matcher import _semantic_document

    (clf_a, idx_a), (clf_b, idx_b) = expected, actual
    docs = [_normalise(t) for t in texts if t.strip()]
    problems = []
    for name, _ in _PIPELINES:
        pa, pb = getattr(clf_a, f"_{name}_pipeline"), getattr(clf_b, f"_{name}_pipeline")
        fa = pa.named_steps["features"].transform(docs)
        fb = pb.named_steps["features"].transform(docs)
        if fa.shape != fb.shape or (fa != fb).nnz:
            problems.append(f"{name} features differ")
            continue
        for ea, eb in zip(
            pa.named_steps["clf"].estimators_, pb.named_steps["clf"].estimators_, strict=True
        ):
            if not np.array_equal(ea.predict_proba(fa), eb.predict_proba(fb)):
                problems.append(f"{name} probabilities differ")
                break
    sem = [_semantic_document(t) for t in texts if t.strip()]
    if not np.array_equal(idx_a._embedder.transform(sem), idx_b._embedder.transform(sem)):
        problems.append("semantic embeddings differ")
    return problems


def compare_models(
    expected: tuple[ScamClassifier, SemanticPatternIndex],
    actual: tuple[ScamClassifier, SemanticPatternIndex],
    texts: list[str],
) -> list[str]:
    """Differences between two model pairs on ``texts`` (empty list: identical behaviour).

    Compares, one text at a time, the raw label probabilities and embeddings bit for bit and
    the full public outputs: labels, strengths, grounded evidence, risk level, recommended
    action, matched patterns, similarities and cues.
    """
    from app.ml.classifier import _normalise
    from app.ml.scam_detector import detect_with

    (clf_a, idx_a), (clf_b, idx_b) = expected, actual
    problems: list[str] = []
    for n, text in enumerate(texts):
        if text.strip():
            for name, _ in _PIPELINES:
                pa, pb = getattr(clf_a, f"_{name}_pipeline"), getattr(clf_b, f"_{name}_pipeline")
                fa = pa.named_steps["features"].transform([_normalise(text)])
                fb = pb.named_steps["features"].transform([_normalise(text)])
                if (fa != fb).nnz:
                    problems.append(f"text {n}: {name} features differ")
                    continue
                for ea, eb in zip(
                    pa.named_steps["clf"].estimators_,
                    pb.named_steps["clf"].estimators_,
                    strict=True,
                ):
                    if not np.array_equal(ea.predict_proba(fa), eb.predict_proba(fb)):
                        problems.append(f"text {n}: {name} probabilities differ")
                        break
            if not np.array_equal(idx_a.embed(text), idx_b.embed(text)):
                problems.append(f"text {n}: semantic embedding differs")
        if detect_with(clf_a, text) != detect_with(clf_b, text):
            problems.append(f"text {n}: detection result differs")
        if idx_a.search(text) != idx_b.search(text):
            problems.append(f"text {n}: semantic matches differ")
    if not np.array_equal(idx_a._ref_embeddings, idx_b._ref_embeddings) or not np.array_equal(
        idx_a._benign_embeddings, idx_b._benign_embeddings
    ):
        problems.append("precomputed pattern embeddings differ")
    return problems


def load_artifacts(directory: Path | None = None) -> LoadedArtifacts:
    """Verify and load the build-time artifacts. Never fits anything. Raises ``ArtifactError``.

    ``directory`` is for the build script and tests; the application always uses the fixed
    ``ARTIFACT_DIR`` inside the package.
    """
    directory = directory or ARTIFACT_DIR
    manifest = read_manifest(directory)
    check_manifest(manifest)
    raw = {name: _read_verified(directory, name, manifest) for name in DATA_FILES}
    clf = _restore_classifier(_load_json(raw["classifier.json"]), _load_npz(raw["classifier.npz"]))
    index = _restore_index(_load_json(raw["semantic.json"]), _load_npz(raw["semantic.npz"]))
    return LoadedArtifacts(classifier=clf, semantic_index=index, manifest=manifest)
