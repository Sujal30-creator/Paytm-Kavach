"""Deterministic multi-concern classification. No model, no network, no stored text.

Every applicable concern is computed (not the first match). The suggested primary is the first
applicable concern in priority order (the order of ``IncidentCategory``). The customer may select or
correct the primary. A concern the customer did not pick stays in ``additional_concerns``, so an
independent concern such as shared sensitive information is never silently dropped.

An ordinary amount discrepancy on a proposed payment is an *observation*. It never creates a
concern. Nothing here classifies anything as confirmed fraud.
"""

from app.schemas.incident import (
    Classification,
    Concern,
    ConcernBasis,
    CustomerFacts,
    CustomerProblem,
    IncidentCategory,
    IncidentContext,
    Observation,
    OtherReason,
    PaymentStatus,
    PrimarySource,
    SensitiveSharing,
)
from app.services.incidents.facts import (
    COMPLETENESS_BLOCKERS,
    OBSERVED_SIGNALS,
    missing_information,
)

SUSPICIOUS_ANALYSIS_INTENTS = frozenset(
    {"credential_or_otp_request", "account_verification_request", "refund_or_reward_offer"}
)
_PRIORITY = {category: index for index, category in enumerate(IncidentCategory)}
_REPORTED = ConcernBasis.CUSTOMER_REPORTED
_FACTS = ConcernBasis.RULE_INFERRED_FROM_CUSTOMER_FACTS
_ANALYSIS = ConcernBasis.RULE_INFERRED_FROM_ANALYSIS


def rule_concerns(facts: CustomerFacts, context: IncidentContext) -> list[Concern]:
    """All concerns the rules find, in priority order."""
    problems = set(facts.reported_problems)
    concerns: list[Concern] = []

    def add(category: IncidentCategory, basis: ConcernBasis, reason: str) -> None:
        concerns.append(Concern(category=category, basis=basis, reason_code=reason))

    if facts.sensitive_info_shared is SensitiveSharing.YES:
        add(IncidentCategory.SENSITIVE_INFORMATION_SHARED, _REPORTED, "customer_shared_sensitive")
    if facts.payment_status is PaymentStatus.MADE_WITHOUT_CUSTOMER_AUTHORISATION:
        add(IncidentCategory.UNAUTHORISED_TRANSACTION, _REPORTED, "payment_not_authorised")
    elif CustomerProblem.UNRECOGNISED_TRANSACTION in problems:
        add(IncidentCategory.UNAUTHORISED_TRANSACTION, _REPORTED, "customer_reported_problem")
    if CustomerProblem.WRONG_RECIPIENT in problems:
        add(IncidentCategory.INCORRECT_RECIPIENT, _REPORTED, "customer_reported_problem")
    if CustomerProblem.DUPLICATE_PAYMENT in problems:
        add(IncidentCategory.DUPLICATE_PAYMENT, _REPORTED, "customer_reported_problem")
    if CustomerProblem.WRONG_AMOUNT in problems:
        add(IncidentCategory.INCORRECT_AMOUNT, _REPORTED, "customer_reported_problem")
    elif (
        facts.payment_status is PaymentStatus.MADE_BY_CUSTOMER
        and facts.reported_amount is not None
        and facts.intended_amount is not None
        and facts.reported_amount != facts.intended_amount
    ):
        add(IncidentCategory.INCORRECT_AMOUNT, _FACTS, "reported_differs_from_intended")
    if CustomerProblem.IMPERSONATION in problems:
        add(IncidentCategory.IMPERSONATION, _REPORTED, "customer_reported_problem")
    if CustomerProblem.SUSPICIOUS_REQUEST in problems:
        add(IncidentCategory.SUSPICIOUS_PAYMENT_REQUEST, _REPORTED, "customer_reported_problem")
    elif context.financial_intent in SUSPICIOUS_ANALYSIS_INTENTS:
        add(IncidentCategory.SUSPICIOUS_PAYMENT_REQUEST, _ANALYSIS, "analysis_intent")
    elif context.financial_intent == "payment_request" and context.urgency_present:
        add(IncidentCategory.SUSPICIOUS_PAYMENT_REQUEST, _ANALYSIS, "payment_request_with_urgency")
    return sorted(concerns, key=lambda c: _PRIORITY[c.category])


def classify(facts: CustomerFacts, context: IncidentContext) -> Classification:
    needs = missing_information(facts)
    complete = not (set(needs) & COMPLETENESS_BLOCKERS)
    concerns = rule_concerns(facts, context)
    if concerns:
        suggested, other_reason = concerns[0].category, None
    else:
        suggested = IncidentCategory.OTHER
        other_reason = (
            OtherReason.NO_RULE_MATCHED if complete else OtherReason.INSUFFICIENT_INFORMATION
        )

    chosen = facts.primary_category
    if chosen is None:
        primary, source = suggested, PrimarySource.SUGGESTED
    elif chosen == suggested:
        primary, source = chosen, PrimarySource.CUSTOMER_ACCEPTED_SUGGESTION
    else:
        primary, source = chosen, PrimarySource.CUSTOMER_SELECTED
        if chosen is not IncidentCategory.OTHER and chosen not in {c.category for c in concerns}:
            concerns.append(
                Concern(category=chosen, basis=_REPORTED, reason_code="customer_selected_category")
            )
            concerns.sort(key=lambda c: _PRIORITY[c.category])

    observations = [
        Observation(code=code) for code in context.assessment_signals if code in OBSERVED_SIGNALS
    ]
    return Classification(
        primary_category=primary,
        primary_source=source,
        suggested_primary=suggested,
        other_reason=other_reason,
        additional_concerns=[c for c in concerns if c.category is not primary],
        concerns=concerns,
        observations=observations,
        complete=complete,
    )
