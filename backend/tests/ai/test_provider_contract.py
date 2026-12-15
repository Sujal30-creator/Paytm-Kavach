"""Provider contract and typed error tests."""

import pytest

from app.ai import errors
from app.ai.provider import AIProvider, ImageInput, TextInput
from app.core.errors import ERROR_SPECS, AppError

CASES = [
    (errors.ProviderTimeout, "ai_timeout", 504),
    (errors.ProviderRateLimited, "ai_rate_limited", 429),
    (errors.ProviderUnavailable, "ai_provider_unavailable", 503),
    (errors.ProviderOutputInvalid, "ai_output_invalid", 502),
    (errors.ProviderMisconfigured, "ai_provider_misconfigured", 503),
    (errors.ProviderInputRejected, "ai_input_rejected", 422),
    (errors.ProviderError, "ai_provider_error", 502),
]


@pytest.mark.parametrize(("cls", "code", "status"), CASES)
def test_each_provider_error_maps_to_a_documented_app_error(cls, code, status):
    err = cls("internal-tag").to_app_error()
    assert isinstance(err, AppError)
    assert (err.code, err.status) == (code, status)
    assert err.message == ERROR_SPECS[code].message


@pytest.mark.parametrize(("cls", "_c", "_s"), CASES)
def test_provider_errors_carry_no_vendor_text(cls, _c, _s):
    err = cls()
    assert str(err) == cls.app_code
    assert err.to_app_error().message == ERROR_SPECS[cls.app_code].message


def test_retryability_flags():
    retryable = {c.__name__ for c, _, _ in CASES if c.retryable}
    assert retryable == {
        "ProviderTimeout",
        "ProviderRateLimited",
        "ProviderUnavailable",
        "ProviderOutputInvalid",
    }


def test_rate_limited_passes_retry_after_to_the_app_error():
    err = errors.ProviderRateLimited(retry_after=7.2).to_app_error()
    assert err.headers["Retry-After"] == "7"
    assert "Retry-After" not in errors.ProviderRateLimited().to_app_error().headers


def test_provider_contract_has_no_payment_or_url_operations():
    members = {m for m in dir(AIProvider) if not m.startswith("_")}
    assert members <= {
        "name",
        "execution_mode",
        "model",
        "external_processing",
        "analyse_text",
        "analyse_image",
        "draft_complaint",
        "aclose",
    }


def test_input_types_are_immutable_values():
    text = TextInput(text="hi", prompt_version="v1")
    image = ImageInput(
        data=b"x",
        mime_type="image/jpeg",
        width=1,
        height=1,
        source_sha256="0" * 64,
        prompt_version="v1",
    )
    with pytest.raises(AttributeError):
        text.text = "changed"  # type: ignore[misc]
    assert image.mime_type == "image/jpeg"
