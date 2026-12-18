"""Build the static local ML artifacts during the deployment build.

Run from backend/ (after ``uv sync``):

    uv run --no-sync python -m scripts.build_ml_artifacts

It fits the scam classifier (on the dataset's train and validation records, exactly as the
runtime did before) and the semantic pattern index, writes them to ``app/ml/model_artifacts`` in the
non-executable format of ``app.ml.artifacts``, then loads them back and checks, bit for bit,
that they behave exactly like the freshly fitted models on the dataset, the pattern library and
the offline evaluation sets. Any difference fails the build (exit status 1), so a deployment
never ships artifacts that disagree with the code.

No network, no AI provider, no database, no downloads. Held-out and regression sets are only
predicted for the equivalence check; nothing is fitted on them.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.ml.artifacts import (  # noqa: E402
    ARTIFACT_DIR,
    DATA_FILES,
    MANIFEST,
    compare_batch,
    compare_models,
    compare_state,
    equivalence_texts,
    load_artifacts,
    output_check_texts,
    write_artifacts,
)
from app.ml.classifier import train_classifier  # noqa: E402
from app.ml.semantic_matcher import build_index  # noqa: E402


def main() -> int:
    started = time.perf_counter()
    clf = train_classifier()
    index = build_index()
    fitted = time.perf_counter()
    manifest = write_artifacts(clf, index, ARTIFACT_DIR)
    loaded = load_artifacts(ARTIFACT_DIR)
    texts = equivalence_texts()
    pair, restored = (clf, index), (loaded.classifier, loaded.semantic_index)
    # 1. The fitted state is identical; 2. every probability and embedding is identical for
    # every text; 3. the full public outputs are identical on the evaluation and pattern sets
    # (the unit tests compare the full outputs on every text).
    problems = compare_state(pair, restored) + compare_batch(pair, restored, texts)
    problems += compare_models(pair, restored, output_check_texts())
    size = sum((ARTIFACT_DIR / name).stat().st_size for name in (*DATA_FILES, MANIFEST))
    report = {
        "event": "ml.artifacts_built",
        "fit_ms": round((fitted - started) * 1000),
        "total_ms": round((time.perf_counter() - started) * 1000),
        "bytes": size,
        "equivalence_texts": len(texts),
        "equivalent": not problems,
        "runtime": manifest["runtime"],
    }
    print(json.dumps(report))
    if problems:
        for line in problems[:20]:
            print(f"equivalence failure: {line}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
