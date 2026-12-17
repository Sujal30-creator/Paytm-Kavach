"""The Phase 3 mock demonstration script, tested offline through an in-process ASGI transport."""

import importlib.util
import re
import urllib.request
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from app.main import create_app
from app.services.incidents.facts import customer_today
from tests.asgi_sync import SyncAsgi
from tests.incident_api_helpers import T0, Clock, CountingProvider

BACKEND = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "demo_incident_journey", BACKEND / "scripts" / "demo_incident_journey.py"
)
demo = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(demo)
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


class Wired:
    """Routes the script's HTTP calls into an app, and records the sessions it used."""

    def __init__(self, monkeypatch, app, clock, mutate=None) -> None:
        self.bridge = SyncAsgi(app)
        self.clock = clock  # the application's clock, shared with the script
        self.sessions: set[str] = set()
        self.mutate = mutate

        def call(api, method, path, body=None, *, session=None):
            if session is not False:
                self.sessions.add(session or api.session)
            status, payload, headers = self.bridge.send(
                method, path, body, None if session is False else (session or api.session)
            )
            if self.mutate:
                payload = self.mutate(method, path, payload) or payload
            return status, payload, headers

        monkeypatch.setattr(demo.Api, "call", call)

    def close(self) -> None:
        self.bridge.close()


@pytest.fixture
def wired(make_settings, monkeypatch):
    made: list[Wired] = []

    def build(settings=None, provider=None, mutate=None):
        clock = Clock()
        app = create_app(
            make_settings(**(settings or {})),
            provider=provider or CountingProvider(),
            clock=clock,
        )
        item = Wired(monkeypatch, app, clock, mutate)
        made.append(item)
        return item

    yield build
    for item in made:
        item.close()


@pytest.mark.parametrize("language", ["en", "hi"])
def test_every_scenario_passes_in_both_languages_with_a_fresh_session_each(wired, capsys, language):
    provider = CountingProvider()
    backend = wired(provider=provider)
    code = demo.run("http://127.0.0.1:8000", "all", language, clock=backend.clock)
    out = capsys.readouterr().out
    assert code == 0, out
    assert "10/10 scenarios passed" in out and "[FAIL]" not in out
    assert out.count("=> PASS") == 10
    # every journey has its own session, plus the strangers used for isolation checks
    assert len(backend.sessions) >= 10
    assert provider.analysis_calls >= 1
    assert provider.draft_calls == 2  # the hero and scenario G each request one consented AI draft


def test_the_output_never_prints_a_session_id_an_identifier_or_a_sensitive_note(wired, capsys):
    backend = wired()
    demo.run("http://127.0.0.1:8000", "all", "en", clock=backend.clock)
    out = capsys.readouterr().out
    assert not UUID.search(out)
    for session in backend.sessions:
        assert session not in out
    assert "482913" not in out and demo.SECRET_LOOKING_NOTE not in out


def test_the_hero_scenario_follows_the_required_order_and_keeps_unpaid_separate(wired, capsys):
    backend = wired()
    assert demo.run("http://127.0.0.1:8000", "hero", "en", clock=backend.clock) == 0
    out = capsys.readouterr().out
    order = [
        "analysis of the INR 499",
        "difference 4500.00",
        "strong warning",
        "unpaid protection plan",
        "the plan says nothing was paid",
        "incident created",
        "template draft",
        "mock-AI draft",
        "intended, reported and difference are exact",
        "facts updated",
        "the earlier draft is stale",
        "explicit regeneration",
        "draft marked reviewed",
        "external submission is customer-reported",
        "incident closed",
        "another session gets HTTP 404",
        "closed incident rejects changes",
    ]
    positions = [out.index(f"[PASS] {item}") for item in order]
    assert positions == sorted(positions)


def test_a_wrong_backend_answer_is_reported_as_a_failure(wired, capsys):
    def corrupt(method, path, payload):
        if method == "POST" and path.endswith("/incidents") and "plan" in payload:
            payload["plan"]["discrepancy"]["difference"] = "4400.00"
            return payload
        return None

    backend = wired(mutate=corrupt)
    code = demo.run("http://127.0.0.1:8000", "B", "en", clock=backend.clock)
    captured = capsys.readouterr()
    assert code == 1 and "[FAIL] difference 4500.00, customer reported" in captured.out
    assert "failed:" in captured.err


@pytest.mark.parametrize(
    "url",
    [
        "http://example.com",
        "https://api.paytm.com",
        "http://10.0.0.5:8000",
        "http://127.0.0.1.evil.example",
        "http://user:pass@127.0.0.1:8000",
        "http://127.0.0.1:8000/api",
        "http://127.0.0.1:8000?x=1",
        "ftp://127.0.0.1",
    ],
)
def test_only_a_plain_loopback_target_is_accepted(url):
    with pytest.raises(demo.Refused):
        demo.check_target(url)
    assert demo.main(["--base-url", url]) == 2


@pytest.mark.parametrize(
    "url", ["http://127.0.0.1:8000", "http://localhost:9000/", "http://[::1]:8000"]
)
def test_loopback_targets_are_accepted(url):
    assert demo.check_target(url) == url.rstrip("/")


def test_live_ai_mode_is_refused_before_any_scenario_runs(
    wired, make_settings, monkeypatch, capsys
):
    calls = []

    def live_readiness(api, method, path, body=None, *, session=None):
        calls.append((method, path))
        return 200, {"modes": {"ai_execution_mode": "live"}}, {}

    monkeypatch.setattr(demo.Api, "call", live_readiness)
    assert demo.main(["--base-url", "http://127.0.0.1:8000"]) == 2
    assert "refuses to use live AI" in capsys.readouterr().err
    assert calls == [("GET", "/api/v1/health/ready")]  # nothing else was sent


def test_an_unreachable_backend_is_a_refusal_not_a_crash(monkeypatch, capsys):
    def down(*args, **kwargs):
        raise OSError("connection refused")

    monkeypatch.setattr(urllib.request.OpenerDirector, "open", down)
    assert demo.main(["--base-url", "http://127.0.0.1:1"]) == 2
    assert "no backend answered" in capsys.readouterr().err


def test_proxies_and_redirects_are_not_used(monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:9")
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:9")
    api = demo.Api("http://127.0.0.1:8000")
    # An empty ProxyHandler registers nothing, and the default (environment) one is replaced.
    assert not any(
        isinstance(h, urllib.request.ProxyHandler) and h.proxies for h in api.opener.handlers
    )
    with pytest.raises(demo.Refused):
        demo._NoRedirect().redirect_request(None, None, 302, "Found", {}, "http://evil.example/")


def test_the_script_never_opens_a_database_or_imports_a_driver():
    source = (BACKEND / "scripts" / "demo_incident_journey.py").read_text(encoding="utf-8")
    for forbidden in ("sqlalchemy", "asyncpg", "psycopg", "DATABASE_URL", "google.genai", "GEMINI"):
        assert forbidden not in source


# ---- incident dates follow the clock they are given, on the India calendar (F-04) ----------


def _at(text: str) -> datetime:
    return datetime.fromisoformat(text)


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        ("2026-12-15T10:00:00+00:00", "2026-12-14"),  # the fixed test clock T0
        ("2027-03-01T06:00:00+00:00", "2027-02-28"),  # month boundary, not a leap year
        ("2028-03-01T06:00:00+00:00", "2028-02-29"),  # leap year
        ("2027-01-01T06:00:00+00:00", "2026-12-31"),  # year boundary
        ("2026-12-16T19:00:00+00:00", "2026-12-16"),  # 00:30 on 17 Dec in India, UTC still 16 Dec
        ("2026-12-16T18:00:00+00:00", "2026-12-15"),  # 23:30 on 16 Dec in India
    ],
)
def test_yesterday_is_the_previous_india_calendar_day(now, expected):
    assert demo.yesterday(_at(now)) == expected


def test_the_script_sends_the_day_before_the_clock_it_is_given_whatever_the_real_date(
    wired, capsys
):
    # A clock later than T0, one earlier, and T0 itself: the demo passes against each because the
    # script and the application share it. The real calendar plays no part.
    for now in (T0 + timedelta(days=400), T0 - timedelta(days=30), T0):
        backend = wired()
        backend.clock.now = now
        sent = []
        original = demo.Api.call

        def spy(api, method, path, body=None, *, session=None, _orig=original, _sent=sent):
            if isinstance(body, dict) and "incident_date" in body:
                _sent.append(body["incident_date"])
            return _orig(api, method, path, body, session=session)

        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(demo.Api, "call", spy)
            assert demo.run("http://127.0.0.1:8000", "B", "en", clock=backend.clock) == 0, (
                capsys.readouterr().out
            )
        expected = (customer_today(now) - timedelta(days=1)).isoformat()
        assert sent and set(sent) == {expected}


def test_standalone_runs_use_real_time_on_the_india_calendar(monkeypatch):
    captured = {}
    monkeypatch.setattr(demo, "check_target", lambda url: url)
    monkeypatch.setattr(demo, "check_ready", lambda api: captured.setdefault("clock", api.clock))
    monkeypatch.setattr(demo, "SCENARIOS", {})
    assert demo.run("http://127.0.0.1:8000", "all", "en") == 0
    before = datetime.now(UTC)
    value = captured["clock"]()
    assert value.tzinfo is not None and abs((value - before).total_seconds()) < 5
    assert demo.yesterday(value) == (customer_today(value) - timedelta(days=1)).isoformat()


def test_a_genuinely_future_incident_date_is_still_refused(wired):
    backend = wired()
    future = (customer_today(backend.clock()) + timedelta(days=1)).isoformat()
    api = demo.Api("http://127.0.0.1:8000", clock=backend.clock)
    status, body, _ = api.call(
        "POST",
        f"{demo.PREFIX}/incidents",
        {**demo.facts(api, "en", incident_date=future), "customer_confirmed": True},
    )
    assert status == 422
    assert body["error"]["details"]["fields"][0]["reason"] == "incident_date_in_future"
