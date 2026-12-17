"""Demonstrate the Phase 3 protect-and-resolve journeys against a LOCAL mock backend.

From ``backend/``:

    uv run uvicorn app.main:create_app --factory            # in one terminal (mock is the default)
    uv run python -m scripts.demo_incident_journey            # in another
    uv run python -m scripts.demo_incident_journey --scenario hero --language hi
    uv run python -m scripts.demo_incident_journey --scenario B --base-url http://127.0.0.1:8765

It talks to ``http://127.0.0.1:8000`` by default. It refuses any non-loopback address, ignores proxy
settings, never follows a redirect, and refuses any backend that is not in mock AI mode, so it can
never trigger a paid AI call. Every journey uses its own fresh demo session. No session id is ever
printed. Everything is synthetic. It submits no complaint anywhere, executes no payment and never
connects to a database (it only speaks HTTP to the local API).

Scenarios: ``hero`` (the integrated demonstration) and A to I of the Phase 3 design:
A unpaid proposed payment, B paid the wrong amount, C wrong recipient, D sensitive information
possibly shared, E suspicious message with nothing paid, F insufficient information, G Hindi
guidance and complaint, H retrieval of the saved incident, I another session. (Retrieval after a
server RESTART needs PostgreSQL: see ``scripts/verify_live_incident_journey.py --verify-restart``.
Scenario J, the AI provider being unavailable, needs a failing provider and is covered by the
automated tests.)

Exit status: 0 all checks passed, 1 a check failed, 2 the target was refused or unreachable.
"""

import argparse
import json
import sys
import textwrap
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib import error, request
from urllib.parse import urlparse

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.ai.mock.provider import load_fixtures  # noqa: E402
from app.services.incidents.facts import customer_today  # noqa: E402

LOOPBACK = {"127.0.0.1", "localhost", "::1"}
TIMEOUT_SECONDS = 10
SESSION_HEADER = "X-Demo-Session-Id"
SAMPLES = {f.id: f.samples[0] for f in load_fixtures() if f.samples}
PREFIX = "/api/v1"
SECRET_LOOKING_NOTE = (
    "I typed my OTP 482913 into a link by mistake"  # synthetic, redacted by the API
)
LOSS_WORDS = ("lost", "loss", "stolen", "transferred", "deducted", "refund", "investigation")


class Refused(Exception):
    """The target is not acceptable. Nothing was sent."""


class _NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001
        raise Refused("the server answered with a redirect. This script never follows redirects")


@dataclass
class Api:
    base: str
    session: str = field(default_factory=lambda: str(uuid.uuid4()))
    calls: int = 0
    # The time incident dates are worked out from. Real time by default. A test passes the clock it
    # gives the application, so the date the script sends and the date the server checks agree.
    clock: Callable[[], datetime] = field(default=lambda: datetime.now(UTC), repr=False)

    def __post_init__(self) -> None:
        self.opener = request.build_opener(request.ProxyHandler({}), _NoRedirect)  # no proxies

    def call(self, method, path, body=None, *, session=None):
        headers = {}
        data = None
        if session is not False:
            headers[SESSION_HEADER] = session or self.session
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        req = request.Request(self.base + path, data=data, headers=headers, method=method)
        self.calls += 1
        try:
            with self.opener.open(req, timeout=TIMEOUT_SECONDS) as response:  # noqa: S310
                return response.status, json.loads(response.read() or b"null"), response.headers
        except error.HTTPError as exc:
            return exc.code, json.loads(exc.read() or b"null"), exc.headers


@dataclass
class Report:
    name: str
    lines: list[str] = field(default_factory=list)
    checks: list[tuple[str, bool]] = field(default_factory=list)

    def note(self, line: str) -> None:
        self.lines.append(line)

    def check(self, label: str, condition: object) -> bool:
        self.checks.append((label, bool(condition)))
        return bool(condition)

    @property
    def passed(self) -> bool:
        return bool(self.checks) and all(ok for _, ok in self.checks)

    def show(self) -> None:
        print(f"\n=== {self.name}")
        for line in self.lines:
            for wrapped in textwrap.wrap(line, 96, subsequent_indent="      ") or [""]:
                print(f"  {wrapped}")
        for label, ok in self.checks:
            print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
        print(f"  => {'PASS' if self.passed else 'FAIL'}")


# ---- helpers ----------------------------------------------------------------------------------


def yesterday(now: datetime) -> str:
    """The day before today on the India calendar: the server's rule for incident dates."""
    return (customer_today(now) - timedelta(days=1)).isoformat()


def codes(plan: dict) -> list[str]:
    return [a["code"] for a in plan["actions"]]


def says_no_loss(plan: dict) -> bool:
    text = " ".join(
        [
            plan["situation"]["headline"],
            plan["situation"]["summary"],
            *(a["text"] for a in plan["actions"]),
        ]
    ).lower()
    # The Chakshu note says the channel is "not for reporting a loss of money": a negation.
    text = text.replace("not for reporting a loss of money", "")
    return not any(word in text for word in LOSS_WORDS)


def facts(api: Api, language: str, **extra) -> dict:
    body = {
        "primary_category": "incorrect_amount",
        "payment_status": "made_by_customer",
        "sensitive_info_shared": "no",
        "reported_amount": "4999.00",
        "intended_amount": "499.00",
        "payment_method": "upi",
        "incident_date": yesterday(api.clock()),
        "reported_problems": ["wrong_amount"],
        "language": language,
    }
    body.update(extra)
    return {k: v for k, v in body.items() if v is not None}


def create(api: Api, report: Report, language: str, **extra) -> dict:
    status, body, headers = api.call(
        "POST", f"{PREFIX}/incidents", {**facts(api, language, **extra), "customer_confirmed": True}
    )
    report.check("incident created (HTTP 201)", status == 201)
    report.check(
        "Location points at the incident",
        headers.get("Location") == f"{PREFIX}/incidents/{body.get('incident_id')}",
    )
    return body


def draft(api: Api, incident_id: str, mode: str, language: str) -> tuple[int, dict]:
    body: dict = {"mode": mode, "language": language}
    if mode == "ai":
        body["consent_external_ai"] = True
    status, result, _ = api.call("POST", f"{PREFIX}/incidents/{incident_id}/draft", body)
    return status, result


def patch(api: Api, incident_id: str, body: dict, *, session=None) -> tuple[int, dict]:
    status, result, _ = api.call(
        "PATCH", f"{PREFIX}/incidents/{incident_id}", body, session=session
    )
    return status, result


def analyse_and_assess(api: Api, report: Report, language: str) -> tuple[str, str, dict]:
    status, analysis, _ = api.call(
        "POST", f"{PREFIX}/analysis/text", {"text": SAMPLES["pay_electricity_499_pending"]}
    )
    report.check("analysis of the INR 499 electricity message (HTTP 201)", status == 201)
    requested = (analysis["result"].get("requested_amount") or {}).get("amount")
    report.note(f"message asks for INR {requested}")
    status, assessment, _ = api.call(
        "POST",
        f"{PREFIX}/payments/assess",
        {
            "analysis_id": analysis["analysis_id"],
            "proposed_payment": {
                "amount": "4999.00",
                "currency": "INR",
                "recipient": {"merchant_id": "mch_sunrise_power"},
            },
            "language": language,
        },
    )
    report.check("proposed INR 4999 assessed (HTTP 201)", status == 201)
    return analysis["analysis_id"], assessment["assessment_id"], assessment


# ---- scenarios --------------------------------------------------------------------------------


def hero(api: Api, language: str) -> Report:
    r = Report("hero. INR 499 bill, INR 4999 proposed, then a separate customer-reported payment")
    analysis_id, assessment_id, assessment = analyse_and_assess(api, r, language)
    comparison = assessment["amounts"]["comparison"]
    r.note(
        f"proposed 4999.00, expected {assessment['amounts']['expected']['amount']}, "
        f"difference {comparison['difference']}, outcome {assessment['outcome']}"
    )
    r.check("difference 4500.00", comparison["difference"] == "4500.00")
    r.check("strong warning", assessment["outcome"] == "strong_warning")
    r.check("payment_executed is false", assessment["meta"]["payment_executed"] is False)

    status, plan, _ = api.call(
        "POST",
        f"{PREFIX}/protection/plan",
        {
            "analysis_id": analysis_id,
            "assessment_id": assessment_id,
            "payment_status": "not_made",
            "sensitive_info_shared": "no",
            "language": language,
        },
    )
    r.check("unpaid protection plan (HTTP 200)", status == 200)
    r.check("the plan says nothing was paid", plan["situation"]["key"] == "not_made_with_proposal")
    r.check("no completed payment, loss or refund is implied", says_no_loss(plan))
    r.check("no discrepancy is invented for an unpaid payment", plan["discrepancy"] is None)
    r.check("the plan made no AI call", plan["meta"]["ai_used"] is False)
    r.note(f"unpaid plan: {plan['situation']['headline']}")

    # A clearly separate scenario: the CUSTOMER now says they did pay. Nothing is inferred.
    r.note("-- separate scenario: the customer explicitly reports having paid INR 4999 --")
    incident = create(
        api,
        r,
        language,
        analysis_id=analysis_id,
        assessment_id=assessment_id,
        description=SECRET_LOOKING_NOTE,
    )
    iid = incident["incident_id"]
    r.check(
        "status guidance_available, revision 1",
        (incident["status"], incident["revision"]) == ("guidance_available", 1),
    )
    r.check(
        "intended 499.00 (from the assessment) and reported 4999.00 (from the customer)",
        incident["facts"]["intended_amount"] == "499.00"
        and incident["facts"]["reported_amount"] == "4999.00",
    )
    r.check(
        "prefilled intended amount is labelled",
        incident["intended_amount_provenance"] == "prefilled_from_assessment",
    )
    r.check(
        "reported discrepancy INR 4500.00 (over, customer reported)",
        incident["plan"]["discrepancy"]
        == {
            "difference": "4500.00",
            "direction": "over",
            "basis": "customer_reported",
            "currency": "INR",
        },
    )
    r.check(
        "the typed secret was redacted and a warning returned",
        "482913" not in incident["facts"]["description"]
        and incident["warnings"] == ["sensitive_value_removed"],
    )
    r.check(
        "a demo reference, not a complaint number",
        incident["demo_reference"].startswith("KVC-DEMO-"),
    )

    status, template = draft(api, iid, "template", language)
    r.check(
        "template draft (HTTP 200), no AI allowance used",
        status == 200 and template["ai_drafts"]["used"] == 0,
    )
    r.check(
        "template is labelled template",
        template["draft"]["generation"]["execution"] == "template"
        and template["draft"]["generation"]["ai_used"] is False,
    )
    status, ai = draft(api, iid, "ai", language)
    generation = ai["draft"]["generation"]
    r.check("mock-AI draft with consent (HTTP 200)", status == 200)
    r.check(
        "labelled mock, never live",
        generation["execution"] == "mock" and generation["provider"] == "mock",
    )
    d = ai["draft"]["discrepancy"]
    r.check(
        "intended, reported and difference are exact in the draft",
        (d["intended_amount"], d["reported_amount"], d["difference"])
        == ("499.00", "4999.00", "4500.00"),
    )
    copy = ai["draft"]["copy_text"]
    r.check(
        "the formatted amounts appear in the copy text",
        all(x in copy for x in ("₹499", "₹4,999", "₹4,500")),
    )
    r.check("no unresolved placeholder", "[[" not in copy)
    r.check(
        "the redacted note is not part of the draft",
        "482913" not in copy and "link" not in copy.lower(),
    )
    r.note(f"draft subject: {ai['draft']['subject']}")

    status, edited = patch(
        api,
        iid,
        {
            "action": "update_facts",
            "customer_confirmed": True,
            "facts": {
                **facts(api, language, analysis_id=analysis_id, assessment_id=assessment_id),
                "reported_amount": "5999.00",
            },
        },
    )
    r.check("facts updated (HTTP 200)", status == 200)
    r.check(
        "the earlier draft is stale and not returned",
        edited["draft_state"] == "stale"
        and edited["draft"] is None
        and edited["stale_draft_notice"],
    )
    r.check(
        "the plan follows the new facts (5500.00)",
        edited["plan"]["discrepancy"]["difference"] == "5500.00",
    )
    status, blocked = patch(api, iid, {"action": "mark_reviewed"})
    r.check(
        "a stale draft cannot be marked reviewed (409)",
        status == 409 and blocked["error"]["code"] == "invalid_transition",
    )
    status, fresh = draft(api, iid, "template", language)
    r.check(
        "explicit regeneration gives a current draft for the new facts",
        status == 200
        and fresh["draft_state"] == "current"
        and fresh["draft"]["discrepancy"]["difference"] == "5500.00",
    )
    status, reviewed = patch(api, iid, {"action": "mark_reviewed"})
    r.check("draft marked reviewed", status == 200 and reviewed["status"] == "customer_reviewed")
    status, reported = patch(api, iid, {"action": "report_external_submission", "channel": "bank"})
    external = reported.get("external_submission") or {}
    r.check(
        "external submission is customer-reported and unverified",
        status == 200
        and external.get("reported_by") == "customer"
        and external.get("verified") is False
        and reported["meta"]["complaint_submitted"] is False,
    )
    status, closed = patch(api, iid, {"action": "close"})
    r.check("incident closed", status == 200 and closed["status"] == "closed_by_customer")
    r.note("timeline: " + ", ".join(e["code"] for e in closed["timeline"]))
    status, other, _ = api.call("GET", f"{PREFIX}/incidents/{iid}", session=str(uuid.uuid4()))
    r.check(
        "another session gets HTTP 404",
        status == 404 and other["error"]["code"] == "incident_not_found",
    )
    status, after, _ = api.call("GET", f"{PREFIX}/incidents/{iid}")
    r.check(
        "the closed incident is still readable",
        status == 200 and after["status"] == "closed_by_customer",
    )
    status, again = patch(api, iid, {"action": "close"})
    status2, again2 = draft(api, iid, "template", language)
    r.check(
        "closed incident rejects changes (409 incident_closed)",
        status == status2 == 409
        and again["error"]["code"] == again2["error"]["code"] == "incident_closed",
    )
    return r


def scenario_a(api: Api, language: str) -> Report:
    r = Report("A. Unpaid proposed payment of INR 4999 for an INR 499 request")
    analysis_id, assessment_id, _ = analyse_and_assess(api, r, language)
    status, plan, _ = api.call(
        "POST",
        f"{PREFIX}/protection/plan",
        {
            "analysis_id": analysis_id,
            "assessment_id": assessment_id,
            "payment_status": "not_made",
            "language": language,
            "sensitive_info_shared": "no",
        },
    )
    r.check("plan (HTTP 200)", status == 200)
    r.check("no loss, refund or transfer is implied", says_no_loss(plan))
    r.check(
        "no cyber-fraud reporting is suggested for an unpaid request",
        "report_cyber_fraud" not in codes(plan),
    )
    r.check(
        "the 4999 amount is only context about the proposed payment",
        plan["context"]["proposed_amount"]["amount"] == "4999.00" and plan["discrepancy"] is None,
    )
    r.note(plan["situation"]["summary"])
    return r


def scenario_b(api: Api, language: str) -> Report:
    r = Report("B. Paid INR 4999, meant INR 499")
    incident = create(api, r, language)
    d = incident["plan"]["discrepancy"]
    r.check(
        "difference 4500.00, customer reported",
        d["difference"] == "4500.00" and d["basis"] == "customer_reported",
    )
    status, body = draft(api, incident["incident_id"], "template", language)
    r.check(
        "draft carries the same discrepancy",
        body["draft"]["discrepancy"]["difference"] == "4500.00",
    )
    r.check("no AI call for a template draft", body["ai_drafts"]["used"] == 0)
    r.note(f"actions: {', '.join(codes(incident['plan']))}")
    return r


def scenario_c(api: Api, language: str) -> Report:
    r = Report("C. Payment to an unintended recipient")
    incident = create(
        api,
        r,
        language,
        primary_category="incorrect_recipient",
        reported_problems=["wrong_recipient"],
        intended_amount=None,
        reported_amount="2500.00",
    )
    status, body = draft(api, incident["incident_id"], "template", language)
    text = body["draft"]["copy_text"]
    r.check(
        "no recipient identity or handle is invented",
        "@" not in text and "merchant" not in text.lower(),
    )
    r.check("no discrepancy without an intended amount", body["draft"]["discrepancy"] is None)
    r.check(
        "no provider-complaint claim of fraud", "report_cyber_fraud" not in codes(incident["plan"])
    )
    return r


def scenario_d(api: Api, language: str) -> Report:
    r = Report("D. Sensitive information possibly shared (types only)")
    status, plan, _ = api.call(
        "POST",
        f"{PREFIX}/protection/plan",
        {
            "payment_status": "not_made",
            "sensitive_info_shared": "yes",
            "shared_info_types": ["otp"],
            "language": language,
        },
    )
    r.check("plan (HTTP 200)", status == 200)
    r.check(
        "protective guidance",
        {"reset_credentials_officially", "watch_account_alerts"} <= set(codes(plan)),
    )
    r.check("a note tells the customer not to share more", bool(plan["situation"]["note"]))
    r.check(
        "classified as sensitive information shared",
        plan["classification"]["primary_category"] == "sensitive_information_shared",
    )
    return r


def scenario_e(api: Api, language: str) -> Report:
    r = Report("E. Suspicious message, nothing paid or shared")
    status, plan, _ = api.call(
        "POST",
        f"{PREFIX}/protection/plan",
        {
            "payment_status": "not_made",
            "sensitive_info_shared": "no",
            "reported_problems": ["suspicious_request"],
            "language": language,
        },
    )
    r.check(
        "preventive plan",
        plan["classification"]["primary_category"] == "suspicious_payment_request",
    )
    r.check("do not pay yet", "do_not_pay_until_checked" in codes(plan))
    r.check("no loss wording", says_no_loss(plan))
    return r


def scenario_f(api: Api, language: str) -> Report:
    r = Report("F. Insufficient information")
    status, plan, _ = api.call("POST", f"{PREFIX}/protection/plan", {"language": language})
    r.check(
        "the plan asks for the missing answers",
        plan["needs_more_information"] == ["payment_status", "sensitive_info_shared"],
    )
    r.check(
        "nothing is claimed", plan["classification"]["other_reason"] == "insufficient_information"
    )
    return r


def scenario_g(api: Api, language: str) -> Report:  # always Hindi
    r = Report("G. Hindi guidance and complaint with identical numbers")
    status, plan_hi, _ = api.call("POST", f"{PREFIX}/protection/plan", {**facts(api, "hi")})
    status, plan_en, _ = api.call("POST", f"{PREFIX}/protection/plan", {**facts(api, "en")})
    r.check("same actions in both languages", codes(plan_hi) == codes(plan_en))
    r.check(
        "Hindi headline", any("\u0900" <= ch <= "\u097f" for ch in plan_hi["situation"]["headline"])
    )
    incident = create(api, r, "hi")
    status, ai = draft(api, incident["incident_id"], "ai", "hi")
    d = ai["draft"]["discrepancy"]
    r.check(
        "Hindi AI-mode draft (mock) keeps 499 / 4999 / 4500",
        (d["intended_amount"], d["reported_amount"], d["difference"])
        == ("499.00", "4999.00", "4500.00"),
    )
    r.check("Hindi text", any("\u0900" <= ch <= "\u097f" for ch in ai["draft"]["subject"]))
    r.note("Hindi text is machine-authored and has not had independent human review")
    return r


def scenario_h(api: Api, language: str) -> Report:
    r = Report("H. Retrieval of the saved incident")
    incident = create(api, r, language)
    iid = incident["incident_id"]
    draft(api, iid, "template", language)
    status, saved, _ = api.call("GET", f"{PREFIX}/incidents/{iid}")
    r.check("same session HTTP 200", status == 200)
    r.check(
        "status, draft and timeline are as saved",
        saved["draft_state"] == "current"
        and [e["code"] for e in saved["timeline"]] == ["incident_created", "draft_generated"],
    )
    r.note("a server RESTART is checked by verify_live_incident_journey.py --verify-restart")
    return r


def scenario_i(api: Api, language: str) -> Report:
    r = Report("I. A different session cannot reach the incident")
    incident = create(api, r, language)
    iid = incident["incident_id"]
    stranger = str(uuid.uuid4())
    results = [
        api.call("GET", f"{PREFIX}/incidents/{iid}", session=stranger)[:2],
        patch(api, iid, {"action": "close"}, session=stranger),
        api.call(
            "POST",
            f"{PREFIX}/incidents/{iid}/draft",
            {"mode": "template", "language": language},
            session=stranger,
        )[:2],
    ]
    r.check("GET, PATCH and draft all answer 404", all(x[0] == 404 for x in results))
    r.check(
        "the same incident_not_found body",
        {x[1]["error"]["code"] for x in results} == {"incident_not_found"},
    )
    status, still, _ = api.call("GET", f"{PREFIX}/incidents/{iid}")
    r.check("the owner's incident is untouched", status == 200 and still["revision"] == 1)
    return r


SCENARIOS = {
    "hero": hero,
    "A": scenario_a,
    "B": scenario_b,
    "C": scenario_c,
    "D": scenario_d,
    "E": scenario_e,
    "F": scenario_f,
    "G": scenario_g,
    "H": scenario_h,
    "I": scenario_i,
}


# ---- target checks ----------------------------------------------------------------------------


def check_target(base_url: str) -> str:
    parsed = urlparse(base_url)
    if parsed.scheme not in ("http", "https") or parsed.hostname not in LOOPBACK:
        raise Refused("only a loopback address (127.0.0.1, localhost) is allowed by this script")
    if (
        parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or parsed.path not in ("", "/")
    ):
        raise Refused("the base URL must be a plain scheme, host and port")
    return base_url.rstrip("/")


def check_ready(api: Api) -> None:
    try:
        status, body, _ = api.call("GET", f"{PREFIX}/health/ready", session=False)
    except (error.URLError, OSError, TimeoutError):
        raise Refused(f"no backend answered at {api.base}. Start it first (see --help)") from None
    if status != 200:
        raise Refused(f"the backend is not ready (HTTP {status})")
    if body["modes"]["ai_execution_mode"] != "mock":
        raise Refused("the backend is not in mock AI mode. This script refuses to use live AI")


def run(
    base_url: str,
    scenario: str,
    language: str,
    *,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> int:
    """Run the scenarios. `clock` is real time unless a test shares its application clock."""
    base = check_target(base_url)
    check_ready(Api(base, clock=clock))
    chosen = SCENARIOS if scenario == "all" else {scenario: SCENARIOS[scenario]}
    print(f"Paytm Kavach incident demo (mock mode, synthetic data, language={language})")
    reports = []
    for key, scenario_fn in chosen.items():
        language_used = "hi" if key == "G" else language
        try:
            report = scenario_fn(
                Api(base, clock=clock), language_used
            )  # a fresh session per journey
        except (AssertionError, KeyError, TypeError, IndexError, error.URLError, OSError) as exc:
            report = Report(scenario_fn.__name__)
            report.check(f"scenario ran ({type(exc).__name__})", False)
        report.show()
        reports.append(report)
    failed = [r.name for r in reports if not r.passed]
    print(
        f"\n{len(reports) - len(failed)}/{len(reports)} scenarios passed. "
        "No complaint was submitted and no payment was made."
    )
    for name in failed:
        print(f"  failed: {name}", file=sys.stderr)
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--scenario", default="all", choices=["all", *SCENARIOS])
    parser.add_argument("--language", default="en", choices=["en", "hi"])
    args = parser.parse_args(argv)
    try:
        return run(args.base_url, args.scenario, args.language)
    except Refused as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
