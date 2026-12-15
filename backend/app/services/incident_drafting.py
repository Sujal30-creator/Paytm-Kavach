"""Complaint drafting orchestration: template mode and AI mode, with no silent substitution.

* ``generate_template_draft`` is pure. It needs no provider, no credentials and no consent.
* ``generate_ai_draft`` builds an allow-listed ``DraftInput``, makes one budgeted provider call
  (the existing ``call_with_budget``), and assembles the result with Python-controlled facts. Any
  provider failure raises its typed error. There is no fallback to the template: the caller (the
  incident service, a later milestone) offers the template as an explicit customer choice.
* Live admission control and the per-incident cap of three AI drafts are applied by the incident
  service and repository in Milestone 3.4, exactly as the analysis service applies admission.
  Mock providers need neither.

Protection guidance (``build_plan``) never imports this module and never depends on drafting.
"""

from datetime import datetime

from app.ai.draft_validation import check_model_draft
from app.ai.provider import AIProvider, DraftInput
from app.ai.retry import RetryPolicy, RetryRuntime, call_with_budget
from app.schemas.incident import (
    CustomerFacts,
    DraftExecution,
    DraftGeneration,
    DraftMode,
    DraftView,
    IncidentContext,
    Language,
)
from app.services.incidents.draft import (
    DraftBasis,
    assemble_draft,
    prepare_draft,
    template_narrative_for,
)
from app.services.incidents.draft_templates import TEMPLATE_VERSION, Narrative


def build_draft_input(basis: DraftBasis, prompt_version: str) -> DraftInput:
    """The explicit allow-list for a provider: enum values and placeholder names only.

    Nothing from ``CustomerFacts`` is passed on except the primary category and the language.
    Amounts, dates, descriptions, names and identifiers cannot be expressed by ``DraftInput``.
    """
    return DraftInput(
        language=basis.language,
        category=basis.classification.primary_category,
        draft_kind=basis.kind,
        placeholders_available=basis.available,
        prompt_version=prompt_version,
    )


def generate_template_draft(
    facts: CustomerFacts, context: IncidentContext, language: Language, now: datetime
) -> DraftView:
    """A draft from the approved template catalogue. No AI, no credentials, no consent."""
    basis = prepare_draft(facts, context, language)
    generation = DraftGeneration(
        mode=DraftMode.TEMPLATE,
        execution=DraftExecution.TEMPLATE,
        ai_used=False,
        template_version=TEMPLATE_VERSION,
    )
    return assemble_draft(basis, template_narrative_for(basis), generation, now)


async def generate_ai_draft(
    facts: CustomerFacts,
    context: IncidentContext,
    language: Language,
    now: datetime,
    *,
    provider: AIProvider,
    prompt_version: str,
    consent_external_ai: bool,
    policy: RetryPolicy,
    runtime: RetryRuntime | None = None,
) -> DraftView:
    """A draft whose three narrative fields come from ``provider`` (mock or live).

    Raises a typed ``ProviderError`` on failure, after at most the existing bounded retries.
    """
    if provider.execution_mode.value == "live" and not consent_external_ai:
        raise ValueError("consent_external_ai is required for a live provider")
    basis = prepare_draft(facts, context, language)
    draft_input = build_draft_input(basis, prompt_version)
    rt = runtime or RetryRuntime()

    async def attempt(timeout_seconds: float):
        return await provider.draft_complaint(draft_input, timeout_seconds=timeout_seconds)

    model_draft = await call_with_budget(
        attempt,
        policy,
        monotonic=rt.monotonic,
        sleep=rt.sleep,
        uniform=rt.uniform,
        provider=provider.name,
        task="complaint_draft",
        prompt_version=prompt_version,
    )
    # A second, provider-independent check: the service never trusts an unvalidated narrative.
    checked = check_model_draft(model_draft, draft_input, stage="service_recheck")
    execution = (
        DraftExecution.LIVE if provider.execution_mode.value == "live" else DraftExecution.MOCK
    )
    generation = DraftGeneration(
        mode=DraftMode.AI,
        execution=execution,
        ai_used=True,
        provider=provider.name,
        model=provider.model,
        prompt_version=prompt_version,
        consent_external_ai=consent_external_ai,
    )
    narrative = Narrative(
        checked.summary, checked.discrepancy_description, checked.requested_assistance
    )
    return assemble_draft(basis, narrative, generation, now)
