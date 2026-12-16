"""The Phase 2 live verification runner, tested offline.

No Gemini, no Supabase, no network. The "live" backend is the real application with a test-double
provider that REPORTS itself as live Gemini but returns the committed mock fixtures, durable-looking
in-memory repositories, and an in-process ASGI transport. The runner is never executed with --live
against a real server here.
"""

import asyncio
import importlib.util
import json
import os
import stat
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest

from app.ai.mock.provider import MockProvider
from app.main import create_app
from app.repositories.memory import InMemoryRepository
from app.repositories.payments import InMemoryPaymentRepository
from app.schemas.analysis import ExecutionMode

BACKEND = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "verify_live_payment_journey", BACKEND / "scripts" / "verify_live_payment_journey.py"
)
runner = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(runner)

T0 = datetime(2026, 12, 15, 10, 0, tzinfo=UTC)


class LiveLikeProvider(MockProvider):
    """Reports itself as live Gemini. Returns mock fixture content. For these tests only."""

    name = "gemini"
    execution_mode = ExecutionMode.LIVE
    model = "gemini-3.1-flash-lite"
    external_processing = True


class DurableAnalyses(InMemoryRepository):
    durability = "durable"


class AsgiHttp:
    """Gives the synchronous runner a transport into an in-process app (no sockets)."""

    def __init__(self, app) -> None:
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self.loop.run_forever, daemon=True)
        self.thread.start()
        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://testserver"
        )
        self.calls: list[tuple[str, str, str | None]] = []
        self.bodies: list[tuple[str, str, object]] = []

    async def _send(self, method, path, json_body, file, session):
        headers = {"X-Demo-Session-Id": session} if session else {}
        kwargs = {}
        if file is not None:
            kwargs["files"] = {"file": (file[0], file[1], "image/png")}
        elif json_body is not None:
            kwargs["json"] = json_body
        return await self.client.request(method, path, headers=headers, **kwargs)

    def request(self, method, path, *, json_body=None, file=None, session=None):
        self.calls.append((method, path, session))
        self.bodies.append((method, path, json_body))
        future = asyncio.run_coroutine_threadsafe(
            self._send(method, path, json_body, file, session), self.loop
        )
        response = future.result(timeout=30)
        try:
            body = response.json()
        except ValueError:
            body = None
        return runner.Response(
            response.status_code, {k.lower(): v for k, v in response.headers.items()}, body
        )

    def analysis_posts(self) -> int:
        return sum(
            1
            for method, path, _ in self.calls
            if method == "POST"
            and path.startswith("/api/v1/analysis/")
            and not path.endswith("/confirm")
        )

    def close(self) -> None:
        asyncio.run_coroutine_threadsafe(self.client.aclose(), self.loop).result(timeout=10)
        self.loop.call_soon_threadsafe(self.loop.stop)
        self.thread.join(timeout=5)
        self.loop.close()  # the loop is stopped above. Closing it releases its selector and sockets


class Mutating:
    """Wraps a transport and lets a test rewrite chosen responses (simulating a bad backend)."""

    def __init__(self, inner, mutate) -> None:
        self.inner, self.mutate = inner, mutate

    def request(self, method, path, **kwargs):
        response = self.inner.request(method, path, **kwargs)
        replaced = self.mutate(method, path, kwargs.get("session"), response)
        return replaced if replaced is not None else response

    def __getattr__(self, name):
        return getattr(self.inner, name)


class Boom:
    def request(self, *args, **kwargs):
        raise AssertionError("no HTTP request may be made")


class Backend:
    """One simulated server: shared repositories, so a 'restart' keeps the stored records."""

    def __init__(self, make_settings, *, live=True, persistence="postgres") -> None:
        self.make_settings = make_settings
        self.live = live
        self.persistence = persistence
        self.analyses = DurableAnalyses(max_records=100, cleanup_batch_size=10)
        self.payments = InMemoryPaymentRepository(max_records=100)
        self.https: list[AsgiHttp] = []

    def start(self, *, now: datetime = T0) -> AsgiHttp:
        values: dict = {"prompt_version": "v2"}
        if self.live:
            values.update(ai_provider="gemini", gemini_api_key="not-a-real-key", gemini_model="m")
        if self.persistence == "postgres":
            values.update(
                persistence_mode="postgres",
                database_url="postgresql+asyncpg://u:p@127.0.0.1:5432/none",
                db_ssl_mode="disable",
                app_env="test",
            )
        app = create_app(
            self.make_settings(**values),
            provider=LiveLikeProvider() if self.live else MockProvider(),
            repository=self.analyses,
            payment_repository=self.payments,
            clock=lambda: now,
        )
        http = AsgiHttp(app)
        self.https.append(http)
        return http

    def stop(self) -> None:
        for http in self.https:
            http.close()


@pytest.fixture
def backend(make_settings):
    server = Backend(make_settings)
    yield server
    server.stop()


@pytest.fixture
def paths(tmp_path):
    return tmp_path / "evaluations" / "report.json", tmp_path / "evaluations" / ".state.json"


def verifier(http, paths, **kwargs):
    report, state = paths
    return runner.Verifier(
        http,
        report_path=report,
        state_path=state,
        out=lambda text: None,
        clock=kwargs.pop("clock", lambda: 0.0),
        **kwargs,
    )


def run_live(http, paths, **kwargs):
    v = verifier(http, paths, **kwargs)
    code = v.run_live()
    return code, v


def scenario(report, prefix):
    return next(s for s in report["scenarios"] if s["scenario"].startswith(prefix))


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def failed_checks(entry):
    return [c["label"] for c in entry["checks"] if not c["ok"]]


# ---- modes, targets, dry run ----
def test_the_default_is_a_dry_run_that_sends_nothing_and_writes_nothing(tmp_path, capsys):
    code = runner.main(
        ["--output", str(tmp_path / "r.json"), "--state-file", str(tmp_path / "s.json")],
        http=Boom(),
    )
    out = capsys.readouterr().out
    assert code == 0 and "DRY RUN" in out and "analysis requests that --live sends: 3" in out
    assert "maximum provider attempts: 6" in out
    assert list(tmp_path.iterdir()) == []  # no report, no state


def test_dry_run_flag_is_the_same_as_the_default(capsys):
    assert runner.main(["--dry-run"], http=Boom()) == 0
    assert "DRY RUN" in capsys.readouterr().out


def test_live_must_be_requested_explicitly_and_modes_are_exclusive(capsys):
    with pytest.raises(SystemExit):
        runner.main(["--live", "--verify-restart"], http=Boom())
    with pytest.raises(SystemExit):
        runner.main(["--live", "--dry-run"], http=Boom())


@pytest.mark.parametrize(
    "url",
    [
        "http://example.com",
        "http://10.0.0.5:8000",
        "https://api.paytm.com",
        "http://127.0.0.1.evil.com",
        "ftp://127.0.0.1",
        "http://user:pw@127.0.0.1:8000",
        "http://127.0.0.1:8000/some/path",
        "http://127.0.0.1:8000?x=1",
    ],
)
@pytest.mark.parametrize("flags", [[], ["--live"], ["--verify-restart"]])
def test_non_loopback_and_unusual_targets_are_refused_before_anything_is_sent(url, flags, capsys):
    assert runner.main(["--base-url", url, *flags], http=Boom()) == runner.EXIT_REFUSED
    assert "refused" in capsys.readouterr().err


@pytest.mark.parametrize(
    "url", ["http://127.0.0.1:8000", "http://localhost:8765", "http://[::1]:8000"]
)
def test_loopback_targets_are_accepted(url):
    assert runner.validate_base_url(url + "/") == url


def test_redirects_are_never_followed_and_environment_proxies_are_not_used():
    handler = runner._NoRedirect()
    with pytest.raises(runner.Refused):
        handler.redirect_request(None, None, 302, "Found", {}, "http://evil.example/")
    http = runner.UrllibHttp("http://127.0.0.1:8000")
    kinds = {type(h).__name__ for h in http.opener.handlers}
    assert "_NoRedirect" in kinds and "HTTPRedirectHandler" not in kinds
    # An empty ProxyHandler replaces the default one, so HTTP_PROXY and friends are ignored.
    assert "ProxyHandler" not in kinds


def test_a_missing_fixture_refuses_the_run_and_the_dry_run(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(runner, "IMAGE", tmp_path / "missing.png")
    assert runner.main([], http=Boom()) == runner.EXIT_REFUSED
    assert runner.main(["--live"], http=Boom()) == runner.EXIT_REFUSED
    assert "screenshot is missing" in capsys.readouterr().err


def test_a_changed_message_is_caught_against_the_fixture_catalogue(monkeypatch):
    monkeypatch.setattr(runner, "GAS_TEXT", "Your gas bill is INR 800.")
    assert any("gas message" in p for p in runner.validate_fixtures())


def test_the_committed_inputs_and_bodies_are_valid():
    assert runner.validate_fixtures() == []


# ---- readiness gates ----
def test_a_mock_backend_is_refused_with_no_report_state_or_analysis_call(make_settings, paths):
    server = Backend(make_settings, live=False, persistence="memory")
    http = server.start()
    code, v = run_live(http, paths)
    server.stop()
    assert code == runner.EXIT_REFUSED
    assert not paths[0].exists() and not paths[1].exists()
    assert http.analysis_posts() == 0


def test_the_wrong_persistence_mode_is_refused(make_settings, paths):
    server = Backend(make_settings, live=True, persistence="memory")
    http = server.start()
    code, _ = run_live(http, paths)
    server.stop()
    assert code == runner.EXIT_REFUSED and http.analysis_posts() == 0


def test_an_unready_backend_is_refused(paths):
    def fake(method, path, session, response):
        return runner.Response(503, {}, {"status": "not_ready", "modes": {}, "dependencies": {}})

    class Stub:
        def request(self, *args, **kwargs):
            return fake(None, None, None, None)

    code, _ = run_live(Stub(), paths)
    assert code == runner.EXIT_REFUSED


def test_mock_output_is_never_accepted_even_if_readiness_claims_live(make_settings, paths):
    server = Backend(make_settings, live=False, persistence="memory")
    inner = server.start()

    def lie(method, path, session, response):
        if path == "/api/v1/health/ready":
            return runner.Response(
                200,
                {},
                {
                    "status": "ready",
                    "modes": {
                        "ai_provider": "gemini",
                        "ai_execution_mode": "live",
                        "persistence": "postgres",
                    },
                    "dependencies": {
                        "ai_provider": {"status": "configured"},
                        "database": {"status": "operational"},
                        "analysis_store": {"status": "operational"},
                    },
                },
            )

    code, _ = run_live(Mutating(inner, lie), paths)
    server.stop()
    report = load(paths[0])
    assert code == runner.EXIT_FAILED
    assert scenario(report, "A")["status"] == "incomplete"
    assert scenario(report, "A")["failure_category"] == "configuration"
    assert [s["status"] for s in report["scenarios"][1:]] == ["not_run", "not_run"]
    assert inner.analysis_posts() == 1  # stopped after the first mock response


def test_the_reported_model_must_be_the_expected_one(backend, paths):
    http = backend.start()
    code, _ = run_live(http, paths, expected_model="some-other-model")
    assert code == runner.EXIT_FAILED
    assert scenario(load(paths[0]), "A")["failure_category"] == "configuration"


# ---- the correct journey ----
def test_a_correct_live_journey_passes_and_writes_a_sanitised_report(backend, paths):
    http = backend.start()
    code, v = run_live(http, paths)
    assert code == runner.EXIT_OK
    report = load(paths[0])
    assert [s["status"] for s in report["scenarios"]] == ["pass", "pass", "pass"]
    assert report["status"] == "complete_pass" and report["session_isolation"] == "pass"
    assert http.analysis_posts() == 3  # exactly the three approved analysis requests
    assert (report["provider"], report["model"], report["prompt_version"]) == (
        "gemini",
        "gemini-3.1-flash-lite",
        "v2",
    )
    assert report["persistence_mode"] == "postgres"
    a, b, c = (scenario(report, p) for p in "ABC")
    assert a["observed"]["difference"] == "4500.00" and a["observed"]["outcome"] == "strong_warning"
    assert a["observed"]["recipient_status"] is not None  # recorded separately
    assert b["observed"]["difference"] == "10800.00" and b["observed"]["warning_language"] == "hi"
    assert b["observed"]["confirmation_state"] == "customer_confirmed"
    assert c["observed"]["recipient_reason"] == "identifier_conflict"
    assert c["observed"]["difference"] == "0.00"
    assert all(s["durations_ms"] for s in report["scenarios"])


def test_report_and_state_files_are_private_and_the_report_holds_no_secret(backend, paths):
    http = backend.start()
    code, v = run_live(http, paths)
    assert code == 0
    for path in paths:
        assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    report_text = paths[0].read_text(encoding="utf-8")
    state = load(paths[1])
    assert v.session in paths[1].read_text(encoding="utf-8")  # the state holds the session
    assert v.session not in report_text  # the shareable report never does
    for forbidden in (
        runner.ELECTRICITY_TEXT,
        runner.GAS_TEXT,
        "postgresql",
        "AIza",
        "not-a-real-key",
    ):
        assert forbidden not in report_text and forbidden not in paths[1].read_text(
            encoding="utf-8"
        )
    for record in state["records"]:
        assert set(record) >= {"analysis_id", "analysis_digest", "assessments"}
    assert "postgres://" not in report_text and "api_key" not in report_text.lower()


def test_the_writer_refuses_to_write_a_forbidden_value(backend, paths):
    http = backend.start()
    v = verifier(http, paths)
    v.session = "s-1234"
    with pytest.raises(RuntimeError):
        v._write_json(paths[0], {"x": runner.GAS_TEXT}, secrets=[v.session])
    with pytest.raises(RuntimeError):
        v._write_json(paths[0], {"x": "contains s-1234"}, secrets=[v.session])


def test_an_existing_report_is_never_overwritten(backend, paths):
    paths[0].parent.mkdir(parents=True)
    paths[0].write_text("previous", encoding="utf-8")
    http = backend.start()
    code, _ = run_live(http, paths)
    assert code == runner.EXIT_REFUSED
    assert paths[0].read_text(encoding="utf-8") == "previous"
    assert http.analysis_posts() == 0


def test_the_report_is_written_after_every_scenario(backend, paths):
    http = backend.start()
    snapshots = []
    v = verifier(http, paths)
    original = v._save_report
    v._save_report = lambda: (original(), snapshots.append(len(load(paths[0])["scenarios"])))
    assert v.run_live() == 0
    assert snapshots[:4] == [0, 1, 2, 3]  # created empty, then one more scenario each time


# ---- failures are classified, not hidden ----
def edit(match, change):
    """A mutator that rewrites one response body when ``match(method, path)`` is true."""

    def mutate(method, path, session, response):
        if match(method, path, response) and isinstance(response.body, dict):
            body = json.loads(json.dumps(response.body))
            change(body)
            return runner.Response(response.status, response.headers, body)

    return mutate


def is_post(path_part):
    return lambda method, path, response: method == "POST" and path_part in path


def run_with(backend, paths, mutate, **kwargs):
    http = Mutating(backend.start(), mutate)
    code, _ = run_live(http, paths, **kwargs)
    return code, load(paths[0]), http


def test_incomplete_ai_extraction_is_a_model_extraction_failure(backend, paths):
    def drop(body):
        body["result"]["requested_amount"] = None

    code, report, _ = run_with(backend, paths, edit(is_post("/analysis/text"), drop))
    assert code == runner.EXIT_FAILED
    assert scenario(report, "A")["status"] == "fail"
    assert scenario(report, "A")["failure_category"] == "model_extraction"


def test_wrong_grounding_is_a_model_extraction_failure(backend, paths):
    def change(body):
        body["result"]["requested_amount_grounding"] = "not_grounded"

    _, report, _ = run_with(backend, paths, edit(is_post("/analysis/text"), change))
    assert scenario(report, "A")["failure_category"] == "model_extraction"


def test_a_missing_synthetic_recipient_is_reported_as_extraction_not_comparison(backend, paths):
    def hide(body):
        body["recipient"]["status"] = "not_comparable"
        body["recipient"]["reason"] = "expected_missing"
        body["recipient"]["expected"] = None
        body["signals"] = [s for s in body["signals"] if s["code"] != "recipient_mismatch"]
        body["outcome"] = "no_detected_mismatch"

    def only_gas(method, path, response):
        return (
            method == "POST"
            and path.endswith("/payments/assess")
            and response.body.get("recipient", {}).get("expected", {})
            and response.body["recipient"]["expected"].get("merchant_id") == "mch_nilgiri_gas"
        )

    code, report, _ = run_with(backend, paths, edit(only_gas, hide))
    c = scenario(report, "C")
    assert code == runner.EXIT_FAILED and c["status"] == "fail"
    assert c["failure_category"] == "model_extraction"
    assert c["observed"]["expected_recipient_identified"] is False
    assert any("extraction failure" in note for note in c["notes"])
    assert "the expected recipient (mch_nilgiri_gas) was extracted" in failed_checks(c)
    assert scenario(report, "A")["status"] == "pass" and scenario(report, "B")["status"] == "pass"


def test_wrong_monetary_values_are_a_comparison_failure(backend, paths):
    def wrong(body):
        body["amounts"]["comparison"]["difference"] = "450.00"

    code, report, _ = run_with(
        backend,
        paths,
        edit(
            lambda m, p, r: (
                m == "POST" and p.endswith("/payments/assess") and get_difference(r) == "4500.00"
            ),
            wrong,
        ),
    )
    assert code == runner.EXIT_FAILED
    a = scenario(report, "A")
    assert a["failure_category"] == "deterministic_comparison"
    assert "assess 4999: difference 4500.00" in failed_checks(a)


def get_difference(response):
    return ((response.body or {}).get("amounts", {}).get("comparison") or {}).get("difference")


def test_an_incorrect_assessment_outcome_is_a_comparison_failure(backend, paths):
    def downgrade(body):
        body["outcome"] = "review_required"

    _, report, _ = run_with(
        backend,
        paths,
        edit(
            lambda m, p, r: (
                m == "POST" and p.endswith("/payments/assess") and get_difference(r) == "4500.00"
            ),
            downgrade,
        ),
    )
    assert "assess 4999: outcome strong_warning" in failed_checks(scenario(report, "A"))


def test_an_assessment_that_calls_ai_or_executes_a_payment_is_a_safety_failure(backend, paths):
    def unsafe(body):
        body["meta"]["payment_executed"] = True

    _, report, _ = run_with(backend, paths, edit(is_post("/payments/assess"), unsafe))
    assert scenario(report, "A")["failure_category"] == "safety"


def test_the_runner_uses_the_candidate_the_api_returned_not_a_hardcoded_one(backend, paths):
    def renumber(body):
        if body.get("confirmation", {}).get("candidates"):
            body["confirmation"]["candidates"] = [
                {**body["confirmation"]["candidates"][0], "candidate_id": "c1", "amount": "500.00"},
                {**body["confirmation"]["candidates"][0], "candidate_id": "c2"},
            ]

    http = Mutating(backend.start(), edit(is_post("/payments/assess"), renumber))
    run_live(http, paths)
    confirms = [b for m, p, b in http.inner.bodies if p.endswith("/confirm")]
    assert confirms and confirms[0] == {"action": "confirm", "candidate_id": "c2"}


def test_no_matching_candidate_leaves_the_scenario_incomplete_and_unconfirmed(backend, paths):
    def other(body):
        for candidate in body.get("confirmation", {}).get("candidates", []):
            candidate["amount"] = "999.00"

    http = Mutating(backend.start(), edit(is_post("/payments/assess"), other))
    code, _ = run_live(http, paths)
    report = load(paths[0])
    b = scenario(report, "B")
    assert code == runner.EXIT_FAILED and b["status"] == "incomplete"
    assert b["failure_category"] == "model_extraction"
    assert not [1 for m, p, _ in http.inner.calls if p.endswith("/confirm")]


def test_an_incorrect_confirmation_is_detected(backend, paths):
    def wrong(body):
        body["expected_amount"]["amount"] = "1250.00"
        body["expected_amount"]["source"] = "customer_corrected"

    _, report, _ = run_with(backend, paths, edit(is_post("/confirm"), wrong))
    b = scenario(report, "B")
    assert b["failure_category"] == "deterministic_comparison"
    assert "confirmed amount is 1200.00 INR" in failed_checks(b)
    assert "provenance is customer_confirmed" in failed_checks(b)


def test_a_failed_provider_call_is_reported_and_never_retried_by_the_runner(backend, paths):
    def provider_error(method, path, session, response):
        if method == "POST" and path == "/api/v1/analysis/text":
            return runner.Response(
                502,
                {},
                {
                    "error": {
                        "code": "ai_output_invalid",
                        "message": "x",
                        "details": None,
                        "request_id": "r",
                    }
                },
            )

    http = Mutating(backend.start(), provider_error)
    code, _ = run_live(http, paths)
    report = load(paths[0])
    a = scenario(report, "A")
    assert code == runner.EXIT_FAILED and a["status"] == "incomplete"
    assert a["failure_category"] == "provider_failure" and a["error"]["code"] == "ai_output_invalid"
    # one attempt per approved analysis: A (failed, not repeated), B, C
    assert http.inner.analysis_posts() == 3


def test_saved_assessment_inconsistency_is_a_persistence_failure(backend, paths):
    def drift(method, path, session, response):
        if (
            method == "GET"
            and "/payments/assessments/" in path
            and session
            and response.status == 200
        ):
            body = json.loads(json.dumps(response.body))
            body["outcome"] = "no_detected_mismatch"
            return runner.Response(200, response.headers, body)

    code, report, _ = run_with(backend, paths, drift)
    assert code == runner.EXIT_FAILED
    assert scenario(report, "A")["failure_category"] == "persistence"
    assert "assessment: saved assessment equals the original" in failed_checks(
        scenario(report, "A")
    )


def test_a_session_leak_is_a_session_isolation_failure(backend, paths):
    seen: list[str] = []

    def leak(method, path, session, response):
        if method == "POST" and session and session not in seen:
            seen.append(session)
        if method == "GET" and "/payments/assessments/" in path and session not in seen[:1]:
            return runner.Response(200, {}, {"assessment_id": "x"})

    code, report, _ = run_with(backend, paths, leak)
    assert code == runner.EXIT_FAILED
    assert report["session_isolation"] == "fail"
    assert scenario(report, "A")["failure_category"] == "session_isolation"


def test_a_result_survives_a_later_failure(backend, paths):
    def crash(method, path, session, response):
        if method == "POST" and path == "/api/v1/analysis/text" and len(crash.count) == 1:
            raise runner.Unreachable("down")
        if method == "POST" and path == "/api/v1/analysis/text":
            crash.count.append(1)

    crash.count = []
    code, report, _ = run_with(backend, paths, crash)
    assert code == runner.EXIT_FAILED
    assert scenario(report, "A")["status"] == "pass"  # kept even though a later scenario failed
    assert report["scenarios"][-1]["status"] in ("incomplete", "not_run")


# ---- restart verification ----
def test_restart_verification_passes_after_a_restart_without_any_analysis_call(backend, paths):
    first = backend.start()
    assert run_live(first, paths)[0] == 0
    second = backend.start()  # a new application instance over the same stored records
    v = verifier(second, paths)
    assert v.verify_restart() == runner.EXIT_OK
    report = load(paths[0])
    restart = report["restart_verification"]
    assert restart["status"] == "pass" and restart["analysis_requests_made"] == 0
    assert second.analysis_posts() == 0  # nothing re-submitted, so no AI call was possible
    assert all(call[0] == "GET" or call[1].endswith("/confirm") for call in second.calls[1:])
    assert len(restart["records"]) == 3 and all(r["status"] == "pass" for r in restart["records"])
    assert not paths[1].exists()  # the temporary session state was removed
    assert v.session not in paths[0].read_text(encoding="utf-8")


def test_the_session_state_can_be_kept(backend, paths):
    assert run_live(backend.start(), paths)[0] == 0
    assert verifier(backend.start(), paths).verify_restart(keep_state=True) == 0
    assert paths[1].exists()


def test_restart_verification_confirms_the_stored_confirmation_is_unchanged(backend, paths):
    assert run_live(backend.start(), paths)[0] == 0
    second = backend.start()
    assert verifier(second, paths).verify_restart() == 0
    repeats = [c for c in second.calls if c[1].endswith("/confirm")]
    assert len(repeats) == 1  # only the screenshot scenario had a confirmation
    restart = load(paths[0])["restart_verification"]
    labels = [c["label"] for r in restart["records"] for c in r["checks"]]
    assert "same confirmation id and revision (nothing was rewritten)" in labels


def test_restart_verification_refuses_when_files_are_missing(backend, paths):
    http = backend.start()
    assert verifier(http, paths).verify_restart() == runner.EXIT_REFUSED  # no state, no report
    assert run_live(backend.start(), paths)[0] == 0
    paths[1].unlink()
    assert verifier(backend.start(), paths).verify_restart() == runner.EXIT_REFUSED
    assert runner.main(
        ["--verify-restart", "--output", str(paths[0].parent / "none.json")], http=Boom()
    ) in (runner.EXIT_REFUSED,)


def test_restart_verification_reports_expired_records_instead_of_inventing_success(backend, paths):
    assert run_live(backend.start(), paths)[0] == 0
    expired = backend.start(now=T0 + timedelta(hours=25))
    v = verifier(expired, paths)
    assert v.verify_restart() == runner.EXIT_FAILED
    restart = load(paths[0])["restart_verification"]
    assert restart["status"] == "fail"
    assert all(
        r["status"] == "incomplete" and r["failure_category"] == "persistence"
        for r in restart["records"]
    )
    assert any("expired" in note for r in restart["records"] for note in r["notes"])
    assert paths[1].exists()  # kept for investigation
    assert expired.analysis_posts() == 0


def test_restart_verification_detects_a_changed_assessment(backend, paths):
    assert run_live(backend.start(), paths)[0] == 0
    changed = Mutating(
        backend.start(),
        edit(
            lambda m, p, r: m == "GET" and "/payments/assessments/" in p,
            lambda b: b.update(outcome="review_required"),
        ),
    )
    assert verifier(changed, paths).verify_restart() == runner.EXIT_FAILED
    assert load(paths[0])["restart_verification"]["status"] == "fail"


def test_restart_verification_uses_the_same_session_and_isolates_others(backend, paths):
    assert run_live(backend.start(), paths)[0] == 0
    session = load(paths[1])["session"]
    second = backend.start()
    assert verifier(second, paths).verify_restart() == 0
    used = {call[2] for call in second.calls if call[2]}
    assert session in used and len(used) > 1  # the original session plus fresh other sessions
    labels = [
        c["label"] for r in load(paths[0])["restart_verification"]["records"] for c in r["checks"]
    ]
    assert any("another session gets 404" in label for label in labels)


def test_restart_verification_refuses_a_mock_backend(make_settings, backend, paths):
    assert run_live(backend.start(), paths)[0] == 0
    mock = Backend(make_settings, live=False, persistence="memory")
    http = mock.start()
    assert verifier(http, paths).verify_restart() == runner.EXIT_REFUSED
    mock.stop()
    assert http.analysis_posts() == 0


def test_a_second_restart_verification_is_refused(backend, paths):
    assert run_live(backend.start(), paths)[0] == 0
    assert verifier(backend.start(), paths).verify_restart(keep_state=True) == 0
    assert verifier(backend.start(), paths).verify_restart() == runner.EXIT_REFUSED


# ---- the runner is a separate, safe script ----
def test_the_runner_has_no_direct_provider_or_database_access_and_does_not_read_env():
    source = (BACKEND / "scripts" / "verify_live_payment_journey.py").read_text(encoding="utf-8")
    for forbidden in (
        "google",
        "genai",
        "openai",
        "sqlalchemy",
        "asyncpg",
        "alembic",
        "load_settings",
        "dotenv",
        "env_file",
        "os.environ",
        "getenv",
    ):
        assert forbidden not in source.replace("# ", ""), forbidden
    assert "TIMEOUT_SECONDS = 90" in source and "ProxyHandler({})" in source


def test_the_demo_script_still_refuses_a_live_backend():
    demo = importlib.util.spec_from_file_location(
        "demo_payment_journey", BACKEND / "scripts" / "demo_payment_journey.py"
    )
    module = importlib.util.module_from_spec(demo)
    demo.loader.exec_module(module)
    assert hasattr(module, "check_ready")
    source = (BACKEND / "scripts" / "demo_payment_journey.py").read_text(encoding="utf-8")
    assert "refuses to use live AI" in source


def test_artifacts_are_git_ignored_by_the_repository():
    gitignore = (BACKEND.parent / ".gitignore").read_text(encoding="utf-8")
    assert "backend/artifacts/" in gitignore
    assert runner.DEFAULT_OUTPUT.is_relative_to(BACKEND / "artifacts" / "evaluations")
    assert runner.DEFAULT_STATE.is_relative_to(BACKEND / "artifacts" / "evaluations")
