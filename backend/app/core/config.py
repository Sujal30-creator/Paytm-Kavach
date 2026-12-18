"""Application settings.

All configuration comes from environment variables (and an optional local ``.env`` file).
Validation collects every problem and reports setting names and rules, never secret values.
"""

import re
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlparse

from pydantic import Field, SecretStr, ValidationError, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic_settings.exceptions import SettingsError

COMPLAINT_PROMPT_NAMESPACE = "complaint"
PROMPTS_DIR = Path(__file__).resolve().parents[1] / "ai" / "prompts"
_PROMPT_VERSION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$")
_ORIGIN_RE = re.compile(r"^https?://[A-Za-z0-9.\-]+(:\d{1,5})?$")
_FIELD_RE = re.compile(r'field "([A-Za-z0-9_]+)"')
_CORS_FORMAT_HINT = 'expected a JSON array of origins, for example ["http://localhost:3000"]'


class ConfigurationError(Exception):
    """Raised when settings are invalid or a configured capability is unavailable."""

    def __init__(self, problems: list[str]) -> None:
        self.problems = problems
        super().__init__("Invalid configuration:\n" + "\n".join(f"- {p}" for p in problems))


def _blank_to_none(value: Any) -> Any:
    if isinstance(value, str) and not value.strip():
        return None
    return value


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
        case_sensitive=False,
    )

    # Application
    app_env: Literal["local", "test", "staging", "production"] = "local"
    app_name: str = Field(default="Paytm Kavach API", min_length=1, max_length=100)
    debug: bool = False
    api_v1_prefix: str = "/api/v1"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    cors_origins: list[str] = Field(default_factory=list)

    # Persistence
    persistence_mode: Literal["memory", "postgres"] = "memory"
    database_url: SecretStr | None = None
    db_pool_size: int = Field(default=5, ge=1, le=20)
    db_max_overflow: int = Field(default=5, ge=0, le=20)
    db_pool_timeout_seconds: float = Field(default=10, ge=1, le=60)
    db_pool_recycle_seconds: int = Field(default=1800, ge=60, le=86400)
    db_connect_timeout_seconds: float = Field(default=10, ge=1, le=60)
    db_ssl_mode: Literal["require", "disable"] = "require"
    readiness_db_timeout_seconds: float = Field(default=2, ge=0.5, le=10)

    # AI
    ai_provider: Literal["mock", "gemini"] = "mock"
    gemini_api_key: SecretStr | None = None
    gemini_model: str | None = None
    gemini_temperature: float | None = Field(default=None, ge=0, le=2)
    prompt_version: str = Field(default="v1", min_length=1, max_length=32)
    complaint_prompt_version: str = Field(default="v1", min_length=1, max_length=32)
    ai_request_timeout_seconds: float = Field(default=45, ge=5, le=120)
    ai_attempt_timeout_seconds: float = Field(default=25, ge=2, le=60)
    ai_max_retries: int = Field(default=1, ge=0, le=2)
    ai_retry_backoff_seconds: float = Field(default=1.0, ge=0.1, le=10)
    ai_max_concurrency: int = Field(default=4, ge=1, le=32)
    ai_rate_limit_per_minute: int = Field(default=20, ge=0, le=600)

    # Local ML checks (scikit-learn/NumPy, no network). Process-local bounds, not per session.
    ml_max_concurrency: int = Field(default=2, ge=1, le=8)
    ml_max_pending: int = Field(default=32, ge=0, le=256)
    ml_rate_limit_per_minute: int = Field(default=600, ge=0, le=10_000)
    # Train the local text models during startup so no customer request pays for it.
    ml_warmup_on_startup: bool = True
    # How the static text models are prepared (app.ml.local_models): "required" loads the
    # build-time artifacts or stops startup, "auto" loads them when valid and otherwise fits
    # locally, "train" always fits. Unset: "required" with APP_ENV=production, else "auto".
    ml_artifact_policy: Literal["auto", "required", "train"] | None = None

    # Input limits
    max_text_chars: int = Field(default=4000, ge=100, le=20000)
    max_image_bytes: int = Field(default=5_242_880, ge=1024, le=20_971_520)
    incident_max_ai_drafts: int = Field(default=3, ge=1, le=10)
    max_incident_description_chars: int = Field(default=500, ge=100, le=1000)
    # Raw bytes accepted for the small JSON bodies of confirm and assess (16 KiB by default).
    max_json_body_bytes: int = Field(default=16_384, ge=1024, le=1_048_576)
    max_image_width: int = Field(default=4096, ge=64, le=16384)
    max_image_height: int = Field(default=4096, ge=64, le=16384)
    max_image_pixels: int = Field(default=12_000_000, ge=4096, le=100_000_000)
    max_money_amount: Decimal = Field(default=Decimal("10000000"), gt=0, le=Decimal("99999999"))
    # Payment verification (demonstration heuristics, not validated fraud thresholds)
    payment_significant_percent: Decimal = Field(default=Decimal("10"), gt=0, le=Decimal("1000"))
    payment_significant_min_amount: Decimal = Field(
        default=Decimal("10.00"), ge=0, le=Decimal("99999999")
    )

    # Retention
    analysis_retention_hours: int = Field(default=24, ge=1, le=168)
    memory_max_records: int = Field(default=1000, ge=10, le=100_000)
    cleanup_batch_size: int = Field(default=100, ge=1, le=1000)

    # ---- field validators -------------------------------------------------------------
    @property
    def effective_ml_artifact_policy(self) -> Literal["auto", "required", "train"]:
        if self.ml_artifact_policy is not None:
            return self.ml_artifact_policy
        return "required" if self.app_env == "production" else "auto"

    @field_validator("ml_artifact_policy", mode="before")
    @classmethod
    def _policy(cls, value: Any) -> Any:
        value = _blank_to_none(value)
        return value.strip().lower() if isinstance(value, str) else value

    @field_validator("app_env", "persistence_mode", "ai_provider", "db_ssl_mode", mode="before")
    @classmethod
    def _lower(cls, value: Any) -> Any:
        return value.strip().lower() if isinstance(value, str) else value

    @field_validator("log_level", mode="before")
    @classmethod
    def _upper(cls, value: Any) -> Any:
        return value.strip().upper() if isinstance(value, str) else value

    @field_validator(
        "gemini_api_key", "database_url", "gemini_model", "gemini_temperature", mode="before"
    )
    @classmethod
    def _blank(cls, value: Any) -> Any:
        value = _blank_to_none(value)
        return value.strip() if isinstance(value, str) else value

    @field_validator("payment_significant_percent", "payment_significant_min_amount")
    @classmethod
    def _few_decimals(cls, value: Decimal) -> Decimal:
        if not value.is_finite() or value.as_tuple().exponent < -2:  # type: ignore[operator]
            raise ValueError("must be a finite number with at most two decimal places")
        return value

    @field_validator("prompt_version")
    @classmethod
    def _prompt_version_exists(cls, value: str) -> str:
        directory = PROMPTS_DIR / value
        if (
            not _PROMPT_VERSION_RE.match(value)
            or not directory.is_dir()
            or value == COMPLAINT_PROMPT_NAMESPACE
        ):
            available = sorted(
                p.name
                for p in PROMPTS_DIR.iterdir()
                if p.is_dir() and p.name[0] != "_" and p.name != COMPLAINT_PROMPT_NAMESPACE
            )
            raise ValueError(
                f"no prompt directory with this name under app/ai/prompts (available: "
                f"{', '.join(available) or 'none'})"
            )
        return value

    @field_validator("complaint_prompt_version")
    @classmethod
    def _complaint_prompt_version_exists(cls, value: str) -> str:
        directory = PROMPTS_DIR / COMPLAINT_PROMPT_NAMESPACE / value
        if not _PROMPT_VERSION_RE.match(value) or not directory.is_dir():
            raise ValueError("no complaint prompt directory with this name")
        return value

    @field_validator("gemini_model")
    @classmethod
    def _model_no_whitespace(cls, value: str | None) -> str | None:
        if value is not None and re.search(r"\s", value):
            raise ValueError("must not contain whitespace")
        return value

    @field_validator("api_v1_prefix")
    @classmethod
    def _prefix(cls, value: str) -> str:
        if not value.startswith("/") or value.endswith("/") or len(value) < 2:
            raise ValueError("must start with '/' and must not end with '/' (for example /api/v1)")
        return value

    @field_validator("cors_origins")
    @classmethod
    def _origins(cls, value: list[str]) -> list[str]:
        for origin in value:
            if origin != "*" and not _ORIGIN_RE.match(origin):
                raise ValueError(
                    "each origin must look like scheme://host[:port] with no path or trailing slash"
                )
        return value

    # ---- cross-field validation -------------------------------------------------------
    @model_validator(mode="after")
    def _check_modes(self) -> "Settings":
        problems: list[str] = []
        if self.ai_provider == "gemini":
            if self.gemini_api_key is None:
                problems.append("GEMINI_API_KEY: required when AI_PROVIDER=gemini")
            if not self.gemini_model:
                problems.append("GEMINI_MODEL: required when AI_PROVIDER=gemini")
            if self.app_env in ("staging", "production") and self.ai_rate_limit_per_minute == 0:
                problems.append(
                    "AI_RATE_LIMIT_PER_MINUTE: must be greater than 0 when AI_PROVIDER=gemini "
                    "and APP_ENV is staging or production"
                )
        if self.persistence_mode == "postgres":
            if self.database_url is None:
                problems.append("DATABASE_URL: required when PERSISTENCE_MODE=postgres")
            else:
                problem = _check_database_url(self.database_url)
                if problem:
                    problems.append(f"DATABASE_URL: {problem}")
        if self.ai_attempt_timeout_seconds > self.ai_request_timeout_seconds:
            problems.append(
                "AI_ATTEMPT_TIMEOUT_SECONDS: must not exceed AI_REQUEST_TIMEOUT_SECONDS"
            )
        if "*" in self.cors_origins and self.app_env != "local":
            problems.append("CORS_ORIGINS: '*' is only allowed when APP_ENV=local")
        if self.db_ssl_mode == "disable" and self.app_env not in ("local", "test"):
            problems.append("DB_SSL_MODE: 'disable' is only allowed when APP_ENV is local or test")
        if problems:
            raise ValueError("\n".join(problems))
        return self

    @property
    def ai_execution_mode(self) -> Literal["mock", "live"]:
        return "mock" if self.ai_provider == "mock" else "live"


def _check_database_url(secret: SecretStr) -> str | None:
    try:
        parsed = urlparse(secret.get_secret_value())
        host = parsed.hostname
    except ValueError:
        return "is not a valid URL"
    if parsed.scheme != "postgresql+asyncpg":
        return "must use the postgresql+asyncpg scheme"
    if not host or not parsed.path.strip("/"):
        return "must include a host and a database name"
    if parsed.query:
        return "must not contain query parameters (use DB_SSL_MODE and the other DB_* settings)"
    return None


def _format_validation_error(exc: ValidationError) -> list[str]:
    lines: list[str] = []
    for err in exc.errors(include_url=False, include_context=False, include_input=False):
        msg = err["msg"].removeprefix("Value error, ")
        loc = err["loc"]
        if loc:
            lines.append(f"{str(loc[0]).upper()}: {msg}")
        else:
            lines.extend(line for line in msg.splitlines() if line.strip())
    return lines or ["configuration could not be validated"]


def load_settings(**overrides: Any) -> Settings:
    """Load settings, converting parse and validation failures into ConfigurationError."""
    try:
        return Settings(**overrides)
    except ValidationError as exc:
        raise ConfigurationError(_format_validation_error(exc)) from None
    except SettingsError as exc:
        match = _FIELD_RE.search(str(exc))
        name = match.group(1).upper() if match else "configuration"
        hint = _CORS_FORMAT_HINT if name == "CORS_ORIGINS" else "value could not be parsed"
        raise ConfigurationError([f"{name}: {hint}"]) from None


@lru_cache
def get_settings() -> Settings:
    return load_settings()
