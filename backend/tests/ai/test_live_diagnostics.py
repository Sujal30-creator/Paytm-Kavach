"""The live-test diagnostic helper is privacy-conscious and useful in a failing assertion."""

import pytest

from tests.ai.live_diagnostics import amount_diagnostic

SENTINELS = [
    "SENTINEL-MESSAGE-TEXT",
    "SENTINEL-EVIDENCE-QUOTE",
    "SENTINEL-EXPLANATION",
    "SENTINEL-ORGANISATION",
    "SENTINEL-RECIPIENT-NAME",
    "sentinel-handle@upi",
    "SENTINEL-MODEL-NAME",
    "SENTINEL-STEP",
    "SENTINEL-FACT",
    "SENTINEL-REQUEST-ID",
]


def body(**overrides):
    result = {
        "detected_language": "en",
        "financial_intent": "payment_request",
        "message_category": "utility_bill",
        "claimed_organisation": "SENTINEL-ORGANISATION",
        "claimed_recipient": {"name": "SENTINEL-RECIPIENT-NAME", "handle": "sentinel-handle@upi"},
        "payment_purpose": "SENTINEL-MESSAGE-TEXT",
        "requested_amount": None,
        "requested_amount_grounding": None,
        "amount_ambiguity": False,
        "amounts": [
            {
                "amount": "499.00",
                "currency": "INR",
                "role": "total_due",
                "evidence_text": "SENTINEL-EVIDENCE-QUOTE",
                "grounding": "grounded",
            }
        ],
        "evidence": [{"text": "SENTINEL-EVIDENCE-QUOTE", "found_in_input": True}],
        "observed_facts": ["SENTINEL-FACT"],
        "ambiguity_indicators": ["recipient_unclear"],
        "explanation": "SENTINEL-EXPLANATION",
        "suggested_next_steps": ["SENTINEL-STEP"],
    }
    result.update(overrides)
    return {
        "status": "completed",
        "result": result,
        "meta": {
            "prompt_version": "v2",
            "model": "SENTINEL-MODEL-NAME",
            "request_id": "SENTINEL-REQUEST-ID",
        },
    }


def test_diagnostic_shows_every_amount_related_field():
    text = amount_diagnostic(body())
    assert "status=completed" in text and "language=en" in text
    assert "intent=payment_request" in text and "category=utility_bill" in text
    assert "prompt_version=v2" in text
    assert "extracted amounts (1):" in text
    assert "1. value=499.00 currency=INR role=total_due grounding=grounded" in text
    assert "derived requested_amount=None grounding=None amount_ambiguity=False" in text
    assert "ambiguity_indicators=[recipient_unclear]" in text


def test_diagnostic_distinguishes_a_wrong_role_from_missing_amounts():
    wrong_role = amount_diagnostic(body())
    missing = amount_diagnostic(body(amounts=[]))
    assert "role=total_due" in wrong_role and "(none:" not in wrong_role
    assert "extracted amounts (0):" in missing and "the model returned no amounts" in missing


def test_diagnostic_shows_a_derived_requested_amount_and_ambiguity():
    text = amount_diagnostic(
        body(
            requested_amount={"amount": "500.00", "currency": "INR"},
            requested_amount_grounding="grounded",
            amounts=[
                {
                    "amount": "500.00",
                    "currency": "INR",
                    "role": "requested",
                    "grounding": "grounded",
                },
                {
                    "amount": "1000.00",
                    "currency": None,
                    "role": "unclear",
                    "grounding": "not_grounded",
                },
            ],
            amount_ambiguity=True,
            ambiguity_indicators=["amount_ambiguous", "requested_amount_ungrounded"],
        )
    )
    assert "derived requested_amount=500.00 INR grounding=grounded amount_ambiguity=True" in text
    assert "2. value=1000.00 currency=None role=unclear grounding=not_grounded" in text
    assert "ambiguity_indicators=[amount_ambiguous, requested_amount_ungrounded]" in text


@pytest.mark.parametrize("sentinel", SENTINELS)
def test_diagnostic_never_includes_sensitive_or_content_fields(sentinel):
    assert sentinel not in amount_diagnostic(body())


def test_unexpected_values_in_structured_fields_are_not_echoed():
    hostile = body(
        detected_language="SENTINEL-MESSAGE-TEXT with spaces",
        amounts=[
            {
                "amount": "SENTINEL-MESSAGE-TEXT",
                "currency": "SENTINEL-MODEL-NAME",
                "role": "Pay me sentinel-handle@upi",
                "grounding": "SENTINEL-EXPLANATION",
            }
        ],
        ambiguity_indicators=["SENTINEL-FACT"],
    )
    text = amount_diagnostic(hostile)
    for sentinel in SENTINELS:
        assert sentinel not in text
    assert "<unexpected>" in text


@pytest.mark.parametrize(
    "broken", [None, {}, {"result": {}}, {"result": {"amounts": 5}}, "text", []]
)
def test_malformed_input_gives_a_safe_message_without_dumping_the_input(broken):
    text = amount_diagnostic(broken)
    assert text.startswith("amount diagnostic unavailable")
    assert "text" not in text.replace(
        "amount diagnostic unavailable: the response did not have the expected shape", ""
    )


def test_diagnostic_appears_in_a_failing_assertion_message():
    """A controlled failing case: the helper output is what the developer would see."""
    response = body()
    with pytest.raises(AssertionError) as info:
        assert response["result"]["requested_amount"] == {"amount": "499.00"}, amount_diagnostic(
            response
        )
    message = str(info.value)
    assert "role=total_due" in message and "grounding=grounded" in message
    assert "SENTINEL-EVIDENCE-QUOTE" not in message.split("assert")[0]
    assert "SENTINEL-MESSAGE-TEXT" not in message


def test_helper_reads_no_environment_and_has_no_secret_inputs():
    import inspect

    import tests.ai.live_diagnostics as module

    source = inspect.getsource(module)
    assert "os.environ" not in source and "getenv" not in source
    assert "GEMINI_API_KEY" not in source


# ---- the evaluation record header ---------------------------------------------------------------

FAKE_KEY = "AIzaSyFAKEFAKEFAKEFAKEFAKEFAKEFAKE12345"


class FakeConfig:
    def __init__(self, markexpr: str) -> None:
        self._markexpr = markexpr

    def getoption(self, name: str, default=None):
        return self._markexpr if name == "markexpr" else default


def test_header_records_provider_prompt_version_and_model_but_never_the_key(make_settings):
    from tests.ai.live_diagnostics import evaluation_header

    settings = make_settings(
        ai_provider="gemini",
        gemini_api_key=FAKE_KEY,
        gemini_model="synthetic-model-1",
        prompt_version="v2",
    )
    line = evaluation_header(settings)
    assert line == "live evaluation: provider=gemini prompt_version=v2 model=synthetic-model-1"
    assert FAKE_KEY not in line


def test_the_header_hook_is_silent_for_a_normal_run():
    from tests.conftest import pytest_report_header

    assert pytest_report_header(FakeConfig("not db and not live_ai")) is None
    assert pytest_report_header(FakeConfig("")) is None


def test_the_header_hook_reports_the_evaluated_configuration_when_live_is_selected(
    monkeypatch, tmp_path
):
    from tests.conftest import pytest_report_header

    monkeypatch.chdir(tmp_path)  # no .env here
    monkeypatch.setenv("GEMINI_API_KEY", FAKE_KEY)
    monkeypatch.setenv("GEMINI_MODEL", "synthetic-model-1")
    monkeypatch.setenv("PROMPT_VERSION", "v2")
    line = pytest_report_header(FakeConfig("live_ai"))
    assert line == "live evaluation: provider=gemini prompt_version=v2 model=synthetic-model-1"
    assert FAKE_KEY not in line


def test_the_header_hook_explains_missing_credentials(monkeypatch, tmp_path):
    from tests.conftest import pytest_report_header

    monkeypatch.chdir(tmp_path)
    line = pytest_report_header(FakeConfig("live_ai"))
    assert "credentials are not configured" in line
