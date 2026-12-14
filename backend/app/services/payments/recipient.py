"""Recipient classification and comparison. Pure, deterministic and independent of any model.

The expected recipient comes only from the stored analysis (``claimed_recipient`` and
``claimed_organisation``). The proposed recipient comes from the request. Trusted merchant data
(ids, display names, categories) is always resolved from the server's own directory. A name or id
sent by the client never establishes identity: ``RecipientInput`` accepts at most one of
``merchant_id``, ``handle`` and ``display_name``, so contradictory fields cannot be sent.

Nothing is ever reconstructed. A masked handle (the Phase 1 form ``ab***@domain``) is only reported
as masked, and visible fragments are never used to guess the full handle. An exact identifier match
with a directory entry is reported as "matches a synthetic demo directory entry", never as verified.

Strong mismatch requires two explicit identifiers that both resolve in the synthetic directory. A
conflict that rests on a display name is review level. Anything that cannot be resolved is
``unknown`` or ``not_comparable``, never a mismatch and never a match.
"""

from dataclasses import dataclass
from enum import StrEnum

from app.schemas.analysis import AmbiguityIndicator, AnalysisResult
from app.schemas.payment import RecipientInput, RecipientStatus, RecipientSummary, RecipientView
from app.services.payments.merchants import Merchant, MerchantDirectory, load_directory


class UnknownMerchant(ValueError):
    """A ``merchant_id`` that is not in the directory. The API reports it as a validation error."""


class PartyKind(StrEnum):
    MISSING = "missing"
    MASKED = "masked"
    AMBIGUOUS = "ambiguous"
    MERCHANT = "merchant"
    UNLISTED_HANDLE = "unlisted_handle"
    UNLISTED_NAME = "unlisted_name"


class Via(StrEnum):
    ID = "id"
    HANDLE = "handle"
    NAME = "name"


@dataclass(frozen=True)
class Party:
    kind: PartyKind
    merchant: Merchant | None = None
    via: Via | None = None
    handle: str | None = None  # normalised, only for an unlisted handle, never stored or shown
    display_name: str | None = None  # only for an unlisted name read from the stored analysis


MISSING = Party(PartyKind.MISSING)


def _names(result: AnalysisResult) -> tuple[list[str], bool]:
    """(names to try in order, whether any came from the claimed recipient rather than the org)."""
    recipient = result.claimed_recipient
    from_recipient = bool(recipient and recipient.name and recipient.name.strip())
    names = []
    if from_recipient:
        names.append(recipient.name.strip())  # type: ignore[union-attr]
    if result.claimed_organisation and result.claimed_organisation.strip():
        names.append(result.claimed_organisation.strip())
    return names, from_recipient


def classify_expected(result: AnalysisResult, directory: MerchantDirectory | None = None) -> Party:
    """Classify the recipient the stored analysis points to."""
    directory = directory or load_directory()
    indicators = set(result.ambiguity_indicators)
    recipient = result.claimed_recipient
    handle = (recipient.handle or "").strip() if recipient else ""
    names, from_recipient = _names(result)
    matched = {m for m in (directory.find_by_name(n) for n in names) if m is not None}

    if handle:
        if "*" in handle:
            return Party(PartyKind.MASKED)
        merchant = directory.find_by_handle(handle)
        if AmbiguityIndicator.RECIPIENT_UNCLEAR in indicators:
            return Party(PartyKind.AMBIGUOUS)
        if merchant is None:
            return Party(PartyKind.UNLISTED_HANDLE, handle=handle.lower())
        if matched - {merchant}:  # the stored name points to a different merchant than the handle
            return Party(PartyKind.AMBIGUOUS)
        return Party(PartyKind.MERCHANT, merchant=merchant, via=Via.HANDLE)

    if not names:
        return MISSING
    if from_recipient and AmbiguityIndicator.RECIPIENT_UNCLEAR in indicators:
        return Party(PartyKind.AMBIGUOUS)
    if not from_recipient and AmbiguityIndicator.ORGANISATION_UNCLEAR in indicators:
        return Party(PartyKind.AMBIGUOUS)
    if len(matched) > 1:
        return Party(PartyKind.AMBIGUOUS)
    if len(matched) == 1:
        return Party(PartyKind.MERCHANT, merchant=next(iter(matched)), via=Via.NAME)
    return Party(PartyKind.UNLISTED_NAME, display_name=names[0])


def classify_proposed(
    recipient: RecipientInput | None, directory: MerchantDirectory | None = None
) -> Party:
    """Classify the payee the customer chose. Raises ``UnknownMerchant`` for an unknown id."""
    directory = directory or load_directory()
    if recipient is None:
        return MISSING
    if recipient.merchant_id is not None:
        merchant = directory.get(recipient.merchant_id)
        if merchant is None:
            raise UnknownMerchant("merchant_id is not in the directory")
        return Party(PartyKind.MERCHANT, merchant=merchant, via=Via.ID)
    if recipient.handle is not None:
        handle = recipient.handle.strip()
        if not handle:
            return MISSING
        if "*" in handle:
            return Party(PartyKind.MASKED)
        merchant = directory.find_by_handle(handle)
        if merchant is not None:
            return Party(PartyKind.MERCHANT, merchant=merchant, via=Via.HANDLE)
        return Party(PartyKind.UNLISTED_HANDLE, handle=handle.lower())
    if recipient.display_name is not None:
        merchant = directory.find_by_name(recipient.display_name)
        if merchant is not None:
            return Party(PartyKind.MERCHANT, merchant=merchant, via=Via.NAME)
        return Party(PartyKind.UNLISTED_NAME)
    return MISSING


def _summary(party: Party) -> RecipientSummary | None:
    """What the response may show: directory data, or the name already stored in the analysis.
    A typed handle is never echoed."""
    if party.kind is PartyKind.MISSING:
        return None
    if party.kind is PartyKind.MERCHANT:
        assert party.merchant is not None
        return RecipientSummary(
            kind="merchant",
            merchant_id=party.merchant.merchant_id,
            display_name=party.merchant.display_name,
        )
    if party.kind is PartyKind.MASKED:
        return RecipientSummary(kind="masked")
    if party.kind is PartyKind.AMBIGUOUS:
        return RecipientSummary(kind="ambiguous")
    return RecipientSummary(kind="unlisted", display_name=party.display_name)


def _is_explicit(party: Party) -> bool:
    """An identifier (id or handle) that resolved in the directory, as opposed to a name."""
    return party.kind is PartyKind.MERCHANT and party.via in (Via.ID, Via.HANDLE)


def _view(status: RecipientStatus, reason: str, expected: Party, proposed: Party) -> RecipientView:
    return RecipientView(
        status=status, reason=reason, expected=_summary(expected), proposed=_summary(proposed)
    )


def compare_parties(expected: Party, proposed: Party) -> RecipientView:
    """The decision table of design section 9. First matching row wins."""
    not_comparable = RecipientStatus.NOT_COMPARABLE
    for party, kind, reason in (
        (expected, PartyKind.MISSING, "expected_missing"),
        (expected, PartyKind.MASKED, "expected_masked"),
        (expected, PartyKind.AMBIGUOUS, "expected_ambiguous"),
        (proposed, PartyKind.MISSING, "proposed_missing"),
        (proposed, PartyKind.MASKED, "proposed_masked"),
        (proposed, PartyKind.AMBIGUOUS, "proposed_ambiguous"),
    ):
        if party.kind is kind:
            return _view(not_comparable, reason, expected, proposed)

    if expected.kind is PartyKind.MERCHANT:
        assert expected.merchant is not None
        if proposed.kind is PartyKind.MERCHANT:
            assert proposed.merchant is not None
            same = proposed.merchant == expected.merchant
            if _is_explicit(expected) and _is_explicit(proposed):
                if same:
                    return _view(
                        RecipientStatus.IDENTIFIER_MATCH,
                        "directory_identifier_match",
                        expected,
                        proposed,
                    )
                return _view(RecipientStatus.MISMATCH, "identifier_conflict", expected, proposed)
            if same:  # at least one side is only a display name
                return _view(RecipientStatus.NAME_ONLY_MATCH, "name_only_match", expected, proposed)
            return _view(RecipientStatus.MISMATCH, "name_conflict", expected, proposed)
        return _view(RecipientStatus.UNKNOWN, "proposed_unlisted", expected, proposed)

    # The stored analysis names a recipient the directory does not know.
    if (
        expected.kind is PartyKind.UNLISTED_HANDLE
        and proposed.kind is PartyKind.UNLISTED_HANDLE
        and expected.handle == proposed.handle
    ):
        return _view(RecipientStatus.UNKNOWN, "unlisted_identifier_match", expected, proposed)
    return _view(RecipientStatus.UNKNOWN, "expected_unlisted", expected, proposed)


def compare_recipient(
    result: AnalysisResult,
    proposed: RecipientInput | None,
    directory: MerchantDirectory | None = None,
) -> RecipientView:
    """Classify both sides and compare them. The one call the service will make."""
    directory = directory or load_directory()
    return compare_parties(
        classify_expected(result, directory), classify_proposed(proposed, directory)
    )
