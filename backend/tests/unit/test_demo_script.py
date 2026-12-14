"""The payment demonstration script: refusals in process, and a full run against a mock server.

The full run starts a real uvicorn process on a free loopback port and runs the script as a separate
process, so the test process itself opens no network connection (the socket guard stays on).
"""

import importlib.util
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[2]


def load_script():
    spec = importlib.util.spec_from_file_location(
        "demo_payment_journey", BACKEND / "scripts" / "demo_payment_journey.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


script = load_script()


@pytest.mark.parametrize(
    "url",
    ["http://example.com", "http://10.0.0.5:8000", "https://api.paytm.com", "ftp://127.0.0.1"],
)
def test_a_non_loopback_target_is_refused_before_anything_is_sent(url, capsys):
    assert script.main(["--base-url", url]) == 2
    assert "refused" in capsys.readouterr().err


def test_a_live_ai_backend_is_refused(monkeypatch, capsys):
    ready = {"modes": {"ai_execution_mode": "live"}}
    monkeypatch.setattr(script.Api, "call", lambda self, *a, **k: (200, ready, {}))
    assert script.main([]) == 2
    assert "mock AI mode" in capsys.readouterr().err


def test_an_unready_backend_is_refused(monkeypatch, capsys):
    monkeypatch.setattr(script.Api, "call", lambda self, *a, **k: (503, {}, {}))
    assert script.main([]) == 2
    assert "not ready" in capsys.readouterr().err


def test_the_script_never_prints_a_session_id_and_uses_finite_timeouts():
    source = (BACKEND / "scripts" / "demo_payment_journey.py").read_text(encoding="utf-8")
    assert "TIMEOUT_SECONDS = 10" in source and "timeout=TIMEOUT_SECONDS" in source
    assert "print(api.session" not in source and "print(self.session" not in source
    assert "gemini" not in source.lower() and "openai" not in source.lower()


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def run_script(port: int, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "scripts.demo_payment_journey",
            "--base-url",
            f"http://127.0.0.1:{port}",
            *args,
        ],
        cwd=BACKEND,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
    )


@pytest.fixture
def mock_server():
    port = free_port()
    env = {
        **os.environ,
        "AI_PROVIDER": "mock",
        "PERSISTENCE_MODE": "memory",
        "PROMPT_VERSION": "v1",
        "APP_ENV": "local",
    }
    process = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:create_app", "--factory", "--port", str(port)],
        cwd=BACKEND,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        deadline = time.time() + 40
        while time.time() < deadline:  # exit status 2 means "not ready yet"
            if run_script(port, "--scenario", "matching").returncode != 2:
                break
            time.sleep(0.5)
        yield port
    finally:
        process.terminate()
        process.wait(timeout=15)


def test_every_scenario_passes_in_english_and_hindi_against_a_mock_server(mock_server):
    english = run_script(mock_server)
    assert english.returncode == 0, english.stdout + english.stderr
    assert "10/10 scenarios passed" in english.stdout and "[FAIL]" not in english.stdout
    hindi = run_script(mock_server, "--language", "hi")
    assert hindi.returncode == 0, hindi.stdout + hindi.stderr
    assert "आपके संदेश में ₹499 का उल्लेख है" in hindi.stdout
    assert "10800.00" in english.stdout and "4500.00" in english.stdout


def test_a_single_scenario_can_be_selected(mock_server):
    result = run_script(mock_server, "--scenario", "session-isolation")
    assert result.returncode == 0 and "1/1 scenarios passed" in result.stdout
