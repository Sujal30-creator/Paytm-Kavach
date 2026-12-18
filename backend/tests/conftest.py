"""Shared test fixtures.

The default suite is offline: an autouse guard fails any attempt to open a network connection.
"""

import io
import json
import logging
import re
import socket
import threading
from collections.abc import AsyncIterator, Callable, Iterator
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from app.core.config import ConfigurationError, Settings, load_settings
from app.core.logging import build_handler
from app.main import create_app
from tests.ai.live_diagnostics import evaluation_header

SETTING_ENV_NAMES = [name.upper() for name in Settings.model_fields]
_INTERNET_FAMILIES = (socket.AF_INET, socket.AF_INET6)


class NetworkBlockedError(RuntimeError):
    pass


@pytest.fixture(autouse=True)
def block_network(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """Fail any internet socket connection unless the test is an opt-in integration test."""
    if request.node.get_closest_marker("db") or request.node.get_closest_marker("live_ai"):
        return
    real_connect = socket.socket.connect
    real_connect_ex = socket.socket.connect_ex
    real_socketpair = socket.socketpair
    local_state = threading.local()

    def guarded_socketpair(*args: Any, **kwargs: Any) -> Any:
        # Windows ProactorEventLoop._make_self_pipe uses socket.socketpair() over loopback.
        local_state.in_socketpair = True
        try:
            return real_socketpair(*args, **kwargs)
        finally:
            local_state.in_socketpair = False

    def guarded_connect(self: socket.socket, address: Any) -> Any:
        if self.family in _INTERNET_FAMILIES and not getattr(local_state, "in_socketpair", False):
            # Close the unusable socket. ``socket.create_connection`` only closes it on OSError,
            # so without this a blocked attempt leaked one open socket per call.
            self.close()
            raise NetworkBlockedError("network access is blocked in the default test suite")
        return real_connect(self, address)

    def guarded_connect_ex(self: socket.socket, address: Any) -> Any:
        if self.family in _INTERNET_FAMILIES and not getattr(local_state, "in_socketpair", False):
            raise NetworkBlockedError("network access is blocked in the default test suite")
        return real_connect_ex(self, address)

    monkeypatch.setattr(socket, "socketpair", guarded_socketpair)
    monkeypatch.setattr(socket.socket, "connect", guarded_connect)
    monkeypatch.setattr(socket.socket, "connect_ex", guarded_connect_ex)


@pytest.fixture(autouse=True)
def clean_environment(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """Remove every setting from the process environment so tests start from defaults.

    Opt-in integration tests (``live_ai``, ``db``) keep the environment: they need the locally
    configured credentials, and they only run when explicitly selected.
    """
    if request.node.get_closest_marker("db") or request.node.get_closest_marker("live_ai"):
        return
    for name in SETTING_ENV_NAMES:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def make_settings() -> Callable[..., Settings]:
    """Build Settings from keyword overrides only (no .env file, no environment)."""

    def factory(**overrides: Any) -> Settings:
        return Settings(_env_file=None, **overrides)

    return factory


@pytest.fixture
def log_lines() -> Iterator[Callable[[], list[dict[str, Any]]]]:
    """Capture application logs with the production handler and formatter."""
    stream = io.StringIO()
    handler = build_handler(stream)
    # Mark differently so configure_logging inside create_app does not remove it.
    handler._kavach_handler = False  # type: ignore[attr-defined]
    logger = logging.getLogger("app")
    previous_level = logger.level
    logger.setLevel(logging.DEBUG)
    logger.addHandler(handler)

    def read() -> list[dict[str, Any]]:
        return [json.loads(line) for line in stream.getvalue().splitlines() if line.strip()]

    try:
        yield read
    finally:
        logger.removeHandler(handler)
        logger.setLevel(previous_level)


@pytest.fixture
def raw_log_text(log_lines: Callable[[], list[dict[str, Any]]]) -> Callable[[], str]:
    """All captured log output as one string (for sentinel searches)."""
    return lambda: json.dumps(log_lines(), ensure_ascii=False)


@pytest.fixture
def scan_log_text(log_lines: Callable[[], list[dict[str, Any]]]) -> Callable[[], str]:
    """Captured logs for short numeric sentinel searches (see ``tests/log_scan.py``)."""
    from tests.log_scan import searchable_log_text

    return lambda: searchable_log_text(log_lines())


def make_client(app: FastAPI) -> httpx.AsyncClient:
    transport = httpx.ASGITransport(app=app)
    return httpx.AsyncClient(transport=transport, base_url="http://testserver")


@pytest.fixture
async def client(make_settings: Callable[..., Settings]) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app(make_settings())
    async with make_client(app) as c:
        yield c


SESSION_A = "3f2b6c1e-8f1a-4d0e-9a52-6a0c0d6f2b11"
SESSION_B = "9c1d2e3f-0a1b-4c2d-8e3f-4a5b6c7d8e9f"


def session_headers(session_id: str = SESSION_A) -> dict[str, str]:
    return {"X-Demo-Session-Id": session_id}


_LIVE_SELECTED = re.compile(r"(?<!not )\blive_ai\b")


def pytest_report_header(config: pytest.Config) -> str | None:
    """When the live suite is selected, record the provider, prompt version and model it uses.

    Nothing is printed for a normal run. The key and every other setting stay out of the header.
    """
    if not _LIVE_SELECTED.search(config.getoption("markexpr", "") or ""):
        return None
    try:
        return evaluation_header(load_settings(ai_provider="gemini"))
    except ConfigurationError:
        return "live evaluation: credentials are not configured, so the live tests will be skipped"


@pytest.fixture
def analysis_id():
    """A fresh analysis identifier (used by the payment repository contract tests)."""
    from uuid import uuid4

    return uuid4()
