"""The protection plan: classification, situation and ordered, deduplicated actions.

Pure and deterministic. A plan never calls an AI provider. The *when* rules live here in Python.
Wording, order and cited resources live in ``protection_guidance.json``. An action based on
``official_guidance`` is returned only when it cites at least one fully verified resource whose
scope matches the customer's situation. Otherwise it is omitted, not shown without a source.

The plan never says a scam is certain, that money was stolen, that a refund is due, that a complaint
was submitted or that an account is secured.
"""

from collections.abc import Callable
from dataclasses import dataclass

from app.schemas.incident import (
    ActionBasis,
    ActionView,
    Classification,
    CustomerFacts,
    IncidentCategory,
    IncidentContext,
    Language,
    LimitationCode,
    LimitationView,
    NeedsInfo,
    NextStep,
    PaymentMethod,
    PaymentStatus,
    PlanMeta,
    ProtectionPlan,
    ResourceView,
    SensitiveSharing,
    SharedInfoType,
    Situation,
)
from app.services.incidents.classify import classify
from app.services.incidents.facts import (
    MADE,
    compute_discrepancy,
    missing_information,
)
from app.services.incidents.guidance import ActionEntry, Guidance, get_guidance
from app.services.incidents.resources import Registry, applies, get_registry, resource_view
from app.services.payments.templates import format_inr

C = IncidentCategory
_FRAUD_LIKE = frozenset(
    {C.UNAUTHORISED_TRANSACTION, C.IMPERSONATION, C.SENSITIVE_INFORMATION_SHARED}
)
_FRAUD_LIKE_OR_SUSPICIOUS = _FRAUD_LIKE | {C.SUSPICIOUS_PAYMENT_REQUEST}
_PAYMENT_PROBLEMS = frozenset(
    {C.INCORRECT_AMOUNT, C.INCORRECT_RECIPIENT, C.DUPLICATE_PAYMENT, C.UNAUTHORISED_TRANSACTION}
)
_SECRET_TYPES = frozenset({SharedInfoType.PASSWORD, SharedInfoType.UPI_PIN, SharedInfoType.OTP})


@dataclass(frozen=True)
class State:
    """Everything an action rule may look at."""

    facts: CustomerFacts
    context: IncidentContext
    categories: frozenset[IncidentCategory]
    needs: tuple[NeedsInfo, ...]

    @property
    def made(self) -> bool:
        return self.facts.payment_status in MADE

    @property
    def not_yet_paid(self) -> bool:
        return self.facts.payment_status in {PaymentStatus.NOT_MADE, PaymentStatus.UNKNOWN}

    @property
    def request_involved(self) -> bool:
        return bool(
            self.categories & {C.SUSPICIOUS_PAYMENT_REQUEST, C.IMPERSONATION}
            or self.context.proposed_amount is not None
            or self.context.financial_intent == "payment_request"
        )


_RULES: dict[str, Callable[[State], bool]] = {
    "do_not_pay_until_checked": lambda s: s.not_yet_paid and s.request_involved,
    "never_share_secrets": lambda s: (
        s.request_involved or C.SENSITIVE_INFORMATION_SHARED in s.categories
    ),
    "do_not_click_links": lambda s: bool(
        s.categories & {C.SUSPICIOUS_PAYMENT_REQUEST, C.IMPERSONATION}
        or s.context.message_category == "kyc_or_account_update"
    ),
    "recheck_amount_and_payee": lambda s: (
        s.not_yet_paid
        and (s.context.proposed_amount is not None or bool(s.context.assessment_signals))
    ),
    "contact_provider_now": lambda s: s.made or C.SENSITIVE_INFORMATION_SHARED in s.categories,
    "find_official_contact": lambda s: s.made or C.SENSITIVE_INFORMATION_SHARED in s.categories,
    # An accidental payment error alone does not trigger fraud-reporting guidance.
    "report_cyber_fraud": lambda s: s.made and bool(s.categories & _FRAUD_LIKE_OR_SUSPICIOUS),
    "do_not_send_more_money": lambda s: s.made and bool(s.categories & _FRAUD_LIKE_OR_SUSPICIOUS),
    "reset_credentials_officially": lambda s: (
        s.facts.sensitive_info_shared is SensitiveSharing.YES
        and (not s.facts.shared_info_types or bool(set(s.facts.shared_info_types) & _SECRET_TYPES))
    ),
    "replace_card": lambda s: SharedInfoType.CARD_DETAILS in s.facts.shared_info_types,
    "save_evidence": lambda s: s.made or s.request_involved,
    "raise_provider_complaint": lambda s: s.made and bool(s.categories & _PAYMENT_PROBLEMS),
    "raise_upi_complaint_in_app": lambda s: (
        s.made
        and bool(s.categories & _PAYMENT_PROBLEMS)
        and s.facts.payment_method in {PaymentMethod.UPI, PaymentMethod.UNKNOWN}
    ),
    "report_suspicious_message": lambda s: bool(
        s.categories & {C.SUSPICIOUS_PAYMENT_REQUEST, C.IMPERSONATION}
    ),
    "watch_account_alerts": lambda s: s.facts.sensitive_info_shared is SensitiveSharing.YES,
    "provide_more_details": lambda s: bool(s.needs),
}


def _situation_key(
    facts: CustomerFacts, context: IncidentContext, classification: Classification, has_difference
) -> str:
    status = facts.payment_status
    if status is PaymentStatus.NOT_MADE:
        expected = context.prefilled_intended_amount
        if (
            context.proposed_amount is not None
            and expected is not None
            and expected.provenance.value == "prefilled_from_assessment"
        ):
            return "not_made_with_proposal"
        key = "not_made"
    elif status is PaymentStatus.MADE_BY_CUSTOMER:
        if has_difference:
            return "made_by_customer_amounts"
        key = "made_by_customer_paid_only" if facts.reported_amount else "made_by_customer"
    elif status is PaymentStatus.MADE_WITHOUT_CUSTOMER_AUTHORISATION:
        key = (
            "made_without_customer_authorisation_amount"
            if facts.reported_amount
            else "made_without_customer_authorisation"
        )
    else:
        key = "unknown"
    if status not in MADE and any(
        c.category is C.SENSITIVE_INFORMATION_SHARED for c in classification.concerns
    ):
        return "sensitive_headline"
    return key


def _situation(
    key: str,
    language: Language,
    facts: CustomerFacts,
    context: IncidentContext,
    classification: Classification,
    discrepancy,
    guidance: Guidance,
) -> Situation:
    text = getattr(guidance.situations[key], language.value)
    values: dict[str, str] = {}
    if context.proposed_amount is not None:
        values["proposed"] = format_inr(context.proposed_amount.amount)
    if context.prefilled_intended_amount is not None:
        values["expected"] = format_inr(context.prefilled_intended_amount.amount)
    if facts.reported_amount is not None:
        values["reported"] = format_inr(facts.reported_amount)
    if facts.intended_amount is not None:
        values["intended"] = format_inr(facts.intended_amount)
    if discrepancy is not None:
        values["difference"] = format_inr(discrepancy.difference)
    note = None
    if any(c.category is C.SENSITIVE_INFORMATION_SHARED for c in classification.concerns):
        note = guidance.sensitive_shared_note.get(language)
    return Situation(
        key=key,
        headline=text.headline.format_map(values),
        summary=text.summary.format_map(values),
        note=note,
    )


def _render(entry: ActionEntry, language: Language, resource: ResourceView | None) -> str:
    text = entry.text.get(language)
    if resource is None:
        return text
    return text.replace("{url}", resource.url or "").replace("{phone}", resource.phone or "")


def _select_actions(
    state: State, language: Language, guidance: Guidance, registry: Registry
) -> tuple[list[ActionView], list[ResourceView]]:
    facts = state.facts
    categories = state.categories
    matches: list[ActionEntry] = [a for a in guidance.actions if _RULES[a.code](state)]
    matches.sort(key=lambda a: (a.priority.value != "immediate", guidance.order(a.code)))
    actions: list[ActionView] = []
    resources: dict[str, ResourceView] = {}
    for entry in matches:
        cited: list[ResourceView] = []
        for resource_id in entry.resource_ids:
            registered = registry.returnable(resource_id)
            if registered is not None and applies(
                registered, categories, facts.payment_status, facts.payment_method
            ):
                cited.append(resource_view(registered, language))
        if entry.basis is ActionBasis.OFFICIAL_GUIDANCE and not cited:
            continue  # official guidance is never shown without a verified, applicable source
        for view in cited:
            resources.setdefault(view.id, view)
        actions.append(
            ActionView(
                code=entry.code,
                priority=entry.priority,
                basis=entry.basis,
                text=_render(entry, language, cited[0] if cited else None),
                resource_ids=[v.id for v in cited],
            )
        )
    return actions, list(resources.values())


def build_plan(
    facts: CustomerFacts,
    context: IncidentContext,
    language: Language | None = None,
    *,
    guidance: Guidance | None = None,
    registry: Registry | None = None,
) -> ProtectionPlan:
    guidance = guidance or get_guidance()
    registry = registry or get_registry()
    language = language or facts.language
    classification = classify(facts, context)
    needs = missing_information(facts)
    categories = frozenset(c.category for c in classification.concerns) | {
        classification.primary_category
    }
    state = State(facts, context, categories - {C.OTHER} or categories, tuple(needs))
    discrepancy = compute_discrepancy(
        facts.payment_status, facts.reported_amount, facts.intended_amount
    )
    has_difference = discrepancy is not None and discrepancy.difference > 0
    key = _situation_key(facts, context, classification, has_difference)
    actions, resources = _select_actions(state, language, guidance, registry)

    next_steps: list[NextStep] = []
    if needs:
        next_steps.append(NextStep.PROVIDE_MORE_INFORMATION)
    next_steps.append(NextStep.CREATE_INCIDENT)
    if state.made:
        next_steps.append(NextStep.PREPARE_COMPLAINT_DRAFT)

    limitation_codes = [
        LimitationCode.GUIDANCE_IS_GENERAL,
        LimitationCode.NOT_LEGAL_OR_FINANCIAL_ADVICE,
        LimitationCode.DEMO_NO_COMPLAINT_SUBMITTED,
    ]
    if state.made and registry.has_unverified_channels():
        limitation_codes.append(LimitationCode.SOME_OFFICIAL_CHANNELS_NOT_VERIFIED)

    return ProtectionPlan(
        language=language,
        classification=classification,
        situation=_situation(
            key,
            language,
            facts,
            context,
            classification,
            discrepancy if has_difference else None,
            guidance,
        ),
        discrepancy=discrepancy,
        context=context,
        actions=actions,
        resources=resources,
        needs_more_information=needs,
        next_steps=next_steps,
        limitations=[
            LimitationView(code=c, text=guidance.limitations[c.value].get(language))
            for c in limitation_codes
        ],
        meta=PlanMeta(
            guidance_version=guidance.version,
            resources_version=registry.version,
            language=language,
            translation_note=guidance.hindi_note if language is Language.HI else None,
        ),
    )
