"""The twelve offline walkthroughs of Milestone 3.2. Real pure logic, no AI, no database."""

import ast
import re
import subprocess
import sys
from pathlib import Path

import pytest

from app.schemas.incident import IncidentCategory as C
from tests import incident_scenarios as sc

BACKEND = Path(__file__).resolve().parents[2]


def codes(p):
    return [a.code for a in p.actions]


def additional(p):
    return {c.category for c in p.classification.additional_concerns}


def test_01_payment_prevented_gets_a_preventive_plan_with_no_loss_or_fraud_class():
    p = sc.s01_payment_prevented()
    assert p.situation.key == "not_made_with_proposal"
    assert "₹4,999" in p.situation.summary and "₹499" in p.situation.summary
    assert p.classification.concerns == [] and p.classification.primary_category is C.OTHER
    assert {"do_not_pay_until_checked", "recheck_amount_and_payee"} <= set(codes(p))
    assert "report_cyber_fraud" not in codes(p) and p.resources == []
    assert p.discrepancy is None
    assert "prepare_complaint_draft" not in [s.value for s in p.next_steps]
    assert "amount_mismatch" in [o.code for o in p.classification.observations]


def test_02_incorrect_amount_paid_reports_the_difference_without_promising_recovery():
    p = sc.s02_incorrect_amount_paid()
    assert p.classification.primary_category is C.INCORRECT_AMOUNT
    assert (str(p.discrepancy.difference), p.discrepancy.direction) == ("4500.00", "over")
    assert "₹4,500" in p.situation.summary
    assert "cannot say whether any money will be returned" in p.situation.summary
    assert "report_cyber_fraud" not in codes(p)
    assert "raise_upi_complaint_in_app" in codes(p)
    assert "prepare_complaint_draft" in [s.value for s in p.next_steps]


def test_03_wrong_recipient_invents_no_identity():
    p = sc.s03_wrong_recipient()
    assert p.classification.primary_category is C.INCORRECT_RECIPIENT
    text = " ".join([p.situation.headline, p.situation.summary, *(a.text for a in p.actions)])
    assert "@" not in text and "recipient" not in p.situation.summary.lower()
    assert "report_cyber_fraud" not in codes(p)
    assert p.discrepancy is None


def test_04_sensitive_information_gets_protective_guidance_and_asks_for_no_secret():
    p = sc.s04_sensitive_info_shared()
    assert p.classification.primary_category is C.SENSITIVE_INFORMATION_SHARED
    assert {"reset_credentials_officially", "replace_card", "watch_account_alerts"} <= set(codes(p))
    assert p.situation.note and "never asks" in p.situation.note
    assert "prepare_complaint_draft" not in [s.value for s in p.next_steps]
    asks = re.compile(r"\b(enter|send|type|tell us) (your )?(otp|pin|cvv|password)", re.I)
    assert not any(asks.search(a.text) for a in p.actions)


def test_05_suspicious_communication_unpaid_has_no_loss_and_only_verified_resources():
    p = sc.s05_suspicious_communication_unpaid()
    assert p.classification.primary_category is C.SUSPICIOUS_PAYMENT_REQUEST
    assert "report_cyber_fraud" not in codes(p) and "do_not_send_more_money" not in codes(p)
    assert [r.id for r in p.resources] == ["sanchar_saathi_chakshu"]
    assert all(r.verification == "verified" for r in p.resources)
    assert "not for reporting a loss of money" in next(
        a.text for a in p.actions if a.code == "report_suspicious_message"
    )


def test_06_unrecognised_transaction_does_not_need_the_customer_to_have_initiated_it():
    p = sc.s06_unrecognised_transaction()
    assert p.classification.primary_category is C.UNAUTHORISED_TRANSACTION
    assert p.situation.key == "made_without_customer_authorisation_amount"
    assert {"report_cyber_fraud", "contact_provider_now"} <= set(codes(p))
    assert p.discrepancy is None  # no intended amount is asked for or invented


def test_07_duplicate_payment_invents_no_amount_or_refund():
    p = sc.s07_duplicate_payment()
    assert p.classification.primary_category is C.DUPLICATE_PAYMENT
    assert "₹" not in p.situation.summary
    assert "reported_amount" in [n.value for n in p.needs_more_information]
    assert "refund" not in " ".join(a.text for a in p.actions if a.basis == "general_practice")
    assert "report_cyber_fraud" not in codes(p)


def test_08_multiple_concerns_keep_a_primary_preserve_the_rest_and_deduplicate():
    p = sc.s08_multiple_concerns()
    assert p.classification.primary_category is C.SENSITIVE_INFORMATION_SHARED
    assert additional(p) == {C.UNAUTHORISED_TRANSACTION, C.SUSPICIOUS_PAYMENT_REQUEST}
    assert len(codes(p)) == len(set(codes(p)))
    assert {
        "reset_credentials_officially",
        "report_cyber_fraud",
        "report_suspicious_message",
        "raise_upi_complaint_in_app",
    } <= set(codes(p))
    immediate = [a.priority.value for a in p.actions]
    assert immediate == sorted(immediate, key=lambda v: v != "immediate")


def test_09_insufficient_information_asks_first_and_claims_nothing():
    p = sc.s09_insufficient_information()
    assert p.classification.other_reason == "insufficient_information"
    assert not p.classification.complete
    assert [n.value for n in p.needs_more_information] == [
        "payment_status",
        "sensitive_info_shared",
    ]
    assert codes(p) == ["provide_more_details"] and p.resources == []
    assert [s.value for s in p.next_steps] == ["provide_more_information", "create_incident"]


def test_10_a_standalone_incident_works_with_no_analysis_or_assessment():
    p = sc.s10_standalone_incident()
    assert not p.context.analysis_available and not p.context.assessment_available
    assert p.classification.primary_category is C.INCORRECT_RECIPIENT
    assert p.classification.primary_source == "customer_accepted_suggestion"
    assert codes(p)


@pytest.mark.parametrize("name", sorted(sc.SCENARIOS))
def test_11_hindi_repeats_each_scenario_with_the_same_structure_and_numbers(name):
    fn = sc.SCENARIOS[name]
    en, hi = fn("en"), fn("hi")
    assert codes(en) == codes(hi)
    assert [r.id for r in en.resources] == [r.id for r in hi.resources]
    assert en.classification == hi.classification
    assert en.discrepancy == hi.discrepancy
    assert en.situation.key == hi.situation.key
    assert [n.value for n in en.next_steps] == [n.value for n in hi.next_steps]
    assert [x.code for x in en.limitations] == [x.code for x in hi.limitations]
    assert re.findall(r"₹[\d,]+(?:\.\d\d)?", en.situation.summary) == re.findall(
        r"₹[\d,]+(?:\.\d\d)?", hi.situation.summary
    )
    assert hi.meta.translation_note and not en.meta.translation_note
    assert re.search(r"[\u0900-\u097F]", hi.situation.headline)


_NO_AI_SCRIPT = """
import sys
class Block:
    def find_spec(self, name, path=None, target=None):
        if name == "app.ai" or name.startswith("app.ai.") or name.split(".")[0] in (
            "google", "openai", "fastapi", "sqlalchemy", "asyncpg", "httpx"
        ):
            raise ImportError("blocked: " + name)
sys.meta_path.insert(0, Block())
sys.path.insert(0, ".")
from app.schemas.incident import CustomerFacts, Language
from app.services.incidents.facts import build_context
from app.services.incidents.plan import build_plan
facts = CustomerFacts(
    payment_status="made_without_customer_authorisation",
    sensitive_info_shared="yes",
    reported_problems=["unrecognised_transaction", "suspicious_request"],
)
for language in (Language.EN, Language.HI):
    p = build_plan(facts, build_context(None, None), language)
    assert p.actions and p.meta.ai_used is False
print("ok")
"""


def test_12_the_plan_needs_no_ai_provider_and_imports_no_ai_framework_or_database_code():
    done = subprocess.run(
        [sys.executable, "-c", _NO_AI_SCRIPT],
        cwd=BACKEND,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert done.returncode == 0, done.stderr[-800:]
    assert done.stdout.strip() == "ok"


def test_incident_modules_import_no_ai_web_or_database_code():
    banned = ("app.ai", "fastapi", "sqlalchemy", "asyncpg", "httpx", "google", "openai", "app.db")
    files = [
        *(BACKEND / "app/services/incidents").glob("*.py"),
        BACKEND / "app/schemas/incident.py",
    ]
    assert len(files) >= 7
    for path in files:
        for node in ast.walk(ast.parse(path.read_text("utf-8"))):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module]
            for name in names:
                assert not name.startswith(banned), (path.name, name)
