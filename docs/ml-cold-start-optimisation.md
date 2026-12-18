# Backend cold-start optimisation (Phase 6F.5)

Status: implemented on `fix/ml-cold-start` (base `ac3114e`), verified locally, **not yet deployed**. Every number
below marked *MacBook* was measured on a development laptop, not on Render. The Render figures are the ones observed
in the production logs before this change. The effect on Render must be measured after the next deploy (see
"Verifying on Render").

## 1. Evidence and root cause

### Render production logs (before)

| Event (UTC) | Time | Since start |
|---|---|---|
| Backend execution started | 16:29:30 | 0 s |
| Application startup began (`app.startup`) | 16:29:53 | 23 s |
| `ml.warmup_completed`, `duration_ms: 108400` | 16:31:41 | 131.2 s |
| Backend ready | 16:31:41 | 131.2 s |

The previous deployment logged a warm-up of 70.2 s. After startup, readiness answered in about 2 ms. The Free
service shuts down after 15 minutes without traffic, so the next visitor waited for all of this again.

### What runs at startup (before)

1. `uv run --no-sync` starts Python and Uvicorn imports `app.main:create_app`. The import chain loads FastAPI,
   Pydantic, SQLAlchemy and, through `app.ml.anomaly_detector`, `sklearn.ensemble` (which loads SciPy and most of
   scikit-learn). On a fresh instance every imported module is also **compiled to bytecode**: `uv sync` does not
   compile bytecode by default, and bytecode written while the service runs is not part of the build.
2. The lifespan logs `app.startup`, then `warm_up_local_models()` runs in a worker thread:
   - loads and validates `app/ml/data/scam_dataset.json` (338 records);
   - fits two TF-IDF (word + character) + one-vs-rest logistic regression pipelines (10 and 8 labels);
   - fits the semantic index: TF-IDF + TruncatedSVD (36 components) on the pattern references and benign anchors;
   - runs one inference through each.
3. Isolation Forest models are **not** part of startup: they are fitted per synthetic history on first use and
   cached (`FOREST_CACHE_SIZE`). That is unchanged.

### Measured stages (*MacBook*, fresh Python process each run, median of 3)

| Stage | ms |
|---|---|
| `import numpy` | 56 |
| `import scipy.sparse` | 135 |
| scikit-learn modules used (`feature_extraction`, `linear_model`, `decomposition`, `ensemble`, `pipeline`) | 940 |
| remaining application imports (FastAPI, SQLAlchemy, app modules) | 553 |
| dataset load and validation | 2 |
| one TF-IDF feature union fit | 53 |
| classifier training (both pipelines, including TF-IDF) | 210 |
| semantic index build (TF-IDF + SVD) | 63 |
| first inference (classifier + semantic) | 7 |
| peak resident memory | 199 MB |

`python -X importtime -c "import app.main"` attributes 1.41 s of 2.38 s to `sklearn.ensemble`.

Real start command (`uv run --no-sync uvicorn …`, `APP_ENV=production`, mock, memory), process start to the first
readiness 200, *MacBook*:

| Configuration | Ready (median) | ML warm-up | Resident memory |
|---|---|---|---|
| Baseline as deployed: no build-time bytecode, models trained at startup | **4.97 s** (6 runs) | 354 ms | 244 MB |
| Baseline with build-time bytecode only | 2.23 s (2 runs, 2.22 and 2.23) | 345 ms | 215 MB |

### Root cause

Two independent bottlenecks, both on the critical path of every cold start:

1. **Model fitting at startup** (the 108.4 s `ml.warmup_completed`). Nothing in it depends on the customer or on
   time: the same repository data produces the same fitted models on every start. On the MacBook it takes 0.35 s;
   on Render it took 108.4 s, about 300 times longer. A 0.15 CPU share alone explains roughly 7 times. The rest was
   not reproduced here (no Linux container or CPU quota is available on this machine). Plausible contributors are CPU
   quota throttling and numerical thread pools sized to the host's cores competing for that quota during the SVD
   and BLAS work of fitting. The fix does not depend on which of these it is: **no model is fitted at startup any
   more**.
2. **Bytecode compilation at startup** (part of the 23 s before `app.startup`). Measured on the MacBook: 2.7 s of
   the 4.97 s cold start, about eight times the ML warm-up there.

What remains is unavoidable without removing features: importing scikit-learn (needed by the Isolation Forest
anomaly check and to hold the fitted text models) and the web framework.

## 2. Architecture

### Before

```
process start → imports (+ bytecode compilation) → lifespan → fit classifier + fit semantic index → ready
```

### After

```
build:   uv sync --compile-bytecode → scripts/build_ml_artifacts (fit once, write, reload, verify) → compileall app
start:   imports (bytecode already compiled) → lifespan → verify + load artifacts (no fitting) → ready
```

New and changed modules:

| File | Role |
|---|---|
| `app/ml/artifacts.py` | Export, write (atomic), verify and load the fitted state; fingerprints; equivalence checks |
| `app/ml/local_models.py` | One process-wide copy of the two models, the loading policy, thread-safe, loaded at most once |
| `app/ml/warmup.py` | Prepares the models with the policy, runs one inference each, precomputes evidence feature names |
| `app/ml/scam_detector.py`, `app/ml/semantic_matcher.py` | Get their model from `local_models` instead of private training caches. `SemanticPatternIndex.from_fitted` builds an index without fitting. The training code path is unchanged |
| `app/main.py` | Lifespan uses the policy; logs `ml.warmup_completed` with `source`, `policy`, `load_ms`; `ml.artifacts_rejected` / `ml.artifacts_unavailable` with a reason code |
| `app/core/config.py` | `ML_ARTIFACT_POLICY` |
| `scripts/build_ml_artifacts.py` | Build step |

Nothing else changed: same API, schemas, thresholds, labels, preprocessing, training data, anomaly detection,
Gemini integration, CORS and migrations.

## 3. Artifact generation

`uv run --no-sync python -m scripts.build_ml_artifacts` (from `backend/`):

1. Fits the classifier with `train_classifier()` on the dataset's `train` and `validation` records, exactly as the
   runtime did before (the production model has always used both; the held-out file is never trained on), and the
   semantic index with the committed pattern library. Same code, hyperparameters, `random_state=42`, threshold 0.40.
2. Writes `app/ml/model_artifacts/` atomically (staging directory, then rename).
3. Loads the files back through the production loader and fails the build (exit 1) unless:
   - the fitted state is identical (every vocabulary, IDF vector, coefficient, intercept, SVD component and
     precomputed embedding);
   - every label probability and embedding is bit-for-bit identical for 582 texts: the whole dataset, every pattern
     reference and benign anchor, every evaluation set in `tests/ai/ml_eval/` and a few edge cases;
   - the full public outputs (labels, strengths, grounded evidence, risk level, recommended action, matched
     patterns, similarities, cues) are identical on the 184 held-out, regression and intent evaluation texts.
     The unit tests compare the full outputs on all 582.

No network, no AI provider, no database, no download. *MacBook*: fitting 0.3 s, the whole script 5.0 s, the full
build command 12.3 s. Two builds produce byte-identical files.

Contents (5,785,064 bytes, about 5.5 MiB):

| File | Contents |
|---|---|
| `manifest.json` | format version, runtime versions, fingerprints, SHA-256 of each file |
| `classifier.json` | label lists, vocabularies in index order, threshold |
| `classifier.npz` | IDF vectors, coefficients, intercepts, classes, iteration counts |
| `semantic.json` | vocabularies, pattern ids |
| `semantic.npz` | IDF vectors, SVD components and spectra, reference and benign embeddings |

The artifacts are **not committed** (`.gitignore`): they are regenerated by every build from the code and data of
that build, so they can never drift from the commit being deployed, and no binary enters the repository.

## 4. Security and integrity policy

- **Non-executable format.** JSON and NumPy `.npz` read with `allow_pickle=False`. No pickle or joblib. The loader
  rebuilds the unfitted scikit-learn objects with the same factory functions that train them and assigns only their
  fitted arrays (using the public `idf_` setter for TF-IDF). A hostile or damaged file can only be rejected. A test
  plants a pickled object with a matching checksum and verifies that it is refused and never executed.
- **Trusted origin.** Files are produced by the deployment build from repository code and data, inside the deployed
  filesystem. They are never committed, downloaded, uploaded or accepted from a request. The directory is a fixed
  path inside the package (`app/ml/model_artifacts`). No setting, header or request field selects another path.
- **Checksums are integrity, not authenticity.** The SHA-256 of every file must match the manifest before anything
  is parsed. This detects truncation or corruption. An attacker able to rewrite both files could also rewrite the
  checksum: authenticity rests on the trusted build and on the non-executable format, not on the checksum.
- **Compatibility.** The manifest must match the process: format version, Python major.minor, and the exact
  scikit-learn, NumPy and SciPy versions.
- **Staleness.** The fingerprints of the training dataset, the pattern library, the canonical model
  hyperparameters, and the implementation files (`classifier.py`, `semantic_matcher.py`, `artifacts.py`) must
  match the files of this build.
- **Validation.** Label lists must equal the code's. Vocabularies must be unique non-empty strings. Every array
  must have the expected dimensionality, dtype and shape relationships, and floats must be finite.
- **No leakage.** Errors carry a reason code and a generic message, never a filesystem path or configuration
  value. No request is served when startup fails. The operator log contains the standard Uvicorn traceback, which
  shows source-file locations only.

Reason codes: `missing`, `invalid_manifest`, `incompatible_format`, `incompatible_versions`, `stale_dataset`,
`stale_pattern_library`, `stale_model_config`, `stale_implementation`, `checksum_mismatch`, `invalid_json`,
`invalid_arrays`, `trained_in_required_mode`.

## 5. Loading policy and failure behaviour

`ML_ARTIFACT_POLICY` (unset: `required` when `APP_ENV=production`, otherwise `auto`):

| Policy | Valid artifacts | Missing or invalid artifacts |
|---|---|---|
| `required` (production) | loaded, nothing fitted | **startup stops** with `ml.artifacts_unavailable` (reason code), exit status 3. No training, no request served |
| `auto` (local, test, staging) | loaded | models fitted in-process; `ml.artifacts_rejected` (reason) is logged when artifacts existed but were unusable |
| `train` (evaluation, rollback) | ignored | fitted in-process at startup, as before 6F.5 |

- With `required` the models are always prepared at startup, even if `ML_WARMUP_ON_STARTUP=false`, so a missing
  artifact can never move training or a failure to a customer request.
- On Render, a deploy that fails to start fails its health check and **the previous deploy keeps serving**. A
  failed ML check is never reported as clear: either the models are loaded, or the service does not start.
- Models are loaded once per process under a lock and only read afterwards. Concurrent requests share one copy.
- Local development and the test suite need no manual step. Without artifacts, `auto` trains as before (0.3 s on
  the MacBook). After `python -m scripts.build_ml_artifacts` they are loaded. Editing one of the fingerprinted files
  makes them stale, and `auto` falls back to training with a warning.

## 6. Thread settings

`render.yaml` sets `OPENBLAS_NUM_THREADS`, `OMP_NUM_THREADS`, `MKL_NUM_THREADS` and `NUMEXPR_NUM_THREADS` to `1`.

Justification from the implementation:
- the instance has 0.15 CPU and one worker;
- local ML calls are already limited to `ML_MAX_CONCURRENCY` worker threads;
- the classifiers use liblinear (single-threaded) with `n_jobs=1`;
- the remaining numerical work at runtime (SVD projection of one short text, embedding dot products, Isolation
  Forest on a few dozen synthetic transactions) is far too small to gain from parallel BLAS.

Library defaults size thread pools to the host's cores, not to the CPU quota. *MacBook* measurement: no difference
(1.94 s vs 1.93 s ready). macOS NumPy uses Accelerate, not OpenBLAS, so this machine cannot show the Linux effect.
The setting is a low-risk precaution, not a measured Render improvement.

## 7. Performance (*MacBook*)

Apple Silicon laptop, 10 cores, Python 3.11.17, scikit-learn 1.9.1, NumPy 2.4.6. Clean copies made with
`git archive ac3114e` (baseline) and from the working tree (optimised), each built with its own Render build
command. Before every start, all bytecode not produced by the build was deleted, emulating a fresh instance. The
first start after creating a copy is an OS file-cache outlier (5.9–10 s for both) and is excluded from the medians.

| Measurement | Before | After |
|---|---|---|
| Process start → readiness 200, median | **4.97 s** (6 runs) | **1.93 s** (5 runs) |
| ML warm-up (`ml.warmup_completed`) | 354 ms (training) | 116 ms (31 ms load + warm-up inferences) |
| Model preparation alone, fresh process | 282 ms training | 48 ms loading (3 runs) |
| Resident memory when ready | 244 MB | 211 MB |
| Resident memory after first requests | 247 MB | 213 MB |
| First `/analysis/semantic-match` | 38 ms | 20 ms |
| First `/analysis/text` (mock) | 10 ms | 10 ms |
| First `/payments/anomaly` (Isolation Forest fit, unchanged) | 83 ms | 84 ms |
| Second anomaly / second semantic match | 6 / 9 ms | 6 / 9 ms |
| 24 concurrent ML requests | all 200, identical to sequential, 183 ms wall | all 200, identical to sequential, 182 ms wall |
| Artifact build (script / whole build command) | – | 5.0 s / 12.3 s |
| Artifact size | – | 5.5 MiB |

Attribution: build-time bytecode alone gives 2.23 s, and artifacts alone give 4.72 s.

Crude CPU-constrained approximation (`taskpolicy -c background`: efficiency cores at background priority; **not** a
0.15 CPU quota), 3 runs each: ready 8.22 s before vs 3.18 s after, ML warm-up 559 ms vs 274 ms.

**Render.** Not measured. Training contributed 108.4 s of the observed 131.2 s and is now removed. The import phase
(23 s before) should shrink by the bytecode compilation it no longer does. A projection from MacBook ratios is not
reliable given the 300× anomaly, so none is claimed.

## 8. Equivalence results

- Original code (`ac3114e`, trained at runtime) vs new code (loading artifacts): byte-identical `detect()` and
  `match_semantic_patterns()` outputs for all 582 texts (English, Hindi, Hinglish; scams and legitimate messages;
  dataset, held-out, regression and pattern sets).
- `scripts/evaluate_ml_models.py`: identical report before and after (validation, held-out, held-out B,
  regression, Features 2–5), timing fields excluded.
- `tests/unit/test_ml_artifacts.py` (45 tests): bit-for-bit probabilities and embeddings, full outputs, unchanged
  held-out labels and evidence grounding, deterministic rebuild, every integrity failure, every policy, loading
  once across threads, production startup with, without and with damaged artifacts, and the rollback switch.

## 9. Development

```bash
cd backend
uv run pytest                                       # works with or without artifacts
uv run --no-sync python -m scripts.build_ml_artifacts   # optional: build them locally
ML_ARTIFACT_POLICY=required uv run uvicorn app.main:create_app --factory   # production loading locally
```

Offline evaluation (`scripts/evaluate_ml_models.py`) still trains its train-only model itself. Its production-model
section uses whatever the policy loads, and the results are identical.

## 10. Deployment (Render)

`render.yaml` is updated, but **a manually created service does not read it**. In the Dashboard of
`kavach-api-demo`:

1. **Settings → Build & Deploy → Build Command**:

   ```
   uv sync --locked --no-dev --compile-bytecode && uv run --no-sync python -m scripts.build_ml_artifacts && uv run --no-sync python -m compileall -q app
   ```

2. **Start Command**, unchanged:

   ```
   uv run --no-sync uvicorn app.main:create_app --factory --host 0.0.0.0 --port "$PORT" --workers 1
   ```

3. **Environment**: add `ML_ARTIFACT_POLICY=required`, `OPENBLAS_NUM_THREADS=1`, `OMP_NUM_THREADS=1`,
   `MKL_NUM_THREADS=1`, `NUMEXPR_NUM_THREADS=1`. Keep the existing variables. No secret is needed in mock mode.
   Root Directory stays `backend`.
4. Merge to `main` and deploy (Manual Deploy → Deploy latest commit, or auto-deploy).

What to expect:
- **Build log:** a line `{"event": "ml.artifacts_built", … "equivalent": true …}`.
- **Startup log:** `ml.warmup_completed` with `"source": "artifacts"` and `"policy": "required"`.
- **If the Build Command was not updated:** the start fails with `ml.artifacts_unavailable` / `reason: missing`,
  the deploy is marked failed and the previous deploy keeps serving. Update the Build Command and redeploy.
- **Persistent disk:** not needed. Artifacts are part of the build output.
- **Migration:** not needed for memory mode.
- **Staging or controlled-live service** (`APP_ENV=staging`): the default policy is `auto`. Use the same Build
  Command so it loads the artifacts instead of training.

### Verifying on Render

After a deploy, let the service spin down (15 minutes idle), then open the site and read from the logs:
- process start → `app.startup`;
- `ml.warmup_completed` `duration_ms` and `load_ms`;
- the time to the first `/api/v1/health/ready` 200.

Compare them with the table in section 1.

## 11. Rollback

- **Quick, no code change:** set `ML_ARTIFACT_POLICY=train` in the Dashboard and redeploy or restart. The service
  then trains at startup exactly as before 6F.5 and ignores the artifacts.
- **Previous code:** use Render's rollback to the last deploy built from `ac3114e`. That reuses its own build, so
  the Build Command does not matter for it. To deploy the old commit again from scratch, set the Build Command back
  to `uv sync --locked --no-dev`, because the old code has no `scripts/build_ml_artifacts`.
- The thread variables can stay in either case. They only cap thread pools.

## 12. Remaining limitations

- The Render improvement is unverified until deployed and measured. The cause of the 300× training slowdown on
  Render was not reproduced here.
- Importing scikit-learn (about 1.4 s on the MacBook, a large part of Render's import phase) remains. It is needed
  for the Isolation Forest anomaly check and the loaded text models. Deferring it would move that cost to the first
  customer request.
- The first anomaly check per synthetic profile still fits an Isolation Forest (about 84 ms on the MacBook), as
  designed.
- Bytecode compiled by uv uses timestamps. If a host changed file modification times between build and run, Python
  would recompile at startup: slower, but correct (the previous behaviour).
- A Render Free cold start still includes the platform's own spin-up before Python starts. This change cannot
  shorten that.
- Any edit to a fingerprinted source file requires a rebuild. Deploys rebuild automatically; local `auto` falls back
  to training with a warning.
