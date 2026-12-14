"""Recipient classification and the comparison decision table (design section 9)."""

import json

import pytest

from app.schemas.payment import RecipientInput, RecipientStatus, SignalCode, SignalSeverity
from app.services.payments.assess import recipient_signal
from app.services.payments.merchants import load_directory
from app.services.payments.recipient import (
    MISSING,
    Party,
    PartyKind,
    UnknownMerchant,
    Via,
    classify_expected,
    classify_proposed,
    compare_parties,
    compare_recipient,
)
from tests.payment_helpers import make_result, mock_image, mock_text

DIR = load_directory()
SUNRISE, UJALA, GAS, WATER = (
    DIR.get(m)
    for m in ("mch_sunrise_power", "mch_ujala_vidyut", "mch_nilgiri_gas", "mch_greenfield_water")
)


def party(kind, merchant=None, via=None, handle=None, name=None):
    return Party(kind, merchant=merchant, via=via, handle=handle, display_name=name)


def by_handle(m):
    return party(PartyKind.MERCHANT, m, Via.HANDLE)  # noqa: E704


def by_id(m):
    return party(PartyKind.MERCHANT, m, Via.ID)  # noqa: E704


def by_name(m):
    return party(PartyKind.MERCHANT, m, Via.NAME)  # noqa: E704


# ---- classifying the expected recipient from the stored analysis --------------------------------


def expected(**kw):
    return classify_expected(make_result(**kw), DIR)


def test_an_explicit_directory_handle_is_a_merchant_by_handle():
    p = expected(claimed_recipient={"handle": "sunrise.power@kavachdemo"})
    assert (p.kind, p.merchant, p.via) == (PartyKind.MERCHANT, SUNRISE, Via.HANDLE)


def test_a_masked_handle_is_only_reported_as_masked_and_never_reconstructed():
    p = expected(claimed_recipient={"handle": "su***@kavachdemo"})
    assert p.kind is PartyKind.MASKED and p.merchant is None and p.handle is None
    # Even though the visible part looks like a directory handle, nothing is inferred from it.
    assert DIR.find_by_handle("su***@kavachdemo") is None


@pytest.mark.parametrize(
    ("kwargs", "kind"),
    [
        ({"claimed_recipient": {"handle": "someone@upi"}}, PartyKind.UNLISTED_HANDLE),
        (
            {
                "claimed_recipient": {"handle": "sunrise.power@kavachdemo"},
                "ambiguity_indicators": ["recipient_unclear"],
            },
            PartyKind.AMBIGUOUS,
        ),
        (
            {
                "claimed_recipient": {"handle": "sunrise.power@kavachdemo"},
                "claimed_organisation": "Greenfield Water Board",
            },
            PartyKind.AMBIGUOUS,
        ),  # handle vs name
        ({"claimed_organisation": "Sunrise Power Ltd"}, PartyKind.MERCHANT),
        (
            {
                "claimed_organisation": "Sunrise Power Ltd",
                "ambiguity_indicators": ["organisation_unclear"],
            },
            PartyKind.AMBIGUOUS,
        ),
        (
            {
                "claimed_organisation": "Sunrise Power Ltd",
                "ambiguity_indicators": ["recipient_unclear"],
            },
            PartyKind.MERCHANT,
        ),  # recipient_unclear concerns the payee, not the organisation
        (
            {
                "claimed_recipient": {"name": "Sunrise Power Ltd"},
                "ambiguity_indicators": ["recipient_unclear"],
            },
            PartyKind.AMBIGUOUS,
        ),
        (
            {"claimed_recipient": {"name": "Sunrise Power"}, "claimed_organisation": "Nilgiri Gas"},
            PartyKind.AMBIGUOUS,
        ),  # two names, two merchants: never pick the first
        ({"claimed_organisation": "Metro Fitness Club"}, PartyKind.UNLISTED_NAME),
        ({"claimed_organisation": "Sunrise"}, PartyKind.UNLISTED_NAME),  # substring is not a match
        ({}, PartyKind.MISSING),
        (
            {"claimed_organisation": "   ", "claimed_recipient": {"name": " ", "handle": " "}},
            PartyKind.MISSING,
        ),
    ],
)
def test_expected_recipient_classification(kwargs, kind):
    assert expected(**kwargs).kind is kind


def test_real_fixture_organisations_resolve_by_name_only():
    result = mock_image("hi_electricity_1200")[0]
    p = classify_expected(result, DIR)
    assert (p.kind, p.merchant.merchant_id, p.via) == (
        PartyKind.MERCHANT,
        "mch_ujala_vidyut",
        Via.NAME,
    )
    assert (
        classify_expected(mock_text("urgent_electricity_bill_499")[0], DIR).kind
        is PartyKind.MISSING
    )
    handle_party = classify_expected(mock_text("pay_electricity_499_pending")[0], DIR)
    assert (handle_party.merchant, handle_party.via) == (SUNRISE, Via.HANDLE)


# ---- classifying the proposed recipient --------------------------------------------------------


@pytest.mark.parametrize(
    ("recipient", "kind", "via"),
    [
        (None, PartyKind.MISSING, None),
        (RecipientInput(), PartyKind.MISSING, None),
        (RecipientInput(handle="  "), PartyKind.MISSING, None),
        (RecipientInput(merchant_id="mch_sunrise_power"), PartyKind.MERCHANT, Via.ID),
        (RecipientInput(handle="Sunrise.Power@kavachdemo"), PartyKind.MERCHANT, Via.HANDLE),
        (RecipientInput(handle="someone@upi"), PartyKind.UNLISTED_HANDLE, None),
        (RecipientInput(handle="su***@kavachdemo"), PartyKind.MASKED, None),
        (RecipientInput(display_name="sunrise power"), PartyKind.MERCHANT, Via.NAME),
        (RecipientInput(display_name="Sunrise Power Private"), PartyKind.UNLISTED_NAME, None),
    ],
)
def test_proposed_recipient_classification(recipient, kind, via):
    p = classify_proposed(recipient, DIR)
    assert (p.kind, p.via) == (kind, via)


def test_an_unknown_merchant_id_is_rejected_and_contradictory_fields_cannot_be_sent():
    with pytest.raises(UnknownMerchant):
        classify_proposed(RecipientInput(merchant_id="mch_made_up"), DIR)
    with pytest.raises(ValueError):  # the schema forbids a merchant id together with other details
        RecipientInput(merchant_id="mch_sunrise_power", display_name="Greenfield Water Board")
    with pytest.raises(ValueError):
        RecipientInput(merchant_id="mch_sunrise_power", handle="greenfield.water@kavachdemo")


def test_client_supplied_names_never_become_trusted_directory_data():
    # The display name comes from the directory, whatever the client typed.
    view = compare_recipient(
        make_result(claimed_organisation="Sunrise Power Ltd"),
        RecipientInput(display_name="  SUNRISE power  "),
        DIR,
    )
    assert view.proposed.display_name == "Sunrise Power Ltd"
    unlisted = compare_recipient(
        make_result(), RecipientInput(display_name="Verified Merchant"), DIR
    )
    assert unlisted.proposed.display_name is None  # an unlisted client name is not echoed or kept


# ---- the decision table ------------------------------------------------------------------------

TABLE = [
    # expected, proposed, status, reason, severity of the raised signal
    (MISSING, by_id(SUNRISE), "not_comparable", "expected_missing", "info"),
    (party(PartyKind.MASKED), by_id(SUNRISE), "not_comparable", "expected_masked", "info"),
    (party(PartyKind.AMBIGUOUS), by_id(SUNRISE), "not_comparable", "expected_ambiguous", "info"),
    (by_handle(SUNRISE), MISSING, "not_comparable", "proposed_missing", "info"),
    (by_handle(SUNRISE), party(PartyKind.MASKED), "not_comparable", "proposed_masked", "info"),
    (by_handle(SUNRISE), by_id(SUNRISE), "identifier_match", "directory_identifier_match", None),
    (
        by_handle(SUNRISE),
        by_handle(SUNRISE),
        "identifier_match",
        "directory_identifier_match",
        None,
    ),
    (by_handle(SUNRISE), by_id(WATER), "mismatch", "identifier_conflict", "strong"),
    (by_handle(SUNRISE), by_handle(GAS), "mismatch", "identifier_conflict", "strong"),
    (by_handle(SUNRISE), by_name(SUNRISE), "name_only_match", "name_only_match", "info"),
    (by_handle(SUNRISE), by_name(WATER), "mismatch", "name_conflict", "review"),
    (
        by_handle(SUNRISE),
        party(PartyKind.UNLISTED_HANDLE, handle="x@upi"),
        "unknown",
        "proposed_unlisted",
        "info",
    ),
    (by_handle(SUNRISE), party(PartyKind.UNLISTED_NAME), "unknown", "proposed_unlisted", "info"),
    (by_name(UJALA), by_id(UJALA), "name_only_match", "name_only_match", "info"),
    (by_name(UJALA), by_name(UJALA), "name_only_match", "name_only_match", "info"),
    (by_name(UJALA), by_id(SUNRISE), "mismatch", "name_conflict", "review"),
    (by_name(UJALA), by_name(SUNRISE), "mismatch", "name_conflict", "review"),
    (
        by_name(UJALA),
        party(PartyKind.UNLISTED_HANDLE, handle="x@upi"),
        "unknown",
        "proposed_unlisted",
        "info",
    ),
    (
        party(PartyKind.UNLISTED_HANDLE, handle="x@upi"),
        party(PartyKind.UNLISTED_HANDLE, handle="x@upi"),
        "unknown",
        "unlisted_identifier_match",
        "info",
    ),
    (
        party(PartyKind.UNLISTED_HANDLE, handle="x@upi"),
        party(PartyKind.UNLISTED_HANDLE, handle="y@upi"),
        "unknown",
        "expected_unlisted",
        "info",
    ),
    (
        party(PartyKind.UNLISTED_HANDLE, handle="x@upi"),
        by_id(SUNRISE),
        "unknown",
        "expected_unlisted",
        "info",
    ),
    (
        party(PartyKind.UNLISTED_NAME, name="Metro Fitness Club"),
        by_id(SUNRISE),
        "unknown",
        "expected_unlisted",
        "info",
    ),
]


@pytest.mark.parametrize(
    ("exp", "prop", "status", "reason", "severity"),
    TABLE,
    ids=[f"{r[3]}-{i}" for i, r in enumerate(TABLE)],
)
def test_decision_table(exp, prop, status, reason, severity):
    view = compare_parties(exp, prop)
    assert (view.status.value, view.reason) == (status, reason)
    signal = recipient_signal(view)  # not an eligible payment here, so incomplete results are info
    assert (signal.severity.value if signal else None) == severity


def test_only_two_resolved_explicit_identifiers_can_make_a_strong_mismatch():
    strong = [r for r in TABLE if r[4] == "strong"]
    assert len(strong) == 2 and all(r[0].via is Via.HANDLE and r[1].merchant for r in strong)
    # a display name on either side, an unlisted handle, or missing data are never strong
    for exp, prop, *_ in TABLE:
        explicit = exp.via in (Via.ID, Via.HANDLE) and prop.via in (Via.ID, Via.HANDLE)
        view = compare_parties(exp, prop)
        if view.status is RecipientStatus.MISMATCH and not explicit:
            assert view.reason == "name_conflict"


def test_an_identifier_match_is_never_called_verified():
    view = compare_parties(by_handle(SUNRISE), by_id(SUNRISE))
    assert "verif" not in json.dumps(view.model_dump(mode="json")).lower()
    assert recipient_signal(view) is None  # and it raises no signal: it is not a safety claim


def test_missing_and_masked_data_never_produce_a_mismatch_or_a_match():
    for exp in (MISSING, party(PartyKind.MASKED), party(PartyKind.AMBIGUOUS)):
        for prop in (by_id(SUNRISE), MISSING, party(PartyKind.MASKED)):
            assert compare_parties(exp, prop).status is RecipientStatus.NOT_COMPARABLE


def test_the_incomplete_comparison_signal_is_review_only_for_an_eligible_payment_with_a_payee():
    view = compare_parties(MISSING, by_id(SUNRISE))
    assert recipient_signal(view).severity is SignalSeverity.INFO
    assert recipient_signal(view, comparison_expected=True).severity is SignalSeverity.REVIEW
    nothing_proposed = compare_parties(by_handle(SUNRISE), MISSING)
    assert (
        recipient_signal(nothing_proposed, comparison_expected=True).severity is SignalSeverity.INFO
    )
    mismatch = compare_parties(by_handle(SUNRISE), by_id(WATER))
    assert recipient_signal(mismatch).severity is SignalSeverity.STRONG
    assert recipient_signal(mismatch).code is SignalCode.RECIPIENT_MISMATCH


def test_a_typed_handle_is_never_echoed_in_the_comparison():
    view = compare_recipient(make_result(), RecipientInput(handle="typed.secret@upi"), DIR)
    assert "typed.secret" not in json.dumps(view.model_dump(mode="json"))
    assert view.proposed.kind == "unlisted"


def test_comparison_is_deterministic_and_does_not_modify_the_analysis():
    result = mock_text("pay_gas_799_to_handle")[0]
    before = result.model_copy(deep=True)
    views = [
        compare_recipient(result, RecipientInput(merchant_id="mch_greenfield_water"), DIR)
        for _ in range(3)
    ]
    assert views[0] == views[1] == views[2] and result == before
