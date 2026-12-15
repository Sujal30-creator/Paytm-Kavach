"""The twelve offline walkthrough scenarios of Milestone 3.2, built from real pure logic."""

from app.schemas.incident import CustomerFacts, Language
from app.services.incidents.facts import build_context
from app.services.incidents.plan import build_plan
from tests.payment_helpers import make_result
from tests.payment_repository_contract import make_assessment
from tests.repository_contract import make_record


def _plan(facts: dict, analysis=None, assessment=None, language="en"):
    return build_plan(
        CustomerFacts(**facts), build_context(analysis, assessment), Language(language)
    )


def _linked():
    analysis = make_record()  # a bill of INR 499
    return analysis, make_assessment(analysis.id)  # the payment screen shows INR 4999


def s01_payment_prevented(language="en"):
    analysis, assessment = _linked()
    return _plan(
        {"payment_status": "not_made", "sensitive_info_shared": "no"},
        analysis,
        assessment,
        language,
    )


def s02_incorrect_amount_paid(language="en"):
    return _plan(
        {
            "primary_category": "incorrect_amount",
            "payment_status": "made_by_customer",
            "sensitive_info_shared": "no",
            "reported_amount": "4999",
            "intended_amount": "499",
            "payment_method": "upi",
            "incident_date": "2026-12-14",
            "reported_problems": ["wrong_amount"],
        },
        language=language,
    )


def s03_wrong_recipient(language="en"):
    return _plan(
        {
            "payment_status": "made_by_customer",
            "sensitive_info_shared": "no",
            "reported_amount": "2500",
            "payment_method": "upi",
            "reported_problems": ["wrong_recipient"],
        },
        language=language,
    )


def s04_sensitive_info_shared(language="en"):
    return _plan(
        {
            "payment_status": "not_made",
            "sensitive_info_shared": "yes",
            "shared_info_types": ["otp", "card_details"],
        },
        language=language,
    )


def s05_suspicious_communication_unpaid(language="en"):
    analysis = make_record().model_copy(
        update={"result": make_result(intent="account_verification_request")}
    )
    return _plan(
        {
            "payment_status": "not_made",
            "sensitive_info_shared": "no",
            "reported_problems": ["suspicious_request"],
        },
        analysis,
        language=language,
    )


def s06_unrecognised_transaction(language="en"):
    return _plan(
        {
            "payment_status": "made_without_customer_authorisation",
            "sensitive_info_shared": "no",
            "reported_amount": "1200",
            "payment_method": "upi",
            "reported_problems": ["unrecognised_transaction"],
        },
        language=language,
    )


def s07_duplicate_payment(language="en"):
    return _plan(
        {
            "payment_status": "made_by_customer",
            "sensitive_info_shared": "no",
            "payment_method": "upi",
            "reported_problems": ["duplicate_payment"],
        },
        language=language,
    )


def s08_multiple_concerns(language="en"):
    return _plan(
        {
            "payment_status": "made_without_customer_authorisation",
            "sensitive_info_shared": "yes",
            "shared_info_types": ["otp"],
            "payment_method": "upi",
            "reported_problems": ["unrecognised_transaction", "suspicious_request"],
        },
        language=language,
    )


def s09_insufficient_information(language="en"):
    return _plan({}, language=language)


def s10_standalone_incident(language="en"):
    return _plan(
        {
            "primary_category": "incorrect_recipient",
            "payment_status": "made_by_customer",
            "sensitive_info_shared": "no",
            "reported_amount": "800",
            "reported_problems": ["wrong_recipient"],
        },
        language=language,
    )


SCENARIOS = {
    "01 payment prevented": s01_payment_prevented,
    "02 incorrect amount paid": s02_incorrect_amount_paid,
    "03 wrong recipient": s03_wrong_recipient,
    "04 sensitive information shared": s04_sensitive_info_shared,
    "05 suspicious communication, unpaid": s05_suspicious_communication_unpaid,
    "06 unrecognised transaction": s06_unrecognised_transaction,
    "07 duplicate payment": s07_duplicate_payment,
    "08 multiple concerns": s08_multiple_concerns,
    "09 insufficient information": s09_insufficient_information,
    "10 standalone incident": s10_standalone_incident,
}
