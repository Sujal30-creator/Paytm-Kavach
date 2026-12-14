"""Default pytest runs must exclude the opt-in ``live_ai`` and ``db`` tests."""

import subprocess
import sys
import textwrap
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]


def run_pytest(*args: str, cwd: Path = BACKEND) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        timeout=120,
    )


def test_the_default_configuration_deselects_live_ai_and_db_tests(tmp_path):
    (tmp_path / "test_markers_sample.py").write_text(
        textwrap.dedent(
            """
            import pytest

            def test_ordinary():
                assert True

            @pytest.mark.live_ai
            def test_live():
                raise AssertionError("a live test ran")

            @pytest.mark.db
            def test_database():
                raise AssertionError("a database test ran")
            """
        )
    )
    result = run_pytest(
        "-c",
        str(BACKEND / "pyproject.toml"),
        "--rootdir",
        str(tmp_path),
        str(tmp_path / "test_markers_sample.py"),
        "-q",
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "1 passed" in result.stdout and "2 deselected" in result.stdout


def test_the_live_suite_is_collected_only_when_selected_explicitly():
    default = run_pytest("--collect-only", "-q", "tests/ai/test_live_gemini.py")
    assert "no tests collected" in default.stdout or "deselected" in default.stdout
    assert "test_live_gemini.py::" not in default.stdout
    selected = run_pytest("--collect-only", "-q", "-m", "live_ai", "tests/ai/test_live_gemini.py")
    assert selected.stdout.count("test_live_gemini.py::") == 10  # collected, never executed


def test_the_markers_are_registered_and_excluded_in_the_project_configuration():
    config = (BACKEND / "pyproject.toml").read_text()
    assert "-m 'not db and not live_ai'" in config
    assert "live_ai:" in config and "db:" in config


def test_live_tests_skip_without_credentials(monkeypatch, tmp_path):
    """Without credentials the live helper skips. It never reads a file outside the cwd."""
    import pytest

    from tests.ai.test_live_gemini import load_live_settings

    monkeypatch.chdir(tmp_path)  # no .env file here
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    with pytest.raises(pytest.skip.Exception):
        load_live_settings()
