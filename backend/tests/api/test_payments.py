"""Milestone 2.4 API: confirm, assess, retrieve and the demo directory (mock AI, memory mode)."""

import asyncio
import json
import uuid
from datetime import UTC, datetime, timedelta

import pytest

from app.ai.mock.provider import MockProvider
from app.core.errors import ERROR_SPECS
from app.main import create_app
from app.repositories.base import RepositoryUnavailable
from tests.conftest import SESSION_A, SESSION_B, make_client, session_headers
from tests.image_helpers import fixture_bytes
from tests.payment_helpers import FIXTURES

TEXT = "/api/v1/analysis/text"
IMAGE = "/api/v1/analysis/image"
ASSESS = "/api/v1/payments/assess"
MERCHANTS = "/api/v1/demo/merchants"
T0 = datetime(2026, 12, 14, 10, 0, tzinfo=UTC)


def sample(fixture_id: str) -> str:
    return FIXTURES[fixture_id].samples[0]


class Clock:
    def __init__(self) -> None:
        self.now = T0

    def __call__(self) -> datetime:
        return self.now


class CountingProvider(MockProvider):
    """A mock provider that counts calls, to prove assessment never reaches an AI provider."""

    def __init__(self) -> None:
        super().__init__()
        self.calls = 0

    async def analyse_text(self, *args, **kwargs):
        self.calls += 1
        return await super().analyse_text(*args, **kwargs)

    async def analyse_image(self, *args, **kwargs):
        self.calls += 1
        return await super().analyse_image(*args, **kwargs)


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def provider() -> CountingProvider:
    return CountingProvider()


@pytest.fixture
async def api(make_settings, clock, provider):
    app = create_app(make_settings(), clock=clock, provider=provider)
    async with make_client(app) as client:
        yield client


async def analyse_text(api, fixture_id, session=SESSION_A) -> str:
    response = await api.post(
        TEXT, json={"text": sample(fixture_id)}, headers=session_headers(session)
    )
    assert response.status_code == 201, response.text
    return response.json()["analysis_id"]


async def analyse_image(api, name="hi_electricity_1200.png", session=SESSION_A) -> str:
    response = await api.post(
        IMAGE,
        files={"file": (name, fixture_bytes(name), "image/png")},
        headers=session_headers(session),
    )
    assert response.status_code == 201, response.text
    return response.json()["analysis_id"]


def confirm_url(analysis_id) -> str:
    return f"/api/v1/analysis/{analysis_id}/confirm"


async def confirm(api, analysis_id, body, session=SESSION_A):
    return await api.post(confirm_url(analysis_id), json=body, headers=session_headers(session))


def proposal(analysis_id, amount, merchant=None, **extra):
    payment = {"amount": amount, "currency": "INR"}
    if merchant:
        payment["recipient"] = {"merchant_id": merchant}
    return {"analysis_id": analysis_id, "proposed_payment": payment, **extra}


async def assess(api, analysis_id, amount, merchant=None, session=SESSION_A, **extra):
    return await api.post(
        ASSESS,
        json=proposal(analysis_id, amount, merchant, **extra),
        headers=session_headers(session),
    )


def customer_text(body) -> str:
    """Everything the customer reads (codes excluded, since a code may contain a forbidden word)."""
    warning = body["warning"]
    notes = [n["text"] for n in warning["limitation_notes"] + warning["action_labels"]]
    return " ".join([warning["headline"], warning["body"], *notes]).lower()


def codes(body) -> list[str]:
    return [s["code"] for s in body["signals"]]


# ---- demo directory ----------------------------------------------------------------------
async def test_the_demo_directory_lists_eight_synthetic_merchants_without_a_session(api):
    response = await api.get(MERCHANTS)
    assert response.status_code == 200
    body = response.json()
    assert body["synthetic"] is True and len(body["merchants"]) == 8
    assert set(body["merchants"][0]) == {
        "merchant_id",
        "display_name",
        "category",
        "synthetic_payment_handle",
    }
    assert all(m["synthetic_payment_handle"].endswith("@kavachdemo") for m in body["merchants"])


# ---- assessment scenarios (1-4, 11-13) ---------------------------------------------------
async def test_exact_amount_and_matching_synthetic_recipient(api):
    analysis = await analyse_text(api, "pay_electricity_499_pending")
    response = await assess(api, analysis, "499.00", "mch_sunrise_power")
    body = response.json()
    assert response.status_code == 201
    assert body["outcome"] == "no_detected_mismatch" and body["signals"] == []
    assert body["amounts"]["comparison"]["exact_match"] is True
    assert body["recipient"]["status"] == "identifier_match"
    assert body["meta"]["payment_executed"] is False and body["meta"]["ai_used"] is False
    assert body["meta"]["verification_performed"] is False


async def test_499_versus_4999_is_a_strong_warning_with_the_exact_difference(api):
    analysis = await analyse_text(api, "pay_electricity_499_pending")
    body = (await assess(api, analysis, "4999.00", "mch_sunrise_power")).json()
    assert body["outcome"] == "strong_warning"
    assert body["amounts"]["comparison"]["difference"] == "4500.00"
    assert body["amounts"]["comparison"]["direction"] == "over"
    assert "significant_overpayment" in codes(body)
    assert body["recommended_actions"][0] == "review_amount"


async def test_correct_amount_with_a_conflicting_recipient(api):
    analysis = await analyse_text(api, "pay_gas_799_to_handle")
    body = (await assess(api, analysis, "799.00", "mch_greenfield_water")).json()
    assert body["amounts"]["comparison"]["exact_match"] is True
    assert body["recipient"]["status"] == "mismatch"
    assert "recipient_mismatch" in codes(body) and "amount_mismatch" not in codes(body)
    assert body["outcome"] == "strong_warning"


async def test_an_unlisted_recipient_is_unknown_and_never_called_verified(api):
    analysis = await analyse_text(api, "pay_electricity_499_pending")
    response = await api.post(
        ASSESS,
        json={
            "analysis_id": analysis,
            "proposed_payment": {
                "amount": "499.00",
                "currency": "INR",
                "recipient": {"handle": "someone@upi"},
            },
        },
        headers=session_headers(),
    )
    body = response.json()
    assert body["recipient"]["status"] == "unknown"
    assert "someone@upi" not in response.text  # a typed handle is never echoed or stored
    text = customer_text(body)
    assert "verified" not in text and "safe" not in text


async def test_combined_amount_and_recipient_mismatch_has_each_reason_once(api):
    analysis = await analyse_text(api, "pay_electricity_499_pending")
    body = (await assess(api, analysis, "4999.00", "mch_greenfield_water")).json()
    assert body["outcome"] == "strong_warning"
    assert len(codes(body)) == len(set(codes(body)))
    assert {"significant_overpayment", "recipient_mismatch"} <= set(codes(body))


async def test_proposed_amount_matching_the_total_due_is_flagged(api):
    analysis = await analyse_text(api, "multiple_amounts_unambiguous")
    body = (await assess(api, analysis, "1500.00")).json()
    related = body["amounts"]["comparison"]["related_amount"]
    assert related["reason"] == "proposed_matches_total_due"
    assert body["amounts"]["expected"]["amount"] == "500.00"


async def test_a_completed_payment_message_is_not_a_new_request(api):
    analysis = await analyse_text(api, "pay_confirmation_water")
    body = (await assess(api, analysis, "1250.00", "mch_greenfield_water")).json()
    assert body["outcome"] == "review_required"
    assert "completed_payment_context" in codes(body)
    assert body["confirmation"]["state"] == "not_applicable"
    assert body["amounts"]["expected"] is None


# ---- screenshot, confirmation and correction (5-10) --------------------------------------
async def test_screenshot_assessment_requires_confirmation_then_uses_it(api):
    analysis = await analyse_image(api)
    before = (await assess(api, analysis, "12000.00", "mch_ujala_vidyut")).json()
    assert before["outcome"] == "confirmation_required"
    assert before["confirmation"]["state"] == "required"
    candidate = before["confirmation"]["candidates"][0]
    assert candidate["amount"] == "1200.00" and candidate["candidate_id"] == "c1"

    confirmed = await confirm(api, analysis, {"action": "confirm", "candidate_id": "c1"})
    assert confirmed.status_code == 200
    record = confirmed.json()
    assert record["state"] == "customer_confirmed" and record["revision"] == 1
    assert record["expected_amount"]["amount"] == "1200.00"
    assert record["expected_amount"]["source"] == "customer_confirmed"
    assert record["candidate_id"] == "c1" and record["differs_from_extracted"] is False
    assert "not verification" in record["notice"]

    after = (await assess(api, analysis, "12000.00", "mch_ujala_vidyut")).json()
    assert after["outcome"] == "strong_warning"
    assert after["amounts"]["comparison"]["difference"] == "10800.00"
    assert after["amounts"]["expected"]["source"] == "customer_confirmed"
    assert after["confirmation"]["confirmation_id"] == record["confirmation_id"]


async def test_competing_amounts_need_a_choice_and_the_choice_is_used(api):
    analysis = await analyse_text(api, "multiple_amounts_ambiguous")
    before = (await assess(api, analysis, "500.00")).json()
    assert before["outcome"] == "confirmation_required"
    assert [c["amount"] for c in before["confirmation"]["candidates"]] == ["500.00", "1000.00"]
    await confirm(api, analysis, {"action": "confirm", "candidate_id": "c2"})
    after = (await assess(api, analysis, "1000.00")).json()
    assert after["amounts"]["comparison"]["exact_match"] is True


async def test_a_correction_keeps_the_original_reading_visible(api):
    analysis = await analyse_image(api)
    corrected = await confirm(
        api, analysis, {"action": "correct", "amount": "1250.00", "currency": "INR"}
    )
    body = corrected.json()
    assert body["state"] == "customer_corrected" and body["differs_from_extracted"] is True
    assert body["expected_amount"]["original_extracted_amount"] == "1200.00"
    assessed = (await assess(api, analysis, "1250.00", "mch_ujala_vidyut")).json()
    assert assessed["amounts"]["expected"]["source"] == "customer_corrected"
    assert "customer_corrected_amount" in assessed["limitations"]


@pytest.mark.parametrize(
    ("corrected", "significant"),
    [("12000.00", True), ("1250.00", False)],
    ids=["1200_to_12000", "1200_to_1250"],
)
async def test_a_significant_correction_is_a_review_signal_not_a_strong_warning(
    api, corrected, significant
):
    analysis = await analyse_image(api)
    await confirm(api, analysis, {"action": "correct", "amount": corrected, "currency": "INR"})
    body = (await assess(api, analysis, corrected, "mch_ujala_vidyut")).json()
    assert ("significant_customer_correction" in codes(body)) is significant
    assert body["amounts"]["comparison"]["exact_match"] is True  # the baseline is the correction
    if significant:
        signal = next(s for s in body["signals"] if s["code"] == "significant_customer_correction")
        assert signal["severity"] == "review"
        assert body["outcome"] == "review_required"


async def test_a_confirmation_cannot_target_an_amount_that_is_not_a_candidate(api):
    analysis = await analyse_text(api, "pay_electricity_499_pending")
    response = await confirm(api, analysis, {"action": "confirm", "candidate_id": "c9"})
    assert response.status_code == 422 and response.json()["error"]["code"] == "invalid_candidate"


async def test_a_not_grounded_amount_is_never_offered_for_confirmation(
    make_settings, clock, provider
):
    from tests.payment_helpers import amount, make_result

    result = make_result(
        amounts=[amount("999.00", "requested", grounding="not_grounded")],
        requested=None,
    )
    from app.repositories.base import AnalysisRecord, session_key
    from app.schemas.analysis import AnalysisStatus, InputType

    app = create_app(make_settings(), clock=clock, provider=provider)
    record = AnalysisRecord(
        id=uuid.uuid4(),
        session_key=session_key(SESSION_A),
        input_type=InputType.TEXT,
        status=AnalysisStatus.COMPLETED,
        provider="mock",
        execution_mode="mock",
        prompt_version="v1",
        result=result,
        created_at=T0,
        expires_at=T0 + timedelta(hours=24),
    )
    await app.state.container.repository.add(record)
    async with make_client(app) as api:
        assert (
            await confirm(api, record.id, {"action": "confirm", "candidate_id": "c1"})
        ).status_code in (422,)
        body = (await assess(api, str(record.id), "999.00")).json()
    assert body["outcome"] == "insufficient_information"
    assert "insufficient_payment_context" in codes(body)
    assert body["confirmation"]["candidates"] == []


async def test_confirmation_is_not_applicable_to_a_non_payment_analysis(api):
    analysis = await analyse_text(api, "pay_confirmation_water")
    response = await confirm(api, analysis, {"action": "confirm", "candidate_id": "c1"})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "confirmation_not_applicable"


async def test_only_inr_is_supported(api):
    analysis = await analyse_image(api)
    corrected = await confirm(
        api, analysis, {"action": "correct", "amount": "10.00", "currency": "USD"}
    )
    assert (
        corrected.status_code == 422 and corrected.json()["error"]["code"] == "unsupported_currency"
    )
    text_analysis = await analyse_text(api, "pay_electricity_499_pending")
    proposed = await api.post(
        ASSESS,
        json={
            "analysis_id": text_analysis,
            "proposed_payment": {"amount": "499.00", "currency": "USD"},
        },
        headers=session_headers(),
    )
    assert (
        proposed.status_code == 422 and proposed.json()["error"]["code"] == "unsupported_currency"
    )


# ---- request validation (16, 17) ---------------------------------------------------------
@pytest.mark.parametrize(
    "body",
    [
        {},
        {"action": "confirm"},
        {"action": "confirm", "candidate_id": "c1", "amount": "1.00"},
        {"action": "correct", "amount": "1.00"},
        {"action": "correct", "amount": "-1", "currency": "INR"},
        {"action": "correct", "amount": "1.001", "currency": "INR"},
        {"action": "correct", "amount": 12.5, "currency": "INR"},
        {"action": "confirm", "candidate_id": "c1", "verified": True},
        {"action": "approve", "candidate_id": "c1"},
    ],
    ids=[
        "empty",
        "no_candidate",
        "mixed",
        "no_currency",
        "negative",
        "three_decimals",
        "float",
        "trust_flag",
        "unknown_action",
    ],
)
async def test_invalid_confirm_bodies_are_rejected(api, body):
    analysis = await analyse_image(api)
    response = await confirm(api, analysis, body)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


@pytest.mark.parametrize(
    "mutate",
    [
        lambda b: b["proposed_payment"].update(amount="0"),
        lambda b: b["proposed_payment"].update(amount="-5.00"),
        lambda b: b["proposed_payment"].update(amount="4999.999"),
        lambda b: b["proposed_payment"].update(amount=4999.0),
        lambda b: b["proposed_payment"].update(amount=True),
        lambda b: b["proposed_payment"].update(amount="1e3"),
        lambda b: b["proposed_payment"].update(amount="99999999999.00"),
        lambda b: b["proposed_payment"].update(extra="x"),
        lambda b: b.update(risk_level="low"),
        lambda b: b.update(expected_amount="4999.00"),
        lambda b: b.update(merchant_verified=True),
        lambda b: b.update(language="fr"),
        lambda b: b.update(analysis_id="not-a-uuid"),
        lambda b: b["proposed_payment"].update(
            recipient={"merchant_id": "mch_sunrise_power", "handle": "x@y"}
        ),
    ],
    ids=[
        "zero",
        "negative",
        "three_decimals",
        "float",
        "boolean",
        "exponent",
        "too_large",
        "unknown_field",
        "client_risk_level",
        "client_expected_amount",
        "client_verified_flag",
        "language",
        "bad_analysis_id",
        "two_recipient_fields",
    ],
)
async def test_invalid_assess_bodies_are_rejected(api, mutate):
    analysis = await analyse_text(api, "pay_electricity_499_pending")
    body = proposal(analysis, "499.00", "mch_sunrise_power")
    mutate(body)
    response = await api.post(ASSESS, json=body, headers=session_headers())
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


async def test_an_unknown_merchant_id_is_a_field_error(api):
    analysis = await analyse_text(api, "pay_electricity_499_pending")
    response = await assess(api, analysis, "499.00", "mch_does_not_exist")
    error = response.json()["error"]
    assert response.status_code == 422 and error["code"] == "validation_error"
    assert error["details"]["fields"][0]["location"].endswith("recipient.merchant_id")


async def test_the_amount_must_be_within_the_configured_maximum(make_settings, clock, provider):
    app = create_app(make_settings(max_money_amount="1000"), clock=clock, provider=provider)
    async with make_client(app) as api:
        analysis = await analyse_text(api, "pay_electricity_499_pending")
        response = await assess(api, analysis, "5000.00", "mch_sunrise_power")
    assert response.status_code == 422 and response.json()["error"]["code"] == "validation_error"


ENDPOINTS = [
    ("post", "/api/v1/analysis/{a}/confirm", {"action": "confirm", "candidate_id": "c1"}),
    ("post", ASSESS, None),
    ("get", "/api/v1/payments/assessments/{a}", None),
]


@pytest.mark.parametrize("header", [None, "", "not-a-uuid", "3F2B6C1E8F1A4D0E9A526A0C0D6F2B11"])
@pytest.mark.parametrize(("method", "path", "body"), ENDPOINTS, ids=["confirm", "assess", "get"])
async def test_a_missing_or_invalid_session_header_is_rejected(api, method, path, body, header):
    analysis = uuid.uuid4()
    headers = {} if header is None else {"X-Demo-Session-Id": header}
    json_body = body if body is not None else proposal(str(analysis), "1.00")
    response = await api.request(
        method.upper(),
        path.format(a=analysis),
        headers=headers,
        **({"json": json_body} if method == "post" else {}),
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_session"


# ---- ownership, expiry, not-found uniformity (18-21) -------------------------------------
def comparable(response) -> tuple:
    error = dict(response.json()["error"])
    error.pop("request_id")
    return response.status_code, error


async def test_another_session_cannot_confirm_assess_or_read(api):
    analysis = await analyse_image(api)
    mine = (await assess(api, analysis, "1200.00", "mch_ujala_vidyut")).json()
    missing = uuid.uuid4()

    foreign_confirm = await confirm(
        api, analysis, {"action": "confirm", "candidate_id": "c1"}, SESSION_B
    )
    unknown_confirm = await confirm(
        api, missing, {"action": "confirm", "candidate_id": "c1"}, SESSION_B
    )
    assert comparable(foreign_confirm) == comparable(unknown_confirm)
    assert foreign_confirm.json()["error"]["code"] == "analysis_not_found"

    foreign_assess = await assess(api, analysis, "1200.00", session=SESSION_B)
    unknown_assess = await assess(api, str(missing), "1200.00", session=SESSION_B)
    assert comparable(foreign_assess) == comparable(unknown_assess)

    url = f"/api/v1/payments/assessments/{mine['assessment_id']}"
    foreign_get = await api.get(url, headers=session_headers(SESSION_B))
    unknown_get = await api.get(
        f"/api/v1/payments/assessments/{missing}", headers=session_headers(SESSION_B)
    )
    assert comparable(foreign_get) == comparable(unknown_get)
    assert foreign_get.status_code == 404
    assert foreign_get.json()["error"]["code"] == "assessment_not_found"
    assert (await api.get(url, headers=session_headers())).status_code == 200


async def test_expired_analysis_and_assessment_references_are_not_found(api, clock):
    analysis = await analyse_image(api)
    await confirm(api, analysis, {"action": "confirm", "candidate_id": "c1"})
    saved = (await assess(api, analysis, "1200.00", "mch_ujala_vidyut")).json()
    url = f"/api/v1/payments/assessments/{saved['assessment_id']}"
    clock.now = datetime.fromisoformat(saved["expires_at"]) - timedelta(seconds=1)
    assert (await api.get(url, headers=session_headers())).status_code == 200
    clock.now = datetime.fromisoformat(saved["expires_at"])  # the boundary itself is expired
    gone = await api.get(url, headers=session_headers())
    assert gone.status_code == 404 and gone.json()["error"]["code"] == "assessment_not_found"
    assert (
        await confirm(api, analysis, {"action": "confirm", "candidate_id": "c1"})
    ).status_code == 404
    assert (await assess(api, analysis, "1200.00")).status_code == 404


async def test_an_assessment_inherits_the_analysis_expiry(api):
    created = (
        await api.post(
            TEXT, json={"text": sample("pay_electricity_499_pending")}, headers=session_headers()
        )
    ).json()
    saved = (await assess(api, created["analysis_id"], "499.00")).json()
    assert saved["expires_at"] == created["expires_at"]
    confirmation = await confirm(
        api, await analyse_image(api), {"action": "confirm", "candidate_id": "c1"}
    )
    assert confirmation.json()["expires_at"] is not None


# ---- idempotency, staleness, history (22-24) ---------------------------------------------
async def test_repeating_a_confirmation_changes_nothing_and_a_new_value_replaces_it(api):
    analysis = await analyse_text(api, "multiple_amounts_ambiguous")
    first = (await confirm(api, analysis, {"action": "confirm", "candidate_id": "c1"})).json()
    repeat = (await confirm(api, analysis, {"action": "confirm", "candidate_id": "c1"})).json()
    assert repeat["confirmation_id"] == first["confirmation_id"] and repeat["revision"] == 1
    second = (await confirm(api, analysis, {"action": "confirm", "candidate_id": "c2"})).json()
    assert second["confirmation_id"] != first["confirmation_id"] and second["revision"] == 2


async def test_a_replaced_confirmation_is_stale_and_history_is_preserved(api):
    analysis = await analyse_text(api, "multiple_amounts_ambiguous")
    first = (await confirm(api, analysis, {"action": "confirm", "candidate_id": "c1"})).json()
    pinned = await assess(api, analysis, "500.00", confirmation_id=first["confirmation_id"])
    assert pinned.status_code == 201
    historical = pinned.json()
    second = (await confirm(api, analysis, {"action": "confirm", "candidate_id": "c2"})).json()

    stale = await assess(api, analysis, "500.00", confirmation_id=first["confirmation_id"])
    assert stale.status_code == 409 and stale.json()["error"]["code"] == "stale_confirmation"
    unpinned = (await assess(api, analysis, "500.00")).json()  # no pin: the current one is used
    assert unpinned["amounts"]["expected"]["amount"] == "1000.00"
    current_pin = await assess(api, analysis, "1000.00", confirmation_id=second["confirmation_id"])
    assert current_pin.status_code == 201
    foreign_pin = await assess(api, analysis, "500.00", confirmation_id=str(uuid.uuid4()))
    assert foreign_pin.status_code == 409

    again = await api.get(
        f"/api/v1/payments/assessments/{historical['assessment_id']}", headers=session_headers()
    )
    body = again.json()
    assert again.status_code == 200
    assert body["amounts"]["expected"]["amount"] == "500.00"  # not the new 1000.00
    assert body["confirmation"]["confirmation_id"] == first["confirmation_id"]
    assert body["confirmation"]["revision"] == 1
    for key in ("outcome", "signals", "amounts", "recipient", "warning", "meta", "created_at"):
        if key == "meta":
            assert {k: v for k, v in body[key].items() if k != "request_id"} == {
                k: v for k, v in historical[key].items() if k != "request_id"
            }
        else:
            assert body[key] == historical[key]


async def test_concurrent_identical_confirmations_agree(api):
    analysis = await analyse_text(api, "multiple_amounts_ambiguous")
    body = {"action": "confirm", "candidate_id": "c1"}
    results = await asyncio.gather(*(confirm(api, analysis, body) for _ in range(6)))
    assert {r.status_code for r in results} == {200}
    assert len({r.json()["confirmation_id"] for r in results}) == 1
    assert {r.json()["revision"] for r in results} == {1}


async def test_concurrent_different_confirmations_leave_one_consistent_current(api):
    analysis = await analyse_text(api, "multiple_amounts_ambiguous")
    results = await asyncio.gather(
        *(
            confirm(api, analysis, {"action": "confirm", "candidate_id": c})
            for c in ("c1", "c2", "c1", "c2")
        )
    )
    assert {r.status_code for r in results} <= {200, 503}
    final = (await assess(api, analysis, "500.00")).json()["confirmation"]
    revisions = [r.json()["revision"] for r in results if r.status_code == 200]
    assert final["revision"] == max(revisions)
    assert len({(r.json()["revision"], r.json()["confirmation_id"]) for r in results}) == len(
        {r.json()["revision"] for r in results}
    )  # one id per revision, never two ids for one revision


# ---- storage failures (25) ---------------------------------------------------------------
class DownPayments:
    durability = "ephemeral"

    def __getattr__(self, name):
        async def fail(*args, **kwargs):
            raise RepositoryUnavailable()

        return fail

    async def aclose(self):
        return None


class DownAnalyses:
    durability = "ephemeral"

    async def get(self, *args, **kwargs):
        raise RepositoryUnavailable()

    async def ping(self):
        return False

    async def aclose(self):
        return None


async def test_a_payment_store_failure_is_a_database_unavailable_error(
    make_settings, clock, provider
):
    app = create_app(make_settings(), clock=clock, provider=provider)
    async with make_client(app) as api:
        analysis = await analyse_image(api)
        app.state.container.payment_repository = DownPayments()
        results = [
            await confirm(api, analysis, {"action": "confirm", "candidate_id": "c1"}),
            await assess(api, analysis, "1200.00"),
            await api.get(
                f"/api/v1/payments/assessments/{uuid.uuid4()}", headers=session_headers()
            ),
        ]
    for response in results:
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "database_unavailable"
        assert "Traceback" not in response.text


async def test_an_analysis_store_failure_is_a_database_unavailable_error(
    make_settings, clock, provider
):
    app = create_app(make_settings(), clock=clock, provider=provider, repository=DownAnalyses())
    async with make_client(app) as api:
        responses = [
            await confirm(api, uuid.uuid4(), {"action": "confirm", "candidate_id": "c1"}),
            await assess(api, str(uuid.uuid4()), "1.00"),
        ]
    assert [r.status_code for r in responses] == [503, 503]


async def test_a_failed_assessment_save_returns_an_error_and_no_assessment(
    make_settings, clock, provider
):
    app = create_app(make_settings(), clock=clock, provider=provider)
    async with make_client(app) as api:
        analysis = await analyse_text(api, "pay_electricity_499_pending")
        store = app.state.container.payment_repository

        async def failing(record):
            raise RepositoryUnavailable()

        store.add_assessment = failing
        response = await assess(api, analysis, "499.00")
    assert response.status_code == 503 and "assessment_id" not in response.text


# ---- no AI, no payment, headers, documentation (27-31) -----------------------------------
async def test_confirmation_and_assessment_never_call_an_ai_provider(api, provider):
    analysis = await analyse_image(api)
    calls = provider.calls
    await confirm(api, analysis, {"action": "confirm", "candidate_id": "c1"})
    saved = (await assess(api, analysis, "12000.00", "mch_ujala_vidyut")).json()
    await api.get(
        f"/api/v1/payments/assessments/{saved['assessment_id']}", headers=session_headers()
    )
    await api.get(MERCHANTS)
    assert provider.calls == calls


async def test_no_response_claims_a_payment_was_made_or_a_recipient_verified(api):
    analysis = await analyse_text(api, "pay_electricity_499_pending")
    response = await assess(api, analysis, "4999.00", "mch_sunrise_power")
    body = response.json()
    assert body["meta"]["payment_executed"] is False
    text = customer_text(body)
    for word in ("verified", "authenticated", "genuine", "guaranteed", "scam", "fraud"):
        assert word not in text
    assert not any(k in body for k in ("balance", "approved", "blocked", "transaction_id"))


async def test_location_and_request_id_headers(api):
    analysis = await analyse_text(api, "pay_electricity_499_pending")
    response = await assess(api, analysis, "499.00")
    body = response.json()
    assert response.headers["Location"] == f"/api/v1/payments/assessments/{body['assessment_id']}"
    assert response.headers["X-Request-ID"] == body["meta"]["request_id"]
    fetched = await api.get(response.headers["Location"], headers=session_headers())
    assert fetched.status_code == 200
    assert fetched.headers["X-Request-ID"] == fetched.json()["meta"]["request_id"]
    confirmed = await confirm(
        api, await analyse_image(api), {"action": "confirm", "candidate_id": "c1"}
    )
    assert confirmed.headers["X-Request-ID"] == confirmed.json()["meta"]["request_id"]


async def test_the_four_endpoints_are_documented(api):
    schema = (await api.get("/openapi.json")).json()
    paths = schema["paths"]
    assert "post" in paths["/api/v1/analysis/{analysis_id}/confirm"]
    assert "post" in paths["/api/v1/payments/assess"]
    assert "get" in paths["/api/v1/payments/assessments/{assessment_id}"]
    assert "get" in paths["/api/v1/demo/merchants"]
    assess_doc = paths["/api/v1/payments/assess"]["post"]
    assert "No payment is" in assess_doc["description"]
    assert {"201", "404", "409", "422"} <= set(assess_doc["responses"])
    assert "409" in paths["/api/v1/analysis/{analysis_id}/confirm"]["post"]["responses"]
    assert "X-Demo-Session-Id" not in json.dumps(paths["/api/v1/demo/merchants"])


async def test_cors_exposes_the_location_header_for_assessment(make_settings, clock, provider):
    app = create_app(
        make_settings(cors_origins=["http://localhost:3000"]), clock=clock, provider=provider
    )
    async with make_client(app) as api:
        analysis = await analyse_text(api, "pay_electricity_499_pending")
        response = await api.post(
            ASSESS,
            json=proposal(analysis, "499.00"),
            headers={**session_headers(), "Origin": "http://localhost:3000"},
        )
        preflight = await api.options(
            ASSESS,
            headers={
                "Origin": "http://localhost:3000",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type,x-demo-session-id",
            },
        )
    exposed = response.headers["access-control-expose-headers"].lower()
    assert "location" in exposed and "x-request-id" in exposed
    assert preflight.status_code == 200


# ---- purge, backward compatibility, privacy (26, 32) -------------------------------------
async def test_phase_1_responses_are_unchanged(api):
    response = await api.post(
        TEXT, json={"text": sample("pay_electricity_499_pending")}, headers=session_headers()
    )
    body = response.json()
    assert response.status_code == 201
    assert set(body) == {
        "analysis_id",
        "input_type",
        "status",
        "created_at",
        "expires_at",
        "result",
        "meta",
    }
    assert (
        await api.get(response.headers["Location"], headers=session_headers())
    ).status_code == 200


async def test_every_new_error_code_is_registered_with_the_documented_status():
    expected = {
        "confirmation_not_applicable": 422,
        "invalid_candidate": 422,
        "unsupported_currency": 422,
        "stale_confirmation": 409,
        "assessment_not_found": 404,
    }
    assert {code: ERROR_SPECS[code].status for code in expected} == expected


async def test_logs_never_contain_message_text_handles_or_the_session_id(
    make_settings, clock, provider, raw_log_text
):
    app = create_app(make_settings(), clock=clock, provider=provider)
    async with make_client(app) as api:
        analysis = await analyse_text(api, "pay_electricity_499_pending")
        await api.post(
            ASSESS,
            json={
                "analysis_id": analysis,
                "proposed_payment": {
                    "amount": "499.00",
                    "currency": "INR",
                    "recipient": {"handle": "private.person@example"},
                },
            },
            headers=session_headers(),
        )
    logs = raw_log_text()
    assert "payment.assessed" in logs
    for secret in ("private.person@example", SESSION_A, "electricity bill of INR 499"):
        assert secret not in logs


async def test_a_pruned_store_removes_expired_payment_records(make_settings, clock, provider):
    app = create_app(make_settings(), clock=clock, provider=provider)
    async with make_client(app) as api:
        analysis = await analyse_image(api)
        await confirm(api, analysis, {"action": "confirm", "candidate_id": "c1"})
        saved = (await assess(api, analysis, "1200.00")).json()
        store = app.state.container.payment_repository
        clock.now = datetime.fromisoformat(saved["expires_at"]) + timedelta(seconds=1)
        removed = await store.delete_expired(now=clock.now, limit=10)
    assert removed == 2
    assert len(store) == 0


# ---- request body limits (Milestone 2.5) ---------------------------------------------------
LIMIT = 16_384


def padded(payload: dict, size: int) -> bytes:
    """A valid JSON document of exactly ``size`` bytes (trailing spaces are legal JSON)."""
    raw = json.dumps(payload).encode()
    return raw + b" " * (size - len(raw))


async def stream(payload: bytes, chunk: int = 1000):
    for start in range(0, len(payload), chunk):
        yield payload[start : start + chunk]


JSON = {"Content-Type": "application/json"}


async def test_payment_bodies_exactly_at_the_limit_are_accepted_and_one_byte_more_is_not(api):
    analysis = await analyse_image(api)
    confirm_body = {"action": "confirm", "candidate_id": "c1"}
    assess_body = proposal(analysis, "12000.00", "mch_ujala_vidyut")
    cases = [
        (confirm_url(analysis), confirm_body, 200),
        (ASSESS, assess_body, 201),
    ]
    for path, payload, ok_status in cases:
        at_limit = await api.post(
            path, content=padded(payload, LIMIT), headers={**session_headers(), **JSON}
        )
        over = await api.post(
            path, content=padded(payload, LIMIT + 1), headers={**session_headers(), **JSON}
        )
        assert at_limit.status_code == ok_status, path
        assert over.status_code == 413, path
        error = over.json()["error"]
        assert error["code"] == "payload_too_large"
        assert error["request_id"] == over.headers["X-Request-ID"]


async def test_streamed_payment_bodies_without_a_content_length_are_counted(api):
    analysis = await analyse_image(api)
    headers = {**session_headers(), **JSON}
    for path, payload in (
        (confirm_url(analysis), {"action": "confirm", "candidate_id": "c1"}),
        (ASSESS, proposal(analysis, "1200.00")),
    ):
        over = await api.post(path, content=stream(padded(payload, LIMIT + 2000)), headers=headers)
        within = await api.post(path, content=stream(padded(payload, 3000)), headers=headers)
        assert over.status_code == 413 and over.json()["error"]["code"] == "payload_too_large"
        assert within.status_code in (200, 201)


async def test_the_limit_applies_to_every_analysis_id_and_only_to_the_confirm_path(api):
    big = b'{"x":"' + b"a" * (LIMIT + 10) + b'"}'
    headers = {**session_headers(), **JSON}
    for analysis in (uuid.uuid4(), "anything"):  # the body is rejected before routing to a handler
        response = await api.post(confirm_url(analysis), content=big, headers=headers)
        assert response.status_code == 413
    # unrelated routes keep their own limits: the text route accepts a larger body
    text = "x" * 3000
    assert (await api.post(TEXT, json={"text": text}, headers=session_headers())).status_code == 201
    assert (await api.post(ASSESS + "/x", content=big, headers=headers)).status_code != 413


async def test_validation_errors_below_the_limit_stay_422(api):
    analysis = await analyse_image(api)
    bad = await confirm(api, analysis, {"action": "confirm"})
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "validation_error"
    garbage = await api.post(ASSESS, content=b"{not json", headers={**session_headers(), **JSON})
    assert garbage.status_code == 422


async def test_the_image_route_keeps_its_own_larger_limit(api):
    analysis = await analyse_image(api)  # the PNG fixture is far above 16 KiB
    assert len(fixture_bytes("hi_electricity_1200.png")) > LIMIT
    assert analysis


# ---- language selection (Milestone 2.5) ----------------------------------------------------
async def test_hindi_is_selected_with_the_language_field_and_english_stays_the_default(api):
    analysis = await analyse_text(api, "pay_electricity_499_pending")
    en = await assess(api, analysis, "4999.00", "mch_sunrise_power")
    hi = await assess(api, analysis, "4999.00", "mch_sunrise_power", language="hi")
    assert en.status_code == hi.status_code == 201
    en_body, hi_body = en.json(), hi.json()
    assert en_body["warning"]["language"] == "en" and hi_body["warning"]["language"] == "hi"
    assert hi_body["warning"]["body"].startswith(
        "आपके संदेश में ₹499 का उल्लेख है, लेकिन आप ₹4,999 का भुगतान करने वाले हैं।"
    )
    # only wording differs: codes, outcome, amounts and signals are identical
    for key in ("outcome", "signals", "amounts", "recipient", "confirmation", "limitations"):
        assert en_body[key] == hi_body[key], key
    assert en_body["recommended_actions"] == hi_body["recommended_actions"]
    assert [n["code"] for n in hi_body["warning"]["action_labels"]] == hi_body[
        "recommended_actions"
    ]
    assert [n["code"] for n in hi_body["warning"]["limitation_notes"]] == hi_body["limitations"]
    # the response is UTF-8 JSON and the saved assessment keeps its language
    assert "आप ₹4,500 अतिरिक्त भुगतान कर सकते हैं।" in hi.content.decode("utf-8")
    again = (await api.get(hi.headers["Location"], headers=session_headers())).json()
    assert again["warning"] == hi_body["warning"]


async def test_hindi_works_for_an_english_screenshot_and_for_confirmation_required(api):
    analysis = await analyse_image(api)
    body = (await assess(api, analysis, "12000.00", "mch_ujala_vidyut", language="hi")).json()
    assert body["outcome"] == "confirmation_required"
    assert body["warning"]["headline"] == "पहले कृपया राशि की पुष्टि करें"
    assert body["confirmation"]["candidates"][0]["amount"] == "1200.00"  # codes and money unchanged
    assert {n["code"] for n in body["warning"]["limitation_notes"]} >= {"amount_read_from_image"}
