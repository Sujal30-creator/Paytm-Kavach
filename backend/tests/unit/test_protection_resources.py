import copy
import json

import pytest

from app.schemas.incident import IncidentCategory, Language, PaymentMethod, PaymentStatus
from app.services.incidents.resources import (
    RESOURCES_FILE,
    RegistryError,
    applies,
    get_registry,
    load_registry,
    resource_view,
)


def raw():
    return json.loads(RESOURCES_FILE.read_text(encoding="utf-8"))


def test_the_shipped_registry_loads_and_has_the_expected_statuses():
    registry = get_registry()
    status = {r.id: r.verification.value for r in registry.resources}
    assert status == {
        "cybercrime_portal": "verified",
        "sanchar_saathi_chakshu": "verified",
        "sanchar_saathi_trusted_contacts": "verified",
        "paytm_app_upi_complaint": "verified",
        "rbi_awareness": "verified_excerpt",
        "rbi_cms": "pending",
        "npci_upi_dispute": "pending",
        "rbi_liability_rules": "superseded",
    }


def test_only_verified_entries_are_returnable():
    registry = get_registry()
    for entry in registry.resources:
        assert (registry.returnable(entry.id) is not None) == (entry.verification == "verified")
    assert registry.returnable("does_not_exist") is None


def test_unverified_entries_carry_no_phone_or_url():
    for entry in get_registry().resources:
        if entry.verification != "verified":
            assert entry.phone is None and entry.url is None


def test_every_verified_entry_maps_claims_to_https_sources():
    for entry in get_registry().resources:
        if entry.verification == "verified":
            assert entry.supported_by
            assert entry.source_url.startswith("https://")
            assert all(c.source_url.startswith("https://") for c in entry.supported_by)


def test_the_only_phone_is_the_cybercrime_helpline():
    phones = {r.id: r.phone for r in get_registry().resources if r.phone}
    assert phones == {"cybercrime_portal": "1930"}


def test_chakshu_is_not_presented_as_a_loss_complaint_channel():
    entry = get_registry().entry("sanchar_saathi_chakshu")
    assert "financial loss" in entry.limitations.en
    assert entry.phone is None
    assert not (set(entry.applies_to.payment_statuses) == {"made_by_customer"})


def test_cybercrime_portal_is_scoped_to_loss_not_payment_mistakes():
    entry = get_registry().entry("cybercrime_portal")
    categories = {c.value for c in entry.applies_to.categories}
    assert not categories & {"incorrect_amount", "incorrect_recipient", "duplicate_payment"}
    assert "not_made" not in {s.value for s in entry.applies_to.payment_statuses}


def test_scope_matching():
    entry = get_registry().entry("paytm_app_upi_complaint")
    made = PaymentStatus.MADE_BY_CUSTOMER
    assert applies(entry, [IncidentCategory.INCORRECT_AMOUNT], made, PaymentMethod.UPI)
    assert not applies(entry, [IncidentCategory.INCORRECT_AMOUNT], made, PaymentMethod.CARD)
    assert not applies(
        entry, [IncidentCategory.INCORRECT_AMOUNT], PaymentStatus.NOT_MADE, PaymentMethod.UPI
    )
    assert not applies(entry, [IncidentCategory.IMPERSONATION], made, PaymentMethod.UPI)


def test_resource_view_is_localised():
    entry = get_registry().entry("cybercrime_portal")
    assert resource_view(entry, Language.EN).title == entry.title.en
    assert resource_view(entry, Language.HI).title == entry.title.hi
    assert resource_view(entry, Language.HI).verification == "verified"


@pytest.mark.parametrize(
    "mutate",
    [
        lambda d: d["resources"][4].update(phone="14448"),  # phone on a verified_excerpt entry
        lambda d: d["resources"][5].update(url="https://cms.rbi.org.in/"),  # url on pending
        lambda d: d["resources"][0].update(supported_by=[]),
        lambda d: d["resources"][0].update(verification="mostly_verified"),
        lambda d: d["resources"][0].update(phone="1930 ext"),
        lambda d: d["resources"][0].update(url="http://www.cybercrime.gov.in/"),
        lambda d: d["resources"][0].pop("source_url"),
        lambda d: d["resources"][0].update(url=None, phone=None),
        lambda d: d["resources"].append(copy.deepcopy(d["resources"][0])),
        lambda d: d["resources"][0].update(unexpected=1),
    ],
)
def test_the_loader_fails_fast_on_unsafe_entries(mutate):
    data = raw()
    mutate(data)
    with pytest.raises(RegistryError):
        load_registry(data)


def test_no_zero_liability_or_refund_promises_in_the_registry():
    text = RESOURCES_FILE.read_text(encoding="utf-8").lower()
    for phrase in ("zero liability", "full refund", "guaranteed", "will be refunded"):
        assert phrase not in text
