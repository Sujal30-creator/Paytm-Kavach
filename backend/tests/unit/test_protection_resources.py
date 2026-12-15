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
        "rbi_awareness": "verified",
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
        lambda d: d["resources"][5].update(phone="14448"),  # a phone on a pending entry
        lambda d: d["resources"][6].update(url="https://www.npci.org.in/"),  # url on pending
        lambda d: d["resources"][4].update(url=None),  # a verified entry needs a url or phone
        lambda d: d["resources"][4].update(supported_by=[]),  # verified needs evidence
        lambda d: d["resources"][4].update(
            applies_to={"categories": [], "payment_statuses": [], "payment_methods": []}
        ),
        lambda d: d["resources"][4].update(verification="verified_excerpt"),  # url only if verified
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


# ---- Task 15.2: the re-checked entries ---------------------------------------------------------

CUSTOMER_VISIBLE = {
    "cybercrime_portal",
    "sanchar_saathi_chakshu",
    "sanchar_saathi_trusted_contacts",
    "paytm_app_upi_complaint",
}
OFFICIAL_HOSTS = {
    "www.rbi.org.in",
    "rbi.org.in",
    "cms.rbi.org.in",
    "www.npci.org.in",
    "sancharsaathi.gov.in",
    "www.cybercrime.gov.in",
    "paytm.com",
}


def test_no_registry_url_points_outside_the_reviewed_official_hosts():
    from urllib.parse import urlparse

    for entry in get_registry().resources:
        urls = [entry.url, entry.source_url, *[c.source_url for c in entry.supported_by]]
        for url in filter(None, urls):
            assert urlparse(url).hostname in OFFICIAL_HOSTS, (entry.id, url)


def test_rbi_awareness_is_verified_from_the_booklet_but_not_a_complaint_channel():
    entry = get_registry().entry("rbi_awareness")
    assert entry.verification == "verified"
    assert entry.url == entry.source_url
    assert entry.url.endswith("English%20BEAWARE.pdf") and "rbi.org.in" in entry.url
    assert entry.phone is None
    assert len(entry.supported_by) >= 4
    assert all(c.source_url == entry.url for c in entry.supported_by)
    assert "not a complaint channel" in entry.limitations.en
    assert "Kehta" not in entry.title.en  # the booklet is a different RBI publication
    assert "not_made" in {s.value for s in entry.applies_to.payment_statuses}


def test_rbi_cms_and_npci_stay_pending_and_hold_no_contact_detail():
    registry = get_registry()
    for resource_id in ("rbi_cms", "npci_upi_dispute"):
        entry = registry.entry(resource_id)
        assert entry.verification == "pending"
        assert entry.url is None and entry.phone is None
        assert entry.supported_by == []
        assert not entry.applies_to.categories
        assert registry.returnable(resource_id) is None
    assert "14448" not in {r.phone for r in registry.resources}


def test_the_superseded_liability_entry_stays_internal_and_makes_no_rule_claim():
    entry = get_registry().entry("rbi_liability_rules")
    assert entry.verification == "superseded" and entry.url is None and entry.phone is None
    assert get_registry().returnable("rbi_liability_rules") is None


def test_guidance_cites_only_the_four_customer_visible_resources():
    from app.services.incidents.guidance import get_guidance

    cited = {rid for action in get_guidance().actions for rid in action.resource_ids}
    assert cited == CUSTOMER_VISIBLE


def test_every_walkthrough_plan_returns_only_customer_visible_resources_in_both_languages():
    from tests.incident_scenarios import SCENARIOS

    for language in ("en", "hi"):
        for build in SCENARIOS.values():
            plan = build(language)
            assert {r.id for r in plan.resources} <= CUSTOMER_VISIBLE
            assert {rid for a in plan.actions for rid in a.resource_ids} <= CUSTOMER_VISIBLE
            assert plan == build(language)  # deterministic
