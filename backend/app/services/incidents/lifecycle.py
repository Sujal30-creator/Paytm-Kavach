"""Incident lifecycle: which action is allowed from which status, and the trusted timeline.

Pure. No repository, no clock of its own (the service passes the injected clock's time), and no
client-supplied timestamp ever enters the timeline. A closed incident stays readable until it
expires but rejects every mutation (``incident_closed``). Nothing here invents an acknowledgement,
a bank investigation, a verified submission, a refund or a resolution: the only external event is
``external_submission_reported``, which records what the customer said.

Transitions (action: allowed from -> result):

* update_facts: guidance_available, draft_prepared, customer_reviewed -> guidance_available when
  the draft became stale or none exists, otherwise the status is unchanged.
* draft (template or ai): guidance_available, draft_prepared, customer_reviewed and
  customer_reported_external_submission -> draft_prepared (an externally reported incident keeps
  its status).
* mark_reviewed: draft_prepared with a current (not stale) draft -> customer_reviewed.
* report_external_submission: guidance_available, draft_prepared, customer_reviewed ->
  customer_reported_external_submission.
* close: any status except closed_by_customer -> closed_by_customer.
"""

from datetime import datetime
from typing import Literal

from app.core.errors import AppError
from app.repositories.incidents import MAX_REVISION, MAX_TIMELINE_EVENTS, IncidentRecord
from app.schemas.incident import (
    DraftMode,
    IncidentStatus,
    TimelineCode,
    TimelineEvent,
)

S = IncidentStatus

ALLOWED_FROM: dict[str, frozenset[IncidentStatus]] = {
    "update_facts": frozenset({S.GUIDANCE_AVAILABLE, S.DRAFT_PREPARED, S.CUSTOMER_REVIEWED}),
    "draft": frozenset(
        {
            S.GUIDANCE_AVAILABLE,
            S.DRAFT_PREPARED,
            S.CUSTOMER_REVIEWED,
            S.CUSTOMER_REPORTED_EXTERNAL_SUBMISSION,
        }
    ),
    "mark_reviewed": frozenset({S.DRAFT_PREPARED}),
    "report_external_submission": frozenset(
        {S.GUIDANCE_AVAILABLE, S.DRAFT_PREPARED, S.CUSTOMER_REVIEWED}
    ),
    "close": frozenset(
        {
            S.GUIDANCE_AVAILABLE,
            S.DRAFT_PREPARED,
            S.CUSTOMER_REVIEWED,
            S.CUSTOMER_REPORTED_EXTERNAL_SUBMISSION,
        }
    ),
}

EXTERNAL_SUBMISSION_NOTE = {
    "en": "You told Kavach that you submitted this elsewhere. Kavach has not verified it.",
    "hi": "आपने Kavach को बताया कि आपने इसे कहीं और भेजा है। Kavach ने इसकी पुष्टि नहीं की है।",
}


def invalid_transition(reason: str) -> AppError:
    return AppError("invalid_transition", details={"reason": reason})


def check_action(action: str, record: IncidentRecord) -> None:
    """Raise ``incident_closed`` for a closed incident and ``invalid_transition`` otherwise."""
    if record.status is S.CLOSED_BY_CUSTOMER:
        raise AppError("incident_closed")
    if record.status not in ALLOWED_FROM[action]:
        raise invalid_transition(f"{action}_not_allowed_from_{record.status.value}")
    if action != "close" and record.revision >= MAX_REVISION - 1:
        raise invalid_transition("revision_limit_reached")


def check_reviewable(record: IncidentRecord) -> None:
    """A draft may be marked reviewed only if there is one and it is current."""
    if record.draft is None:
        raise invalid_transition("no_draft_to_review")
    if record.draft_stale:
        raise invalid_transition("draft_is_stale")


def status_after_draft(status: IncidentStatus) -> IncidentStatus:
    if status is S.CUSTOMER_REPORTED_EXTERNAL_SUBMISSION:
        return status
    return S.DRAFT_PREPARED


def event(
    code: TimelineCode,
    now: datetime,
    actor: Literal["system", "customer"],
    *,
    channel: str | None = None,
    mode: DraftMode | None = None,
) -> TimelineEvent:
    return TimelineEvent(code=code, at=now, actor=actor, channel=channel, mode=mode)


def appended(timeline: list[TimelineEvent], new: TimelineEvent) -> list[TimelineEvent]:
    """The timeline with one more event. Bounded: the oldest middle event is dropped, never the
    creation event or the newest one."""
    result = [*timeline, new]
    if len(result) > MAX_TIMELINE_EVENTS:
        del result[1]
    return result
