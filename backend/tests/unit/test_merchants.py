"""The synthetic merchant directory: the committed file, validation and exact matching."""

import copy
import json
from collections import Counter
from dataclasses import FrozenInstanceError

import pytest

from app.core.redaction import redact_text, synthetic_handles
from app.services.payments import merchants
from app.services.payments.merchants import DirectoryError, build_directory, load_directory
from tests.payment_helpers import FIXTURES


@pytest.fixture
def document():
    return json.loads(merchants.DIRECTORY_FILE.read_text("utf-8"))


def test_the_committed_directory_has_the_eight_approved_synthetic_merchants():
    directory = load_directory()
    assert directory.version == "1" and directory.synthetic is True
    assert len(directory.merchants) == 8
    assert Counter(m.category for m in directory.merchants) == {
        "electricity": 2,
        "broadband": 2,
        "gas": 1,
        "water": 1,
        "education": 1,
        "local_retail": 1,
    }
    assert all(m.synthetic_payment_handle.endswith("@kavachdemo") for m in directory.merchants)
    assert all(m.merchant_id.startswith("mch_") for m in directory.merchants)
    assert "not Paytm data" in directory.notice


def test_loaded_directory_is_immutable_and_cached():
    directory = load_directory()
    assert load_directory() is directory
    with pytest.raises(FrozenInstanceError):
        directory.merchants[0].display_name = "Changed"
    with pytest.raises(FrozenInstanceError):
        directory.version = "2"
    with pytest.raises(TypeError):
        directory._by_id["mch_new"] = directory.merchants[0]


def test_existing_fictional_organisations_are_reused():
    directory = load_directory()
    names = {m.display_name for m in directory.merchants}
    assert {
        "Sunrise Power Ltd",
        "उजाला विद्युत निगम",
        "Nilgiri Gas Services",
        "Greenfield Water Board",
        "Lakeview Academy",
        "Harbour Mobile",
    } <= names
    organisations = {
        f.extraction.claimed_organisation
        for f in FIXTURES.values()
        if f.extraction.claimed_organisation
    }
    unlisted = {o for o in organisations if directory.find_by_name(o) is None}
    assert unlisted == {"Metro Fitness Club"}  # the only fixture organisation outside the directory


# ---- one source of synthetic handles ------------------------------------------------------------


def test_directory_handles_are_kept_by_redaction_and_other_handles_are_still_masked():
    directory = load_directory()
    for merchant in directory.merchants:
        assert redact_text(f"pay {merchant.synthetic_payment_handle} today").count("***") == 0
        assert merchant.synthetic_payment_handle in synthetic_handles()
    assert "ra***@oksbi" in redact_text("send to rahul@oksbi")  # a real-looking handle is masked
    assert "su***@kavachdemo" in redact_text("send to sunrise.fake@kavachdemo")  # not in directory


def test_the_two_handle_sources_do_not_overlap_or_contradict():
    legacy = {
        h.lower()
        for h in json.loads(
            (merchants.DIRECTORY_FILE.parent / "synthetic_handles.json").read_text("utf-8")
        )["handles"]
    }
    directory = {m.synthetic_payment_handle.lower() for m in load_directory().merchants}
    assert not legacy & directory  # no handle is listed twice
    assert synthetic_handles() == frozenset(legacy | directory)
    assert {"kyc-update@upi", "demo.shop@upi"} <= synthetic_handles()  # Phase 1 entries unchanged


# ---- validation --------------------------------------------------------------------------------


def mutate(document, change):
    doc = copy.deepcopy(document)
    change(doc)
    return doc


BAD_DOCUMENTS = {
    "unsupported_version": lambda d: d.update(directory_version="2"),
    "not_labelled_synthetic": lambda d: d.update(synthetic=False),
    "missing_top_level_field": lambda d: d.pop("notice"),
    "unexpected_top_level_field": lambda d: d.update(extra="x"),
    "too_few_merchants": lambda d: d.update(merchants=d["merchants"][:5]),
    "too_many_merchants": lambda d: d.update(merchants=d["merchants"] * 2),
    "merchants_not_a_list": lambda d: d.update(merchants={}),
    "duplicate_merchant_id": lambda d: d["merchants"][1].update(merchant_id="mch_sunrise_power"),
    "bad_merchant_id": lambda d: d["merchants"][0].update(merchant_id="sunrise"),
    "duplicate_handle": lambda d: d["merchants"][1].update(
        synthetic_payment_handle="SUNRISE.power@kavachdemo"
    ),
    "real_looking_handle": lambda d: d["merchants"][0].update(synthetic_payment_handle="a@okaxis"),
    "uppercase_handle": lambda d: d["merchants"][0].update(
        synthetic_payment_handle="Sunrise.Power@kavachdemo"
    ),
    "empty_display_name": lambda d: d["merchants"][0].update(display_name="  "),
    "empty_alias": lambda d: d["merchants"][0].update(aliases=["ok", ""]),
    "aliases_not_a_list": lambda d: d["merchants"][0].update(aliases="Sunrise"),
    "unknown_category": lambda d: d["merchants"][0].update(category="casino"),
    "missing_merchant_field": lambda d: d["merchants"][0].pop("category"),
    "unexpected_merchant_field": lambda d: d["merchants"][0].update(verified=True),
    "alias_collides_with_another_merchant": lambda d: d["merchants"][1]["aliases"].append(
        "SUNRISE   power ltd"
    ),
    "two_names_normalise_to_the_same_key": lambda d: d["merchants"][0]["aliases"].append(
        "sunrise  POWER"
    ),
    "alias_repeats_the_display_name": lambda d: d["merchants"][0]["aliases"].append(
        "sunrise power ltd"
    ),
}


@pytest.mark.parametrize("name", sorted(BAD_DOCUMENTS))
def test_invalid_directories_are_rejected_at_load_time(document, name):
    with pytest.raises(DirectoryError):
        build_directory(mutate(document, BAD_DOCUMENTS[name]))


@pytest.mark.parametrize("bad", [None, [], "text", 5])
def test_a_directory_that_is_not_an_object_is_rejected(bad):
    with pytest.raises(DirectoryError):
        build_directory(bad)


def test_a_valid_document_builds(document):
    assert len(build_directory(document).merchants) == 8


# ---- deterministic, exact matching ------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "merchant_id"),
    [
        ("Sunrise Power Ltd", "mch_sunrise_power"),
        ("  sunrise   POWER ltd ", "mch_sunrise_power"),  # case and spacing only
        ("Sunrise Power", "mch_sunrise_power"),  # alias
        ("उजाला विद्युत निगम", "mch_ujala_vidyut"),
        ("ujala vidyut nigam", "mch_ujala_vidyut"),
        ("Harbour", "mch_harbour_mobile"),
    ],
)
def test_names_and_aliases_match_exactly_after_normalisation(name, merchant_id):
    assert load_directory().find_by_name(name).merchant_id == merchant_id


@pytest.mark.parametrize(
    "name",
    [
        "Sunrise",
        "Sunrise Power Limited",
        "Sunrise Power Ltd.",
        "Sunrise Power Ltd Delhi",
        "Power",
        "Sunrise-Power",
        "Sunrize Power Ltd",
        "Greenfield",
        "उजाला",
        "",
        "   ",
    ],
)
def test_near_misses_substrings_and_fuzzy_variants_never_match(name):
    assert load_directory().find_by_name(name) is None


@pytest.mark.parametrize(
    ("handle", "merchant_id"),
    [
        ("sunrise.power@kavachdemo", "mch_sunrise_power"),
        ("  Sunrise.Power@KavachDemo ", "mch_sunrise_power"),
        ("corner.kirana@kavachdemo", "mch_corner_kirana"),
    ],
)
def test_handles_match_exactly_ignoring_case_and_outer_spaces(handle, merchant_id):
    assert load_directory().find_by_handle(handle).merchant_id == merchant_id


@pytest.mark.parametrize(
    "handle",
    [
        "sunrise.power@kavachdemo.in",
        "sunrise@kavachdemo",
        "sunrise.power",
        "sunrise.pow*r@kavachdemo",
        "su***@kavachdemo",
        "unknown@kavachdemo",
        "sunrise.power@upi",
        "",
    ],
)
def test_handles_never_match_by_prefix_fragment_or_domain(handle):
    assert load_directory().find_by_handle(handle) is None


def test_lookup_by_id_and_unknown_ids():
    directory = load_directory()
    assert directory.get("mch_nilgiri_gas").category == "gas"
    assert directory.get("mch_missing") is None and directory.get("") is None
