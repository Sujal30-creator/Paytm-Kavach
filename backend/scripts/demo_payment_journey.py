"""Demonstrate the payment verification journeys against a LOCAL mock backend.

From ``backend/``:

    uv run uvicorn app.main:create_app --factory            # in one terminal
    uv run python -m scripts.demo_payment_journey            # in another
    uv run python -m scripts.demo_payment_journey --scenario overpayment --language hi

It talks to ``http://127.0.0.1:8000`` by default. It refuses any non-loopback address and any
backend that is not in mock AI mode, so it can never trigger a paid AI call. A fresh demo session is
generated for each run and is never printed. Everything is synthetic. Exit status: 0 all checks
passed, 1 a check failed, 2 the target was refused or unreachable.
"""

import argparse
import json
import sys
import textwrap
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from urllib import error, request
from urllib.parse import urlparse

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
from app.ai.mock.provider import load_fixtures  # noqa: E402

IMAGE = BACKEND / "tests" / "ai" / "eval" / "images" / "hi_electricity_1200.png"
LOOPBACK = {"127.0.0.1", "localhost", "::1"}
TIMEOUT_SECONDS = 10
SESSION_HEADER = "X-Demo-Session-Id"
SAMPLES = {f.id: f.samples[0] for f in load_fixtures() if f.samples}


class Refused(Exception):
    """The target is not acceptable. Nothing was sent."""


@dataclass
class Api:
    base: str
    session: str
    calls: int = 0

    def call(self, method, path, body=None, *, session=None, files=None):
        headers = {}
        data = None
        if session is not False:
            headers[SESSION_HEADER] = session or self.session
        if files is not None:
            boundary = uuid.uuid4().hex
            name, content = files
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
        elif body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        req = request.Request(self.base + path, data=data, headers=headers, method=method)
        self.calls += 1
        try:
            with request.urlopen(req, timeout=TIMEOUT_SECONDS) as response:  # noqa: S310
                return response.status, json.loads(response.read() or b"null"), response.headers
        except error.HTTPError as exc:
            return exc.code, json.loads(exc.read() or b"null"), exc.headers


@dataclass
class Report:
    name: str
    expected: str = "-"
    proposed: str = "-"
    outcome: str = "-"
    difference: str = "-"
    recipient: str = "-"
    headline: str = ""
    body: str = ""
    checks: list[tuple[str, bool]] = field(default_factory=list)

    def check(self, label: str, condition: bool) -> None:
        self.checks.append((label, bool(condition)))

    @property
    def passed(self) -> bool:
        return all(ok for _, ok in self.checks)

    def show(self) -> None:
        print(f"\n=== {self.name}")
        print(f"  expected amount : {self.expected}")
        print(f"  proposed amount : {self.proposed}")
        print(f"  outcome         : {self.outcome}")
        print(f"  difference      : {self.difference}")
        print(f"  recipient       : {self.recipient}")
        if self.headline:
            print(f"  headline        : {self.headline}")
            for line in textwrap.wrap(self.body, 92):
                print(f"    {line}")
        for label, ok in self.checks:
            print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
        print(f"  => {'PASS' if self.passed else 'FAIL'}")


def payment(analysis_id, amount, merchant=None, language="en", **extra):
    proposed = {"amount": amount, "currency": "INR"}
    if merchant:
        proposed["recipient"] = {"merchant_id": merchant}
    return {"analysis_id": analysis_id, "proposed_payment": proposed, "language": language, **extra}


def analyse_text(api, fixture):
    status, body, _ = api.call("POST", "/api/v1/analysis/text", {"text": SAMPLES[fixture]})
    assert status == 201, f"analysis failed with {status}"
    return body["analysis_id"]


def analyse_screenshot(api):
    status, body, _ = api.call(
        "POST", "/api/v1/analysis/image", files=(IMAGE.name, IMAGE.read_bytes())
    )
    assert status == 201, f"screenshot analysis failed with {status}"
    return body["analysis_id"]


def assess(api, report, body, expected_status=201):
    status, result, headers = api.call("POST", "/api/v1/payments/assess", body)
    report.check(f"HTTP {expected_status}", status == expected_status)
    if status == 201:
        report.proposed = result["amounts"]["proposed"]["amount"]
        expected = result["amounts"]["expected"]
        report.expected = f"{expected['amount']} ({expected['source']})" if expected else "none yet"
        report.outcome = result["outcome"]
        comparison = result["amounts"]["comparison"]
        report.difference = comparison["difference"] if comparison else "-"
        report.recipient = result["recipient"]["status"]
        report.headline, report.body = result["warning"]["headline"], result["warning"]["body"]
        report.check("a payment was not executed", result["meta"]["payment_executed"] is False)
    return result


def confirm(api, analysis_id, body):
    return api.call("POST", f"/api/v1/analysis/{analysis_id}/confirm", body)


# ---- scenarios --------------------------------------------------------------------------------
def matching(api, language):
    r = Report("1. Matching electricity payment")
    result = assess(
        api,
        r,
        payment(
            analyse_text(api, "pay_electricity_499_pending"),
            "499.00",
            "mch_sunrise_power",
            language,
        ),
    )
    r.check("no detected mismatch", result["outcome"] == "no_detected_mismatch")
    r.check("difference 0.00", result["amounts"]["comparison"]["difference"] == "0.00")
    return r


def overpayment(api, language):
    r = Report("2. INR 499 requested, INR 4999 entered")
    result = assess(
        api,
        r,
        payment(
            analyse_text(api, "pay_electricity_499_pending"),
            "4999.00",
            "mch_sunrise_power",
            language,
        ),
    )
    r.check("strong warning", result["outcome"] == "strong_warning")
    r.check("difference 4500.00", r.difference == "4500.00")
    return r


def recipient_mismatch(api, language):
    r = Report("3. Right amount, different payee")
    result = assess(
        api,
        r,
        payment(
            analyse_text(api, "pay_gas_799_to_handle"), "799.00", "mch_greenfield_water", language
        ),
    )
    r.check("recipient mismatch", r.recipient == "mismatch")
    r.check(
        "signal recipient_mismatch", "recipient_mismatch" in [s["code"] for s in result["signals"]]
    )
    return r


def screenshot_confirmation(api, language):
    r = Report("4. Hindi screenshot: confirm INR 1200, then pay INR 12000")
    analysis = analyse_screenshot(api)
    body = payment(analysis, "12000.00", "mch_ujala_vidyut", language)
    before = assess(api, r, body)
    r.check("confirmation required first", before["outcome"] == "confirmation_required")
    candidate = before["confirmation"]["candidates"][0]
    status, confirmed, _ = confirm(
        api, analysis, {"action": "confirm", "candidate_id": candidate["candidate_id"]}
    )
    r.check("candidate confirmed (HTTP 200)", status == 200 and confirmed["revision"] == 1)
    after = assess(api, r, {**body, "confirmation_id": confirmed["confirmation_id"]})
    r.check("strong warning after confirmation", after["outcome"] == "strong_warning")
    r.check("difference 10800.00", r.difference == "10800.00")
    r.check(
        "provenance customer_confirmed",
        after["amounts"]["expected"]["source"] == "customer_confirmed",
    )
    return r


def total_due(api, language):
    r = Report("5. The original bill total is entered by mistake")
    result = assess(
        api,
        r,
        payment(analyse_text(api, "multiple_amounts_unambiguous"), "1500.00", None, language),
    )
    related = result["amounts"]["comparison"]["related_amount"]
    r.check("matches the total due", related and related["reason"] == "proposed_matches_total_due")
    return r


def competing(api, language):
    r = Report("6. Competing amounts need a choice")
    analysis = analyse_text(api, "multiple_amounts_ambiguous")
    body = payment(analysis, "1000.00", None, language)
    before = assess(api, r, body)
    r.check("confirmation required", before["outcome"] == "confirmation_required")
    r.check("two candidates", len(before["confirmation"]["candidates"]) == 2)
    status, _, _ = confirm(api, analysis, {"action": "confirm", "candidate_id": "c2"})
    after = assess(api, r, body)
    r.check(
        "chosen amount matches", status == 200 and after["amounts"]["comparison"]["exact_match"]
    )
    return r


def completed(api, language):
    r = Report("7. Completed-payment message")
    result = assess(
        api,
        r,
        payment(
            analyse_text(api, "pay_confirmation_water"), "1250.00", "mch_greenfield_water", language
        ),
    )
    r.check(
        "completed payment context",
        "completed_payment_context" in [s["code"] for s in result["signals"]],
    )
    r.check("review required", result["outcome"] == "review_required")
    return r


def significant_correction(api, language):
    r = Report("8. Significant customer correction (1200 -> 12000)")
    analysis = analyse_screenshot(api)
    status, body, _ = confirm(
        api, analysis, {"action": "correct", "amount": "12000.00", "currency": "INR"}
    )
    r.check(
        "correction accepted",
        status == 200 and body["expected_amount"]["original_extracted_amount"] == "1200.00",
    )
    result = assess(api, r, payment(analysis, "12000.00", "mch_ujala_vidyut", language))
    r.check(
        "signal significant_customer_correction",
        "significant_customer_correction" in [s["code"] for s in result["signals"]],
    )
    r.check("review required, not strong", result["outcome"] == "review_required")
    return r


def saved_retrieval(api, language):
    r = Report("9. Saved assessment retrieval")
    analysis = analyse_text(api, "pay_electricity_499_pending")
    saved = assess(api, r, payment(analysis, "4999.00", "mch_sunrise_power", language))
    status, again, _ = api.call("GET", f"/api/v1/payments/assessments/{saved['assessment_id']}")
    r.check("same session HTTP 200", status == 200)
    r.check(
        "identical stored result",
        again["outcome"] == saved["outcome"] and again["warning"] == saved["warning"],
    )
    return r


def isolation(api, language):
    r = Report("10. A different session cannot read it")
    analysis = analyse_text(api, "pay_electricity_499_pending")
    saved = assess(api, r, payment(analysis, "499.00", "mch_sunrise_power", language))
    other = str(uuid.uuid4())
    status, body, _ = api.call(
        "GET", f"/api/v1/payments/assessments/{saved['assessment_id']}", session=other
    )
    r.check(
        "other session HTTP 404", status == 404 and body["error"]["code"] == "assessment_not_found"
    )
    status, body, _ = confirm_as(api, analysis, other)
    r.check("other session cannot confirm", status == 404)
    return r


def confirm_as(api, analysis, session):
    return api.call(
        "POST",
        f"/api/v1/analysis/{analysis}/confirm",
        {"action": "confirm", "candidate_id": "c1"},
        session=session,
    )


SCENARIOS = {
    "matching": matching,
    "overpayment": overpayment,
    "recipient-mismatch": recipient_mismatch,
    "screenshot-confirmation": screenshot_confirmation,
    "total-due": total_due,
    "competing-amounts": competing,
    "completed-payment": completed,
    "significant-correction": significant_correction,
    "saved-retrieval": saved_retrieval,
    "session-isolation": isolation,
}


def check_target(base_url: str) -> str:
    parsed = urlparse(base_url)
    if parsed.scheme not in ("http", "https") or parsed.hostname not in LOOPBACK:
        raise Refused("only a loopback address (127.0.0.1, localhost) is allowed by this script")
    return base_url.rstrip("/")


def check_ready(api: Api) -> None:
    try:
        status, body, _ = api.call("GET", "/api/v1/health/ready", session=False)
    except (error.URLError, OSError, TimeoutError):
        raise Refused(f"no backend answered at {api.base}. Start it first (see --help)") from None
    if status != 200:
        raise Refused(f"the backend is not ready (HTTP {status})")
    if body["modes"]["ai_execution_mode"] != "mock":
        raise Refused("the backend is not in mock AI mode. This script refuses to use live AI")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--scenario", default="all", choices=["all", *SCENARIOS])
    parser.add_argument("--language", default="en", choices=["en", "hi"])
    args = parser.parse_args(argv)
    try:
        api = Api(check_target(args.base_url), str(uuid.uuid4()))
        check_ready(api)
    except Refused as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    chosen = SCENARIOS if args.scenario == "all" else {args.scenario: SCENARIOS[args.scenario]}
    print(f"Paytm Kavach payment demo (mock mode, synthetic data, language={args.language})")
    reports = []
    for run in chosen.values():
        try:
            report = run(api, args.language)
        except (AssertionError, KeyError, TypeError, error.URLError, OSError) as exc:
            report = Report(run.__name__)
            report.check(f"scenario ran ({type(exc).__name__})", False)
        report.show()
        reports.append(report)
    failed = [r.name for r in reports if not r.passed]
    print(f"\n{len(reports) - len(failed)}/{len(reports)} scenarios passed. No payment was made.")
    for name in failed:
        print(f"  failed: {name}", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
