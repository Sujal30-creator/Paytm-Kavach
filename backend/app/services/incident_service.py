"""Incident service: plan, create, get, patch and draft.

Nothing here executes a payment, submits a complaint or contacts anyone. AI is called only by
``draft`` in mode ``ai``, never by plan, create, get or patch.

Concurrency and cost control for AI drafts:

* An *AI drafting operation* is reserved atomically in the repository (``reserve_ai_draft``)
  **before** the provider is called, after live admission control has accepted the request. The
  cap (``INCIDENT_MAX_AI_DRAFTS``, default 3) counts admitted operations. Provider retries inside
  one operation (the existing ``call_with_budget``) are not counted separately. A provider failure
  keeps the operation counted, except a misconfiguration where no provider ever ran. Template
  drafts never use the allowance. An ordinary edit never resets it.
* No transaction or lock is held while the provider runs. After the call the incident is
  re-read. If it was closed or expired, or its facts changed (the facts digest of the stored draft
  no longer matches), the new draft is discarded and a 409 is returned: it is never attached to
  other facts, it is never regenerated automatically and no second provider call is made.
* The repository write after the call is compare-and-swap on ``revision``. A conflict re-reads and
  rechecks. It never calls the provider again.
"""

import secrets
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from typing import TypeVar
from uuid import UUID, uuid4

from app.ai.errors import ProviderError, ProviderMisconfigured
from app.ai.retry import RetryPolicy, RetryRuntime
from app.core.config import Settings
from app.core.errors import AppError
from app.core.limits import LiveAdmission
from app.core.logging import get_logger, log_event
from app.repositories.base import AnalysisRecord, AnalysisRepository, RepositoryUnavailable
from app.repositories.incidents import (
    IncidentRecord,
    IncidentRepository,
    ReferenceCollision,
    ReserveResult,
    RevisionConflict,
)
from app.repositories.payments import AssessmentRecord, PaymentRepository
from app.schemas.analysis import ExecutionMode, Persistence
from app.schemas.incident import (
    CloseAction,
    CreateIncidentRequest,
    CustomerFacts,
    DraftMode,
    DraftQuota,
    DraftRequest,
    DraftState,
    DraftView,
    ExternalSubmissionView,
    IncidentContext,
    IncidentMeta,
    IncidentResponse,
    IncidentStatus,
    MarkReviewedAction,
    PatchRequest,
    PlanRequest,
    ProtectionPlan,
    ReportExternalSubmissionAction,
    SourceInfo,
    TimelineCode,
    UpdateFactsAction,
)
from app.services.analysis_service import AnalysisNotFound
from app.services.incident_drafting import generate_ai_draft, generate_template_draft
from app.services.incidents import lifecycle
from app.services.incidents.draft import facts_digest, prepare_draft
from app.services.incidents.facts import (
    FactsError,
    build_context,
    check_incident_date,
    customer_today,
    resolve_financial_facts,
    sanitise_description,
)
from app.services.incidents.plan import build_plan

logger = get_logger("incidents")
T = TypeVar("T")

MAX_WRITE_ATTEMPTS = 3
_REFERENCE_ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"  # base32, matches the table check
STALE_NOTICE = {
    "en": "Your details changed after this draft was made, so it is out of date and is not shown. "
    "Please prepare a new draft.",
    "hi": "इस मसौदे के बाद आपके विवरण बदल गए हैं, इसलिए यह पुराना है और दिखाया नहीं जा रहा। "
    "कृपया नया मसौदा तैयार करें।",
}


def new_demo_reference() -> str:
    """A random display label, never a credential. Unique in storage (``ReferenceCollision``)."""
    return "KVC-DEMO-" + "".join(secrets.choice(_REFERENCE_ALPHABET) for _ in range(8))


def _field_error(location: str, reason: str) -> AppError:
    return AppError(
        "validation_error", details={"fields": [{"location": location, "reason": reason}]}
    )


async def _storage(call: Awaitable[T]) -> T:
    try:
        return await call
    except RepositoryUnavailable:
        raise AppError("database_unavailable") from None


class IncidentService:
    def __init__(
        self,
        *,
        incident_repository: IncidentRepository,
        analysis_repository: AnalysisRepository,
        payment_repository: PaymentRepository,
        provider,  # noqa: ANN001 - an AIProvider (mock or live)
        settings: Settings,
        clock: Callable[[], datetime],
        admission: LiveAdmission | None = None,
        retry_policy: RetryPolicy | None = None,
        retry_runtime: RetryRuntime | None = None,
        new_id: Callable[[], UUID] = uuid4,
        new_reference: Callable[[], str] = new_demo_reference,
    ) -> None:
        self._incidents = incident_repository
        self._analyses = analysis_repository
        self._payments = payment_repository
        self._provider = provider
        self._settings = settings
        self._clock = clock
        self._admission = admission
        self._retry_policy = retry_policy or RetryPolicy.from_settings(settings)
        self._retry_runtime = retry_runtime or RetryRuntime()
        self._new_id = new_id
        self._new_reference = new_reference

    # ---- inputs ------------------------------------------------------------------------------

    async def _sources(
        self, facts: CustomerFacts, session_key: str, now: datetime
    ) -> tuple[AnalysisRecord | None, AssessmentRecord | None]:
        """Server-side validation of the references. Nothing a client sends about a source is
        trusted: values come only from the stored records of this session."""
        analysis = assessment = None
        if facts.analysis_id is not None:
            analysis = await _storage(self._analyses.get(facts.analysis_id, session_key, now=now))
            if analysis is None:
                raise AnalysisNotFound()
        if facts.assessment_id is not None:
            assessment = await _storage(
                self._payments.get_assessment(facts.assessment_id, session_key, now=now)
            )
            if assessment is None:
                raise AppError("assessment_not_found")
            if assessment.analysis_id != facts.analysis_id:
                raise _field_error(
                    "body.assessment_id", "assessment_does_not_belong_to_the_analysis"
                )
        return analysis, assessment

    async def _prepare(
        self,
        facts: CustomerFacts,
        session_key: str,
        now: datetime,
        *,
        stored: IncidentRecord | None = None,
    ) -> tuple[CustomerFacts, list[str], IncidentContext, datetime | None]:
        """Sanitised facts, warnings, context and the earliest source expiry."""
        try:
            check_incident_date(facts.incident_date, today=customer_today(now))
        except FactsError as exc:
            raise _field_error("body.incident_date", exc.code) from None
        cleaned = sanitise_description(
            facts.description, max_chars=self._settings.max_incident_description_chars
        )
        facts = facts.model_copy(update={"description": cleaned.text})
        same_sources = stored is not None and (facts.analysis_id, facts.assessment_id) == (
            stored.analysis_id,
            stored.assessment_id,
        )
        try:
            analysis, assessment = await self._sources(facts, session_key, now)
        except AppError as exc:
            if not (same_sources and exc.code in {"analysis_not_found", "assessment_not_found"}):
                raise
            # The customer is editing an incident whose source was removed early. Keep the
            # snapshot taken when it was valid. A different reference is validated strictly.
            assert stored is not None
            return facts, list(cleaned.warnings), stored.plan.context, stored.source_expires_at
        context = build_context(analysis, assessment)
        expiries = [r.expires_at for r in (analysis, assessment) if r is not None]
        return facts, list(cleaned.warnings), context, min(expiries) if expiries else None

    # ---- output ------------------------------------------------------------------------------

    async def _source_info(self, record: IncidentRecord, now: datetime) -> SourceInfo:
        if record.analysis_id is None:
            return SourceInfo(source_state="not_linked", source_available=False)
        analysis = await _storage(
            self._analyses.get(record.analysis_id, record.session_key, now=now)
        )
        available = analysis is not None
        if available and record.assessment_id is not None:
            assessment = await _storage(
                self._payments.get_assessment(record.assessment_id, record.session_key, now=now)
            )
            available = assessment is not None
        return SourceInfo(
            source_state="available" if available else "removed_early",
            source_available=available,
            source_expires_at=record.source_expires_at,
        )

    async def _response(
        self,
        record: IncidentRecord,
        request_id: str,
        now: datetime,
        warnings: list[str] | None = None,
    ) -> IncidentResponse:
        draft: DraftView | None = None
        state = DraftState.NONE
        notice = None
        if record.draft is not None and record.draft_stale:
            state, notice = DraftState.STALE, STALE_NOTICE[record.language.value]
        elif record.draft is not None:
            state, draft = DraftState.CURRENT, record.draft
        limit = self._settings.incident_max_ai_drafts
        reported = [
            e for e in record.timeline if e.code is TimelineCode.EXTERNAL_SUBMISSION_REPORTED
        ]
        external = None
        if reported:
            external = ExternalSubmissionView(
                channel=reported[-1].channel or "other",
                reported_at=reported[-1].at,
                note=lifecycle.EXTERNAL_SUBMISSION_NOTE[record.language.value],
            )
        resolved = resolve_financial_facts(record.facts, record.plan.context)
        return IncidentResponse(
            incident_id=record.id,
            demo_reference=record.demo_reference,
            status=record.status,
            revision=record.revision,
            language=record.language,
            facts=record.facts,
            intended_amount_provenance=resolved.intended_provenance,
            plan=record.plan,
            draft_state=state,
            draft=draft,
            stale_draft_notice=notice,
            ai_drafts=DraftQuota(
                used=record.ai_draft_count,
                limit=limit,
                remaining=max(0, limit - record.ai_draft_count),
            ),
            external_submission=external,
            timeline=record.timeline,
            source=await self._source_info(record, now),
            warnings=warnings or [],
            created_at=record.created_at,
            updated_at=record.updated_at,
            expires_at=record.expires_at,
            meta=IncidentMeta(
                request_id=request_id,
                persistence=(
                    Persistence.DURABLE
                    if self._incidents.durability == "durable"
                    else Persistence.EPHEMERAL
                ),
            ),
        )

    # ---- plan ----------------------------------------------------------------------------------

    async def plan(self, body: PlanRequest, session_key: str) -> ProtectionPlan:
        """Stateless guidance. Stores nothing and never calls an AI provider."""
        now = self._clock()
        facts = CustomerFacts.model_validate(body.model_dump())
        facts, _, context, _ = await self._prepare(facts, session_key, now)
        return build_plan(facts, context, facts.language)

    # ---- create ------------------------------------------------------------------------------

    async def create(
        self, body: CreateIncidentRequest, session_key: str, request_id: str
    ) -> IncidentResponse:
        now = self._clock()
        facts = CustomerFacts.model_validate(body.model_dump(exclude={"customer_confirmed"}))
        facts, warnings, context, source_expires_at = await self._prepare(facts, session_key, now)
        plan = build_plan(facts, context, facts.language)
        expiry = now + timedelta(hours=self._settings.analysis_retention_hours)
        if source_expires_at is not None:
            expiry = min(expiry, source_expires_at)  # never outlives the source
        for _ in range(MAX_WRITE_ATTEMPTS):
            record = IncidentRecord(
                id=self._new_id(),
                demo_reference=self._new_reference(),
                session_key=session_key,
                primary_category=plan.classification.primary_category,
                status=IncidentStatus.GUIDANCE_AVAILABLE,
                language=facts.language,
                analysis_id=facts.analysis_id,
                assessment_id=facts.assessment_id,
                source_expires_at=source_expires_at,
                facts=facts,
                plan=plan,
                timeline=[lifecycle.event(TimelineCode.INCIDENT_CREATED, now, "customer")],
                created_at=now,
                updated_at=now,
                expires_at=expiry,
            )
            try:
                await _storage(self._incidents.add(record))
            except ReferenceCollision:
                continue
            self._log("incident.created", record)
            return await self._response(record, request_id, now, warnings)
        raise AppError("service_busy")

    # ---- read ----------------------------------------------------------------------------------

    async def _load(self, incident_id: UUID, session_key: str, now: datetime) -> IncidentRecord:
        record = await _storage(self._incidents.get(incident_id, session_key, now=now))
        if record is None:  # missing, expired and other-session are indistinguishable
            raise AppError("incident_not_found")
        return record

    async def get(self, incident_id: UUID, session_key: str, request_id: str) -> IncidentResponse:
        """The stored incident. Never regenerates a plan or a draft and never calls AI."""
        now = self._clock()
        record = await self._load(incident_id, session_key, now)
        return await self._response(record, request_id, now)

    # ---- mutations -----------------------------------------------------------------------------

    def _next(self, record: IncidentRecord, now: datetime, **changes) -> IncidentRecord:
        return record.model_copy(
            update={"revision": record.revision + 1, "updated_at": now, **changes}
        )

    async def _mutate(
        self,
        incident_id: UUID,
        session_key: str,
        build: Callable[[IncidentRecord, datetime], IncidentRecord],
    ) -> tuple[IncidentRecord, datetime]:
        """Read, build the next revision, compare-and-swap. A conflict re-reads and rebuilds
        (cheap, no provider involved) a bounded number of times."""
        for _ in range(MAX_WRITE_ATTEMPTS):
            now = self._clock()
            current = await self._load(incident_id, session_key, now)
            updated = build(current, now)
            try:
                await _storage(
                    self._incidents.replace(updated, expected_revision=current.revision, now=now)
                )
            except RevisionConflict:
                continue
            self._log("incident.updated", updated)
            return updated, now
        raise AppError("service_busy")

    async def patch(
        self, incident_id: UUID, session_key: str, body: PatchRequest, request_id: str
    ) -> IncidentResponse:
        warnings: list[str] = []
        if isinstance(body, UpdateFactsAction):
            warnings, record, now = await self._update_facts(incident_id, session_key, body)
        elif isinstance(body, MarkReviewedAction):
            record, now = await self._mutate(incident_id, session_key, self._review)
        elif isinstance(body, ReportExternalSubmissionAction):
            record, now = await self._mutate(
                incident_id, session_key, lambda r, n: self._report(r, n, body.channel)
            )
        elif isinstance(body, CloseAction):
            record, now = await self._mutate(incident_id, session_key, self._close)
        else:  # pragma: no cover - the tagged union is exhaustive
            raise AppError("validation_error")
        return await self._response(record, request_id, now, warnings)

    def _review(self, record: IncidentRecord, now: datetime) -> IncidentRecord:
        lifecycle.check_action("mark_reviewed", record)
        lifecycle.check_reviewable(record)
        return self._next(
            record,
            now,
            status=IncidentStatus.CUSTOMER_REVIEWED,
            timeline=lifecycle.appended(
                record.timeline, lifecycle.event(TimelineCode.DRAFT_REVIEWED, now, "customer")
            ),
        )

    def _report(self, record: IncidentRecord, now: datetime, channel: str) -> IncidentRecord:
        lifecycle.check_action("report_external_submission", record)
        return self._next(
            record,
            now,
            status=IncidentStatus.CUSTOMER_REPORTED_EXTERNAL_SUBMISSION,
            timeline=lifecycle.appended(
                record.timeline,
                lifecycle.event(
                    TimelineCode.EXTERNAL_SUBMISSION_REPORTED, now, "customer", channel=channel
                ),
            ),
        )

    def _close(self, record: IncidentRecord, now: datetime) -> IncidentRecord:
        lifecycle.check_action("close", record)
        return self._next(
            record,
            now,
            status=IncidentStatus.CLOSED_BY_CUSTOMER,
            timeline=lifecycle.appended(
                record.timeline, lifecycle.event(TimelineCode.INCIDENT_CLOSED, now, "customer")
            ),
        )

    async def _update_facts(
        self, incident_id: UUID, session_key: str, body: UpdateFactsAction
    ) -> tuple[list[str], IncidentRecord, datetime]:
        first = await self._load(incident_id, session_key, self._clock())
        lifecycle.check_action("update_facts", first)
        facts, warnings, context, source_expires_at = await self._prepare(
            body.facts, session_key, self._clock(), stored=first
        )
        plan = build_plan(facts, context, facts.language)

        def build(record: IncidentRecord, now: datetime) -> IncidentRecord:
            lifecycle.check_action("update_facts", record)
            stale = record.draft_stale
            if record.draft is not None and not stale:
                # The draft stays valid only if every fact it depends on is unchanged.
                basis = prepare_draft(facts, context, record.draft.language)
                stale = facts_digest(basis) != record.draft.facts_digest
            status = record.status
            if stale or record.draft is None:
                status = IncidentStatus.GUIDANCE_AVAILABLE
            expiry = record.expires_at
            if source_expires_at is not None:
                expiry = min(expiry, source_expires_at)  # never extended, only shortened
            return self._next(
                record,
                now,
                status=status,
                primary_category=plan.classification.primary_category,
                language=facts.language,
                analysis_id=facts.analysis_id,
                assessment_id=facts.assessment_id,
                source_expires_at=source_expires_at,
                facts=facts,
                plan=plan,
                draft_stale=stale,
                expires_at=expiry,
                timeline=lifecycle.appended(
                    record.timeline, lifecycle.event(TimelineCode.FACTS_UPDATED, now, "customer")
                ),
            )

        record, now = await self._mutate(incident_id, session_key, build)
        return warnings, record, now

    # ---- draft ---------------------------------------------------------------------------------

    async def draft(
        self, incident_id: UUID, session_key: str, body: DraftRequest, request_id: str
    ) -> IncidentResponse:
        now = self._clock()
        record = await self._load(incident_id, session_key, now)
        lifecycle.check_action("draft", record)
        if body.mode is DraftMode.TEMPLATE:
            # Deterministic. No provider, no consent, no AI allowance used.
            def build(rec: IncidentRecord, at: datetime) -> IncidentRecord:
                lifecycle.check_action("draft", rec)
                draft = generate_template_draft(rec.facts, rec.plan.context, body.language, at)
                return self._with_draft(rec, draft, at, DraftMode.TEMPLATE)

            updated, at = await self._mutate(incident_id, session_key, build)
            return await self._response(updated, request_id, at)

        draft = await self._ai_draft(record, body, session_key)
        return await self._store_ai_draft(incident_id, session_key, draft, request_id)

    def _with_draft(
        self, record: IncidentRecord, draft: DraftView, now: datetime, mode: DraftMode
    ) -> IncidentRecord:
        return self._next(
            record,
            now,
            draft=draft,
            draft_stale=False,
            status=lifecycle.status_after_draft(record.status),
            timeline=lifecycle.appended(
                record.timeline,
                lifecycle.event(TimelineCode.DRAFT_GENERATED, now, "system", mode=mode),
            ),
        )

    async def _ai_draft(
        self, record: IncidentRecord, body: DraftRequest, session_key: str
    ) -> DraftView:
        live = self._provider.execution_mode == ExecutionMode.LIVE
        if live and (self._admission is None or self._retry_policy is None):
            raise AppError("internal_error")  # a live provider never runs without its limits

        async def reserve_and_generate() -> DraftView:
            limit = self._settings.incident_max_ai_drafts
            result = await _storage(
                self._incidents.reserve_ai_draft(
                    record.id, session_key, now=self._clock(), limit=limit
                )
            )
            if result is ReserveResult.LIMIT_REACHED:
                raise AppError("draft_limit_reached", details={"limit": limit})
            if result is ReserveResult.UNAVAILABLE:
                await self._load(record.id, session_key, self._clock())  # incident_not_found
                raise AppError("incident_closed")
            try:
                return await generate_ai_draft(
                    record.facts,
                    record.plan.context,
                    body.language,
                    self._clock(),
                    provider=self._provider,
                    prompt_version=self._settings.complaint_prompt_version,
                    consent_external_ai=body.consent_external_ai,
                    policy=self._retry_policy,
                    runtime=self._retry_runtime,
                )
            except ProviderError as exc:
                if isinstance(exc, ProviderMisconfigured):
                    await _storage(self._incidents.release_ai_draft(record.id, session_key))
                log_event(
                    logger,
                    "incident.draft_failed",
                    incident_id=str(record.id),
                    draft_mode=DraftMode.AI.value,
                    provider=self._provider.name,
                    prompt_version=self._settings.complaint_prompt_version,
                    error_code=exc.app_code,
                    **exc.diagnostic(),  # allow-listed stage, field and reason of the final error
                )
                raise exc.to_app_error() from None

        if live:
            assert self._admission is not None
            async with self._admission.admit():  # rate limit and concurrency, taken once
                return await reserve_and_generate()
        return await reserve_and_generate()

    async def _store_ai_draft(
        self, incident_id: UUID, session_key: str, draft: DraftView, request_id: str
    ) -> IncidentResponse:
        """Attach a finished draft to the *current* facts, or discard it. No provider call here."""
        for _ in range(MAX_WRITE_ATTEMPTS):
            now = self._clock()
            current = await self._load(incident_id, session_key, now)  # expired: not found
            lifecycle.check_action("draft", current)  # closed: incident_closed
            expected = facts_digest(
                prepare_draft(current.facts, current.plan.context, draft.language)
            )
            if expected != draft.facts_digest:
                log_event(
                    logger,
                    "incident.draft_discarded",
                    incident_id=str(incident_id),
                    draft_mode=DraftMode.AI.value,
                    error_code="invalid_transition",
                )
                raise lifecycle.invalid_transition("facts_changed_during_generation")
            updated = self._with_draft(current, draft, now, DraftMode.AI)
            try:
                await _storage(
                    self._incidents.replace(updated, expected_revision=current.revision, now=now)
                )
            except RevisionConflict:
                continue
            self._log("incident.draft_stored", updated, draft_mode=DraftMode.AI.value)
            return await self._response(updated, request_id, now)
        raise AppError("service_busy")

    # ---- logging -------------------------------------------------------------------------------

    @staticmethod
    def _log(event_name: str, record: IncidentRecord, **extra: str) -> None:
        log_event(
            logger,
            event_name,
            incident_id=str(record.id),
            incident_category=record.primary_category.value,
            incident_status=record.status.value,
            **extra,
        )
