"""The assessment engine: outcomes, precedence, signals, related amounts and determinism."""

import ast
import json
from decimal import Decimal
from pathlib import Path

import pytest

from app.schemas.analysis import AnalysisStatus, InputType
from app.schemas.payment import (
    AmountSource,
    AssessmentOutcome,
    ConfirmationState,
    RecipientStatus,
    RecipientSummary,
    RecipientView,
    RecommendedAction,
    RelatedAmountReason,
    Signal,
    SignalCode,
    SignalSeverity,
)
from app.services.payments.assess import (
    AssessConfig,
    _merge,
    assess_payment,
    outcome_for,
    sort_signals,
)
from app.services.payments.compare import InvalidAmount
from app.services.payments.context import build_context
from tests.payment_helpers import (
    amount,
    confirmation,
    context_for,
    make_result,
    mock_image,
    mock_text,
)

D = Decimal
O = AssessmentOutcome  # noqa: E741
INFO, REVIEW, STRONG = SignalSeverity.INFO, SignalSeverity.REVIEW, SignalSeverity.STRONG


def run(context, proposed, *, currency="INR", recipient=None, config=None):
    return assess_payment(
        context,
        proposed_amount=D(proposed),
        proposed_currency=currency,
        recipient=recipient,
        config=config,
    )


def codes(detail):
    return [s.code.value for s in detail.signals]


def text_context(value="499.00", **kw):
    result = make_result(
        amounts=[amount(value, "requested")], requested=value, grounding="grounded", **kw
    )
    return build_context(result, input_type=InputType.TEXT, status=AnalysisStatus.COMPLETED)


def recipient(status, reason, *, expected=None, proposed=None):
    def summary(mid):
        return (
            None
            if mid is None
            else RecipientSummary(kind="merchant", merchant_id=mid, display_name=mid)
        )

    return RecipientView(
        status=status, reason=reason, expected=summary(expected), proposed=summary(proposed)
    )


# ---- amount outcomes ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("expected", "proposed", "outcome", "amount_codes"),
    [
        ("499.00", "499.00", O.NO_DETECTED_MISMATCH, []),
        ("499.00", "4999.00", O.STRONG_WARNING, ["significant_overpayment", "amount_mismatch"]),
        ("499.00", "500.00", O.REVIEW_REQUIRED, ["amount_mismatch"]),
        ("1200.00", "900.00", O.REVIEW_REQUIRED, ["amount_mismatch", "significant_underpayment"]),
        ("100.00", "110.00", O.STRONG_WARNING, ["significant_overpayment", "amount_mismatch"]),
        ("100.00", "109.99", O.REVIEW_REQUIRED, ["amount_mismatch"]),
        ("50.00", "56.00", O.REVIEW_REQUIRED, ["amount_mismatch"]),
        ("5000.00", "5400.00", O.REVIEW_REQUIRED, ["amount_mismatch"]),
        ("1000.00", "1000.01", O.REVIEW_REQUIRED, ["amount_mismatch"]),
    ],
)
def test_amount_outcomes(expected, proposed, outcome, amount_codes):
    detail = run(text_context(expected), proposed)
    assert detail.outcome is outcome
    amount_only = [c for c in codes(detail) if c not in ("recipient_not_comparable",)]
    assert amount_only == amount_codes


def test_scenario_499_versus_4999_gives_the_demonstration_result():
    detail = run(text_context("499.00"), "4999.00")
    comparison = detail.amounts.comparison
    assert (str(comparison.difference), comparison.direction.value) == ("4500.00", "over")
    assert str(comparison.relative_percent) == "901.80" and comparison.significant
    assert detail.amounts.expected.source is AmountSource.GROUNDED_TEXT
    assert "Review the amount before continuing" in detail.warning.body
    assert "You may be paying ₹4,500 extra" in detail.warning.body
    assert detail.recommended_actions == [
        RecommendedAction.REVIEW_AMOUNT,
        RecommendedAction.CHECK_OFFICIAL_SOURCE,
        RecommendedAction.CANCEL_PAYMENT,
    ]


def test_an_amount_match_is_not_safe_and_not_a_recipient_match():
    detail = run(text_context("499.00"), "499.00")
    assert detail.outcome is O.NO_DETECTED_MISMATCH
    assert detail.recipient.status is RecipientStatus.NOT_COMPARABLE
    assert codes(detail) == ["recipient_not_comparable"]  # missing information is never a match
    assert "matches the amount mentioned" in detail.warning.body
    assert "recipient_not_verified" in detail.limitations


def test_a_significant_overpayment_is_strong_and_a_significant_underpayment_is_review():
    assert run(text_context("1000.00"), "1100.00").outcome is O.STRONG_WARNING
    assert run(text_context("1000.00"), "900.00").outcome is O.REVIEW_REQUIRED


def test_custom_thresholds_change_significance_only():
    ctx = text_context("1000.00")
    assert run(ctx, "1050.00").outcome is O.REVIEW_REQUIRED
    loose = AssessConfig(significant_percent=D("5"), significant_min_amount=D("1.00"))
    assert run(ctx, "1050.00", config=loose).outcome is O.STRONG_WARNING
    assert run(ctx, "1049.99", config=loose).outcome is O.REVIEW_REQUIRED


# ---- related amounts ---------------------------------------------------------------------------


def test_total_due_match_keeps_the_requested_baseline_and_explains_the_mistake():
    detail = run(context_for(mock_text("multiple_amounts_unambiguous")), "1500.00")
    assert str(detail.amounts.expected.amount) == "500.00"  # never replaced by 1500
    comparison = detail.amounts.comparison
    assert str(comparison.difference) == "1000.00" and comparison.direction.value == "over"
    related = comparison.related_amount
    assert related.reason is RelatedAmountReason.TOTAL_DUE and str(related.paid_amount) == "1000.00"
    assert detail.outcome is O.STRONG_WARNING
    assert codes(detail).count("amount_mismatch") == 1  # no extra signal for the related amount
    assert (
        "The message lists a total due of ₹1,500, and says ₹1,000 has already been paid. "
        "It requests ₹500. You appear to have entered the total due."
    ) in detail.warning.body
    assert detail.signals[1].details["related_amount_reason"] == "proposed_matches_total_due"


def test_already_paid_match_is_reported_as_what_the_message_says():
    detail = run(context_for(mock_text("multiple_amounts_unambiguous")), "1000.00")
    related = detail.amounts.comparison.related_amount
    assert related.reason is RelatedAmountReason.ALREADY_PAID and related.paid_amount is None
    assert "the message says was already paid" in detail.warning.body
    assert "paid_amount_not_verified" in detail.limitations
    assert "verified" not in detail.warning.body.replace("does not verify", "")


def test_related_amounts_never_change_the_outcome():
    plain = make_result(
        amounts=[amount("500.00", "requested")], requested="500.00", grounding="grounded"
    )
    rich = make_result(
        amounts=[amount("1500.00", "total_due"), amount("500.00", "requested")],
        requested="500.00",
        grounding="grounded",
    )
    outcomes = [
        run(build_context(r, input_type=InputType.TEXT, status=AnalysisStatus.COMPLETED), "1500.00")
        for r in (plain, rich)
    ]
    assert outcomes[0].outcome is outcomes[1].outcome
    assert [s.code for s in outcomes[0].signals] == [s.code for s in outcomes[1].signals]
    assert outcomes[0].amounts.comparison.related_amount is None
    assert outcomes[1].amounts.comparison.related_amount is not None


def test_several_roles_sharing_the_proposed_value_give_no_unique_reason():
    result = make_result(
        amounts=[
            amount("1500.00", "total_due"),
            amount("1500.00", "reference"),
            amount("500.00", "requested"),
        ],
        requested="500.00",
        grounding="grounded",
    )
    ctx = build_context(result, input_type=InputType.TEXT, status=AnalysisStatus.COMPLETED)
    detail = run(ctx, "1500.00")
    related = detail.amounts.comparison.related_amount
    assert related.reason is RelatedAmountReason.MULTIPLE and related.paid_amount is None
    assert "so the reason for the difference cannot be determined" in detail.warning.body


def test_unclear_roles_and_other_currencies_are_not_used_as_facts():
    result = make_result(
        amounts=[
            amount("1500.00", "unclear"),
            amount("1500.00", "other", currency="other"),
            amount("500.00", "requested"),
        ],
        requested="500.00",
        grounding="grounded",
    )
    ctx = build_context(result, input_type=InputType.TEXT, status=AnalysisStatus.COMPLETED)
    assert run(ctx, "1500.00").amounts.comparison.related_amount is None


def test_an_image_derived_related_amount_is_hedged():
    analysis = mock_image("multi_amount_bill")  # screenshot: 4500 total, 2000 paid, 2500 requested
    detail = run(context_for(analysis, confirmation("2500.00")), "4500.00")
    related = detail.amounts.comparison.related_amount
    assert related.reason is RelatedAmountReason.TOTAL_DUE and related.uncertain is True
    assert "appears to list a total due of ₹4,500" in detail.warning.body
    assert "You confirmed ₹2,500." in detail.warning.body


# ---- confirmation, eligibility and missing information -----------------------------------------


@pytest.mark.parametrize(
    ("analysis", "reason", "code"),
    [
        (mock_image("hi_electricity_1200"), "image_amount", "amount_confirmation_required"),  # 17
        (mock_text("words_only_amount"), "words_only_amount", "amount_confirmation_required"),  # 18
        (
            mock_text("multiple_amounts_ambiguous"),
            "competing_requested_amounts",
            "ambiguous_requested_amount",
        ),  # 19
    ],
)
def test_uncertain_amounts_need_confirmation_and_are_not_compared(analysis, reason, code):
    detail = run(context_for(analysis), "500.00")
    assert detail.outcome is O.CONFIRMATION_REQUIRED
    assert detail.amounts.expected is None and detail.amounts.comparison is None
    assert (
        detail.confirmation.state is ConfirmationState.REQUIRED and detail.confirmation.candidates
    )
    assert code in codes(detail)
    signal = next(s for s in detail.signals if s.code.value == code)
    assert signal.reason == reason
    assert not {"amount_mismatch", "significant_overpayment", "significant_underpayment"} & set(
        codes(detail)
    )  # no monetary signal from an ineligible amount
    assert RecommendedAction.CONFIRM_AMOUNT in detail.recommended_actions


def test_a_confirmed_amount_is_compared_and_labelled():
    detail = run(
        context_for(mock_image("hi_electricity_1200"), confirmation("1200.00")), "12000.00"
    )
    assert detail.outcome is O.STRONG_WARNING
    assert str(detail.amounts.comparison.difference) == "10800.00"
    assert detail.amounts.expected.source is AmountSource.CUSTOMER_CONFIRMED
    assert detail.confirmation.state is ConfirmationState.CUSTOMER_CONFIRMED
    assert detail.confirmation.confirmation_id is not None and detail.confirmation.candidates == []


@pytest.mark.parametrize(
    ("analysis", "outcome", "code", "reason"),
    [
        (
            mock_image("payment_confirmation"),
            O.REVIEW_REQUIRED,
            "completed_payment_context",
            "payment_already_received",
        ),  # 20
        (
            mock_text("not_financial"),
            O.INSUFFICIENT_INFORMATION,
            "insufficient_payment_context",
            "no_payment_request",
        ),  # 21
        (
            mock_text("missing_amount"),
            O.INSUFFICIENT_INFORMATION,
            "insufficient_payment_context",
            "no_amount_stated",
        ),  # 16
        (
            mock_image("unreadable_obscured"),
            O.INSUFFICIENT_INFORMATION,
            "insufficient_payment_context",
            "unreadable_or_insufficient",
        ),
    ],
)
def test_contexts_that_cannot_be_compared(analysis, outcome, code, reason):
    detail = run(context_for(analysis), "500.00")
    assert detail.outcome is outcome and detail.amounts.comparison is None
    assert detail.amounts.expected is None
    signal = next(s for s in detail.signals if s.code.value == code)
    assert signal.reason == reason
    assert RecommendedAction.CONFIRM_AMOUNT not in detail.recommended_actions


def test_a_completed_payment_message_does_not_recommend_paying():
    detail = run(context_for(mock_image("payment_confirmation")), "700.00")
    assert "Check before paying again" in detail.warning.body
    assert RecommendedAction.CHECK_OFFICIAL_SOURCE in detail.recommended_actions
    assert "pay now" not in detail.warning.body.lower()


def test_an_ineligible_amount_cannot_produce_a_positive_match():
    # The proposed amount equals the unconfirmed screenshot amount, yet nothing is "matched".
    detail = run(context_for(mock_image("hi_electricity_1200")), "1200.00")
    assert detail.outcome is O.CONFIRMATION_REQUIRED and detail.amounts.comparison is None
    assert "matches the amount mentioned" not in detail.warning.body


# ---- currency ----------------------------------------------------------------------------------


def currency_context(currency):
    result = make_result(
        amounts=[amount("499.00", "requested", currency=currency)],
        requested="499.00",
        grounding="grounded",
        requested_currency=currency,
    )
    return build_context(result, input_type=InputType.TEXT, status=AnalysisStatus.COMPLETED)


def test_a_proposed_currency_other_than_inr_is_never_compared_or_converted():  # 14
    detail = run(text_context("499.00"), "499.00", currency="USD")
    assert detail.outcome is O.REVIEW_REQUIRED and detail.amounts.comparison is None
    signal = next(s for s in detail.signals if s.code is SignalCode.CURRENCY_MISMATCH)
    assert signal.reason == "proposed_currency_unsupported"


def test_an_expected_amount_in_another_currency_is_not_silently_treated_as_inr():  # 14
    detail = run(currency_context("other"), "499.00")
    assert detail.outcome is O.REVIEW_REQUIRED and detail.amounts.comparison is None
    signal = next(s for s in detail.signals if s.code is SignalCode.CURRENCY_MISMATCH)
    assert signal.reason == "expected_currency_unsupported"
    assert RecommendedAction.REVIEW_AMOUNT in detail.recommended_actions


def test_an_unstated_expected_currency_is_compared_with_a_limitation():
    detail = run(currency_context(None), "4999.00")
    assert detail.amounts.comparison is not None and detail.outcome is O.STRONG_WARNING
    assert "expected_currency_unstated" in detail.limitations


# ---- recipient and urgency ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("view", "code", "severity"),
    [
        (
            recipient(RecipientStatus.MISMATCH, "identifier_conflict", expected="a", proposed="b"),
            "recipient_mismatch",
            STRONG,
        ),
        (
            recipient(RecipientStatus.MISMATCH, "name_conflict", expected="a", proposed="b"),
            "recipient_mismatch",
            REVIEW,
        ),
        (recipient(RecipientStatus.UNKNOWN, "proposed_unlisted"), "recipient_unknown", INFO),
        (
            recipient(
                RecipientStatus.NAME_ONLY_MATCH, "name_only_match", expected="a", proposed="a"
            ),
            "recipient_not_comparable",
            REVIEW,
        ),
        (
            recipient(RecipientStatus.NOT_COMPARABLE, "expected_masked"),
            "recipient_not_comparable",
            INFO,
        ),
    ],
)
def test_recipient_results_map_to_signals(view, code, severity):
    detail = run(text_context("499.00"), "499.00", recipient=view)
    signal = next(s for s in detail.signals if s.code.value == code)
    assert signal.severity is severity and detail.recipient == view


INCOMPLETE_VIEWS = [
    recipient(RecipientStatus.NOT_COMPARABLE, "expected_missing", proposed="mch_a"),
    RecipientView(
        status=RecipientStatus.NOT_COMPARABLE,
        reason="expected_masked",
        expected=RecipientSummary(kind="masked"),
        proposed=RecipientSummary(kind="merchant", merchant_id="mch_a", display_name="A"),
    ),
    recipient(RecipientStatus.NOT_COMPARABLE, "expected_ambiguous", proposed="mch_a"),
    RecipientView(
        status=RecipientStatus.UNKNOWN,
        reason="proposed_unlisted",
        proposed=RecipientSummary(kind="unlisted"),
    ),
    recipient(
        RecipientStatus.NAME_ONLY_MATCH, "name_only_match", expected="mch_a", proposed="mch_a"
    ),
]


@pytest.mark.parametrize("view", INCOMPLETE_VIEWS, ids=lambda v: v.reason)
def test_an_incomplete_recipient_comparison_needs_review_for_an_eligible_payment(view):
    detail = run(text_context("499.00"), "499.00", recipient=view)  # the amount matches
    assert detail.outcome is O.REVIEW_REQUIRED
    signal = next(s for s in detail.signals if s.code.value.startswith("recipient_"))
    assert signal.severity is REVIEW and signal.reason == view.reason
    assert RecommendedAction.REVIEW_RECIPIENT in detail.recommended_actions
    body = detail.warning.body
    assert "matches the amount mentioned, but the recipient check is incomplete" in body
    assert "Review who you are paying" in body  # an amount match is not a recipient match
    assert "recipient_mismatch" not in codes(detail)  # missing data is never a confirmed conflict


def test_no_recipient_review_is_raised_when_no_payee_was_proposed():
    view = recipient(RecipientStatus.NOT_COMPARABLE, "proposed_missing", expected="mch_a")
    view = view.model_copy(update={"proposed": None})
    detail = run(text_context("499.00"), "499.00", recipient=view)
    assert detail.outcome is O.NO_DETECTED_MISMATCH


@pytest.mark.parametrize(
    ("analysis", "outcome"),
    [
        (mock_image("hi_electricity_1200"), O.CONFIRMATION_REQUIRED),  # amount needs confirmation
        (mock_text("multiple_amounts_ambiguous"), O.CONFIRMATION_REQUIRED),
        (mock_text("not_financial"), O.INSUFFICIENT_INFORMATION),  # unrelated message
        (mock_image("unreadable_obscured"), O.INSUFFICIENT_INFORMATION),
        (
            mock_image("payment_confirmation"),
            O.REVIEW_REQUIRED,
        ),  # completed, review for its own reason
    ],
)
def test_there_is_no_blanket_recipient_review_without_an_eligible_comparison(analysis, outcome):
    view = INCOMPLETE_VIEWS[0]
    detail = run(context_for(analysis), "500.00", recipient=view)
    assert detail.outcome is outcome
    signal = next(s for s in detail.signals if s.code.value.startswith("recipient_"))
    assert signal.severity is INFO


def test_a_strong_conflict_stays_visible_alongside_an_incomplete_amount():
    view = recipient(RecipientStatus.MISMATCH, "identifier_conflict", expected="a", proposed="b")
    detail = run(context_for(mock_image("hi_electricity_1200")), "500.00", recipient=view)
    assert detail.outcome is O.STRONG_WARNING
    assert {"recipient_mismatch", "amount_confirmation_required"} <= set(codes(detail))


def test_an_identifier_match_raises_no_signal_and_is_never_called_verified():
    view = recipient(
        RecipientStatus.IDENTIFIER_MATCH, "directory_identifier_match", expected="a", proposed="a"
    )
    detail = run(text_context("499.00"), "499.00", recipient=view)
    assert codes(detail) == [] and detail.outcome is O.NO_DETECTED_MISMATCH
    assert "matches a synthetic demo directory entry" in detail.warning.body
    assert detail.recommended_actions == []


def test_a_strong_recipient_mismatch_stays_visible_with_a_matching_amount():
    view = recipient(RecipientStatus.MISMATCH, "identifier_conflict", expected="a", proposed="b")
    detail = run(text_context("499.00"), "499.00", recipient=view)
    assert detail.outcome is O.STRONG_WARNING
    assert RecommendedAction.CANCEL_PAYMENT in detail.recommended_actions
    assert "Check who you are paying" in detail.warning.body


def test_a_strong_recipient_mismatch_is_not_hidden_by_other_outcomes():
    view = recipient(RecipientStatus.MISMATCH, "identifier_conflict", expected="a", proposed="b")
    for analysis in (mock_image("hi_electricity_1200"), mock_text("not_financial")):
        detail = run(context_for(analysis), "500.00", recipient=view)
        assert detail.outcome is O.STRONG_WARNING
        assert "recipient_mismatch" in codes(detail)  # and the other reasons are kept too
        assert len(codes(detail)) >= 2


def test_urgency_alone_never_raises_the_outcome():
    detail = run(text_context("499.00", urgency=["URGENT", "pay today"]), "499.00")
    assert detail.outcome is O.NO_DETECTED_MISMATCH
    assert next(s for s in detail.signals if s.code is SignalCode.URGENCY_PRESENT).severity is INFO


# ---- precedence, deduplication, determinism ----------------------------------------------------


def sig(code, severity):
    return Signal(code=code, severity=severity, reason="r")


@pytest.mark.parametrize(
    ("signals", "outcome"),
    [
        ([], O.NO_DETECTED_MISMATCH),
        (
            [(SignalCode.URGENCY_PRESENT, INFO), (SignalCode.RECIPIENT_UNKNOWN, INFO)],
            O.NO_DETECTED_MISMATCH,
        ),
        ([(SignalCode.INSUFFICIENT_PAYMENT_CONTEXT, INFO)], O.INSUFFICIENT_INFORMATION),
        (
            [(SignalCode.AMOUNT_MISMATCH, REVIEW), (SignalCode.INSUFFICIENT_PAYMENT_CONTEXT, INFO)],
            O.REVIEW_REQUIRED,
        ),
        (
            [
                (SignalCode.AMOUNT_CONFIRMATION_REQUIRED, REVIEW),
                (SignalCode.CURRENCY_MISMATCH, REVIEW),
            ],
            O.CONFIRMATION_REQUIRED,
        ),
        (
            [
                (SignalCode.AMBIGUOUS_REQUESTED_AMOUNT, REVIEW),
                (SignalCode.RECIPIENT_MISMATCH, STRONG),
            ],
            O.STRONG_WARNING,
        ),
        (
            [
                (SignalCode.SIGNIFICANT_OVERPAYMENT, STRONG),
                (SignalCode.AMOUNT_MISMATCH, REVIEW),
                (SignalCode.URGENCY_PRESENT, INFO),
            ],
            O.STRONG_WARNING,
        ),
    ],
)
def test_outcome_precedence(signals, outcome):
    assert outcome_for([sig(c, s) for c, s in signals]) is outcome


def test_correlated_signals_do_not_escalate_beyond_the_strongest_severity():
    one = outcome_for([sig(SignalCode.AMOUNT_MISMATCH, REVIEW)])
    many = outcome_for(
        [
            sig(c, REVIEW)
            for c in (
                SignalCode.AMOUNT_MISMATCH,
                SignalCode.SIGNIFICANT_UNDERPAYMENT,
                SignalCode.CURRENCY_MISMATCH,
                SignalCode.COMPLETED_PAYMENT_CONTEXT,
            )
        ]
    )
    assert one is many is O.REVIEW_REQUIRED


def test_merging_keeps_one_signal_per_code_with_the_highest_severity():
    bag = {}
    _merge(
        bag,
        Signal(code=SignalCode.RECIPIENT_MISMATCH, severity=REVIEW, reason="a", details={"x": "1"}),
    )
    _merge(
        bag,
        Signal(code=SignalCode.RECIPIENT_MISMATCH, severity=STRONG, reason="b", details={"y": "2"}),
    )
    _merge(
        bag,
        Signal(code=SignalCode.RECIPIENT_MISMATCH, severity=INFO, reason="c", details={"z": "3"}),
    )
    assert len(bag) == 1
    only = bag[SignalCode.RECIPIENT_MISMATCH]
    assert only.severity is STRONG and only.reason == "b" and set(only.details) == {"x", "y", "z"}


def test_signals_are_ordered_by_severity_then_the_fixed_table_order():
    bag = {}
    for code, severity in [
        (SignalCode.URGENCY_PRESENT, INFO),
        (SignalCode.AMOUNT_MISMATCH, REVIEW),
        (SignalCode.RECIPIENT_MISMATCH, STRONG),
        (SignalCode.SIGNIFICANT_OVERPAYMENT, STRONG),
        (SignalCode.RECIPIENT_UNKNOWN, INFO),
        (SignalCode.CURRENCY_MISMATCH, REVIEW),
    ]:
        _merge(bag, sig(code, severity))
    assert [s.code.value for s in sort_signals(bag)] == [
        "significant_overpayment",
        "recipient_mismatch",
        "amount_mismatch",
        "currency_mismatch",
        "recipient_unknown",
        "urgency_present",
    ]


def test_identical_inputs_give_identical_output_and_no_duplicate_codes():
    ctx = text_context("499.00", urgency=["URGENT"])
    first, second = run(ctx, "4999.00"), run(ctx, "4999.00")
    assert first.model_dump_json() == second.model_dump_json()
    assert len(codes(first)) == len(set(codes(first)))


# ---- invalid proposed amounts and shape of the output ------------------------------------------


@pytest.mark.parametrize(
    "bad",
    [
        D("0"),
        D("-1"),
        D("NaN"),
        D("Infinity"),
        D("1.234"),
        499.0,
        499,
        True,
        "499.00",
        D("100000000"),
    ],
)
def test_invalid_proposed_amounts_are_rejected(bad):
    with pytest.raises(InvalidAmount) as info:
        assess_payment(text_context("499.00"), proposed_amount=bad, proposed_currency="INR")
    assert info.value.reason == "invalid_proposed_amount"


def test_the_configured_maximum_applies_to_the_proposed_amount():
    config = AssessConfig(max_amount=D("1000.00"))
    assert run(text_context("499.00"), "1000.00", config=config)
    with pytest.raises(InvalidAmount):
        run(text_context("499.00"), "1000.01", config=config)


def test_the_output_has_no_score_risk_probability_or_safe_field_and_flags_are_clear():
    detail = run(text_context("499.00"), "4999.00")
    keys: set[str] = set()

    def walk(node):
        if isinstance(node, dict):
            keys.update(node)
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(json.loads(detail.model_dump_json()))
    assert not {
        k for k in keys if any(w in k for w in ("score", "risk", "probab", "confidence", "safe"))
    }
    assert not {k for k in keys if "verif" in k}


def test_the_engine_has_no_runtime_dependency_on_ai_web_or_database_code():
    root = Path(__file__).resolve().parents[2] / "app" / "services" / "payments"
    forbidden = ("app.ai", "fastapi", "starlette", "sqlalchemy", "asyncpg", "httpx", "google")
    for path in root.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text("utf-8"))):
            names = []
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module]
            for name in names:
                assert not name.startswith(forbidden), (path.name, name)


# ---- significant customer correction (refinement A) ---------------------------------------------


def correction_context(original, corrected, *, input_type=InputType.IMAGE, ambiguity=False):
    """A screenshot analysis whose single extracted amount ``original`` the customer corrected."""
    result = make_result(
        amounts=[amount(original, "requested", grounding="not_checkable")],
        requested=None if ambiguity else original,
        grounding=None if ambiguity else "not_checkable",
    )
    from uuid import uuid4

    from app.services.payments.context import TrustedConfirmation

    trusted = TrustedConfirmation(
        confirmation_id=uuid4(),
        kind=ConfirmationState.CUSTOMER_CORRECTED,
        amount=D(corrected),
        currency="INR",
        extracted_amount=D(original),
        differs_from_extracted=True,
    )
    return build_context(
        result, input_type=input_type, status=AnalysisStatus.COMPLETED, confirmation=trusted
    )


@pytest.mark.parametrize(
    ("original", "corrected", "significant"),
    [
        ("499.00", "4999.00", True),  # 901.80 percent, INR 4500
        ("499.00", "500.00", False),  # INR 1
        ("1200.00", "1250.00", False),  # INR 50 but only 4.17 percent
        ("1200.00", "12000.00", True),
        ("100.00", "110.00", True),  # exactly on both thresholds
        ("100.00", "109.99", False),
        ("50.00", "56.00", False),  # percent reached, minimum not
        ("1200.00", "900.00", True),  # downwards corrections count too
    ],
)
def test_a_large_customer_correction_is_a_review_signal_when_the_proposed_amount_matches(
    original, corrected, significant
):
    detail = run(correction_context(original, corrected), corrected)
    assert detail.amounts.comparison.exact_match  # the correction stays the comparison baseline
    assert detail.amounts.expected.source is AmountSource.CUSTOMER_CORRECTED
    assert str(detail.amounts.expected.original_extracted_amount) == original
    present = "significant_customer_correction" in codes(detail)
    assert present is significant
    if significant:
        signal = next(
            s for s in detail.signals if s.code is SignalCode.SIGNIFICANT_CUSTOMER_CORRECTION
        )
        assert signal.severity is REVIEW and detail.outcome is O.REVIEW_REQUIRED  # never strong
        assert signal.details["original_extracted_amount"] == original
        assert signal.details["corrected_amount"] == corrected
        assert RecommendedAction.REVIEW_AMOUNT in detail.recommended_actions
        body = detail.warning.body
        assert (
            f"You corrected the amount from {templates_inr(original)} (as read from the screenshot)"
            in body
        )
        assert "large change from the original reading" in body
        assert FORBIDDEN_RE.search(body) is None  # no fraud claim, no "verified"
    else:
        assert detail.outcome is O.NO_DETECTED_MISMATCH


def templates_inr(value):
    from app.services.payments.templates import format_inr

    return format_inr(D(value))


FORBIDDEN_RE = __import__("re").compile(
    r"\b(fraud|scam|verified|genuine|safe)\b", __import__("re").I
)


def test_the_correction_signal_uses_the_configured_thresholds():
    loose = AssessConfig(significant_percent=D("1"), significant_min_amount=D("1.00"))
    detail = run(correction_context("1200.00", "1250.00"), "1250.00", config=loose)
    assert "significant_customer_correction" in codes(detail)


def test_there_is_no_correction_signal_without_a_unique_original_reading():
    result = make_result(
        amounts=[amount("500.00", "requested"), amount("1000.00", "requested")], ambiguity=True
    )
    from uuid import uuid4

    from app.services.payments.context import TrustedConfirmation

    trusted = TrustedConfirmation(
        confirmation_id=uuid4(),
        kind=ConfirmationState.CUSTOMER_CORRECTED,
        amount=D("9000.00"),
        currency="INR",
        extracted_amount=None,
        differs_from_extracted=True,
    )
    ctx = build_context(
        result, input_type=InputType.TEXT, status=AnalysisStatus.COMPLETED, confirmation=trusted
    )
    detail = run(ctx, "9000.00")
    assert "significant_customer_correction" not in codes(detail)
    assert (
        detail.amounts.expected.original_extracted_amount is None
    )  # no arbitrary candidate chosen


def test_a_significant_correction_never_hides_or_inflates_a_stronger_signal():
    ctx = correction_context("499.00", "4999.00")
    view = recipient(RecipientStatus.MISMATCH, "identifier_conflict", expected="a", proposed="b")
    detail = run(ctx, "49999.00", recipient=view)
    assert detail.outcome is O.STRONG_WARNING
    assert {
        "significant_overpayment",
        "recipient_mismatch",
        "significant_customer_correction",
    } <= set(codes(detail))
    assert len(codes(detail)) == len(set(codes(detail)))
    only = run(ctx, "49999.00")
    assert only.outcome is O.STRONG_WARNING  # still strong without the recipient signal


def test_the_original_reading_is_described_as_read_never_verified():
    detail = run(correction_context("499.00", "4999.00"), "4999.00")
    assert "as read from the screenshot" in detail.warning.body
    assert "verified" not in detail.warning.body
