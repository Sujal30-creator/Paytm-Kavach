"""Compare Gemini's reading of the approved synthetic screenshots as PNG and as JPEG (Task 25.2).

Run from ``backend/``:

    uv run python -m scripts.evaluate_image_encodings --dry-run
    uv run python -m scripts.evaluate_image_encodings --live --fixture en_electricity_499 \
        --encoding both
    uv run python -m scripts.evaluate_image_encodings --live --encoding both

The production upload endpoint re-encodes every screenshot as JPEG quality 90, so uploading a PNG
and a JPEG there does not show what Gemini receives in each encoding. This runner is evaluation
only. It reads the committed fixture files listed in ``tests/ai/eval/images/manifest.json`` and
sends each file's own bytes with its own MIME type (``image/png`` or ``image/jpeg``), with no
re-encoding. It reuses the production Gemini provider, prompt files, schema, post-processing,
retry budget and live admission controls through ``AnalysisService.extract_image``. The encoding
is the only variable. Nothing here is reachable from the API.

Nothing is sent to Gemini unless ``--live`` is given. The default is a dry run, which needs no
credentials, reads no ``.env`` file and makes no network call.

Everything is synthetic. Results contain no image bytes, prompts, raw SDK or provider payloads,
credentials or model prose.
"""

import argparse
import asyncio
import hashlib
import json
import os
import re
import statistics
import sys
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from io import BytesIO
from pathlib import Path
from typing import Any

from PIL import Image

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.ai.errors import ProviderError  # noqa: E402
from app.ai.gemini import GeminiProvider, build_gemini_client  # noqa: E402
from app.ai.prompts.loader import load_prompts  # noqa: E402
from app.ai.provider import ImageInput  # noqa: E402
from app.ai.retry import RetryPolicy, RetryRuntime  # noqa: E402
from app.core.config import ConfigurationError, Settings, load_settings  # noqa: E402
from app.core.errors import AppError  # noqa: E402
from app.core.limits import ConcurrencyGuard, LiveAdmission, SlidingWindowRateLimiter  # noqa: E402
from app.repositories.memory import InMemoryRepository  # noqa: E402
from app.schemas.analysis import AmountRole, AnalysisResult, AnalysisStatus, Grounding  # noqa: E402
from app.services.analysis_service import AnalysisService  # noqa: E402
from app.services.image_input import ImageLimits, sniff_format  # noqa: E402

RUNNER_VERSION = 1
RESULT_SCHEMA = "image_encoding_evaluation/1"
IMAGES_DIR = BACKEND / "tests" / "ai" / "eval" / "images"
DEFAULT_OUTPUT = BACKEND / "artifacts" / "evaluations" / "image_encoding_results.json"
REQUIRED_PROMPT_VERSION = "v2"


@dataclass(frozen=True)
class Encoding:
    name: str  # command-line and result name
    manifest_key: str  # key in the manifest "files" and "sha256" objects
    mime: str
    pil_format: str


ENCODINGS = {
    "png": Encoding("png", "png", "image/png", "PNG"),
    "jpeg": Encoding("jpeg", "jpeg_q90", "image/jpeg", "JPEG"),
}

_FILE_NAME = re.compile(r"^[a-z0-9_]{1,60}\.(png|q90\.jpg)$")
_ID = re.compile(r"^[a-z0-9_]{1,60}$")
_SHA = re.compile(r"^[0-9a-f]{64}$")
_STATUSES = {s.value for s in AnalysisStatus}
_ROLES = {r.value for r in AmountRole}
_GROUNDINGS = {g.value for g in Grounding}

# A scenario passes only if every applicable check in these three groups is true.
CORE_CHECKS = (
    "status",
    "requested_amount",
    "requested_currency",
    "amount_currencies",
    "amount_values",
    "amount_roles",
    "amount_pairs",
    "ambiguity",
    "no_invented_amounts",
    "insufficient_input_handling",
)
GROUNDING_CHECKS = ("amounts_not_checkable", "requested_grounding")
LANGUAGE_CHECKS = ("language",)

ERROR_CATEGORIES = {
    "ai_timeout": "timeout",
    "ai_rate_limited": "rate_limited",
    "ai_provider_unavailable": "unavailable",
    "ai_provider_misconfigured": "misconfigured",
    "ai_output_invalid": "output_invalid",
    "ai_input_rejected": "input_rejected",
    "ai_provider_error": "provider_error",
    "rate_limit_exceeded": "admission",
    "service_busy": "admission",
}


class FixtureError(Exception):
    """A fixture or the manifest is missing, corrupted or inconsistent."""


# ---- manifest and fixture integrity ------------------------------------------------------------


@dataclass(frozen=True)
class ManifestEntry:
    id: str
    fixture_id: str
    language: str
    scenario: str
    files: dict[str, str]
    sha256: dict[str, str]
    width: int
    height: int
    expected: dict[str, Any]


@dataclass(frozen=True)
class Manifest:
    entries: tuple[ManifestEntry, ...]
    sha256: str  # digest of manifest.json, recorded so results from other revisions are refused


@dataclass(frozen=True)
class VerifiedFixture:
    entry: ManifestEntry
    encoding: Encoding
    data: bytes = field(repr=False)
    size_bytes: int = 0
    width: int = 0
    height: int = 0
    sha256: str = ""


def _decimal_ok(value: object) -> bool:
    try:
        return isinstance(value, str) and Decimal(value).is_finite()
    except InvalidOperation:
        return False


def validate_entry(raw: object) -> tuple[ManifestEntry | None, list[str]]:
    """Check one manifest entry's structure. Returns the entry and any problems found."""
    problems: list[str] = []
    if not isinstance(raw, dict):
        return None, ["entry is not an object"]
    entry_id = raw.get("id")
    label = entry_id if isinstance(entry_id, str) else "<unnamed>"

    def bad(message: str) -> None:
        problems.append(f"{label}: {message}")

    if not isinstance(entry_id, str) or not _ID.match(entry_id):
        bad("id is missing or not a plain identifier")
    fixture_id = raw.get("fixture_id")
    if not isinstance(fixture_id, str) or not _ID.match(fixture_id):
        bad("fixture_id is missing or not a plain identifier")
    for key in ("language", "scenario"):
        if not isinstance(raw.get(key), str) or not raw[key]:
            bad(f"{key} is missing")
    files, shas = raw.get("files"), raw.get("sha256")
    for enc in ENCODINGS.values():
        name = files.get(enc.manifest_key) if isinstance(files, dict) else None
        if not isinstance(name, str) or not _FILE_NAME.match(name):
            bad(f"files.{enc.manifest_key} is missing or not a plain approved file name")
        elif isinstance(entry_id, str):
            suffix = ".png" if enc.pil_format == "PNG" else ".q90.jpg"
            if name != f"{entry_id}{suffix}":
                bad(f"files.{enc.manifest_key} does not follow the <id>{suffix} naming")
        digest = shas.get(enc.manifest_key) if isinstance(shas, dict) else None
        if not isinstance(digest, str) or not _SHA.match(digest):
            bad(f"sha256.{enc.manifest_key} is missing or malformed")
    dims = raw.get("dimensions")
    width = dims.get("width") if isinstance(dims, dict) else None
    height = dims.get("height") if isinstance(dims, dict) else None
    if not (isinstance(width, int) and isinstance(height, int) and width > 0 and height > 0):
        bad("dimensions.width and dimensions.height are missing")
    expected = raw.get("expected")
    if not isinstance(expected, dict):
        bad("expected is missing")
    else:
        if expected.get("status") not in _STATUSES:
            bad("expected.status is missing or unknown")
        requested = expected.get("requested_amount", "<missing>")
        if requested is not None and not _decimal_ok(requested):
            bad("expected.requested_amount must be a decimal string or null")
        amounts = expected.get("amounts")
        if not isinstance(amounts, list) or not all(
            isinstance(a, list) and len(a) == 2 and _decimal_ok(a[0]) and a[1] in _ROLES
            for a in amounts
        ):
            bad("expected.amounts must be a list of [decimal string, role]")
        if not isinstance(expected.get("amount_ambiguity"), bool):
            bad("expected.amount_ambiguity must be a boolean")
        grounding = expected.get("requested_amount_grounding", "<missing>")
        if grounding is not None and grounding not in _GROUNDINGS:
            bad("expected.requested_amount_grounding is missing or unknown")
        currency = expected.get("currency", "<missing>")
        if currency not in (None, "INR", "other"):
            bad("expected.currency must be INR, other or null")
        if isinstance(amounts, list) and bool(amounts) != (currency is not None):
            bad("expected.currency must be set exactly when expected amounts exist")
    if problems:
        return None, problems
    assert isinstance(files, dict) and isinstance(shas, dict) and isinstance(expected, dict)
    assert isinstance(width, int) and isinstance(height, int)
    return (
        ManifestEntry(
            id=raw["id"],
            fixture_id=raw["fixture_id"],
            language=raw["language"],
            scenario=raw["scenario"],
            files=dict(files),
            sha256=dict(shas),
            width=width,
            height=height,
            expected=dict(expected),
        ),
        [],
    )


def load_manifest(images_dir: Path = IMAGES_DIR) -> Manifest:
    """Load and validate the manifest. Raises ``FixtureError`` listing every problem."""
    path = images_dir / "manifest.json"
    try:
        raw_bytes = path.read_bytes()
        document = json.loads(raw_bytes)
    except (OSError, ValueError) as exc:
        raise FixtureError(f"the manifest cannot be read: {type(exc).__name__}") from None
    items = document.get("images") if isinstance(document, dict) else None
    if not isinstance(items, list) or not items:
        raise FixtureError("the manifest has no 'images' list")
    entries: list[ManifestEntry] = []
    problems: list[str] = []
    for item in items:
        entry, found = validate_entry(item)
        problems.extend(found)
        if entry:
            entries.append(entry)
    ids = [e.id for e in entries]
    if len(set(ids)) != len(ids):
        problems.append("duplicate scenario ids in the manifest")
    if problems:
        raise FixtureError("; ".join(problems))
    return Manifest(entries=tuple(entries), sha256=hashlib.sha256(raw_bytes).hexdigest())


def verify_fixture(
    entry: ManifestEntry, encoding: Encoding, limits: ImageLimits, images_dir: Path = IMAGES_DIR
) -> VerifiedFixture:
    """Read one approved fixture and check it against the manifest. Raises ``FixtureError``.

    Only the file the manifest names for this scenario and encoding is read. The bytes are
    returned unchanged: they are never decoded and re-saved.
    """
    name = entry.files[encoding.manifest_key]
    where = f"{entry.id}/{encoding.name}"
    base = images_dir.resolve()
    path = images_dir / name
    if path.is_symlink() or path.resolve().parent != base:
        raise FixtureError(f"{where}: the file is not directly inside the approved image folder")
    try:
        data = path.read_bytes()
    except OSError:
        raise FixtureError(f"{where}: the fixture file is missing or unreadable") from None
    if not data:
        raise FixtureError(f"{where}: the fixture file is empty")
    if len(data) > limits.max_bytes:
        raise FixtureError(f"{where}: the file exceeds the configured MAX_IMAGE_BYTES")
    digest = hashlib.sha256(data).hexdigest()
    if digest != entry.sha256[encoding.manifest_key]:
        raise FixtureError(f"{where}: SHA-256 does not match the manifest (changed or corrupted)")
    detected = sniff_format(data)
    if detected != encoding.pil_format:
        raise FixtureError(
            f"{where}: content is {detected or 'not an image'}, not a real {encoding.pil_format}"
        )
    try:
        with Image.open(BytesIO(data), formats=[encoding.pil_format]) as image:
            width, height = image.size
            if getattr(image, "is_animated", False):
                raise FixtureError(f"{where}: the image is animated")
            image.load()
    except FixtureError:
        raise
    except Exception:
        raise FixtureError(f"{where}: the image cannot be decoded") from None
    if (width, height) != (entry.width, entry.height):
        raise FixtureError(
            f"{where}: dimensions {width}x{height} differ from the manifest "
            f"{entry.width}x{entry.height}"
        )
    if width > limits.max_width or height > limits.max_height or width * height > limits.max_pixels:
        raise FixtureError(f"{where}: dimensions exceed the configured image limits")
    return VerifiedFixture(entry, encoding, data, len(data), width, height, digest)


@dataclass(frozen=True)
class Case:
    entry: ManifestEntry
    encoding: Encoding

    @property
    def key(self) -> str:
        return f"{self.entry.id}:{self.encoding.name}"


def select_cases(manifest: Manifest, fixtures: list[str] | None, encoding: str) -> list[Case]:
    """Choose the cases to run. Fixtures are matched by scenario id or fixture id."""
    entries = list(manifest.entries)
    if fixtures:
        wanted = set(fixtures)
        known = {e.id for e in entries} | {e.fixture_id for e in entries}
        unknown = sorted(wanted - known)
        if unknown:
            raise FixtureError(f"unknown fixture id(s): {', '.join(unknown)}")
        entries = [e for e in entries if e.id in wanted or e.fixture_id in wanted]
    names = ["png", "jpeg"] if encoding == "both" else [encoding]
    return [Case(e, ENCODINGS[n]) for e in entries for n in names]


# ---- correctness comparison --------------------------------------------------------------------


def _money_counter(pairs: list[tuple[Decimal, str]], index: int | None) -> Counter:
    if index is None:
        return Counter(pairs)
    return Counter(p[index] for p in pairs)


def extract_facts(status: AnalysisStatus, result: AnalysisResult) -> dict[str, Any]:
    """The comparable, non-sensitive facts of one analysis. No prose, quotes or recipients."""
    return {
        "status": status.value,
        "language": result.detected_language.value,
        "requested_amount": None
        if result.requested_amount is None
        else str(result.requested_amount.amount),
        "requested_currency": None
        if result.requested_amount is None or result.requested_amount.currency is None
        else result.requested_amount.currency.value,
        "requested_amount_grounding": None
        if result.requested_amount_grounding is None
        else result.requested_amount_grounding.value,
        "amount_ambiguity": result.amount_ambiguity,
        "amounts": [
            {
                "amount": str(a.amount),
                "currency": None if a.currency is None else a.currency.value,
                "role": a.role.value,
                "grounding": a.grounding.value,
            }
            for a in result.amounts
        ],
    }


def compare(entry: ManifestEntry, facts: dict[str, Any]) -> dict[str, bool | None]:
    """Compare facts with the manifest. ``True``/``False`` are results, ``None`` is not applicable.

    Amounts are compared as ``Decimal``. Roles are compared as multisets, so order does not
    matter and duplicate obligations still have to appear the right number of times. An expected
    ``null`` is a real expectation: it passes only when the actual value is also ``null``.
    """
    expected = entry.expected
    exp_requested = expected["requested_amount"]
    act_requested = facts["requested_amount"]
    expected_pairs = [(Decimal(v), role) for v, role in expected["amounts"]]
    actual_pairs = [(Decimal(a["amount"]), a["role"]) for a in facts["amounts"]]
    expected_currency = expected["currency"]

    if exp_requested is None:
        requested_ok = act_requested is None
    else:
        requested_ok = act_requested is not None and Decimal(act_requested) == Decimal(
            exp_requested
        )

    checks: dict[str, bool | None] = {
        "status": facts["status"] == expected["status"],
        "requested_amount": requested_ok,
        "requested_currency": None
        if exp_requested is None
        else facts["requested_currency"] == expected_currency,
        "amount_currencies": None
        if not expected_pairs
        else bool(facts["amounts"])
        and all(a["currency"] == expected_currency for a in facts["amounts"]),
        "amount_values": _money_counter(actual_pairs, 0) == _money_counter(expected_pairs, 0),
        "amount_roles": _money_counter(actual_pairs, 1) == _money_counter(expected_pairs, 1),
        "amount_pairs": _money_counter(actual_pairs, None) == _money_counter(expected_pairs, None),
        "ambiguity": facts["amount_ambiguity"] is expected["amount_ambiguity"],
        "no_invented_amounts": None
        if expected_pairs
        else not actual_pairs and act_requested is None,
        "insufficient_input_handling": None
        if expected["status"] != "insufficient_input"
        else facts["status"] == "insufficient_input" and not actual_pairs,
        "amounts_not_checkable": all(a["grounding"] == "not_checkable" for a in facts["amounts"]),
        "requested_grounding": facts["requested_amount_grounding"]
        == expected["requested_amount_grounding"],
        "language": None
        if expected["status"] != "completed"
        else facts["language"] == entry.language,
    }
    return checks


def group_passed(checks: dict[str, bool | None], names: tuple[str, ...]) -> bool:
    return all(checks[n] is not False for n in names)


def classify(checks: dict[str, bool | None]) -> dict[str, bool]:
    core = group_passed(checks, CORE_CHECKS)
    grounding = group_passed(checks, GROUNDING_CHECKS)
    language = group_passed(checks, LANGUAGE_CHECKS)
    return {
        "core_financial": core,
        "grounding": grounding,
        "language": language,
        "scenario": core and grounding and language,
    }


# ---- evaluation-only usage recording around the SDK client --------------------------------------


@dataclass
class UsageRecorder:
    """Counts SDK calls (provider attempts), their latency and any token usage reported."""

    calls: int = 0
    provider_seconds: float = 0.0
    input_tokens: int | None = None
    output_tokens: int | None = None
    monotonic: Callable[[], float] = time.monotonic

    def reset(self) -> None:
        self.calls = 0
        self.provider_seconds = 0.0
        self.input_tokens = None
        self.output_tokens = None

    def add_usage(self, usage: object) -> None:
        for source, target in (
            ("prompt_token_count", "input_tokens"),
            ("candidates_token_count", "output_tokens"),
        ):
            value = getattr(usage, source, None)
            if isinstance(value, int) and not isinstance(value, bool):
                setattr(self, target, (getattr(self, target) or 0) + value)


class _RecordingModels:
    def __init__(self, models: Any, recorder: UsageRecorder) -> None:
        self._models = models
        self._recorder = recorder

    async def generate_content(self, **kwargs: Any) -> Any:
        recorder = self._recorder
        recorder.calls += 1
        started = recorder.monotonic()
        try:
            response = await self._models.generate_content(**kwargs)
        finally:
            recorder.provider_seconds += recorder.monotonic() - started
        recorder.add_usage(getattr(response, "usage_metadata", None))
        return response


class _RecordingAio:
    def __init__(self, aio: Any, recorder: UsageRecorder) -> None:
        self._aio = aio
        self.models = _RecordingModels(aio.models, recorder)

    async def aclose(self) -> None:
        await self._aio.aclose()


class RecordingClient:
    """Wraps the SDK client so the evaluation can observe attempts and token counts."""

    def __init__(self, client: Any, recorder: UsageRecorder) -> None:
        self.aio = _RecordingAio(client.aio, recorder)


# ---- one evaluation case -----------------------------------------------------------------------


def error_info(exc: BaseException) -> tuple[str, str]:
    """(category, error code) for a failure. Only registry codes are kept, never messages."""
    if isinstance(exc, ProviderError):
        code = exc.app_code
    elif isinstance(exc, AppError):
        code = exc.code
    else:
        return "unexpected", type(exc).__name__
    return ERROR_CATEGORIES.get(code, "provider_error"), code


@dataclass
class RunContext:
    settings: Settings
    service: AnalysisService
    recorder: UsageRecorder
    provider_name: str
    model: str | None
    monotonic: Callable[[], float] = time.monotonic


def base_record(ctx: RunContext, fixture: VerifiedFixture) -> dict[str, Any]:
    entry = fixture.entry
    return {
        "case": f"{entry.id}:{fixture.encoding.name}",
        "fixture": entry.id,
        "encoding": fixture.encoding.name,
        "mime_type": fixture.encoding.mime,
        "size_bytes": fixture.size_bytes,
        "width": fixture.width,
        "height": fixture.height,
        "fixture_sha256": fixture.sha256,
        "provider": ctx.provider_name,
        "model": ctx.model,
        "prompt_version": ctx.settings.prompt_version,
        "expected": {
            "status": entry.expected["status"],
            "requested_amount": entry.expected["requested_amount"],
            "currency": entry.expected["currency"],
            "amount_ambiguity": entry.expected["amount_ambiguity"],
            "amounts": entry.expected["amounts"],
            "language": entry.language if entry.expected["status"] == "completed" else None,
        },
    }


async def evaluate_case(ctx: RunContext, fixture: VerifiedFixture) -> dict[str, Any]:
    """Run one fixture and encoding through the production extraction path and score it."""
    record = base_record(ctx, fixture)
    image = ImageInput(
        data=fixture.data,
        mime_type=fixture.encoding.mime,
        width=fixture.width,
        height=fixture.height,
        source_sha256=fixture.sha256,
        prompt_version=ctx.settings.prompt_version,
    )
    ctx.recorder.reset()
    started = ctx.monotonic()
    facts: dict[str, Any] | None = None
    failure: BaseException | None = None
    try:
        result, status = await ctx.service.extract_image(image)
        facts = extract_facts(status, result)
    except (asyncio.CancelledError, KeyboardInterrupt):
        raise
    except Exception as exc:  # recorded by category and code only
        failure = exc
    elapsed = ctx.monotonic() - started
    record["timing"] = {
        "total_elapsed_seconds": round(elapsed, 3),
        "provider_latency_seconds": round(ctx.recorder.provider_seconds, 3),
    }
    record["provider_attempts"] = ctx.recorder.calls
    record["tokens"] = {
        "input": ctx.recorder.input_tokens,
        "output": ctx.recorder.output_tokens,
    }
    if failure is not None:
        category, code = error_info(failure)
        record.update(
            result="provider_failure",
            error={"category": category, "code": code},
            structured_output_valid=False if category == "output_invalid" else None,
            actual=None,
            checks=None,
            groups=None,
        )
        return record
    assert facts is not None
    checks = compare(fixture.entry, facts)
    groups = classify(checks)
    record.update(
        result="passed" if groups["scenario"] else "failed",
        error=None,
        structured_output_valid=True,
        actual={
            "status": facts["status"],
            "requested_amount": facts["requested_amount"],
            "requested_currency": facts["requested_currency"],
            "requested_amount_grounding": facts["requested_amount_grounding"],
            "amount_ambiguity": facts["amount_ambiguity"],
            "language": facts["language"],
            "amounts": facts["amounts"],
            "roles": sorted(a["role"] for a in facts["amounts"]),
        },
        checks=checks,
        groups=groups,
    )
    return record


# ---- results file ------------------------------------------------------------------------------


FORBIDDEN_FRAGMENTS = ("AIza", "iVBORw0KGgo", "/9j/4AAQ", "base64,", "data:image", "BEGIN PRIVATE")


def assert_sanitised(text: str, secrets: tuple[str, ...] = ()) -> None:
    """Refuse to write a results file that contains anything that looks like a secret or image."""
    for fragment in FORBIDDEN_FRAGMENTS:
        if fragment in text:
            raise RuntimeError("the results contain forbidden content and were not written")
    for secret in secrets:
        if secret and secret in text:
            raise RuntimeError("the results contain forbidden content and were not written")


def write_results(path: Path, document: dict[str, Any], secrets: tuple[str, ...] = ()) -> None:
    """Write the results atomically, so an interrupted run never leaves a half-written file."""
    text = json.dumps(document, ensure_ascii=False, indent=2) + "\n"
    assert_sanitised(text, secrets)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, path)


def run_identity(settings: Settings, manifest: Manifest, limits: ImageLimits) -> dict[str, Any]:
    return {
        "runner_version": RUNNER_VERSION,
        "provider": settings.ai_provider,
        "model": settings.gemini_model,
        "prompt_version": settings.prompt_version,
        "manifest_sha256": manifest.sha256,
        "max_retries": settings.ai_max_retries,
        "attempt_timeout_seconds": settings.ai_attempt_timeout_seconds,
        "request_timeout_seconds": settings.ai_request_timeout_seconds,
        "temperature": settings.gemini_temperature,
        "image_limits": {
            "max_bytes": limits.max_bytes,
            "max_width": limits.max_width,
            "max_height": limits.max_height,
            "max_pixels": limits.max_pixels,
        },
    }


IDENTITY_KEYS = ("runner_version", "provider", "model", "prompt_version", "manifest_sha256")


def load_previous(path: Path, identity: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Load earlier results for ``--resume``. Refuses a file from a different model or prompt."""
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
        run, results = document["run"], document["results"]
    except (OSError, ValueError, KeyError, TypeError):
        raise FixtureError(
            "the existing results file cannot be read as evaluation results"
        ) from None
    if document.get("schema") != RESULT_SCHEMA:
        raise FixtureError("the existing results file has a different schema")
    mismatched = [k for k in IDENTITY_KEYS if run.get(k) != identity.get(k)]
    if mismatched:
        raise FixtureError(
            "the existing results come from a different run configuration "
            f"({', '.join(mismatched)}). Use another --output file instead of mixing them."
        )
    return {r["case"]: r for r in results}


# ---- the run -----------------------------------------------------------------------------------


@dataclass
class RunOutcome:
    document: dict[str, Any]
    aborted_reason: str | None = None


async def run_cases(
    ctx: RunContext,
    fixtures: list[VerifiedFixture],
    *,
    identity: dict[str, Any],
    output: Path,
    previous: dict[str, dict[str, Any]],
    log: Callable[[str], None],
    secrets: tuple[str, ...] = (),
) -> RunOutcome:
    """Run the cases one after another and save the results file after every case."""
    started_at = datetime.now(UTC).isoformat()
    results: dict[str, dict[str, Any]] = dict(previous)
    order = [f"{f.entry.id}:{f.encoding.name}" for f in fixtures]
    aborted: str | None = None

    def document(complete: bool) -> dict[str, Any]:
        return {
            "schema": RESULT_SCHEMA,
            "run": {
                **identity,
                "started_at": started_at,
                "updated_at": datetime.now(UTC).isoformat(),
                "planned_cases": order,
                "complete": complete,
            },
            "results": list(results.values()),
        }

    def save(complete: bool) -> None:
        write_results(output, document(complete), secrets)

    def finished(key: str) -> bool:
        return key in results and results[key]["result"] != "provider_failure"

    try:
        for index, fixture in enumerate(fixtures, start=1):
            key = f"{fixture.entry.id}:{fixture.encoding.name}"
            if finished(key):
                if results[key].get("fixture_sha256") != fixture.sha256:
                    raise FixtureError(f"{key}: the fixture changed since the earlier result")
                log(f"[{index}/{len(fixtures)}] {key}: reused earlier result (no request sent)")
                continue
            log(
                f"[{index}/{len(fixtures)}] {key}: sending {fixture.size_bytes} bytes "
                f"as {fixture.encoding.mime} ..."
            )
            record = await evaluate_case(ctx, fixture)
            results[key] = record
            save(False)
            log(
                f"    {record['result']} in {record['timing']['total_elapsed_seconds']}s "
                f"({record['provider_attempts']} attempt(s))"
            )
            if record["result"] == "provider_failure" and (
                record["error"]["category"] == "misconfigured"
            ):
                aborted = "the provider reported a configuration problem (key or model)"
                break
    finally:
        done = all(finished(k) for k in order)
        if results:
            save(done and aborted is None)
    return RunOutcome(document(all(finished(k) for k in order) and aborted is None), aborted)


# ---- summary -----------------------------------------------------------------------------------


def _stats(values: list[float]) -> str:
    if not values:
        return "n/a"
    return (
        f"mean {statistics.mean(values):.2f}s  median {statistics.median(values):.2f}s  "
        f"min {min(values):.2f}s  max {max(values):.2f}s"
    )


def _rate(results: list[dict[str, Any]], names: tuple[str, ...]) -> str:
    applicable = [
        r for r in results if r["checks"] and any(r["checks"][n] is not None for n in names)
    ]
    if not applicable:
        return "n/a"
    good = sum(1 for r in applicable if all(r["checks"][n] is not False for n in names))
    return f"{good}/{len(applicable)}"


def summarise(document: dict[str, Any], cases: list[Case], sizes: dict[str, int]) -> str:
    """A readable summary of the planned cases found in ``document``."""
    by_key = {r["case"]: r for r in document["results"]}
    run = document["run"]
    lines = [
        "",
        "Image encoding evaluation",
        f"  provider={run['provider']}  model={run['model']}  "
        f"prompt_version={run['prompt_version']}",
        "  Scenario passes only when core financial, grounding and language checks all hold.",
    ]
    for name in dict.fromkeys(c.encoding.name for c in cases):
        planned = [c for c in cases if c.encoding.name == name]
        got = [by_key[c.key] for c in planned if c.key in by_key]
        done = [r for r in got if r["result"] != "provider_failure"]
        failures = [r for r in got if r["result"] == "provider_failure"]
        payload = [sizes[c.key] for c in planned]
        lines += [
            "",
            f"[{name.upper()}]  ({ENCODINGS[name].mime})",
            f"  attempted {len(got)}  completed {len(done)}  "
            f"passed {sum(r['result'] == 'passed' for r in done)}  "
            f"failed {sum(r['result'] == 'failed' for r in done)}  "
            f"provider failures {len(failures)}  skipped {len(planned) - len(got)}",
            f"  requested amount correct : {_rate(done, ('requested_amount',))}",
            f"  monetary roles correct   : {_rate(done, ('amount_roles',))}",
            f"  amounts (value+role)     : {_rate(done, ('amount_pairs',))}",
            f"  ambiguity correct        : {_rate(done, ('ambiguity',))}",
            f"  grounding invariants     : {_rate(done, GROUNDING_CHECKS)}",
            f"  language recognised      : {_rate(done, LANGUAGE_CHECKS)}",
            "  total duration           : "
            + _stats([r["timing"]["total_elapsed_seconds"] for r in got]),
            f"  provider latency         : "
            f"{_stats([r['timing']['provider_latency_seconds'] for r in got])}",
            f"  mean payload             : {statistics.mean(payload):.0f} bytes"
            if payload
            else "  mean payload             : n/a",
            f"  retries observed         : {sum(max(r['provider_attempts'] - 1, 0) for r in got)}",
        ]
        tokens = [r["tokens"] for r in got if r["tokens"]["input"] is not None]
        if tokens:
            lines.append(
                f"  tokens (reported)        : input {sum(t['input'] for t in tokens)}  "
                f"output {sum(t['output'] or 0 for t in tokens)}  over {len(tokens)} case(s)"
            )
        else:
            lines.append("  tokens (reported)        : not reported by the SDK")
        for r in failures:
            lines.append(f"  provider failure         : {r['fixture']} -> {r['error']['category']}")
    lines += ["", "By fixture (result, seconds, bytes):"]
    header = f"  {'fixture':<24}{'PNG':<22}{'JPEG':<22}note"
    lines.append(header)
    for fixture in dict.fromkeys(c.entry.id for c in cases):
        cells, outcomes = [], []
        for name in ("png", "jpeg"):
            case = next(
                (c for c in cases if c.entry.id == fixture and c.encoding.name == name), None
            )
            if case is None:
                cells.append("-")
                continue
            r = by_key.get(case.key)
            if r is None:
                cells.append("skipped")
                continue
            outcomes.append(r["result"])
            cells.append(
                f"{r['result']} {r['timing']['total_elapsed_seconds']:.1f}s "
                f"{r['size_bytes'] // 1024}K"
            )
        note = ""
        if len(outcomes) == 2 and outcomes[0] != outcomes[1]:
            note = "encodings disagree"
        lines.append(
            f"  {fixture:<24}{cells[0]:<22}{cells[1] if len(cells) > 1 else '-':<22}{note}"
        )
    failing = [
        r
        for r in document["results"]
        if r["result"] == "failed" and r["case"] in {c.key for c in cases}
    ]
    if failing:
        lines += ["", "Failed checks:"]
        for r in failing:
            bad = [k for k, v in r["checks"].items() if v is False]
            lines.append(f"  {r['case']}: {', '.join(bad)}")
    return "\n".join(lines)


# ---- dry run -----------------------------------------------------------------------------------


@dataclass
class DryRunReport:
    text: str
    problems: list[str]
    planned: int
    max_attempts: int


def dry_run(
    settings: Settings, manifest: Manifest, cases: list[Case], images_dir: Path = IMAGES_DIR
) -> DryRunReport:
    """Verify every selected fixture and describe the live run. Makes no network call."""
    limits = ImageLimits.from_settings(settings)
    problems: list[str] = []
    rows: list[str] = []
    sizes = {"png": 0, "jpeg": 0}
    counts = {"png": 0, "jpeg": 0}
    for case in cases:
        try:
            v = verify_fixture(case.entry, case.encoding, limits, images_dir)
        except FixtureError as exc:
            problems.append(str(exc))
            rows.append(f"  {case.entry.id:<24}{case.encoding.name:<6}FAILED")
            continue
        sizes[case.encoding.name] += v.size_bytes
        counts[case.encoding.name] += 1
        rows.append(
            f"  {case.entry.id:<24}{case.encoding.name:<6}{case.encoding.mime:<12}"
            f"{v.size_bytes:>8} B  {v.width}x{v.height}  sha256 {v.sha256[:12]}... ok"
        )
    planned = len(cases)
    per_request = 1 + settings.ai_max_retries
    max_attempts = planned * per_request
    scenarios = list(dict.fromkeys(c.entry.id for c in cases))
    lines = [
        "Image encoding evaluation: DRY RUN (no Gemini request is made, no .env file is read)",
        f"  manifest sha256     : {manifest.sha256[:16]}...",
        f"  scenarios selected  : {len(scenarios)} ({', '.join(scenarios)})",
        f"  planned evaluations : {planned}",
        f"  prompt version      : {settings.prompt_version} "
        "(from the process environment; a live run also reads backend/.env)",
        f"  retry budget        : up to {settings.ai_max_retries} retry per request, "
        f"{settings.ai_attempt_timeout_seconds:g}s per attempt, "
        f"{settings.ai_request_timeout_seconds:g}s per request",
        f"  initial requests    : {planned}",
        f"  maximum attempts    : {max_attempts} ({planned} x {per_request})",
        f"  worst-case duration : {planned * settings.ai_request_timeout_seconds:g}s "
        "(every request exhausting its budget)",
        "",
        "Fixtures:",
        *rows,
        "",
    ]
    for name in ("png", "jpeg"):
        if counts[name]:
            lines.append(
                f"  {name.upper()} payload: total {sizes[name]} B, mean "
                f"{sizes[name] // counts[name]} B over {counts[name]} file(s)"
            )
    if settings.ai_rate_limit_per_minute and planned > settings.ai_rate_limit_per_minute:
        lines.append(
            f"  WARNING: {planned} requests exceed AI_RATE_LIMIT_PER_MINUTE="
            f"{settings.ai_rate_limit_per_minute}. Later cases would be turned away by the "
            "application's own limit. Raise it for the run or evaluate in two batches with "
            "--fixture and --resume."
        )
    if problems:
        lines += ["", "PROBLEMS:", *[f"  - {p}" for p in problems]]
    else:
        lines.append("  All selected fixtures verified (SHA-256, real format, dimensions, limits).")
    return DryRunReport("\n".join(lines), problems, planned, max_attempts)


# ---- command line ------------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.evaluate_image_encodings",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="verify fixtures only (the default)")
    mode.add_argument("--live", action="store_true", help="send requests to Gemini (billable)")
    parser.add_argument(
        "--fixture",
        action="append",
        metavar="FIXTURE_ID",
        help="scenario id from manifest.json (repeatable). Default: all",
    )
    parser.add_argument("--encoding", choices=("png", "jpeg", "both"), default="both")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="results JSON path")
    parser.add_argument(
        "--resume",
        action="store_true",
        help="keep completed results in an existing --output file and retry only failed cases",
    )
    parser.add_argument(
        "--allow-any-prompt-version",
        action="store_true",
        help=f"allow a live run with a prompt version other than {REQUIRED_PROMPT_VERSION}",
    )
    return parser


ClientFactory = Callable[[Settings], Any]


def default_client_factory(settings: Settings) -> Any:
    assert settings.gemini_api_key is not None
    return build_gemini_client(settings.gemini_api_key.get_secret_value())


async def live_run(
    settings: Settings,
    manifest: Manifest,
    cases: list[Case],
    args: argparse.Namespace,
    *,
    client_factory: ClientFactory = default_client_factory,
    retry_runtime: RetryRuntime | None = None,
    log: Callable[[str], None] = print,
    images_dir: Path = IMAGES_DIR,
) -> tuple[RunOutcome, dict[str, int]]:
    """Verify, then run the cases sequentially through the production extraction path."""
    if settings.ai_provider != "gemini":
        raise FixtureError("a live evaluation requires AI_PROVIDER=gemini")
    limits = ImageLimits.from_settings(settings)
    fixtures = [verify_fixture(c.entry, c.encoding, limits, images_dir) for c in cases]
    sizes = {c.key: f.size_bytes for c, f in zip(cases, fixtures, strict=True)}
    identity = run_identity(settings, manifest, limits)
    output: Path = args.output
    previous: dict[str, dict[str, Any]] = {}
    if await asyncio.to_thread(output.exists):
        if not args.resume:
            raise FixtureError(
                f"{output} already exists. Use --resume to continue it, or choose another "
                "--output. Existing results are never overwritten."
            )
        previous = load_previous(output, identity)
    prompts = load_prompts(settings.prompt_version)
    recorder = UsageRecorder()
    client = RecordingClient(client_factory(settings), recorder)
    provider = GeminiProvider(
        client,
        model=settings.gemini_model or "",
        prompts=prompts,
        temperature=settings.gemini_temperature,
    )
    try:
        admission = LiveAdmission(
            SlidingWindowRateLimiter(settings.ai_rate_limit_per_minute),
            ConcurrencyGuard(settings.ai_max_concurrency),
        )
        service = AnalysisService(
            provider=provider,
            repository=InMemoryRepository(max_records=1),
            settings=settings,
            clock=lambda: datetime.now(UTC),
            admission=admission,
            retry_policy=RetryPolicy.from_settings(settings),
            retry_runtime=retry_runtime,
        )
        ctx = RunContext(settings, service, recorder, provider.name, provider.model)
        secret = settings.gemini_api_key.get_secret_value() if settings.gemini_api_key else ""
        outcome = await run_cases(
            ctx,
            fixtures,
            identity=identity,
            output=output,
            previous=previous,
            log=log,
            secrets=(secret,),
        )
    finally:
        await provider.aclose()  # releases the SDK client exactly once
    return outcome, sizes


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    live = bool(args.live)
    try:
        # A dry run never reads .env, so it loads no credential. A live run uses normal settings.
        settings = (
            load_settings(ai_provider="gemini")
            if live
            else load_settings(_env_file=None, ai_provider="mock")
        )
        manifest = load_manifest()
        cases = select_cases(manifest, args.fixture, args.encoding)
    except (ConfigurationError, FixtureError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if not live:
        report = dry_run(settings, manifest, cases)
        print(report.text)
        return 1 if report.problems else 0

    if settings.prompt_version != REQUIRED_PROMPT_VERSION and not args.allow_any_prompt_version:
        print(
            f"error: the live evaluation is defined for prompt {REQUIRED_PROMPT_VERSION}, but "
            f"PROMPT_VERSION={settings.prompt_version}. "
            f"Set PROMPT_VERSION={REQUIRED_PROMPT_VERSION} "
            "or pass --allow-any-prompt-version.",
            file=sys.stderr,
        )
        return 2
    print(
        f"LIVE evaluation: provider=gemini model={settings.gemini_model} "
        f"prompt_version={settings.prompt_version} requests={len(cases)} "
        f"(max attempts {len(cases) * (1 + settings.ai_max_retries)})"
    )
    try:
        outcome, sizes = asyncio.run(live_run(settings, manifest, cases, args))
    except KeyboardInterrupt:
        print("\ninterrupted: results so far were saved. Re-run with --resume.", file=sys.stderr)
        return 130
    except (FixtureError, ConfigurationError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(summarise(outcome.document, cases, sizes))
    print(f"\nresults written to {args.output}")
    if outcome.aborted_reason:
        print(f"stopped early: {outcome.aborted_reason}", file=sys.stderr)
        return 1
    return 0 if all(r["result"] == "passed" for r in outcome.document["results"]) else 1


if __name__ == "__main__":
    sys.exit(main())
