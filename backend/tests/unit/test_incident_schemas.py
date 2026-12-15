import pytest
from pydantic import TypeAdapter, ValidationError

from app.schemas.incident import (
    CreateIncidentRequest,
    CustomerFacts,
    DraftRequest,
    IncidentCategory,
    PatchRequest,
    PaymentStatus,
    PlanRequest,
)

CREATE = {
    "primary_category": "incorrect_amount",
    "payment_status": "made_by_customer",
    "sensitive_info_shared": "no",
    "customer_confirmed": True,
}


def test_defaults_are_unknown_and_empty():
    facts = CustomerFacts()
    assert facts.payment_status is PaymentStatus.UNKNOWN
    assert facts.primary_category is None
    assert facts.currency == "INR"
    assert PlanRequest().language == "en"


def test_unknown_fields_are_rejected():
    with pytest.raises(ValidationError):
        CustomerFacts(unexpected=1)


@pytest.mark.parametrize("value", [499.0, True, "-1", "1e3", "499.001", "0", "abc"])
def test_amounts_are_strict_decimal_strings(value):
    with pytest.raises(ValidationError):
        CustomerFacts(payment_status="made_by_customer", reported_amount=value)


def test_amounts_serialise_as_two_place_decimals():
    facts = CustomerFacts(payment_status="made_by_customer", reported_amount="4999")
    assert str(facts.reported_amount) == "4999.00"


@pytest.mark.parametrize("status", ["not_made", "unknown"])
def test_reported_amount_needs_a_made_payment(status):
    with pytest.raises(ValidationError):
        CustomerFacts(payment_status=status, reported_amount="10.00")


@pytest.mark.parametrize("problem", ["wrong_amount", "wrong_recipient", "duplicate_payment"])
@pytest.mark.parametrize("status", ["not_made", "unknown", "made_without_customer_authorisation"])
def test_customer_payment_problems_need_a_payment_by_the_customer(problem, status):
    with pytest.raises(ValidationError):
        CustomerFacts(payment_status=status, reported_problems=[problem])
    CustomerFacts(payment_status="made_by_customer", reported_problems=[problem])


def test_unrecognised_transaction_needs_unauthorised_status():
    with pytest.raises(ValidationError):
        CustomerFacts(
            payment_status="made_by_customer", reported_problems=["unrecognised_transaction"]
        )
    CustomerFacts(
        payment_status="made_without_customer_authorisation",
        reported_problems=["unrecognised_transaction"],
    )


def test_shared_types_need_a_yes_answer():
    with pytest.raises(ValidationError):
        CustomerFacts(sensitive_info_shared="no", shared_info_types=["otp"])
    CustomerFacts(sensitive_info_shared="yes", shared_info_types=["otp", "upi_pin"])


def test_lists_are_unique_and_bounded():
    with pytest.raises(ValidationError):
        CustomerFacts(sensitive_info_shared="yes", shared_info_types=["otp", "otp"])
    with pytest.raises(ValidationError):
        CustomerFacts(reported_problems=["suspicious_request", "suspicious_request"])


def test_assessment_needs_analysis():
    with pytest.raises(ValidationError):
        CustomerFacts(assessment_id="00000000-0000-4000-8000-000000000001")


def test_description_has_a_hard_cap():
    with pytest.raises(ValidationError):
        CustomerFacts(description="x" * 1001)


def test_create_requires_key_answers_and_confirmation():
    assert CreateIncidentRequest(**CREATE).primary_category is IncidentCategory.INCORRECT_AMOUNT
    for missing in ("primary_category", "payment_status", "sensitive_info_shared"):
        body = {k: v for k, v in CREATE.items() if k != missing}
        with pytest.raises(ValidationError):
            CreateIncidentRequest(**body)
    with pytest.raises(ValidationError):
        CreateIncidentRequest(**{**CREATE, "customer_confirmed": False})


def test_patch_is_a_discriminated_union_with_full_replace_facts():
    adapter = TypeAdapter(PatchRequest)
    assert adapter.validate_python({"action": "close"}).action == "close"
    update = adapter.validate_python(
        {"action": "update_facts", "customer_confirmed": True, "facts": {}}
    )
    assert update.facts.payment_status is PaymentStatus.UNKNOWN
    with pytest.raises(ValidationError):
        adapter.validate_python(
            {"action": "update_facts", "facts": {}, "customer_confirmed": False}
        )
    with pytest.raises(ValidationError):
        adapter.validate_python({"action": "report_external_submission", "channel": "email"})
    with pytest.raises(ValidationError):
        adapter.validate_python({"action": "delete"})


def test_ai_draft_needs_consent():
    assert DraftRequest().mode == "template"
    with pytest.raises(ValidationError):
        DraftRequest(mode="ai")
    assert DraftRequest(mode="ai", consent_external_ai=True).mode == "ai"


def test_category_declaration_order_is_the_priority_order():
    assert [c.value for c in IncidentCategory] == [
        "sensitive_information_shared",
        "unauthorised_transaction",
        "incorrect_recipient",
        "duplicate_payment",
        "incorrect_amount",
        "impersonation",
        "suspicious_payment_request",
        "other",
    ]
