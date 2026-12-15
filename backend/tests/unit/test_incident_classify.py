import pytest

from app.schemas.incident import CustomerFacts
from app.schemas.incident import IncidentCategory as C
from app.services.incidents.classify import classify, rule_concerns
from app.services.incidents.facts import build_context
from tests.payment_helpers import make_result
from tests.payment_repository_contract import make_assessment
from tests.repository_contract import make_record

EMPTY = build_context(None, None)


def facts(**kw):
    kw.setdefault("sensitive_info_shared", "no")
    return CustomerFacts(**kw)


def cats(result):
    return [c.category for c in result.concerns]


def test_nothing_applicable_is_other_with_a_reason():
    done = classify(facts(payment_status="not_made"), EMPTY)
    assert done.primary_category is C.OTHER and done.other_reason == "no_rule_matched"
    assert done.primary_source == "suggested" and done.complete
    unfinished = classify(CustomerFacts(), EMPTY)
    assert unfinished.other_reason == "insufficient_information" and not unfinished.complete


def test_every_applicable_concern_is_found_in_priority_order():
    result = classify(
        CustomerFacts(
            payment_status="made_without_customer_authorisation",
            sensitive_info_shared="yes",
            shared_info_types=["otp"],
            reported_problems=["unrecognised_transaction", "suspicious_request"],
        ),
        EMPTY,
    )
    assert cats(result) == [
        C.SENSITIVE_INFORMATION_SHARED,
        C.UNAUTHORISED_TRANSACTION,
        C.SUSPICIOUS_PAYMENT_REQUEST,
    ]
    assert result.suggested_primary is C.SENSITIVE_INFORMATION_SHARED
    assert result.primary_category is C.SENSITIVE_INFORMATION_SHARED
    assert [c.category for c in result.additional_concerns] == cats(result)[1:]
    assert all(c.basis == "customer_reported" for c in result.concerns)


def test_customer_choice_wins_and_the_suggestion_is_kept_as_additional():
    result = classify(
        facts(
            payment_status="made_by_customer",
            primary_category="incorrect_amount",
            reported_problems=["wrong_recipient", "wrong_amount"],
        ),
        EMPTY,
    )
    assert result.suggested_primary is C.INCORRECT_RECIPIENT
    assert result.primary_category is C.INCORRECT_AMOUNT
    assert result.primary_source == "customer_selected"
    assert [c.category for c in result.additional_concerns] == [C.INCORRECT_RECIPIENT]


def test_accepting_the_suggestion_is_recorded():
    result = classify(
        facts(
            payment_status="made_by_customer",
            primary_category="duplicate_payment",
            reported_problems=["duplicate_payment"],
        ),
        EMPTY,
    )
    assert result.primary_source == "customer_accepted_suggestion"
    assert result.additional_concerns == []


def test_independent_sensitive_concern_survives_a_different_primary():
    result = classify(
        CustomerFacts(
            payment_status="made_by_customer",
            primary_category="incorrect_amount",
            sensitive_info_shared="yes",
            reported_problems=["wrong_amount"],
        ),
        EMPTY,
    )
    assert result.primary_category is C.INCORRECT_AMOUNT
    assert C.SENSITIVE_INFORMATION_SHARED in [c.category for c in result.additional_concerns]


def test_customer_selected_category_without_a_rule_is_kept_as_a_customer_concern():
    result = classify(facts(payment_status="not_made", primary_category="impersonation"), EMPTY)
    assert result.primary_category is C.IMPERSONATION
    assert result.concerns[0].basis == "customer_reported"
    assert result.concerns[0].reason_code == "customer_selected_category"


def test_amount_concern_is_inferred_from_differing_amounts():
    result = classify(
        facts(payment_status="made_by_customer", reported_amount="4999", intended_amount="499"),
        EMPTY,
    )
    assert result.primary_category is C.INCORRECT_AMOUNT
    assert result.concerns[0].basis == "rule_inferred_from_customer_facts"
    equal = classify(
        facts(payment_status="made_by_customer", reported_amount="499", intended_amount="499"),
        EMPTY,
    )
    assert C.INCORRECT_AMOUNT not in cats(equal)


def test_unauthorised_status_alone_is_enough():
    result = classify(facts(payment_status="made_without_customer_authorisation"), EMPTY)
    assert cats(result) == [C.UNAUTHORISED_TRANSACTION]


def test_an_ordinary_discrepancy_on_a_proposed_payment_is_not_a_concern():
    analysis = make_record()
    context = build_context(analysis, make_assessment(analysis.id))
    result = classify(facts(payment_status="not_made"), context)
    assert result.concerns == []
    assert result.primary_category is C.OTHER
    codes = [o.code for o in result.observations]
    assert "amount_mismatch" in codes
    assert all(o.applies_to == "proposed_payment_only" for o in result.observations)
    # Nothing is ever classified as confirmed fraud: there is no such category.
    assert not any("fraud" in c.value for c in C)


@pytest.mark.parametrize(
    "intent",
    ["credential_or_otp_request", "account_verification_request", "refund_or_reward_offer"],
)
def test_suspicious_analysis_intents_add_a_concern(intent):
    record = make_record().model_copy(update={"result": make_result(intent=intent)})
    result = classify(facts(payment_status="not_made"), build_context(record, None))
    assert cats(result) == [C.SUSPICIOUS_PAYMENT_REQUEST]
    assert result.concerns[0].basis == "rule_inferred_from_analysis"


def test_payment_request_is_suspicious_only_with_urgency():
    calm = make_record().model_copy(update={"result": make_result()})
    urgent = make_record().model_copy(update={"result": make_result(urgency=["pay now"])})
    assert rule_concerns(facts(payment_status="not_made"), build_context(calm, None)) == []
    assert cats_of(facts(payment_status="not_made"), build_context(urgent, None)) == [
        C.SUSPICIOUS_PAYMENT_REQUEST
    ]


def cats_of(f, context):
    return [c.category for c in rule_concerns(f, context)]


def test_classification_is_deterministic():
    f = CustomerFacts(payment_status="made_by_customer", reported_problems=["wrong_amount"])
    assert classify(f, EMPTY) == classify(f, EMPTY)
