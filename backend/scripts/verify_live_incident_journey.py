"""Phase 3 live verification runner. Separate from the mock-only demo script.

It talks only to a RUNNING local FastAPI application over HTTP. It never contacts Gemini or
PostgreSQL itself, never starts or stops the server, and never reads ``.env``. Everything is
synthetic: one standalone, customer-confirmed incident (the customer says they paid INR 4999 when
they meant INR 499), so no analysis request is ever needed.

From ``backend/``:

    uv run python -m scripts.verify_live_incident_journey           # dry run (the default)
    uv run python -m scripts.verify_live_incident_journey --live    # real Gemini + PostgreSQL
    uv run python -m scripts.verify_live_incident_journey --verify-restart   # after a restart

Budget of ``--live``: no analysis request, ONE AI complaint-drafting request (explicit consent). The
runner never repeats it. Under the default backend setting AI_MAX_RETRIES=1 the backend may make at
most two provider attempts for that one request. The runner reports only what the API reveals: the
number of admitted AI operations (``ai_drafts.used``), never an SDK attempt count.

The report separates the outcomes that matter (``outcomes``): template generation, AI generation,
whether the saved draft is an AI draft or only the earlier template, restart verification, and the
overall result. A passing restart check of a template-only incident never counts as AI draft
persistence. Why the backend rejected a narrative (stage, field, reason) is NOT exposed by the API:
it is only in the backend's own log events ``ai.attempt_failed`` and ``incident.draft_failed``.

Exit status: 0 everything passed, 1 a check failed or the run was incomplete, 2 the run was refused
(bad target, wrong server mode, existing report, missing file or state, unsafe output path).
"""

import argparse
import copy
import json
import os
import re
import sys
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from pydantic import TypeAdapter  # noqa: E402

from app.schemas.incident import (  # noqa: E402
    CreateIncidentRequest,
    DraftRequest,
    IncidentResponse,
    PatchRequest,
)
from scripts.verify_live_payment_journey import (  # noqa: E402
    Http,
    Refused,
    Response,
    Unreachable,
    UrllibHttp,
    digest,
    error_code,
    get,
    is_uuid,
    validate_base_url,
)

RUNNER_VERSION = "2"
ARTIFACTS = BACKEND / "artifacts" / "evaluations"  # git-ignored (see .gitignore)
DEFAULT_OUTPUT = ARTIFACTS / "phase3_live_results.json"
DEFAULT_STATE = ARTIFACTS / ".phase3_live_session.json"
DEFAULT_MODEL = "gemini-3.1-flash-lite"
EXPECTED_COMPLAINT_PROMPT = "v1"
EXIT_OK, EXIT_FAILED, EXIT_REFUSED = 0, 1, 2
PREFIX = "/api/v1"

REPORTED, INTENDED, DIFFERENCE = "4999.00", "499.00", "4500.00"
CATEGORY_ORDER = (
    "configuration",
    "provider_failure",
    "structured_output_validation",
    "complaint_safety_validation",
    "monetary_inconsistency",
    "persistence",
    "session_isolation",
    "http_or_transport",
)
# Words the model-written fields must never contain. The fixed notices legitimately say things such
# as "not an official acknowledgement", so only the narrative fields are scanned.
FABRICATED_CLAIMS = re.compile(
    r"\b(refund(ed|s)?|reimburs\w*|recover(ed|y)|guarantee\w*|acknowledg\w*|ticket|"
    r"complaint number|"
    r"has been (submitted|filed|lodged)|was (submitted|filed|lodged)|already contacted|"
    r"investigation|scam\w*|stolen)\b",
    re.IGNORECASE,
)
STEP_NAMES = (
    "readiness",
    "create the synthetic incident",
    "protection guidance",
    "template draft (no Gemini call)",
    "one AI draft with explicit consent",
    "live metadata",
    "monetary facts",
    "draft is current, no placeholders, no fabricated claims",
    "mark reviewed",
    "retrieve and compare",
    "another session gets 404",
    "save sanitised report and restart state",
)


def create_payload(today: str, language: str = "en") -> dict[str, Any]:
    return {
        "primary_category": "incorrect_amount",
        "payment_status": "made_by_customer",
        "sensitive_info_shared": "no",
        "reported_amount": REPORTED,
        "intended_amount": INTENDED,
        "payment_method": "upi",
        "incident_date": today,
        "reported_problems": ["wrong_amount"],
        "language": language,
        "customer_confirmed": True,
    }


TEMPLATE_BODY = {"mode": "template", "language": "en"}
AI_BODY = {"mode": "ai", "language": "en", "consent_external_ai": True}
REVIEW_BODY = {"action": "mark_reviewed"}


def validate_plan(today: str) -> list[str]:
    """Problems with the request bodies the live run would send. Empty means they are valid."""
    problems = []
    try:
        CreateIncidentRequest.model_validate(create_payload(today))
        DraftRequest.model_validate(TEMPLATE_BODY)
        DraftRequest.model_validate(AI_BODY)
        TypeAdapter(PatchRequest).validate_python(REVIEW_BODY)
    except ValueError:
        problems.append("a planned request body does not satisfy the API request models")
    return problems


def dry_run(base_url: str, today: str) -> int:
    problems = validate_plan(today)
    print(
        "Phase 3 live verification: DRY RUN (nothing is sent, no Gemini call, no database change)"
    )
    print(f"target (not contacted): {base_url}")
    for index, step in enumerate(STEP_NAMES, 1):
        print(f"  {index:>2}. {step}")
    print("\n  analysis requests that --live sends: 0")
    print("  AI drafting requests that --live sends: 1 (explicit consent, never repeated by it)")
    print(
        "  the backend may retry a transient provider failure once under the default "
        "AI_MAX_RETRIES=1,\n  so at most 2 provider attempts for that one request. "
        "The actual count is not observable here."
    )
    print("  --live needs: AI_PROVIDER=gemini, PERSISTENCE_MODE=postgres, a ready backend")
    print(
        "  a successful AI draft must report the complaint prompt version given by "
        "--expected-complaint-prompt\n  (default v1). Set COMPLAINT_PROMPT_VERSION on the backend "
        "to match. Use a fresh --output and --state-file per run."
    )
    print(
        "  a rejected narrative is reported by the API only as ai_output_invalid. The stage, field "
        "and reason\n  are in the backend log events ai.attempt_failed and incident.draft_failed"
    )
    if problems:
        for problem in problems:
            print(f"  PROBLEM: {problem}", file=sys.stderr)
        return EXIT_REFUSED
    print(
        "\n  request bodies: valid. Next: start the server in live mode, then run again with --live"
    )
    return EXIT_OK


@dataclass
class Result:
    name: str
    status: str = "not_run"  # pass, fail, incomplete, not_run
    category: str | None = None
    checks: list[dict[str, Any]] = field(default_factory=list)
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
            "observed": self.observed,
            "checks": self.checks,
            "error": self.error,
            "notes": self.notes,
        }


def classify_error(response: Response) -> str:
    """Map an API failure to a runner category. The API does not say whether the model's JSON or
    the complaint-safety check rejected a narrative: both are ``ai_output_invalid``."""
    code = error_code(response.body) or ""
    if code == "ai_output_invalid":
        return "structured_output_validation"
    if code == "ai_provider_misconfigured":
        return "configuration"
    if code.startswith("ai_") or code in ("rate_limit_exceeded", "service_busy"):
        return "provider_failure"
    return "http_or_transport"


def stable_view(body: Any) -> dict[str, Any]:
    """The persisted fields that must be identical between two reads of one incident."""
    keys = (
        "incident_id",
        "demo_reference",
        "status",
        "revision",
        "language",
        "facts",
        "plan",
        "draft_state",
        "ai_drafts",
        "timeline",
        "source",
        "created_at",
        "updated_at",
        "expires_at",
    )
    view = {k: copy.deepcopy(body.get(k)) for k in keys}
    draft = body.get("draft")
    view["draft_digest"] = digest(draft) if draft else None
    view["draft_facts_digest"] = (draft or {}).get("facts_digest")
    return view


def persisted_draft_kind(body: Any) -> str | None:
    """What the SAVED incident holds: ``ai_live``, ``ai_mock``, ``template`` or ``None``."""
    generation = get(body, "draft", "generation", default=None)
    if not isinstance(generation, dict):
        return None
    if generation.get("mode") == "ai":
        return "ai_live" if generation.get("execution") == "live" else "ai_mock"
    return "template" if generation.get("mode") == "template" else None


def live_outcomes_unknown() -> dict[str, Any]:
    return {
        "template_generation": "not_run",
        "ai_generation": "not_run",
        "persisted_draft": None,
        "template_only_after_ai_failure": False,
        "ai_draft_persisted": False,
        "restart_verification": "not_run",
        "ai_draft_persistence_after_restart": "not_verified",
        "overall": "fail",
    }


def live_outcomes(result: Result) -> dict[str, Any]:
    """The separated outcomes of a live run. ``overall`` stays ``fail`` until the restart check."""
    outcomes = live_outcomes_unknown()
    observed = result.observed
    outcomes["template_generation"] = observed.get("template_generation", "not_run")
    outcomes["ai_generation"] = observed.get("ai_generation", "not_run")
    persisted = observed.get("persisted_draft")
    outcomes["persisted_draft"] = persisted
    outcomes["ai_draft_persisted"] = persisted == "ai_live" and result.status == "pass"
    outcomes["template_only_after_ai_failure"] = (
        outcomes["ai_generation"] == "fail" and persisted == "template"
    )
    outcomes["overall"] = "pending_restart" if result.status == "pass" else "fail"
    return outcomes


class Verifier:
    def __init__(
        self,
        http: Http,
        *,
        expected_model: str = DEFAULT_MODEL,
        expected_complaint_prompt: str = EXPECTED_COMPLAINT_PROMPT,
        report_path: Path = DEFAULT_OUTPUT,
        state_path: Path = DEFAULT_STATE,
        clock: Callable[[], float] = time.monotonic,
        today: Callable[[], datetime] = lambda: datetime.now(UTC),
        new_session: Callable[[], str] = lambda: str(uuid.uuid4()),
        out: Callable[[str], None] = print,
    ) -> None:
        self.http = http
        self.expected_model = expected_model
        self.expected_complaint_prompt = expected_complaint_prompt
        self.report_path = report_path
        self.state_path = state_path
        self.clock = clock
        self.today = today
        self.new_session = new_session
        self.say = out
        self.session = ""
        self.mutating_requests = 0
        self.ai_requests = 0
        self.report: dict[str, Any] = {}
        self.state: dict[str, Any] = {}

    # -- plumbing ----------------------------------------------------------------------------
    def _call(self, result: Result | None, key: str | None, method: str, path: str, **kwargs):
        if method != "GET" and path != f"{PREFIX}/health/ready":
            self.mutating_requests += 1
            if path.endswith("/draft") and (kwargs.get("json_body") or {}).get("mode") == "ai":
                self.ai_requests += 1
        started = self.clock()
        response = self.http.request(method, path, **kwargs)
        elapsed = int((self.clock() - started) * 1000)
        if result is not None:
            result.http_statuses.append(response.status)
            if key:
                result.durations_ms[key] = result.durations_ms.get(key, 0) + elapsed
        return response

    def readiness(self) -> dict[str, Any]:
        response = self.http.request("GET", f"{PREFIX}/health/ready")
        body = response.body if isinstance(response.body, dict) else {}
        modes, deps = body.get("modes", {}), body.get("dependencies", {})
        problems = []
        if response.status != 200 or body.get("status") != "ready":
            problems.append("the backend is not ready")
        if modes.get("ai_provider") != "gemini" or modes.get("ai_execution_mode") != "live":
            problems.append(
                "the backend is not using the live Gemini provider (mock is never accepted)"
            )
        if modes.get("persistence") != "postgres":
            problems.append(
                "the backend is not using PostgreSQL persistence (memory is never accepted)"
            )
        for name in ("database", "analysis_store"):
            if get(deps, name, "status") != "operational":
                problems.append(f"dependency {name} is not operational")
        if problems:
            raise Refused("; ".join(problems))
        return modes

    def _write_json(self, path: Path, data: dict[str, Any], *, forbidden: list[str]) -> None:
        text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
        banned = [v for v in (*forbidden, "postgresql", "AIza", "[[") if v]
        for item in banned:
            if item in text:
                raise RuntimeError("refusing to write a file that contains a forbidden value")
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        temporary = path.with_name(path.name + f".{uuid.uuid4().hex[:8]}.tmp")
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.replace(temporary, path)
        os.chmod(path, 0o600)

    def _forbidden_in_report(self, draft_texts: list[str]) -> list[str]:
        return [self.session, *draft_texts]

    # -- the live journey --------------------------------------------------------------------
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
        if self.state_path.exists():
            self.say(
                f"refused: {self.state_path.name} already exists. Finish or remove the old run"
            )
            return EXIT_REFUSED
        self.session = self.new_session()
        started_at = self.today()
        self.report = {
            "runner_version": RUNNER_VERSION,
            "evaluation_date": started_at.date().isoformat(),
            "mode": "live",
            "status": "running",
            "provider": modes.get("ai_provider"),
            "execution_mode": modes.get("ai_execution_mode"),
            "persistence_mode": modes.get("persistence"),
            "requests_planned": {"analysis": 0, "ai_drafts": 1, "template_drafts": 1},
            "provider_attempt_note": (
                "At most 2 provider attempts for the one AI request under AI_MAX_RETRIES=1. "
                "The attempt count is not observable through the API."
            ),
            "expected_complaint_prompt_version": self.expected_complaint_prompt,
            "diagnostics_note": (
                "The API reports only ai_output_invalid for a rejected narrative. The rejection "
                "stage, field and reason are in the backend log events ai.attempt_failed and "
                "incident.draft_failed, not in this report."
            ),
            "scenario": None,
            "outcomes": None,
            "restart_verification": None,
            "notes": [
                "Synthetic smoke verification of one incident. No accuracy, precision, recall or "
                "fraud-detection performance is measured or claimed."
            ],
        }
        self.state = {
            "version": 1,
            "created": started_at.date().isoformat(),
            "session": self.session,
        }
        self._write_json(self.report_path, self.report, forbidden=[self.session])  # claim the path
        self._write_json(self.state_path, self.state, forbidden=[])
        self.say("LIVE run: 0 analysis requests, 1 AI drafting request. Synthetic data only.")
        result = Result("synthetic incorrect-amount incident")
        draft_texts: list[str] = []
        try:
            self._journey(result, started_at, draft_texts)
        except Unreachable:
            result.error = {
                "step": "connection",
                "http_status": None,
                "code": None,
                "category": "http_or_transport",
            }
            result.status = "incomplete"
        result.settle()
        self.report["scenario"] = result.as_dict()
        self.report["outcomes"] = live_outcomes(result)
        self.state["persisted_draft"] = result.observed.get("persisted_draft")
        self.report["ai_drafting_requests_sent"] = self.ai_requests
        self.report["status"] = (
            "complete_pass" if result.status == "pass" else "complete_with_failures"
        )
        self._write_json(
            self.report_path, self.report, forbidden=self._forbidden_in_report(draft_texts)
        )
        self._write_json(self.state_path, self.state, forbidden=[])
        self.say(
            f"  {result.name}: {result.status.upper()}"
            + (f" ({result.category})" if result.category else "")
        )
        outcomes = self.report["outcomes"]
        self.say(
            f"  template generation: {outcomes['template_generation']}, "
            f"AI generation: {outcomes['ai_generation']}, "
            f"saved draft: {outcomes['persisted_draft'] or 'none'}"
        )
        if outcomes["ai_generation"] == "fail":
            self.say(
                "  the API does not say why. Check the backend log events ai.attempt_failed and "
                "incident.draft_failed (stage, field, reason)"
            )
        self.say(f"report: {self.report_path}")
        if result.status == "pass":
            self.say("Passed. Restart the server, then run with --verify-restart.")
            return EXIT_OK
        self.say("Some checks failed or were incomplete. See the report. Nothing was retried.")
        return EXIT_FAILED

    def _fail(self, result: Result, step: str, response: Response) -> None:
        result.error = {
            "step": step,
            "http_status": response.status,
            "code": error_code(response.body),
            "category": classify_error(response),
        }
        result.status = "incomplete"

    def _money(self, result: Result, plan_discrepancy: Any, facts: Any, step: str) -> None:
        reported, intended = facts.get("reported_amount"), facts.get("intended_amount")
        ok_values = reported == REPORTED and intended == INTENDED
        result.check(
            "monetary_inconsistency", f"{step}: reported 4999.00 and intended 499.00", ok_values
        )
        if ok_values and plan_discrepancy:
            computed = Decimal(reported) - Decimal(intended)
            result.check(
                "monetary_inconsistency",
                f"{step}: discrepancy is exactly 4500.00 (over, customer_reported)",
                plan_discrepancy.get("difference") == DIFFERENCE
                and Decimal(plan_discrepancy["difference"]) == computed
                and plan_discrepancy.get("direction") == "over"
                and plan_discrepancy.get("basis") == "customer_reported",
            )
        else:
            result.check("monetary_inconsistency", f"{step}: a discrepancy exists", False)

    def _journey(self, result: Result, started_at: datetime, draft_texts: list[str]) -> None:
        today = (started_at - timedelta(days=1)).date().isoformat()
        # 2. create the synthetic incident
        created = self._call(
            result,
            "create_ms",
            "POST",
            f"{PREFIX}/incidents",
            json_body=create_payload(today),
            session=self.session,
        )
        if created.status != 201:
            self._fail(result, "create", created)
            return
        body = created.body
        result.check(
            "persistence",
            "incident id is a UUID and Location matches",
            is_uuid(body.get("incident_id"))
            and created.headers.get("location") == f"{PREFIX}/incidents/{body.get('incident_id')}",
        )
        incident_id = body["incident_id"]
        url = f"{PREFIX}/incidents/{incident_id}"
        self.state["incident_id"] = incident_id
        result.check(
            "persistence",
            "meta.persistence is durable",
            get(body, "meta", "persistence") == "durable",
        )
        result.check(
            "configuration",
            "response flags: demo only, nothing submitted, nothing paid",
            get(body, "meta", "demo_only") is True
            and get(body, "meta", "complaint_submitted") is False
            and get(body, "meta", "payment_executed") is False,
        )
        self._money(result, get(body, "plan", "discrepancy"), body.get("facts", {}), "creation")
        # 3. protection guidance
        plan = body.get("plan", {})
        actions = [a.get("code") for a in plan.get("actions", [])]
        result.check(
            "complaint_safety_validation",
            "guidance exists and is not AI-generated",
            bool(actions) and get(plan, "meta", "ai_used") is False,
        )
        result.check(
            "complaint_safety_validation",
            "an accidental payment error alone does not trigger fraud reporting",
            "report_cyber_fraud" not in actions,
        )
        result.check(
            "complaint_safety_validation",
            "no AI allowance used yet",
            get(body, "ai_drafts", "used") == 0,
        )
        # 4. template draft, zero Gemini calls
        template = self._call(
            result,
            "template_ms",
            "POST",
            f"{url}/draft",
            json_body=TEMPLATE_BODY,
            session=self.session,
        )
        if template.status != 200:
            self._fail(result, "template_draft", template)
            return
        result.observed["template_generation"] = "pass"
        generation = get(template.body, "draft", "generation", default={})
        result.check(
            "configuration",
            "template draft is labelled template, ai_used false",
            generation.get("execution") == "template"
            and generation.get("ai_used") is False
            and generation.get("provider") is None,
        )
        result.check(
            "configuration",
            "the template used no AI allowance (ai_drafts.used is 0)",
            get(template.body, "ai_drafts", "used") == 0,
        )
        # 5. exactly one AI draft with explicit consent. Never repeated by the runner.
        ai = self._call(
            result, "ai_draft_ms", "POST", f"{url}/draft", json_body=AI_BODY, session=self.session
        )
        if ai.status != 200:
            self._fail(result, "ai_draft", ai)
            result.observed["ai_generation"] = "fail"
            self._finish_state(result, url, draft_texts)
            return
        body = ai.body
        draft = body.get("draft") or {}
        draft_texts.extend(
            t
            for t in (
                draft.get("subject"),
                draft.get("summary"),
                draft.get("requested_assistance"),
                draft.get("copy_text"),
            )
            if t
        )
        generation = draft.get("generation", {})
        # 6. live metadata against the actual response
        if generation.get("execution") == "mock" or generation.get("provider") == "mock":
            result.check("configuration", "response is NOT mock output", False)
            result.error = {
                "step": "ai_draft",
                "http_status": 200,
                "code": None,
                "category": "configuration",
            }
            result.status = "incomplete"
            return
        result.check(
            "configuration",
            "generation.mode is ai and execution is live",
            generation.get("mode") == "ai" and generation.get("execution") == "live",
        )
        result.check(
            "configuration",
            "provider gemini, ai_used true, consent recorded",
            generation.get("provider") == "gemini"
            and generation.get("ai_used") is True
            and generation.get("consent_external_ai") is True,
        )
        result.check(
            "configuration",
            "model is the expected configured model",
            generation.get("model") == self.expected_model,
        )
        result.check(
            "configuration",
            f"complaint prompt version is {self.expected_complaint_prompt}",
            generation.get("prompt_version") == self.expected_complaint_prompt,
        )
        result.check(
            "configuration",
            "exactly one AI operation is counted",
            get(body, "ai_drafts", "used") == 1,
        )
        result.observed.update(
            {
                "model": generation.get("model"),
                # Observable only here, in a successful AI draft's generation metadata.
                "complaint_prompt_version": generation.get("prompt_version"),
                "ai_drafts": body.get("ai_drafts"),
                "ai_generation": "pass",
            }
        )
        # 7. monetary facts in the draft
        d = draft.get("discrepancy") or {}
        result.check(
            "monetary_inconsistency",
            "draft discrepancy is 499.00 / 4999.00 / 4500.00",
            (d.get("intended_amount"), d.get("reported_amount"), d.get("difference"))
            == (INTENDED, REPORTED, DIFFERENCE),
        )
        copy_text = draft.get("copy_text", "")
        result.check(
            "monetary_inconsistency",
            "formatted amounts are present (₹499, ₹4,999, ₹4,500)",
            all(x in copy_text for x in ("₹499", "₹4,999", "₹4,500")),
        )
        # 8. current, no placeholders, no fabricated claims
        result.check(
            "complaint_safety_validation", "draft is current", body.get("draft_state") == "current"
        )
        result.check(
            "complaint_safety_validation",
            "no unresolved placeholder anywhere in the response",
            "[[" not in json.dumps(body, ensure_ascii=False),
        )
        narrative = " ".join(
            [
                draft.get("summary", ""),
                draft.get("requested_assistance", ""),
                (draft.get("discrepancy") or {}).get("text", ""),
            ]
        )
        result.check(
            "complaint_safety_validation",
            "no fabricated payment, refund, recovery or submission claim in the model-written text",
            not FABRICATED_CLAIMS.search(narrative),
        )
        result.check(
            "complaint_safety_validation",
            "nothing submitted and no payment executed",
            get(body, "meta", "complaint_submitted") is False
            and get(body, "meta", "payment_executed") is False,
        )
        # 9. mark reviewed
        reviewed = self._call(
            result, "review_ms", "PATCH", url, json_body=REVIEW_BODY, session=self.session
        )
        if reviewed.status != 200:
            self._fail(result, "mark_reviewed", reviewed)
            self._finish_state(result, url, draft_texts)
            return
        result.check(
            "persistence",
            "status customer_reviewed",
            get(reviewed.body, "status") == "customer_reviewed",
        )
        self._finish_state(result, url, draft_texts, last=reviewed.body)

    def _finish_state(
        self, result: Result, url: str, draft_texts: list[str], last: Any = None
    ) -> None:
        # 10. retrieve and compare the saved incident
        saved = self._call(result, "get_ms", "GET", url, session=self.session)
        if saved.status != 200:
            self._fail(result, "retrieve", saved)
            return
        if last is not None:
            result.check(
                "persistence",
                "the saved incident equals the last response (stable fields)",
                stable_view(saved.body) == stable_view(last),
            )
        result.check(
            "persistence",
            "retrieval is still durable",
            get(saved.body, "meta", "persistence") == "durable",
        )
        view = stable_view(saved.body)
        # 11. another session
        other = self._call(result, None, "GET", url, session=self.new_session())
        result.check(
            "session_isolation",
            "another session gets 404 incident_not_found",
            other.status == 404 and error_code(other.body) == "incident_not_found",
        )
        try:
            IncidentResponse.model_validate(saved.body)
            result.check(
                "persistence", "the saved body satisfies the IncidentResponse schema", True
            )
        except ValueError:
            result.check(
                "persistence", "the saved body satisfies the IncidentResponse schema", False
            )
        # 12. restart state: stable fields only, no draft text
        self.state["expected"] = view
        result.observed.update(
            {
                "status": view["status"],
                "revision": view["revision"],
                "draft_state": view["draft_state"],
                "persisted_draft": persisted_draft_kind(saved.body),
            }
        )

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
            incident_id = self.state["incident_id"]
            expected = self.state["expected"]
        except (OSError, ValueError, KeyError):
            self.say(
                "refused: the state or the report cannot be read, or the live run saved no incident"
            )
            return EXIT_REFUSED
        if self.report.get("restart_verification"):
            self.say("refused: restart verification is already recorded in this report")
            return EXIT_REFUSED
        self.mutating_requests = 0
        result = Result("restart: saved incident")
        url = f"{PREFIX}/incidents/{incident_id}"
        fetched = self._call(result, None, "GET", url, session=self.session)
        if fetched.status == 404:
            result.error = {
                "step": "incident",
                "http_status": 404,
                "code": error_code(fetched.body),
                "category": "persistence",
            }
            result.notes.append("the incident is missing or has expired (incidents last 24 hours)")
            result.status = "incomplete"
        else:
            now = self.today()
            view = stable_view(fetched.body) if fetched.status == 200 else {}
            result.check("persistence", "incident HTTP 200 after restart", fetched.status == 200)
            for key, label in (
                ("revision", "revision unchanged"),
                ("status", "status unchanged"),
                ("timeline", "timeline unchanged (codes, actors and server times)"),
                ("draft_facts_digest", "draft facts digest unchanged"),
                ("draft_digest", "draft content unchanged"),
                ("ai_drafts", "AI allowance unchanged"),
                ("expires_at", "expiry unchanged"),
                ("facts", "confirmed facts unchanged"),
                ("demo_reference", "demo reference unchanged"),
            ):
                result.check("persistence", label, view.get(key) == expected.get(key))
            result.check(
                "persistence",
                "incident is still durable",
                get(fetched.body, "meta", "persistence") == "durable",
            )
            result.check(
                "persistence",
                "the incident has not expired",
                bool(view)
                and datetime.fromisoformat(view["expires_at"].replace("Z", "+00:00")) > now,
            )
            other = self._call(result, None, "GET", url, session=self.new_session())
            result.check(
                "session_isolation",
                "another session still gets 404",
                other.status == 404 and error_code(other.body) == "incident_not_found",
            )
        result.settle()
        ok = result.status == "pass"
        persisted = self.state.get("persisted_draft")
        if persisted != "ai_live":
            result.notes.append(
                "the saved draft is not a live AI draft, so this restart check does not verify "
                "AI draft persistence"
            )
        outcomes = dict(self.report.get("outcomes") or live_outcomes_unknown())
        outcomes["restart_verification"] = "pass" if ok else "fail"
        outcomes["ai_draft_persistence_after_restart"] = (
            "verified" if ok and persisted == "ai_live" else "not_verified"
        )
        outcomes["overall"] = (
            "pass"
            if ok and outcomes.get("ai_generation") == "pass" and persisted == "ai_live"
            else "fail"
        )
        self.report["outcomes"] = outcomes
        self.report["restart_verification"] = {
            "status": "pass" if ok else "fail",
            "date": self.today().date().isoformat(),
            "provider": modes.get("ai_provider"),
            "persistence_mode": modes.get("persistence"),
            "mutating_requests_made": self.mutating_requests,
            "record": result.as_dict(),
        }
        self._write_json(self.report_path, self.report, forbidden=[self.session])
        self.say(
            f"  {result.name}: {result.status.upper()}"
            + (f" ({result.category})" if result.category else "")
        )
        self.say(
            f"  AI draft persistence after restart: "
            f"{outcomes['ai_draft_persistence_after_restart'].upper().replace('_', ' ')}"
            + ("" if persisted == "ai_live" else f" (saved draft: {persisted or 'none'})")
        )
        self.say(f"  overall: {outcomes['overall'].upper()}")
        if ok and not keep_state:
            self.state_path.unlink(missing_ok=True)
            self.say("temporary session state removed")
        elif not ok:
            self.say("some checks failed: the session state was kept so you can investigate")
        return EXIT_OK if ok else EXIT_FAILED


def ensure_private_location(path: Path) -> Path:
    """Reports and state live only under the git-ignored artifacts directory."""
    resolved = path.resolve()
    if ARTIFACTS.resolve() not in resolved.parents:
        raise Refused("report and state files must live under backend/artifacts/evaluations/")
    return resolved


def main(argv: list[str] | None = None, *, http: Http | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--dry-run", action="store_true", help="validate and print the plan (default)"
    )
    mode.add_argument("--live", action="store_true", help="run the one live scenario")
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
        "--expected-complaint-prompt",
        default=EXPECTED_COMPLAINT_PROMPT,
        help="the complaint prompt version a successful AI draft must report (v1 or v2)",
    )
    parser.add_argument(
        "--keep-state", action="store_true", help="keep the state after a passing restart check"
    )
    args = parser.parse_args(argv)
    try:
        base = validate_base_url(args.base_url)
        if not (args.live or args.verify_restart):
            return dry_run(base, (datetime.now(UTC) - timedelta(days=1)).date().isoformat())
        verifier = Verifier(
            http or UrllibHttp(base),
            expected_model=args.expected_model,
            expected_complaint_prompt=args.expected_complaint_prompt,
            report_path=ensure_private_location(args.output),
            state_path=ensure_private_location(args.state_file),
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
