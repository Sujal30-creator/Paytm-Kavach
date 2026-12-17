"""The Phase 3 live verification runner, tested offline. No Gemini, no database, no network.

The "live" backend is the real application with a test-double provider that REPORTS itself as live
Gemini but writes its narrative with the offline mock generator. Storage is in memory but reports
itself durable. The transport is an in-process ASGI bridge. ``--live`` is never run against a real
server here.
"""

import importlib.util
import json
import os
import re
import stat
import urllib.request
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from app.ai.errors import ProviderMisconfigured, ProviderOutputInvalid, ProviderUnavailable
from app.main import create_app
from app.repositories.incidents import InMemoryIncidentRepository
from app.repositories.memory import InMemoryRepository
from app.repositories.payments import InMemoryPaymentRepository
from app.schemas.analysis import ExecutionMode
from tests.asgi_sync import SyncAsgi
from tests.incident_api_helpers import CountingProvider

BACKEND = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "verify_live_incident_journey", BACKEND / "scripts" / "verify_live_incident_journey.py"
)
runner = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(runner)
T0 = datetime(2026, 12, 15, 10, 0, tzinfo=UTC)
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


class LiveLike(CountingProvider):
    """Reports itself as live Gemini. Narrative from the offline mock. For these tests only."""

    name = "gemini"
    execution_mode = ExecutionMode.LIVE
    model = "gemini-3.1-flash-lite"
    external_processing = True


class MockLike(CountingProvider):
    """A backend that CLAIMS live in its settings but really returns mock output."""


class DurableAnalyses(InMemoryRepository):
    durability = "durable"


class DurableIncidents(InMemoryIncidentRepository):
    durability = "durable"


class Transport:
    """Gives the synchronous runner an in-process transport, and records every request."""

    def __init__(self, app) -> None:
        self.bridge = SyncAsgi(app)

    def request(self, method, path, *, json_body=None, file=None, session=None):
        status, body, headers = self.bridge.send(method, path, json_body, session)
        return runner.Response(status, {k.lower(): v for k, v in headers.items()}, body)

    @property
    def calls(self):
        return self.bridge.calls

    def mutating(self):
        return self.bridge.mutating()

    def close(self):
        self.bridge.close()


class Mutating:
    """Wraps a transport and lets a test rewrite chosen responses (a bad backend)."""

    def __init__(self, inner, mutate) -> None:
        self.inner, self.mutate = inner, mutate

    def request(self, method, path, **kwargs):
        response = self.inner.request(method, path, **kwargs)
        replaced = self.mutate(method, path, kwargs.get("session"), response)
        return replaced if replaced is not None else response

    def __getattr__(self, name):
        return getattr(self.inner, name)


class Backend:
    """One simulated server whose repositories survive a 'restart'."""

    def __init__(self, make_settings, *, live=True, persistence="postgres", provider=None) -> None:
        self.make_settings = make_settings
        self.live, self.persistence = live, persistence
        self.provider = provider or (LiveLike() if live else CountingProvider())
        self.analyses = DurableAnalyses(max_records=100, cleanup_batch_size=10)
        self.payments = InMemoryPaymentRepository(max_records=100)
        self.incidents = DurableIncidents(max_records=100)
        self.transports: list[Transport] = []

    def start(self, *, now: datetime = T0) -> Transport:
        values: dict = {"complaint_prompt_version": "v1"}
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
            provider=self.provider,
            repository=self.analyses,
            payment_repository=self.payments,
            incident_repository=self.incidents,
            clock=lambda: now,
        )
        transport = Transport(app)
        self.transports.append(transport)
        return transport

    def stop(self) -> None:
        for transport in self.transports:
            transport.close()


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
        today=kwargs.pop("today", lambda: T0),
        **kwargs,
    )


def run_live(http, paths, **kwargs):
    v = verifier(http, paths, **kwargs)
    return v.run_live(), v


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def failed(report):
    return [c["label"] for c in report["scenario"]["checks"] if not c["ok"]]


# ---- dry run -----------------------------------------------------------------------------------


def test_the_dry_run_is_the_default_sends_nothing_and_validates_the_plan(capsys, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("a dry run must not touch the network")

    monkeypatch.setattr(urllib.request.OpenerDirector, "open", forbidden)
    assert runner.main([]) == 0
    out = capsys.readouterr().out
    assert "DRY RUN" in out and "analysis requests that --live sends: 0" in out
    assert "AI drafting requests that --live sends: 1" in out
    assert "at most 2 provider attempts" in out and "not observable" in out
    assert runner.main(["--dry-run", "--base-url", "http://localhost:9000"]) == 0


def test_the_planned_bodies_satisfy_the_real_request_models():
    assert runner.validate_plan("2026-12-14") == []
    body = runner.create_payload("2026-12-14")
    assert (body["reported_amount"], body["intended_amount"]) == ("4999.00", "499.00")
    assert (
        body["payment_status"] == "made_by_customer"
        and body["primary_category"] == "incorrect_amount"
    )
    assert body["sensitive_info_shared"] == "no" and body["language"] == "en"
    assert "analysis_id" not in body and "description" not in body


# ---- refusals ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "url",
    [
        "http://example.com",
        "https://api.example.com:8000",
        "http://127.0.0.1.evil.example",
        "http://user:pass@127.0.0.1:8000",
        "http://127.0.0.1:8000/api",
        "http://127.0.0.1:8000?key=1",
    ],
)
def test_only_a_plain_loopback_target_is_accepted(url, capsys):
    assert runner.main(["--base-url", url]) == 2
    assert runner.main(["--live", "--base-url", url]) == 2


def test_redirects_are_rejected_and_proxies_ignored(monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:9")
    http = runner.UrllibHttp("http://127.0.0.1:8000")
    assert not any(
        isinstance(h, urllib.request.ProxyHandler) and h.proxies for h in http.opener.handlers
    )
    with pytest.raises(runner.Refused):
        refuser = next(h for h in http.opener.handlers if type(h).__name__ == "_NoRedirect")
        refuser.redirect_request(None, None, 302, "Found", {}, "http://evil/")


@pytest.mark.parametrize(
    ("live", "persistence"), [(False, "postgres"), (True, "memory"), (False, "memory")]
)
def test_a_mock_or_memory_backend_is_refused_before_any_request(
    make_settings, paths, live, persistence
):
    server = Backend(make_settings, live=live, persistence=persistence)
    http = server.start()
    try:
        code, v = run_live(http, paths)
    finally:
        server.stop()
    assert code == 2
    assert [c[:2] for c in http.calls] == [("GET", "/api/v1/health/ready")]
    assert not paths[0].exists() and not paths[1].exists()


def test_an_unready_backend_is_refused(make_settings, paths):
    server = Backend(make_settings)
    http = server.start()

    class Down(DurableAnalyses):
        async def ping(self):
            return False

    server.analyses.ping = Down().ping
    try:
        code, _ = run_live(http, paths)
    finally:
        server.stop()
    assert code == 2 and len(http.calls) == 1


def test_an_existing_report_or_state_is_never_overwritten(backend, paths):
    http = backend.start()
    report, state = paths
    report.parent.mkdir(parents=True)
    report.write_text("{}", encoding="utf-8")
    code, _ = run_live(http, paths)
    assert code == 2 and report.read_text(encoding="utf-8") == "{}"
    assert http.mutating() == []
    report.unlink()
    state.write_text("{}", encoding="utf-8")
    code, _ = run_live(backend.start(), paths)
    assert code == 2 and state.read_text(encoding="utf-8") == "{}"


def test_output_paths_outside_the_artifacts_directory_are_refused(monkeypatch, tmp_path):
    monkeypatch.setattr(runner, "ARTIFACTS", tmp_path / "artifacts")
    boom = type(
        "Boom", (), {"request": lambda *a, **k: (_ for _ in ()).throw(AssertionError("no request"))}
    )()
    assert runner.main(["--live", "--output", str(tmp_path / "elsewhere.json")], http=boom) == 2
    assert runner.main(["--verify-restart", "--state-file", "/tmp/x.json"], http=boom) == 2
    assert (
        runner.main(
            ["--live", "--output", str(tmp_path / "artifacts" / ".." / "x.json")], http=boom
        )
        == 2
    )


def test_the_default_locations_are_git_ignored_artifacts():
    ignore = (BACKEND.parent / ".gitignore").read_text(encoding="utf-8")
    assert "backend/artifacts/" in ignore
    assert runner.ARTIFACTS == BACKEND / "artifacts" / "evaluations"
    assert runner.DEFAULT_OUTPUT.parent == runner.DEFAULT_STATE.parent == runner.ARTIFACTS


# ---- a passing live run ------------------------------------------------------------------------


def test_a_live_run_makes_exactly_one_ai_request_and_no_analysis_request(backend, paths):
    http = backend.start()
    code, v = run_live(http, paths)
    report = load(paths[0])
    assert code == 0 and report["status"] == "complete_pass", failed(report)
    assert backend.provider.draft_calls == 1  # one AI drafting request reached the provider
    assert backend.provider.analysis_calls == 0
    assert [(m, p.split("/")[-1]) for m, p, _, _ in http.calls if m == "POST"] == [
        ("POST", "incidents"),
        ("POST", "draft"),
        ("POST", "draft"),
    ]
    assert not any("/analysis" in p or "/payments" in p for _, p, _, _ in http.calls)
    assert report["ai_drafting_requests_sent"] == 1
    assert report["requests_planned"] == {"analysis": 0, "ai_drafts": 1, "template_drafts": 1}
    assert "not observable" in report["provider_attempt_note"]
    scenario = report["scenario"]
    assert scenario["status"] == "pass" and scenario["failure_category"] is None
    assert scenario["observed"]["ai_drafts"]["used"] == 1
    assert scenario["observed"]["model"] == "gemini-3.1-flash-lite"
    labels = {c["label"] for c in scenario["checks"]}
    for expected in (
        "template draft is labelled template, ai_used false",
        "generation.mode is ai and execution is live",
        "exactly one AI operation is counted",
        "draft discrepancy is 499.00 / 4999.00 / 4500.00",
        "no unresolved placeholder anywhere in the response",
        "another session gets 404 incident_not_found",
    ):
        assert expected in labels, expected


def test_the_live_run_ends_with_a_reviewed_current_draft(backend, paths):
    http = backend.start()
    run_live(http, paths)
    incident = next(iter(backend.incidents._records.values()))
    assert incident.status.value == "customer_reviewed" and not incident.draft_stale
    assert incident.draft.generation.execution.value == "live"
    assert incident.ai_draft_count == 1
    assert str(incident.plan.discrepancy.difference) == "4500.00"


def test_the_report_and_state_are_sanitised_private_and_free_of_drafts(backend, paths):
    http = backend.start()
    code, v = run_live(http, paths)
    report_path, state_path = paths
    text = report_path.read_text(encoding="utf-8")
    incident = next(iter(backend.incidents._records.values()))
    for forbidden in (
        v.session,
        str(incident.id),
        incident.demo_reference,
        incident.draft.subject,
        incident.draft.summary,
        incident.draft.copy_text,
        "postgresql",
        "AIza",
        "not-a-real-key",
        "[[",
    ):
        assert forbidden not in text, forbidden
    assert not UUID.search(text)
    assert stat.S_IMODE(report_path.stat().st_mode) == 0o600
    assert stat.S_IMODE(state_path.stat().st_mode) == 0o600
    assert stat.S_IMODE(report_path.parent.stat().st_mode) == 0o700
    state = load(state_path)
    assert state["session"] == v.session and state["incident_id"] == str(incident.id)
    assert "copy_text" not in state_path.read_text(encoding="utf-8")  # no draft text in the state
    assert not list(report_path.parent.glob("*.tmp"))


def test_a_file_containing_a_forbidden_value_is_never_written(backend, paths):
    v = verifier(backend.start(), paths)
    with pytest.raises(RuntimeError):
        v._write_json(paths[0], {"x": "postgresql+asyncpg://u:p@h/d"}, forbidden=[])
    with pytest.raises(RuntimeError):
        v._write_json(paths[0], {"x": "has [[reported_amount]]"}, forbidden=[])
    with pytest.raises(RuntimeError):
        v._write_json(paths[0], {"x": "contains SECRET-1"}, forbidden=["SECRET-1"])
    assert not paths[0].exists()


# ---- failure classification --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("failure", "category"),
    [
        (ProviderUnavailable, "provider_failure"),
        (ProviderOutputInvalid, "structured_output_validation"),
        (ProviderMisconfigured, "configuration"),
    ],
)
def test_provider_failures_are_classified_and_never_repeated_by_the_runner(
    make_settings, paths, failure, category
):
    server = Backend(make_settings, provider=type("P", (LiveLike,), {})(fail_with=failure))
    http = server.start()
    try:
        code, v = run_live(http, paths)
    finally:
        server.stop()
    report = load(paths[0])
    assert code == 1 and report["scenario"]["status"] == "incomplete"
    assert report["scenario"]["failure_category"] == category
    assert report["ai_drafting_requests_sent"] == 1  # the runner sent ONE request
    assert server.provider.draft_calls <= 2  # the backend's own retry budget, never the runner's
    assert (
        sum(
            1 for m, p, _, b in http.calls if p.endswith("/draft") and (b or {}).get("mode") == "ai"
        )
        == 1
    )
    state = load(paths[1])
    assert "incident_id" in state  # the incident exists even though the draft failed


def test_a_mock_response_is_never_accepted_as_live_evidence(make_settings, paths):
    server = Backend(make_settings, provider=MockLike())  # settings say live, the provider is mock
    http = server.start()
    try:
        code, _ = run_live(http, paths)
    finally:
        server.stop()
    report = load(paths[0])
    assert code == 1 and report["scenario"]["failure_category"] == "configuration"
    assert "response is NOT mock output" in failed(report)


def _rewrite(path_suffix, method, editor):
    def mutate(m, path, session, response):
        if m == method and path.endswith(path_suffix) and response.status in (200, 201):
            body = json.loads(json.dumps(response.body))
            editor(body)
            return runner.Response(response.status, response.headers, body)
        return None

    return mutate


@pytest.mark.parametrize(
    ("label", "method", "suffix", "editor", "category"),
    [
        (
            "wrong discrepancy in the plan",
            "POST",
            "/incidents",
            lambda b: b["plan"]["discrepancy"].update(difference="4400.00"),
            "monetary_inconsistency",
        ),
        (
            "wrong amount in the draft",
            "POST",
            "/draft",
            lambda b: b["draft"] and b["draft"]["discrepancy"].update(difference="4400.00"),
            "monetary_inconsistency",
        ),
        (
            "an unresolved placeholder",
            "POST",
            "/draft",
            lambda b: (
                b["draft"] and b["draft"].update(summary="I request help with [[reported_amount]].")
            ),
            "complaint_safety_validation",
        ),
        (
            "a fabricated refund claim",
            "POST",
            "/draft",
            lambda b: (
                b["draft"] and b["draft"].update(requested_assistance="Please confirm my refund.")
            ),
            "complaint_safety_validation",
        ),
        (
            "a stale draft presented as current",
            "POST",
            "/draft",
            lambda b: b.update(draft_state="stale"),
            "complaint_safety_validation",
        ),
        (
            "the incident changes between two reads",
            "GET",
            "/api/v1/incidents/PLACEHOLDER",
            lambda b: b.update(revision=99),
            "persistence",
        ),
    ],
)
def test_bad_backend_answers_are_classified(
    backend, paths, label, method, suffix, editor, category
):
    http = backend.start()

    def mutate(m, path, session, response):
        if method == "GET":
            if m == "GET" and "/incidents/" in path and session == mutate.session:
                return _rewrite("", "GET", editor)(m, path, session, response)
            return None
        return _rewrite(suffix, method, editor)(m, path, session, response)

    mutate.session = None
    wrapped = Mutating(http, mutate)
    v = verifier(wrapped, paths)
    # the runner picks its own session id; capture it for the GET-only rewrite
    original = v.new_session
    v.new_session = lambda: setattr(mutate, "session", sid := original()) or sid
    code = v.run_live()
    report = load(paths[0])
    assert code == 1, label
    assert report["scenario"]["failure_category"] == category, (label, failed(report))


def test_another_session_that_can_read_the_incident_is_a_session_isolation_failure(backend, paths):
    http = backend.start()
    calls = {"gets": 0}

    def mutate(method, path, session, response):
        if method == "GET" and "/incidents/" in path:
            calls["gets"] += 1
            if calls["gets"] == 2:  # the second read is the other-session request
                return runner.Response(200, response.headers, {"incident_id": "x"})
        return None

    code, _ = run_live(Mutating(http, mutate), paths)
    report = load(paths[0])
    assert code == 1 and report["scenario"]["failure_category"] == "session_isolation"


def test_a_transport_failure_is_http_or_transport_and_incomplete(backend, paths):
    http = backend.start()

    class Dead:
        def __init__(self, inner):
            self.inner = inner

        def request(self, method, path, **kwargs):
            if method == "POST":
                raise runner.Unreachable("down")
            return self.inner.request(method, path, **kwargs)

    code, _ = run_live(Dead(http), paths)
    report = load(paths[0])
    assert code == 1 and report["scenario"]["failure_category"] == "http_or_transport"
    assert report["scenario"]["status"] == "incomplete"


def test_the_failure_categories_have_a_stable_priority():
    assert runner.CATEGORY_ORDER == (
        "configuration",
        "provider_failure",
        "structured_output_validation",
        "complaint_safety_validation",
        "monetary_inconsistency",
        "persistence",
        "session_isolation",
        "http_or_transport",
    )


# ---- restart verification ----------------------------------------------------------------------


def passing_live(backend, paths):
    http = backend.start()
    code, v = run_live(http, paths)
    assert code == 0
    return v


def restart_checker(http, paths, **kwargs):
    return verifier(http, paths, **kwargs)


def test_restart_verification_reuses_the_session_and_makes_no_mutating_request(backend, paths):
    passing_live(backend, paths)
    calls_before = backend.provider.draft_calls
    second = backend.start()  # the "restart": new application, same stored data
    v = restart_checker(second, paths)
    assert v.verify_restart() == 0
    assert second.mutating() == []  # no create, draft, patch or analysis
    assert backend.provider.draft_calls == calls_before and backend.provider.analysis_calls == 0
    report = load(paths[0])
    restart = report["restart_verification"]
    assert restart["status"] == "pass" and restart["mutating_requests_made"] == 0
    assert all(c["ok"] for c in restart["record"]["checks"])
    assert not paths[1].exists()  # temporary state removed after success
    # the original session was reused, and another session was refused
    sessions = {s for m, p, s, _ in second.calls if "/incidents/" in p}
    assert len(sessions) == 2


def test_restart_state_can_be_kept_and_a_second_verification_is_refused(backend, paths):
    passing_live(backend, paths)
    assert restart_checker(backend.start(), paths).verify_restart(keep_state=True) == 0
    assert paths[1].exists()
    assert restart_checker(backend.start(), paths).verify_restart() == 2  # already recorded


def test_restart_needs_a_live_report_and_a_saved_state(backend, paths):
    assert restart_checker(backend.start(), paths).verify_restart() == 2
    passing_live(backend, paths)
    paths[1].unlink()
    assert restart_checker(backend.start(), paths).verify_restart() == 2


def test_restart_refuses_a_mock_backend(backend, make_settings, paths):
    passing_live(backend, paths)
    mock = Backend(make_settings, live=False)
    mock.incidents = backend.incidents
    transport = mock.start()
    try:
        assert restart_checker(transport, paths).verify_restart() == 2
    finally:
        mock.stop()
    assert transport.mutating() == []


def test_an_expired_incident_is_an_incomplete_persistence_result_and_state_is_kept(backend, paths):
    passing_live(backend, paths)
    later = backend.start(now=T0 + timedelta(hours=25))
    v = restart_checker(later, paths, today=lambda: T0 + timedelta(hours=25))
    assert v.verify_restart() == 1
    restart = load(paths[0])["restart_verification"]
    assert restart["status"] == "fail"
    assert restart["record"]["failure_category"] == "persistence"
    assert restart["record"]["status"] == "incomplete" and paths[1].exists()


def test_a_changed_stored_incident_fails_the_comparison(backend, paths):
    passing_live(backend, paths)
    record = next(iter(backend.incidents._records.values()))
    backend.incidents._records[record.id] = record.model_copy(
        update={"revision": record.revision + 1, "ai_draft_count": 0}
    )
    assert restart_checker(backend.start(), paths).verify_restart() == 1
    checks = load(paths[0])["restart_verification"]["record"]["checks"]
    broken = {c["label"] for c in checks if not c["ok"]}
    assert {"revision unchanged", "AI allowance unchanged"} <= broken
    assert paths[1].exists()


def test_after_a_restart_another_session_reading_the_incident_is_a_failure(backend, paths):
    passing_live(backend, paths)

    def mutate(method, path, session, response):
        if method == "GET" and "/incidents/" in path and session != load(paths[1])["session"]:
            return runner.Response(200, response.headers, {"incident_id": "x"})
        return None

    v = restart_checker(Mutating(backend.start(), mutate), paths)
    assert v.verify_restart() == 1
    record = load(paths[0])["restart_verification"]["record"]
    assert record["failure_category"] == "session_isolation"


def test_the_restart_report_stays_sanitised(backend, paths):
    v = passing_live(backend, paths)
    session = v.session
    restart_checker(backend.start(), paths).verify_restart()
    text = paths[0].read_text(encoding="utf-8")
    assert session not in text and not UUID.search(text) and "[[" not in text
    assert stat.S_IMODE(paths[0].stat().st_mode) == 0o600


def test_main_wires_live_and_restart_through_the_artifacts_guard(backend, tmp_path, monkeypatch):
    artifacts = tmp_path / "artifacts"
    monkeypatch.setattr(runner, "ARTIFACTS", artifacts)
    output, state = artifacts / "r.json", artifacts / ".s.json"
    http = backend.start()
    monkeypatch.setattr(
        runner,
        "datetime",
        type(
            "D",
            (),
            {"now": staticmethod(lambda tz=None: T0), "fromisoformat": datetime.fromisoformat},
        ),
    )
    args = ["--live", "--output", str(output), "--state-file", str(state)]
    assert runner.main(args, http=http) == 0
    assert output.exists() and state.exists()
    assert runner.main(args, http=http) == 2  # never overwritten
    again = ["--verify-restart", "--output", str(output), "--state-file", str(state)]
    assert runner.main(again, http=backend.start()) == 0


def test_the_script_never_imports_a_database_driver_or_a_vendor_sdk():
    source = (BACKEND / "scripts" / "verify_live_incident_journey.py").read_text(encoding="utf-8")
    for forbidden in (
        "sqlalchemy",
        "asyncpg",
        "google.genai",
        "load_settings",
        "dotenv",
        "env_file",
    ):
        assert forbidden not in source
    # Only a configured (non-empty) test database URL can leak into the source. An unset or empty
    # variable is not a URL, and "" is a substring of every string. The check is reduced to a
    # boolean so a failure never prints the URL.
    url = os.environ.get("TEST_DATABASE_URL")
    leaked = bool(url) and url in source
    assert not leaked, "TEST_DATABASE_URL appears in the script source"


# ---- separated outcomes (Task 15.3 follow-up) ------------------------------------------------


def test_a_failed_ai_draft_is_reported_as_template_only_persistence(make_settings, paths):
    server = Backend(
        make_settings, provider=type("P", (LiveLike,), {})(fail_with=ProviderOutputInvalid)
    )
    try:
        code, _ = run_live(server.start(), paths)
        report = load(paths[0])
        outcomes = report["outcomes"]
        assert code == 1
        assert outcomes["template_generation"] == "pass"
        assert outcomes["ai_generation"] == "fail"
        assert outcomes["persisted_draft"] == "template"
        assert outcomes["template_only_after_ai_failure"] is True
        assert outcomes["ai_draft_persisted"] is False
        assert outcomes["overall"] == "fail"
        assert "ai.attempt_failed" in report["diagnostics_note"]
        # The restart check of that saved incident passes, but never as AI draft persistence.
        restart = restart_checker(server.start(), paths)
        assert restart.verify_restart() == 0
        after = load(paths[0])
        assert after["restart_verification"]["status"] == "pass"
        assert after["outcomes"]["restart_verification"] == "pass"
        assert after["outcomes"]["ai_draft_persistence_after_restart"] == "not_verified"
        assert after["outcomes"]["overall"] == "fail"
        notes = after["restart_verification"]["record"]["notes"]
        assert any("does not verify AI draft persistence" in n for n in notes)
    finally:
        server.stop()


def test_a_passing_live_and_restart_run_is_the_only_overall_pass(backend, paths):
    passing_live(backend, paths)
    outcomes = load(paths[0])["outcomes"]
    assert outcomes["ai_generation"] == "pass" and outcomes["persisted_draft"] == "ai_live"
    assert outcomes["ai_draft_persisted"] is True and outcomes["overall"] == "pending_restart"
    assert restart_checker(backend.start(), paths).verify_restart() == 0
    outcomes = load(paths[0])["outcomes"]
    assert outcomes["ai_draft_persistence_after_restart"] == "verified"
    assert outcomes["overall"] == "pass"


def test_the_expected_complaint_prompt_version_is_checked_against_the_response(backend, paths):
    code, _ = run_live(backend.start(), paths, expected_complaint_prompt="v2")
    report = load(paths[0])
    assert code == 1 and "complaint prompt version is v2" in failed(report)
    assert report["expected_complaint_prompt_version"] == "v2"
    assert report["scenario"]["observed"]["complaint_prompt_version"] == "v1"


def test_a_v2_backend_passes_with_the_v2_expectation(make_settings, paths):
    server = Backend(make_settings)
    original = server.make_settings
    server.make_settings = lambda **v: original(**{**v, "complaint_prompt_version": "v2"})
    try:
        code, _ = run_live(server.start(), paths, expected_complaint_prompt="v2")
        report = load(paths[0])
        assert code == 0, failed(report)
        assert report["scenario"]["observed"]["complaint_prompt_version"] == "v2"
    finally:
        server.stop()


def test_main_accepts_an_expected_complaint_prompt_and_fresh_paths(backend, tmp_path, monkeypatch):
    artifacts = tmp_path / "artifacts"
    monkeypatch.setattr(runner, "ARTIFACTS", artifacts)
    output, state = artifacts / "phase3_live_v2_results.json", artifacts / ".phase3_live_v2.json"
    original = artifacts / "phase3_live_results.json"
    artifacts.mkdir()
    original.write_text('{"kept": true}')
    args = ["--live", "--output", str(original), "--state-file", str(state)]
    assert runner.main(args, http=backend.start()) == 2  # an existing report is never replaced
    assert original.read_text() == '{"kept": true}' and not state.exists()
    args = ["--live", "--expected-complaint-prompt", "v2", "--output", str(output)]
    args += ["--state-file", str(state)]
    assert runner.main(args, http=backend.start()) == 1  # the v1 backend does not match v2
    assert load(output)["expected_complaint_prompt_version"] == "v2"
