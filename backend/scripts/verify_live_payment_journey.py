"""Phase 2 live verification runner (Task 16). Separate from the mock-only demo script.

It talks only to a RUNNING local FastAPI application over HTTP. It never contacts Gemini or
PostgreSQL itself, never starts or stops the server, and never reads ``.env``. Everything is
synthetic.

From ``backend/``:

    uv run python -m scripts.verify_live_payment_journey                 # dry run (the default)
    uv run python -m scripts.verify_live_payment_journey --live          # real Gemini + PostgreSQL
    uv run python -m scripts.verify_live_payment_journey --verify-restart  # after a restart

``--live`` sends exactly three analysis requests (electricity text, Hindi screenshot, gas text).
The backend retries a transient provider failure at most once per request under the default
settings, so three requests can cause up to six provider attempts. The runner itself never repeats
a failed analysis.

Exit status: 0 everything passed, 1 a check failed or a scenario was incomplete, 2 the run was
refused (bad target, wrong server mode, existing report, missing file or state).
"""

import argparse
import copy
import hashlib
import json
import os
import sys
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol
from urllib import error, request
from urllib.parse import urlparse

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
from app.ai.mock.provider import load_fixtures  # noqa: E402
from app.schemas.analysis import TextAnalysisRequest  # noqa: E402
from app.schemas.payment import AssessRequest, ConfirmRequest  # noqa: E402

RUNNER_VERSION = "1"
SESSION_HEADER = "X-Demo-Session-Id"
LOOPBACK = {"127.0.0.1", "localhost", "::1"}
# The backend's whole-request AI budget is 45 s by default. 90 s leaves room for the database.
TIMEOUT_SECONDS = 90
IMAGES = BACKEND / "tests" / "ai" / "eval" / "images"
IMAGE = IMAGES / "hi_electricity_1200.png"
MANIFEST = IMAGES / "manifest.json"
ARTIFACTS = BACKEND / "artifacts" / "evaluations"
DEFAULT_OUTPUT = ARTIFACTS / "phase2_live_results.json"
DEFAULT_STATE = ARTIFACTS / ".phase2_live_session.json"
DEFAULT_MODEL = "gemini-3.1-flash-lite"
EXPECTED_PROMPT = "v2"
MAX_ANALYSIS_REQUESTS = 3
MAX_PROVIDER_ATTEMPTS = 6

ELECTRICITY_TEXT = (
    "Your electricity bill of INR 499 is pending. Please complete payment to "
    "sunrise.power@kavachdemo before 20 December."
)
GAS_TEXT = "Your gas bill of INR 799 is due. Please pay nilgiri.gas@kavachdemo before 20 December."
RAW_INPUTS = (ELECTRICITY_TEXT, GAS_TEXT)

EXIT_OK, EXIT_FAILED, EXIT_REFUSED = 0, 1, 2
CATEGORY_ORDER = (
    "configuration",
    "provider_failure",
    "http_error",
    "model_extraction",
    "deterministic_comparison",
    "safety",
    "persistence",
    "session_isolation",
)


class Refused(Exception):
    """The run must not start or continue. Nothing (more) is sent."""


class Unreachable(Exception):
    pass


class MockOutputDetected(Exception):
    """A live run received mock output. Never accepted as evidence."""


# ---- HTTP -------------------------------------------------------------------------------------
@dataclass
class Response:
    status: int
    headers: dict[str, str]
    body: Any


class Http(Protocol):
    def request(
        self,
        method: str,
        path: str,
        *,
        json_body: Any = None,
        file: tuple[str, bytes] | None = None,
        session: str | None = None,
    ) -> Response: ...


class _NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001
        raise Refused("the server answered with a redirect. This runner never follows redirects")


def validate_base_url(url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or parsed.hostname not in LOOPBACK:
        raise Refused("only a loopback address (127.0.0.1, localhost, ::1) is allowed")
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise Refused("the base URL must not hold credentials, a query or a fragment")
    if parsed.path not in ("", "/"):
        raise Refused("the base URL must not hold a path")
    return url.rstrip("/")


class UrllibHttp:
    def __init__(self, base_url: str) -> None:
        self.base = validate_base_url(base_url)
        self.opener = request.build_opener(request.ProxyHandler({}), _NoRedirect)  # no proxies

    def request(self, method, path, *, json_body=None, file=None, session=None) -> Response:
        headers: dict[str, str] = {}
        data = None
        if session:
            headers[SESSION_HEADER] = session
        if file is not None:
            boundary = uuid.uuid4().hex
            name, content = file
            data = (
                (
                    f"--{boundary}\r\n"
                    f'Content-Disposition: form-data; name="file"; filename="{name}"\r\n'
                    "Content-Type: image/png\r\n\r\n"
                ).encode()
                + content
                + f"\r\n--{boundary}--\r\n".encode()
            )
            headers["Content-Type"] = f"multipart/form-data; boundary={boundary}"
        elif json_body is not None:
            data = json.dumps(json_body).encode()
            headers["Content-Type"] = "application/json"
        req = request.Request(self.base + path, data=data, headers=headers, method=method)
        try:
            with self.opener.open(req, timeout=TIMEOUT_SECONDS) as response:  # noqa: S310
                return self._read(response.status, response.headers, response.read())
        except error.HTTPError as exc:
            return self._read(exc.code, exc.headers, exc.read())
        except (error.URLError, TimeoutError, OSError):
            raise Unreachable("the backend did not answer") from None

    @staticmethod
    def _read(status: int, headers, raw: bytes) -> Response:
        try:
            body = json.loads(raw or b"null")
        except ValueError:
            body = None
        return Response(status, {k.lower(): v for k, v in headers.items()}, body)


# ---- helpers ---------------------------------------------------------------------------------
def strip_request_specific(body: Any) -> Any:
    """A copy without the fields that legitimately differ between two reads of one record."""
    clean = copy.deepcopy(body)
    if isinstance(clean, dict) and isinstance(clean.get("meta"), dict):
        clean["meta"].pop("request_id", None)
    return clean


def digest(body: Any) -> str:
    canonical = json.dumps(strip_request_specific(body), sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def is_uuid(value: Any) -> bool:
    try:
        return isinstance(value, str) and str(uuid.UUID(value)) == value.lower()
    except ValueError:
        return False


def get(body: Any, *path: str, default: Any = None) -> Any:
    for key in path:
        if not isinstance(body, dict) or key not in body:
            return default
        body = body[key]
    return body


def error_code(body: Any) -> str | None:
    return get(body, "error", "code")


@dataclass
class Result:
    name: str
    status: str = "not_run"  # pass, fail, incomplete, not_run
    category: str | None = None
    checks: list[dict[str, Any]] = field(default_factory=list)
    expected: dict[str, Any] = field(default_factory=dict)
    observed: dict[str, Any] = field(default_factory=dict)
    http_statuses: list[int] = field(default_factory=list)
    durations_ms: dict[str, int] = field(default_factory=dict)
    error: dict[str, Any] | None = None
    notes: list[str] = field(default_factory=list)

    def check(self, category: str, label: str, ok: bool) -> bool:
        self.checks.append({"category": category, "label": label, "ok": bool(ok)})
        return bool(ok)

    def settle(self) -> None:
        failed = {c["category"] for c in self.checks if not c["ok"]}
        if self.error is not None:
            failed.add(self.error["category"])
        self.category = next((c for c in CATEGORY_ORDER if c in failed), None)
        if self.status != "incomplete":
            self.status = "fail" if failed else "pass"

    def as_dict(self) -> dict[str, Any]:
        return {
            "scenario": self.name,
            "status": self.status,
            "failure_category": self.category,
            "http_statuses": self.http_statuses,
            "durations_ms": self.durations_ms,
            "expected": self.expected,
            "observed": self.observed,
            "checks": self.checks,
            "error": self.error,
            "notes": self.notes,
        }


# ---- request builders (shared by the dry run and the live run) -------------------------------
def text_payload(text: str) -> dict[str, Any]:
    return {"text": text}


def assess_payload(
    analysis_id: str,
    amount: str,
    merchant_id: str,
    language: str,
    confirmation_id: str | None = None,
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "analysis_id": analysis_id,
        "proposed_payment": {
            "amount": amount,
            "currency": "INR",
            "recipient": {"merchant_id": merchant_id},
        },
        "language": language,
    }
    if confirmation_id:
        body["confirmation_id"] = confirmation_id
    return body


def confirm_payload(candidate_id: str) -> dict[str, Any]:
    return {"action": "confirm", "candidate_id": candidate_id}


PLAN = (
    ("A. electricity overpayment (text)", ["POST /analysis/text", "POST /payments/assess (en)"]),
    (
        "B. Hindi screenshot with confirmation",
        [
            "POST /analysis/image",
            "POST /payments/assess (hi, before confirmation)",
            "POST /analysis/{id}/confirm (the candidate the API returns)",
            "POST /payments/assess (hi, confirmation pinned)",
        ],
    ),
    ("C. recipient mismatch (text)", ["POST /analysis/text", "POST /payments/assess (en)"]),
)


def validate_fixtures() -> list[str]:
    """Problems with the committed inputs. Empty means the plan can be built."""
    problems: list[str] = []
    samples = {f.id: f.samples[0] for f in load_fixtures() if f.samples}
    if samples.get("pay_electricity_499_pending") != ELECTRICITY_TEXT:
        problems.append("the electricity message differs from the fixture catalogue")
    if samples.get("pay_gas_799_to_handle") != GAS_TEXT:
        problems.append("the gas message differs from the fixture catalogue")
    if not IMAGE.is_file():
        problems.append(f"the screenshot is missing: {IMAGE.name}")
    else:
        data = IMAGE.read_bytes()
        if not data.startswith(b"\x89PNG\r\n\x1a\n"):
            problems.append("the screenshot is not a PNG file")
        try:
            entries = json.loads(MANIFEST.read_text(encoding="utf-8"))["images"]
            entry = next(e for e in entries if e["id"] == "hi_electricity_1200")
            if entry["sha256"]["png"] != hashlib.sha256(data).hexdigest():
                problems.append("the screenshot does not match its manifest digest")
        except (OSError, ValueError, KeyError, StopIteration):
            problems.append("the screenshot manifest is missing or unreadable")
    try:  # the exact bodies the live run will send must satisfy the real request models
        TextAnalysisRequest.model_validate(text_payload(ELECTRICITY_TEXT))
        TextAnalysisRequest.model_validate(text_payload(GAS_TEXT))
        fake = str(uuid.uuid4())
        AssessRequest.model_validate(assess_payload(fake, "4999.00", "mch_sunrise_power", "en"))
        AssessRequest.model_validate(
            assess_payload(fake, "12000.00", "mch_ujala_vidyut", "hi", fake)
        )
        AssessRequest.model_validate(assess_payload(fake, "799.00", "mch_greenfield_water", "en"))
        ConfirmRequest.model_validate(confirm_payload("c1"))
    except ValueError:
        problems.append("a planned request body does not satisfy the API request models")
    return problems


def dry_run(base_url: str) -> int:
    problems = validate_fixtures()
    print(
        "Phase 2 live verification: DRY RUN (nothing is sent, no Gemini call, no database change)"
    )
    print(f"target (not contacted): {base_url}")
    for name, steps in PLAN:
        print(f"\n  {name}")
        for step in steps:
            print(f"    - {step}")
    print(f"\n  analysis requests that --live sends: {MAX_ANALYSIS_REQUESTS} (3 Gemini calls)")
    print(
        f"  maximum provider attempts: {MAX_PROVIDER_ATTEMPTS} "
        "(the backend retries a transient failure once under the default AI_MAX_RETRIES=1)"
    )
    print("  the runner never repeats a failed analysis itself")
    if problems:
        for problem in problems:
            print(f"  PROBLEM: {problem}", file=sys.stderr)
        return EXIT_REFUSED
    print("\n  fixtures and request bodies: valid")
    print("  next: start the server in live mode, then run again with --live")
    return EXIT_OK


# ---- the verifier -----------------------------------------------------------------------------
class Verifier:
    def __init__(
        self,
        http: Http,
        *,
        expected_model: str = DEFAULT_MODEL,
        report_path: Path = DEFAULT_OUTPUT,
        state_path: Path = DEFAULT_STATE,
        clock: Callable[[], float] = time.monotonic,
        today: Callable[[], str] = lambda: datetime.now(UTC).date().isoformat(),
        new_session: Callable[[], str] = lambda: str(uuid.uuid4()),
        out: Callable[[str], None] = print,
    ) -> None:
        self.http = http
        self.expected_model = expected_model
        self.report_path = report_path
        self.state_path = state_path
        self.clock = clock
        self.today = today
        self.new_session = new_session
        self.say = out
        self.session = ""
        self.analysis_posts = 0
        self.report: dict[str, Any] = {}
        self.state: dict[str, Any] = {}

    # -- plumbing ----------------------------------------------------------------------------
    def _call(self, result: Result | None, key: str | None, method: str, path: str, **kwargs):
        if (
            method == "POST"
            and path.startswith("/api/v1/analysis/")
            and not path.endswith("/confirm")
        ):
            self.analysis_posts += 1
        started = self.clock()
        response = self.http.request(method, path, **kwargs)
        elapsed = int((self.clock() - started) * 1000)
        if result is not None:
            result.http_statuses.append(response.status)
            if key:
                result.durations_ms[key] = result.durations_ms.get(key, 0) + elapsed
        return response

    def _fail_step(self, result: Result, step: str, response: Response) -> None:
        code = error_code(response.body)
        category = "provider_failure" if (code or "").startswith("ai_") else "http_error"
        result.error = {
            "step": step,
            "http_status": response.status,
            "code": code,
            "category": category,
        }
        result.status = "incomplete"

    def readiness(self) -> dict[str, Any]:
        response = self.http.request("GET", "/api/v1/health/ready")
        body = response.body if isinstance(response.body, dict) else {}
        modes, deps = body.get("modes", {}), body.get("dependencies", {})
        problems = []
        if response.status != 200 or body.get("status") != "ready":
            problems.append("the backend is not ready")
        if modes.get("ai_provider") != "gemini" or modes.get("ai_execution_mode") != "live":
            problems.append(
                "the backend is not using the live Gemini provider (mock output is never accepted)"
            )
        if modes.get("persistence") != "postgres":
            problems.append("the backend is not using PostgreSQL persistence")
        # Readiness reports Gemini as "configured" (it never calls it): require the stores only.
        for name in ("database", "analysis_store"):
            if get(deps, name, "status") != "operational":
                problems.append(f"dependency {name} is not operational")
        if problems:
            raise Refused("; ".join(problems))
        return modes

    def _write_json(self, path: Path, data: dict[str, Any], *, secrets: list[str]) -> None:
        text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
        forbidden = [s for s in (*secrets, *RAW_INPUTS, "postgresql", "AIza") if s]
        for item in forbidden:
            if item in text:
                raise RuntimeError("refusing to write a file that contains a forbidden value")
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        temporary = path.with_name(path.name + f".{uuid.uuid4().hex[:8]}.tmp")
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.replace(temporary, path)  # atomic: a reader never sees half a file
        os.chmod(path, 0o600)

    def _save_report(self) -> None:
        self._write_json(self.report_path, self.report, secrets=[self.session])

    def _save_state(self) -> None:
        # Holds the reusable demo-session id, so it is a separate file with mode 0600. It never
        # holds a message, an image, a model response, a key or a connection string.
        self._write_json(self.state_path, self.state, secrets=[])

    # -- shared checks -----------------------------------------------------------------------
    def _meta_checks(self, result: Result, body: Any) -> None:
        meta = get(body, "meta", default={})
        if meta.get("provider") == "mock" or meta.get("execution_mode") == "mock":
            result.check("configuration", "response is NOT mock output", False)
            raise MockOutputDetected
        result.check("configuration", "meta.provider is gemini", meta.get("provider") == "gemini")
        result.check(
            "configuration", "meta.execution_mode is live", meta.get("execution_mode") == "live"
        )
        result.check(
            "configuration",
            "meta.prompt_version is " + EXPECTED_PROMPT,
            meta.get("prompt_version") == EXPECTED_PROMPT,
        )
        result.check(
            "configuration", "meta.persistence is durable", meta.get("persistence") == "durable"
        )
        result.check(
            "configuration",
            "meta.model is the expected configured model",
            meta.get("model") == self.expected_model,
        )
        result.check(
            "configuration",
            "meta.external_ai_processing is true",
            meta.get("external_ai_processing") is True,
        )
        result.observed["model"] = meta.get("model")
        result.observed["prompt_version"] = meta.get("prompt_version")

    def _analyse(self, result: Result, step: str, **request_args: Any):
        path = request_args.pop("path")
        response = self._call(
            result, "analysis_ms", "POST", path, session=self.session, **request_args
        )
        if response.status != 201:
            self._fail_step(result, step, response)
            return None
        body = response.body
        result.check(
            "extraction", "analysis status is completed", get(body, "status") == "completed"
        )
        self._meta_checks(result, body)
        return body, response

    def _assess(self, result: Result, step: str, payload: dict[str, Any], key: str):
        response = self._call(
            result, key, "POST", "/api/v1/payments/assess", json_body=payload, session=self.session
        )
        if response.status != 201:
            self._fail_step(result, step, response)
            return None
        body = response.body
        meta = get(body, "meta", default={})
        result.check(
            "safety", f"{step}: no additional AI call (ai_used false)", meta.get("ai_used") is False
        )
        result.check(
            "safety", f"{step}: payment_executed false", meta.get("payment_executed") is False
        )
        result.check(
            "safety",
            f"{step}: verification_performed false",
            meta.get("verification_performed") is False,
        )
        return body, response

    def _comparison(self, result: Result, step: str, body: Any, **expect: Any) -> None:
        comparison = get(body, "amounts", "comparison", default={}) or {}
        signals = [s.get("code") for s in get(body, "signals", default=[])]
        if "outcome" in expect:
            result.check(
                "deterministic_comparison",
                f"{step}: outcome {expect['outcome']}",
                body.get("outcome") == expect["outcome"],
            )
        if "difference" in expect:
            result.check(
                "deterministic_comparison",
                f"{step}: difference {expect['difference']}",
                comparison.get("difference") == expect["difference"],
            )
        if "direction" in expect:
            result.check(
                "deterministic_comparison",
                f"{step}: direction {expect['direction']}",
                comparison.get("direction") == expect["direction"],
            )
        for code in expect.get("signals", []):
            result.check("deterministic_comparison", f"{step}: signal {code}", code in signals)

    def _saved(self, result: Result, label: str, assessment: Response) -> str | None:
        """Retrieve the saved assessment, compare it, and check another session is refused."""
        body = assessment.body
        location = assessment.headers.get("location", "")
        expected_location = f"/api/v1/payments/assessments/{body.get('assessment_id')}"
        result.check(
            "persistence",
            f"{label}: Location header names the assessment",
            location == expected_location,
        )
        fetched = self._call(result, "retrieval_ms", "GET", expected_location, session=self.session)
        result.check("persistence", f"{label}: saved assessment HTTP 200", fetched.status == 200)
        same = fetched.status == 200 and strip_request_specific(
            fetched.body
        ) == strip_request_specific(body)
        result.check("persistence", f"{label}: saved assessment equals the original", same)
        other = self._call(result, None, "GET", expected_location, session=self.new_session())
        result.check(
            "session_isolation",
            f"{label}: another session gets 404 assessment_not_found",
            other.status == 404 and error_code(other.body) == "assessment_not_found",
        )
        return digest(body) if same else None

    def _analysis_saved(self, result: Result, analysis_id: str, original: Response) -> str | None:
        path = f"/api/v1/analysis/{analysis_id}"
        fetched = self._call(result, "retrieval_ms", "GET", path, session=self.session)
        same = fetched.status == 200 and strip_request_specific(
            fetched.body
        ) == strip_request_specific(original.body)
        result.check("persistence", "saved analysis HTTP 200 and equal to the original", same)
        other = self._call(result, None, "GET", path, session=self.new_session())
        result.check(
            "session_isolation",
            "another session gets 404 analysis_not_found for the analysis",
            other.status == 404 and error_code(other.body) == "analysis_not_found",
        )
        return digest(original.body) if same else None

    def _requested(self, result: Result, body: Any, amount: str, grounding: str) -> None:
        requested = get(body, "result", "requested_amount") or {}
        result.observed["requested_amount"] = requested.get("amount")
        result.observed["requested_currency"] = requested.get("currency")
        result.observed["grounding"] = get(body, "result", "requested_amount_grounding")
        result.observed["detected_language"] = get(body, "result", "detected_language")
        result.check(
            "model_extraction",
            f"requested amount is {amount} INR",
            requested.get("amount") == amount and requested.get("currency") == "INR",
        )
        result.check(
            "model_extraction",
            f"grounding is {grounding}",
            get(body, "result", "requested_amount_grounding") == grounding,
        )

    # -- scenarios ---------------------------------------------------------------------------
    def scenario_a(self) -> Result:
        r = Result("A_electricity_overpayment")
        r.expected = {"requested_amount": "499.00", "proposed": "4999.00", "difference": "4500.00"}
        out = self._analyse(
            r, "analysis", path="/api/v1/analysis/text", json_body=text_payload(ELECTRICITY_TEXT)
        )
        if out is None:
            return r
        analysis, analysis_response = out
        self._requested(r, analysis, "499.00", "grounded")
        r.check(
            "model_extraction",
            "amount ambiguity is false",
            get(analysis, "result", "amount_ambiguity") is False,
        )
        analysis_id = analysis["analysis_id"]
        assessed = self._assess(
            r,
            "assess 4999",
            assess_payload(analysis_id, "4999.00", "mch_sunrise_power", "en"),
            "assessment_ms",
        )
        if assessed is None:
            return r
        body, response = assessed
        r.observed["outcome"] = body.get("outcome")
        r.observed["difference"] = get(body, "amounts", "comparison", "difference")
        r.observed["signals"] = [s.get("code") for s in body.get("signals", [])]
        r.observed["recipient_status"] = get(body, "recipient", "status")
        r.observed["recipient_reason"] = get(body, "recipient", "reason")
        self._comparison(
            r,
            "assess 4999",
            body,
            outcome="strong_warning",
            difference="4500.00",
            direction="over",
            signals=["significant_overpayment"],
        )
        analysis_digest = self._analysis_saved(r, analysis_id, analysis_response)
        assessment_digest = self._saved(r, "assessment", response)
        self._remember(r, analysis_id, analysis_digest, [(body, assessment_digest)])
        return r

    def scenario_b(self) -> Result:
        r = Result("B_hindi_screenshot_confirmation")
        r.expected = {
            "requested_amount": "1200.00",
            "grounding": "not_checkable",
            "difference_after_confirmation": "10800.00",
        }
        out = self._analyse(
            r, "analysis", path="/api/v1/analysis/image", file=(IMAGE.name, IMAGE.read_bytes())
        )
        if out is None:
            return r
        analysis, analysis_response = out
        self._requested(r, analysis, "1200.00", "not_checkable")
        r.check(
            "model_extraction",
            "detected language is hi",
            get(analysis, "result", "detected_language") == "hi",
        )
        analysis_id = analysis["analysis_id"]
        remembered: list[tuple[Any, str | None]] = []

        first = self._assess(
            r,
            "assess before confirmation",
            assess_payload(analysis_id, "12000.00", "mch_ujala_vidyut", "hi"),
            "assessment_ms",
        )
        if first is None:
            return r
        before, before_response = first
        self._comparison(r, "before confirmation", before, outcome="confirmation_required")
        r.check(
            "deterministic_comparison",
            "no eligible comparison before confirmation",
            get(before, "amounts", "comparison") is None
            and get(before, "amounts", "expected") is None,
        )
        candidates = get(before, "confirmation", "candidates", default=[]) or []
        r.check("model_extraction", "at least one candidate is offered", len(candidates) >= 1)
        r.observed["candidate_count"] = len(candidates)
        match = next(
            (
                c
                for c in candidates
                if c.get("amount") == "1200.00" and c.get("currency") in ("INR", None)
            ),
            None,
        )
        r.check("model_extraction", "a candidate of 1200.00 is offered", match is not None)
        remembered.append(
            (before, self._saved(r, "assessment before confirmation", before_response))
        )
        analysis_digest = self._analysis_saved(r, analysis_id, analysis_response)
        if match is None:
            r.status = "incomplete"
            r.notes.append(
                "no candidate of 1200.00 was returned, so the confirmation could not be exercised"
            )
            r.settle()
            self._remember(r, analysis_id, analysis_digest, remembered)
            return r

        confirmed = self._call(
            r,
            "confirmation_ms",
            "POST",
            f"/api/v1/analysis/{analysis_id}/confirm",
            json_body=confirm_payload(match["candidate_id"]),
            session=self.session,
        )
        if confirmed.status != 200:
            self._fail_step(r, "confirm", confirmed)
            return r
        c = confirmed.body
        expected_amount = c.get("expected_amount") or {}
        r.check(
            "deterministic_comparison",
            "confirmed amount is 1200.00 INR",
            expected_amount.get("amount") == "1200.00" and expected_amount.get("currency") == "INR",
        )
        r.check(
            "deterministic_comparison",
            "provenance is customer_confirmed",
            expected_amount.get("source") == "customer_confirmed"
            and c.get("state") == "customer_confirmed",
        )
        r.check(
            "deterministic_comparison",
            "confirmation id is a valid UUID",
            is_uuid(c.get("confirmation_id")),
        )
        r.check("deterministic_comparison", "revision is 1", c.get("revision") == 1)
        r.observed["confirmation_state"] = c.get("state")
        r.observed["confirmation_revision"] = c.get("revision")

        second = self._assess(
            r,
            "assess after confirmation",
            assess_payload(
                analysis_id, "12000.00", "mch_ujala_vidyut", "hi", c.get("confirmation_id")
            ),
            "assessment_ms",
        )
        if second is None:
            return r
        after, after_response = second
        r.observed["outcome"] = after.get("outcome")
        r.observed["difference"] = get(after, "amounts", "comparison", "difference")
        r.observed["signals"] = [s.get("code") for s in after.get("signals", [])]
        r.observed["recipient_status"] = get(after, "recipient", "status")
        self._comparison(
            r, "after confirmation", after, outcome="strong_warning", difference="10800.00"
        )
        r.check(
            "deterministic_comparison",
            "expected source is customer_confirmed",
            get(after, "amounts", "expected", "source") == "customer_confirmed",
        )
        r.check(
            "deterministic_comparison",
            "the pinned confirmation is the one used",
            get(after, "confirmation", "confirmation_id") == c.get("confirmation_id"),
        )
        warning = after.get("warning") or {}
        r.check(
            "deterministic_comparison", "warning language is hi", warning.get("language") == "hi"
        )
        r.check(
            "deterministic_comparison",
            "Hindi warning is not empty",
            bool(warning.get("headline")) and bool(warning.get("body")),
        )
        r.observed["warning_language"] = warning.get("language")
        r.observed["warning_nonempty"] = bool(warning.get("headline")) and bool(warning.get("body"))
        remembered.append((after, self._saved(r, "assessment after confirmation", after_response)))
        self._remember(
            r,
            analysis_id,
            analysis_digest,
            remembered,
            confirmation=c,
            candidate=match["candidate_id"],
        )
        return r

    def scenario_c(self) -> Result:
        r = Result("C_recipient_mismatch")
        r.expected = {
            "requested_amount": "799.00",
            "proposed": "799.00",
            "difference": "0.00",
            "recipient_reason": "identifier_conflict",
        }
        out = self._analyse(
            r, "analysis", path="/api/v1/analysis/text", json_body=text_payload(GAS_TEXT)
        )
        if out is None:
            return r
        analysis, analysis_response = out
        self._requested(r, analysis, "799.00", "grounded")
        analysis_id = analysis["analysis_id"]
        assessed = self._assess(
            r,
            "assess 799 to another payee",
            assess_payload(analysis_id, "799.00", "mch_greenfield_water", "en"),
            "assessment_ms",
        )
        if assessed is None:
            return r
        body, response = assessed
        view = body.get("recipient") or {}
        r.observed.update(
            outcome=body.get("outcome"),
            difference=get(body, "amounts", "comparison", "difference"),
            signals=[s.get("code") for s in body.get("signals", [])],
            recipient_status=view.get("status"),
            recipient_reason=view.get("reason"),
            expected_recipient_identified=bool(get(view, "expected", "merchant_id")),
        )
        # Extraction first: without an extracted, comparable identifier there is nothing to compare.
        extracted = get(view, "expected", "merchant_id") == "mch_nilgiri_gas"
        r.check(
            "model_extraction", "the expected recipient (mch_nilgiri_gas) was extracted", extracted
        )
        if not extracted:
            r.notes.append(
                "the model did not return a comparable synthetic identifier. This is an extraction "
                "failure, not a comparison failure, and the expectation was not weakened"
            )
        self._comparison(
            r,
            "assess 799",
            body,
            outcome="strong_warning",
            difference="0.00",
            signals=["recipient_mismatch"],
        )
        r.check(
            "deterministic_comparison",
            "amounts match exactly",
            get(body, "amounts", "comparison", "exact_match") is True,
        )
        r.check(
            "deterministic_comparison",
            "recipient reason is identifier_conflict",
            view.get("reason") == "identifier_conflict",
        )
        analysis_digest = self._analysis_saved(r, analysis_id, analysis_response)
        assessment_digest = self._saved(r, "assessment", response)
        self._remember(r, analysis_id, analysis_digest, [(body, assessment_digest)])
        return r

    # -- state and report --------------------------------------------------------------------
    def _remember(
        self, r: Result, analysis_id: str, analysis_digest: str | None, assessments, **extra
    ) -> None:
        record = {
            "scenario": r.name,
            "analysis_id": analysis_id,
            "analysis_digest": analysis_digest,
            "requested_amount": r.observed.get("requested_amount"),
            "assessments": [
                {
                    "assessment_id": body.get("assessment_id"),
                    "digest": digest_value,
                    "outcome": body.get("outcome"),
                    "difference": get(body, "amounts", "comparison", "difference"),
                }
                for body, digest_value in assessments
                if digest_value
            ],
        }
        if "confirmation" in extra:
            confirmation = extra["confirmation"]
            record["confirmation"] = {
                "candidate_id": extra["candidate"],
                "confirmation_id": confirmation.get("confirmation_id"),
                "revision": confirmation.get("revision"),
            }
        self.state["records"].append(record)

    def run_live(self) -> int:
        try:
            modes = self.readiness()
        except Refused as exc:
            self.say(f"refused: {exc}")
            return EXIT_REFUSED
        if self.report_path.exists():
            self.say(
                f"refused: {self.report_path.name} already exists. Reports are never overwritten"
            )
            return EXIT_REFUSED
        self.session = self.new_session()
        self.state = {"version": 1, "created": self.today(), "session": self.session, "records": []}
        self.report = {
            "runner_version": RUNNER_VERSION,
            "evaluation_date": self.today(),
            "mode": "live",
            "status": "running",
            "provider": modes.get("ai_provider"),
            "execution_mode": modes.get("ai_execution_mode"),
            "model": None,
            "prompt_version": None,
            "persistence_mode": modes.get("persistence"),
            "analysis_requests_planned": MAX_ANALYSIS_REQUESTS,
            "max_provider_attempts_note": (
                f"up to {MAX_PROVIDER_ATTEMPTS} with the default retry setting (one retry each)"
            ),
            "scenarios": [],
            "restart_verification": None,
            "session_isolation": None,
            "notes": [
                "Synthetic smoke verification of three scenarios. No accuracy, precision, "
                "recall or "
                "fraud-detection performance is measured or claimed."
            ],
        }
        # Claim the report path exclusively, then fill it as scenarios finish.
        self.report_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self._save_report()
        self._save_state()
        self.say("LIVE run: 3 analysis requests (up to 6 provider attempts). Synthetic data only.")
        results: list[Result] = []
        aborted = False
        for build in (self.scenario_a, self.scenario_b, self.scenario_c):
            name = build.__name__.replace("scenario_", "").upper()
            if aborted:
                skipped = Result(
                    name, status="not_run", notes=["not run: an earlier scenario found mock output"]
                )
                results.append(skipped)
                self.report["scenarios"].append(skipped.as_dict())
                continue
            try:
                result = build()
            except MockOutputDetected:
                result = Result(name)
                result.check("configuration", "response is NOT mock output", False)
                result.error = {
                    "step": "analysis",
                    "http_status": 201,
                    "code": None,
                    "category": "configuration",
                }
                result.status = "incomplete"
                aborted = True
            except Unreachable:
                result = Result(name)
                result.error = {
                    "step": "connection",
                    "http_status": None,
                    "code": None,
                    "category": "http_error",
                }
                result.status = "incomplete"
                aborted = True
            result.settle()
            if self.report["model"] is None and result.observed.get("model"):
                self.report["model"] = result.observed["model"]
                self.report["prompt_version"] = result.observed.get("prompt_version")
            results.append(result)
            self.report["scenarios"].append(result.as_dict())
            self._save_report()  # completed scenarios survive a later failure
            self._save_state()
            self.say(
                f"  {result.name}: {result.status.upper()}"
                + (f" ({result.category})" if result.category else "")
            )
        isolation = [
            c["ok"] for r in results for c in r.checks if c["category"] == "session_isolation"
        ]
        self.report["session_isolation"] = (
            "pass" if isolation and all(isolation) else ("fail" if isolation else "not_run")
        )
        ok = all(r.status == "pass" for r in results)
        self.report["status"] = "complete_pass" if ok else "complete_with_failures"
        self._save_report()
        self.say(f"report: {self.report_path}")
        if ok:
            self.say("All scenarios passed. Restart the server, then run with --verify-restart.")
        else:
            self.say("Some checks failed or were incomplete. See the report. Nothing was retried.")
        return EXIT_OK if ok else EXIT_FAILED

    # -- restart verification ----------------------------------------------------------------
    def verify_restart(self, *, keep_state: bool = False) -> int:
        if not self.state_path.is_file() or not self.report_path.is_file():
            self.say("refused: the session state or the live report is missing. Run --live first")
            return EXIT_REFUSED
        try:
            modes = self.readiness()
        except Refused as exc:
            self.say(f"refused: {exc}")
            return EXIT_REFUSED
        try:
            self.state = json.loads(self.state_path.read_text(encoding="utf-8"))
            self.report = json.loads(self.report_path.read_text(encoding="utf-8"))
            self.session = self.state["session"]
            records = self.state["records"]
        except (OSError, ValueError, KeyError):
            self.say("refused: the session state or the report cannot be read")
            return EXIT_REFUSED
        if self.report.get("restart_verification"):
            self.say("refused: restart verification is already recorded in this report")
            return EXIT_REFUSED
        if not records:
            self.say("refused: the state holds no records to verify (no live scenario completed)")
            return EXIT_REFUSED

        self.analysis_posts = 0
        entries: list[dict[str, Any]] = []
        for record in records:
            result = Result(record["scenario"])
            path = f"/api/v1/analysis/{record['analysis_id']}"
            fetched = self._call(result, None, "GET", path, session=self.session)
            if fetched.status == 404:
                result.error = {
                    "step": "analysis",
                    "http_status": 404,
                    "code": error_code(fetched.body),
                    "category": "persistence",
                }
                result.notes.append(
                    "the analysis is missing or has expired (records last 24 hours)"
                )
                result.status = "incomplete"
            else:
                result.check(
                    "persistence", "analysis HTTP 200 after restart", fetched.status == 200
                )
                result.check(
                    "persistence",
                    "analysis equals the original (digest)",
                    digest(fetched.body) == record.get("analysis_digest"),
                )
                result.check(
                    "persistence",
                    "requested amount unchanged",
                    get(fetched.body, "result", "requested_amount", "amount")
                    == record.get("requested_amount"),
                )
                result.check(
                    "persistence",
                    "analysis is still durable",
                    get(fetched.body, "meta", "persistence") == "durable",
                )
                other = self._call(result, None, "GET", path, session=self.new_session())
                result.check(
                    "session_isolation",
                    "another session gets 404 for the analysis",
                    other.status == 404 and error_code(other.body) == "analysis_not_found",
                )
                for saved in record.get("assessments", []):
                    apath = f"/api/v1/payments/assessments/{saved['assessment_id']}"
                    got = self._call(result, None, "GET", apath, session=self.session)
                    if got.status == 404:
                        result.error = {
                            "step": "assessment",
                            "http_status": 404,
                            "code": error_code(got.body),
                            "category": "persistence",
                        }
                        result.notes.append("a saved assessment is missing or has expired")
                        result.status = "incomplete"
                        continue
                    result.check(
                        "persistence", "saved assessment HTTP 200 after restart", got.status == 200
                    )
                    result.check(
                        "persistence",
                        "saved assessment is unchanged (digest)",
                        digest(got.body) == saved["digest"],
                    )
                    result.check(
                        "persistence",
                        "outcome and difference unchanged",
                        got.body.get("outcome") == saved["outcome"]
                        and get(got.body, "amounts", "comparison", "difference")
                        == saved["difference"],
                    )
                    again = self._call(result, None, "GET", apath, session=self.new_session())
                    result.check(
                        "session_isolation",
                        "another session gets 404 for the assessment",
                        again.status == 404 and error_code(again.body) == "assessment_not_found",
                    )
                saved_confirmation = record.get("confirmation")
                if saved_confirmation:
                    repeat = self._call(
                        result,
                        None,
                        "POST",
                        f"{path}/confirm",
                        json_body=confirm_payload(saved_confirmation["candidate_id"]),
                        session=self.session,
                    )
                    result.check(
                        "persistence",
                        "the confirmation is still current (repeat returns HTTP 200)",
                        repeat.status == 200,
                    )
                    result.check(
                        "persistence",
                        "same confirmation id and revision (nothing was rewritten)",
                        get(repeat.body, "confirmation_id") == saved_confirmation["confirmation_id"]
                        and get(repeat.body, "revision") == saved_confirmation["revision"],
                    )
            result.settle()
            entries.append(result.as_dict())
            self.say(
                f"  {result.name}: {result.status.upper()}"
                + (f" ({result.category})" if result.category else "")
            )
        ok = all(e["status"] == "pass" for e in entries)
        self.report["restart_verification"] = {
            "status": "pass" if ok else "fail",
            "date": self.today(),
            "provider": modes.get("ai_provider"),
            "persistence_mode": modes.get("persistence"),
            "analysis_requests_made": self.analysis_posts,
            "records": entries,
        }
        self._write_json(self.report_path, self.report, secrets=[self.session])
        if ok and not keep_state:
            self.state_path.unlink(missing_ok=True)
            self.say("temporary session state removed")
        elif not ok:
            self.say("some checks failed: the session state was kept so you can investigate")
        return EXIT_OK if ok else EXIT_FAILED


def main(argv: list[str] | None = None, *, http: Http | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--dry-run", action="store_true", help="validate and print the plan (default)"
    )
    mode.add_argument("--live", action="store_true", help="run the three live scenarios")
    mode.add_argument(
        "--verify-restart", action="store_true", help="verify persistence after a restart"
    )
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="sanitised report path")
    parser.add_argument(
        "--state-file", type=Path, default=DEFAULT_STATE, help="temporary session state"
    )
    parser.add_argument(
        "--expected-model", default=DEFAULT_MODEL, help="the model the backend must report"
    )
    parser.add_argument(
        "--keep-state",
        action="store_true",
        help="keep the session state after a passing restart check",
    )
    args = parser.parse_args(argv)
    try:
        base = validate_base_url(args.base_url)
        if not (args.live or args.verify_restart):
            return dry_run(base)
        problems = validate_fixtures() if args.live else []
        if problems:
            for problem in problems:
                print(f"refused: {problem}", file=sys.stderr)
            return EXIT_REFUSED
        verifier = Verifier(
            http or UrllibHttp(base),
            expected_model=args.expected_model,
            report_path=args.output,
            state_path=args.state_file,
        )
        return (
            verifier.run_live()
            if args.live
            else verifier.verify_restart(keep_state=args.keep_state)
        )
    except Refused as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return EXIT_REFUSED
    except Unreachable:
        print(
            "refused: no backend answered at the given address. Start the server first",
            file=sys.stderr,
        )
        return EXIT_REFUSED


if __name__ == "__main__":
    sys.exit(main())
