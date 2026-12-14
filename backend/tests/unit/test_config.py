"""Configuration parsing and validation tests (no application startup)."""

from decimal import Decimal
from pathlib import Path

import pytest

from app.core.config import ConfigurationError, Settings, load_settings

SECRET_KEY = "AIzaSyFAKEFAKEFAKEFAKEFAKEFAKEFAKE12345"
SECRET_URL = (
    "postgresql+asyncpg://postgres.fakeref:fake-pass-word-123@pooler.example.test:5432/postgres"
)
ENV_EXAMPLE = Path(__file__).resolve().parents[2] / ".env.example"


def test_defaults_match_the_design(make_settings):
    s = make_settings()
    assert s.app_env == "local"
    assert s.debug is False
    assert s.api_v1_prefix == "/api/v1"
    assert s.log_level == "INFO"
    assert s.cors_origins == []
    assert s.persistence_mode == "memory"
    assert s.ai_provider == "mock"
    assert s.ai_execution_mode == "mock"
    assert s.ai_request_timeout_seconds == 45
    assert s.ai_attempt_timeout_seconds == 25
    assert s.ai_max_retries == 1
    assert s.ai_max_concurrency == 4
    assert s.ai_rate_limit_per_minute == 20
    assert s.max_text_chars == 4000
    assert s.max_image_bytes == 5_242_880
    assert s.analysis_retention_hours == 24
    assert s.max_money_amount == Decimal("10000000")
    assert s.gemini_api_key is None
    assert s.gemini_model is None
    assert s.database_url is None


def test_loads_from_environment(monkeypatch):
    monkeypatch.setenv("LOG_LEVEL", "debug")
    monkeypatch.setenv("AI_MAX_RETRIES", "2")
    monkeypatch.setenv("MAX_MONEY_AMOUNT", "5000.50")
    s = load_settings(_env_file=None)
    assert s.log_level == "DEBUG"
    assert s.ai_max_retries == 2
    assert s.max_money_amount == Decimal("5000.50")


def test_cors_origins_json_array(monkeypatch):
    monkeypatch.setenv("CORS_ORIGINS", '["http://localhost:3000", "https://app.example.test"]')
    s = load_settings(_env_file=None)
    assert s.cors_origins == ["http://localhost:3000", "https://app.example.test"]


@pytest.mark.parametrize(
    "raw", ["http://localhost:3001", "http://a.test,http://b.test", "[not json"]
)
def test_cors_origins_rejects_non_json_lists(monkeypatch, raw):
    monkeypatch.setenv("CORS_ORIGINS", raw)
    with pytest.raises(ConfigurationError) as info:
        load_settings(_env_file=None)
    message = str(info.value)
    assert "CORS_ORIGINS" in message
    assert '["http://localhost:3000"]' in message
    assert raw not in message


@pytest.mark.parametrize(
    "origin",
    ["http://localhost:3000/", "http://localhost:3000/path", "localhost:3000", "ftp://x.test"],
)
def test_cors_origin_format_is_checked(make_settings, origin):
    with pytest.raises(ValueError, match="origin"):
        make_settings(cors_origins=[origin])


def test_wildcard_origin_only_in_local(make_settings):
    assert make_settings(cors_origins=["*"]).cors_origins == ["*"]
    with pytest.raises(ValueError, match="CORS_ORIGINS"):
        make_settings(cors_origins=["*"], app_env="production")


# ---- the four operating mode combinations --------------------------------------------------


def test_mode_mock_and_memory_needs_nothing(make_settings):
    s = make_settings(ai_provider="mock", persistence_mode="memory")
    assert s.gemini_api_key is None and s.database_url is None


def test_mode_gemini_and_memory_needs_key_and_model(make_settings):
    s = make_settings(ai_provider="gemini", gemini_api_key=SECRET_KEY, gemini_model="model-x")
    assert s.ai_execution_mode == "live"
    with pytest.raises(ValueError) as info:
        make_settings(ai_provider="gemini")
    assert "GEMINI_API_KEY" in str(info.value) and "GEMINI_MODEL" in str(info.value)


def test_mode_mock_and_postgres_needs_database_url(make_settings):
    s = make_settings(persistence_mode="postgres", database_url=SECRET_URL)
    assert s.persistence_mode == "postgres"
    with pytest.raises(ValueError, match="DATABASE_URL"):
        make_settings(persistence_mode="postgres")


def test_mode_gemini_and_postgres(make_settings):
    s = make_settings(
        ai_provider="gemini",
        gemini_api_key=SECRET_KEY,
        gemini_model="model-x",
        persistence_mode="postgres",
        database_url=SECRET_URL,
    )
    assert s.ai_provider == "gemini" and s.persistence_mode == "postgres"


def test_all_problems_are_reported_together(monkeypatch):
    monkeypatch.setenv("AI_PROVIDER", "gemini")
    monkeypatch.setenv("PERSISTENCE_MODE", "postgres")
    with pytest.raises(ConfigurationError) as info:
        load_settings(_env_file=None)
    problems = " ".join(info.value.problems)
    assert "GEMINI_API_KEY" in problems
    assert "GEMINI_MODEL" in problems
    assert "DATABASE_URL" in problems


def test_blank_values_are_unset(monkeypatch, make_settings):
    monkeypatch.setenv("GEMINI_MODEL", "   ")
    monkeypatch.setenv("DATABASE_URL", "")
    s = load_settings(_env_file=None)
    assert s.gemini_model is None and s.database_url is None
    with pytest.raises(ValueError, match="GEMINI_MODEL"):
        make_settings(ai_provider="gemini", gemini_api_key=SECRET_KEY, gemini_model="  ")


@pytest.mark.parametrize("value", ["openai", "anthropic"])
def test_unsupported_ai_provider_lists_supported_values(monkeypatch, value):
    monkeypatch.setenv("AI_PROVIDER", value)
    with pytest.raises(ConfigurationError) as info:
        load_settings(_env_file=None)
    message = str(info.value)
    assert "AI_PROVIDER" in message
    assert "'mock'" in message and "'gemini'" in message


@pytest.mark.parametrize(
    "url",
    [
        "postgresql://u:p@host.test:5432/db",
        "postgresql+asyncpg://u:p@:5432/db",
        "postgresql+asyncpg://u:p@host.test:5432/",
        "not a url",
    ],
)
def test_database_url_format_is_checked(make_settings, url):
    with pytest.raises(ValueError, match="DATABASE_URL"):
        make_settings(persistence_mode="postgres", database_url=url)


def test_timeout_relationship(make_settings):
    with pytest.raises(ValueError, match="AI_ATTEMPT_TIMEOUT_SECONDS"):
        make_settings(ai_request_timeout_seconds=10, ai_attempt_timeout_seconds=20)


def test_gemini_in_production_requires_rate_limit(make_settings):
    kwargs = dict(
        ai_provider="gemini", gemini_api_key=SECRET_KEY, gemini_model="m", app_env="production"
    )
    with pytest.raises(ValueError, match="AI_RATE_LIMIT_PER_MINUTE"):
        make_settings(ai_rate_limit_per_minute=0, **kwargs)
    assert make_settings(ai_rate_limit_per_minute=20, **kwargs).ai_rate_limit_per_minute == 20
    assert make_settings(ai_rate_limit_per_minute=0, app_env="local").ai_rate_limit_per_minute == 0


def test_ssl_disable_only_local_or_test(make_settings):
    assert make_settings(db_ssl_mode="disable", app_env="test").db_ssl_mode == "disable"
    with pytest.raises(ValueError, match="DB_SSL_MODE"):
        make_settings(db_ssl_mode="disable", app_env="production")


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("ai_request_timeout_seconds", 0),
        ("ai_attempt_timeout_seconds", 1),
        ("ai_max_retries", 3),
        ("ai_max_retries", -1),
        ("ai_max_concurrency", 0),
        ("ai_rate_limit_per_minute", 601),
        ("max_text_chars", 99),
        ("max_image_bytes", 10),
        ("max_money_amount", 0),
        ("analysis_retention_hours", 0),
        ("memory_max_records", 5),
        ("cleanup_batch_size", 0),
        ("db_pool_size", 0),
    ],
)
def test_out_of_range_values_name_the_setting(make_settings, name, value):
    with pytest.raises(ValueError) as info:
        make_settings(**{name: value})
    assert name.upper() in str(info.value).upper() or name in str(info.value)


def test_range_errors_are_reported_by_setting_name(monkeypatch):
    monkeypatch.setenv("AI_MAX_RETRIES", "9")
    with pytest.raises(ConfigurationError) as info:
        load_settings(_env_file=None)
    assert "AI_MAX_RETRIES" in str(info.value)


@pytest.mark.parametrize("prefix", ["api/v1", "/api/v1/", "/"])
def test_api_prefix_format(make_settings, prefix):
    with pytest.raises(ValueError, match="API_V1_PREFIX|start with"):
        make_settings(api_v1_prefix=prefix)


# ---- secret protection -----------------------------------------------------------------------


def test_secrets_are_hidden_in_repr_and_str(make_settings):
    s = make_settings(
        ai_provider="gemini",
        gemini_api_key=SECRET_KEY,
        gemini_model="m",
        persistence_mode="postgres",
        database_url=SECRET_URL,
    )
    for text in (repr(s), str(s), repr(s.gemini_api_key), str(s.database_url)):
        assert SECRET_KEY not in text
        assert "fake-pass-word-123" not in text
    assert s.gemini_api_key.get_secret_value() == SECRET_KEY


def test_configuration_errors_never_contain_secret_values(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", SECRET_KEY)
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:fake-pass-word-123@host.test/db")
    monkeypatch.setenv("PERSISTENCE_MODE", "postgres")
    monkeypatch.setenv("AI_PROVIDER", "gemini")  # model missing on purpose
    with pytest.raises(ConfigurationError) as info:
        load_settings(_env_file=None)
    message = str(info.value)
    assert "DATABASE_URL" in message and "GEMINI_MODEL" in message
    assert SECRET_KEY not in message
    assert "fake-pass-word-123" not in message


# ---- .env.example --------------------------------------------------------------------------


def test_env_example_loads_in_mock_mode_with_placeholders_only(monkeypatch):
    s = load_settings(_env_file=ENV_EXAMPLE)
    assert s.ai_provider == "mock" and s.persistence_mode == "memory"
    assert s.cors_origins == ["http://localhost:3000"]
    assert s.gemini_api_key is None and s.database_url is None and s.gemini_model is None


def test_env_example_documents_every_setting():
    text = ENV_EXAMPLE.read_text()
    for name in Settings.model_fields:
        assert f"{name.upper()}=" in text, f"{name.upper()} missing from .env.example"


def test_env_example_contains_no_credentials():
    text = ENV_EXAMPLE.read_text()
    assert "AIza" not in text
    for line in text.splitlines():
        if line.startswith(("GEMINI_API_KEY=", "DATABASE_URL=", "GEMINI_MODEL=")):
            assert line.split("=", 1)[1] == ""


# ---- Phase 2 payment thresholds ------------------------------------------------------------------


def test_payment_thresholds_default_to_the_approved_demonstration_values(make_settings):
    s = make_settings()
    assert s.payment_significant_percent == Decimal("10")
    assert s.payment_significant_min_amount == Decimal("10.00")


def test_payment_thresholds_can_be_configured(make_settings, monkeypatch):
    s = make_settings(payment_significant_percent="5", payment_significant_min_amount="0")
    assert (s.payment_significant_percent, s.payment_significant_min_amount) == (
        Decimal("5"),
        Decimal("0"),
    )
    monkeypatch.setenv("PAYMENT_SIGNIFICANT_PERCENT", "12.5")
    monkeypatch.setenv("PAYMENT_SIGNIFICANT_MIN_AMOUNT", "25.50")
    loaded = load_settings(_env_file=None)
    assert loaded.payment_significant_percent == Decimal("12.5")
    assert loaded.payment_significant_min_amount == Decimal("25.50")


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("payment_significant_percent", "0"),
        ("payment_significant_percent", "-5"),
        ("payment_significant_percent", "1000.01"),
        ("payment_significant_percent", "10.123"),
        ("payment_significant_percent", "NaN"),
        ("payment_significant_percent", "abc"),
        ("payment_significant_min_amount", "-0.01"),
        ("payment_significant_min_amount", "10.001"),
        ("payment_significant_min_amount", "Infinity"),
        ("payment_significant_min_amount", "100000000"),
    ],
)
def test_invalid_payment_thresholds_are_rejected_at_startup(make_settings, name, value):
    with pytest.raises(ValueError):
        make_settings(**{name: value})
