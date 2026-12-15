from datetime import timedelta

import pytest

from app.core.errors import AppError
from app.repositories.incidents import MAX_REVISION, MAX_TIMELINE_EVENTS
from app.schemas.incident import IncidentStatus as S
from app.schemas.incident import TimelineCode
from app.services.incidents import lifecycle
from tests.incident_repository_contract import make_incident
from tests.repository_contract import T0

ALL = list(S)
ALLOWED = {
    "update_facts": {S.GUIDANCE_AVAILABLE, S.DRAFT_PREPARED, S.CUSTOMER_REVIEWED},
    "draft": {
        S.GUIDANCE_AVAILABLE,
        S.DRAFT_PREPARED,
        S.CUSTOMER_REVIEWED,
        S.CUSTOMER_REPORTED_EXTERNAL_SUBMISSION,
    },
    "mark_reviewed": {S.DRAFT_PREPARED},
    "report_external_submission": {S.GUIDANCE_AVAILABLE, S.DRAFT_PREPARED, S.CUSTOMER_REVIEWED},
    "close": {
        S.GUIDANCE_AVAILABLE,
        S.DRAFT_PREPARED,
        S.CUSTOMER_REVIEWED,
        S.CUSTOMER_REPORTED_EXTERNAL_SUBMISSION,
    },
}


@pytest.mark.parametrize("action", sorted(ALLOWED))
@pytest.mark.parametrize("status", ALL)
def test_the_transition_table(action, status):
    record = make_incident(status=status)
    if status is S.CLOSED_BY_CUSTOMER:
        with pytest.raises(AppError) as closed:
            lifecycle.check_action(action, record)
        assert closed.value.code == "incident_closed"
    elif status in ALLOWED[action]:
        lifecycle.check_action(action, record)
    else:
        with pytest.raises(AppError) as invalid:
            lifecycle.check_action(action, record)
        assert invalid.value.code == "invalid_transition"


def test_the_revision_cap_stops_edits_but_not_closing():
    at_cap = make_incident(revision=MAX_REVISION - 1)
    for action in ("update_facts", "draft", "report_external_submission"):
        with pytest.raises(AppError) as capped:
            lifecycle.check_action(action, at_cap)
        assert capped.value.details == {"reason": "revision_limit_reached"}
    lifecycle.check_action("close", at_cap)


def test_a_draft_must_exist_and_be_current_to_be_reviewed():
    with pytest.raises(AppError, match="invalid_transition"):
        lifecycle.check_reviewable(make_incident())
    draft = _draft()
    lifecycle.check_reviewable(make_incident(draft=draft))
    with pytest.raises(AppError):
        lifecycle.check_reviewable(make_incident(draft=draft, draft_stale=True))


def _draft():
    from tests.draft_helpers import incorrect_amount, template_draft

    return template_draft(incorrect_amount())


def test_an_externally_reported_incident_keeps_its_status_after_a_new_draft():
    assert lifecycle.status_after_draft(S.CUSTOMER_REPORTED_EXTERNAL_SUBMISSION) is (
        S.CUSTOMER_REPORTED_EXTERNAL_SUBMISSION
    )
    for status in (S.GUIDANCE_AVAILABLE, S.DRAFT_PREPARED, S.CUSTOMER_REVIEWED):
        assert lifecycle.status_after_draft(status) is S.DRAFT_PREPARED


def test_events_take_their_time_from_the_caller_and_cannot_claim_an_outcome():
    event = lifecycle.event(TimelineCode.INCIDENT_CLOSED, T0, "customer")
    assert event.at == T0
    assert {c.value for c in TimelineCode} == {
        "incident_created",
        "facts_updated",
        "draft_generated",
        "draft_reviewed",
        "external_submission_reported",
        "incident_closed",
    }  # no acknowledgement, investigation, refund or resolution event exists


def test_the_timeline_is_bounded_and_keeps_the_first_and_newest_events():
    timeline = [lifecycle.event(TimelineCode.INCIDENT_CREATED, T0, "customer")]
    for minute in range(1, MAX_TIMELINE_EVENTS + 20):
        timeline = lifecycle.appended(
            timeline,
            lifecycle.event(TimelineCode.FACTS_UPDATED, T0 + timedelta(minutes=minute), "customer"),
        )
    assert len(timeline) == MAX_TIMELINE_EVENTS
    assert timeline[0].code is TimelineCode.INCIDENT_CREATED
    assert timeline[-1].at == T0 + timedelta(minutes=MAX_TIMELINE_EVENTS + 19)
