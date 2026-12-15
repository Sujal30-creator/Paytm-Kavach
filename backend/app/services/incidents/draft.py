"""Deterministic complaint draft assembly, the facts digest and staleness.

Python controls every fact in a draft: the payment status, category, amounts, discrepancy,
direction, currency, date, method, provenance, evidence checklist, missing information, limitations
and the review notice. A narrative (from the template catalogue or a validated model) only adds
three short, placeholder-bearing sentences. Placeholders are replaced by plain token substitution
from an explicit table. Nothing is evaluated or formatted dynamically.

Money comes from the Phase 3 fact resolver (Phase 2 ``compare_amounts`` and ``Decimal``). A draft
never uses an unexecuted proposed payment as a payment or a loss, and never describes an extracted
bill amount as verified. The customer's free-text description is intentionally omitted from drafts.
Pure and offline: no AI call, no database.
"""

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from app.schemas.incident import (
    PLACEHOLDER_PATTERN,
    Classification,
    CustomerFacts,
    DetailRow,
    DraftDiscrepancy,
    DraftGeneration,
    DraftKind,
    DraftLimitationView,
    DraftView,
    IncidentCategory,
    IncidentContext,
    Language,
    NeedsInfo,
    PaymentStatus,
    Placeholder,
    Provenance,
    SensitiveSharing,
)
from app.services.incidents import draft_templates as t
from app.services.incidents.classify import classify
from app.services.incidents.draft_templates import Narrative
from app.services.incidents.facts import (
    MADE,
    ResolvedFacts,
    missing_information,
    resolve_financial_facts,
)
from app.services.payments.templates import format_inr

DIGEST_VERSION = "1"
_TOKEN = re.compile(PLACEHOLDER_PATTERN)


class DraftAssemblyError(ValueError):
    """A narrative could not be assembled. It never carries the narrative text."""


@dataclass(frozen=True)
class DraftBasis:
    """The deterministic inputs of a draft. Built once from customer-confirmed facts."""

    facts: CustomerFacts
    language: Language
    kind: DraftKind
    classification: Classification
    resolved: ResolvedFacts
    values: dict[Placeholder, str]
    missing: tuple[NeedsInfo, ...]

    @property
    def available(self) -> tuple[Placeholder, ...]:
        return tuple(p for p in Placeholder if p in self.values)

    @property
    def has_discrepancy(self) -> bool:
        return Placeholder.DIFFERENCE in self.values


def draft_kind_for(status: PaymentStatus) -> DraftKind:
    if status in MADE:
        return DraftKind.PAYMENT_COMPLAINT
    if status is PaymentStatus.NOT_MADE:
        return DraftKind.REQUEST_ENQUIRY
    return DraftKind.INCIDENT_SUMMARY


def prepare_draft(facts: CustomerFacts, context: IncidentContext, language: Language) -> DraftBasis:
    classification = classify(facts, context)
    resolved = resolve_financial_facts(facts, context)
    made = facts.payment_status in MADE
    values: dict[Placeholder, str] = {}
    if made and resolved.reported_amount is not None:
        values[Placeholder.REPORTED_AMOUNT] = format_inr(resolved.reported_amount)
    if facts.payment_status is PaymentStatus.MADE_BY_CUSTOMER and resolved.intended_amount:
        values[Placeholder.INTENDED_AMOUNT] = format_inr(resolved.intended_amount)
    discrepancy = resolved.discrepancy
    both = Placeholder.REPORTED_AMOUNT in values and Placeholder.INTENDED_AMOUNT in values
    if discrepancy is not None and discrepancy.difference > 0 and made and both:
        # Offered only with both amounts, so a partial set is never described as a discrepancy.
        values[Placeholder.DIFFERENCE] = format_inr(discrepancy.difference)
    if facts.incident_date is not None:
        values[Placeholder.INCIDENT_DATE] = facts.incident_date.isoformat()
    method = facts.payment_method
    if method.value != "unknown":
        values[Placeholder.PAYMENT_METHOD] = t.METHOD_LABEL[language][method]
    return DraftBasis(
        facts=facts,
        language=language,
        kind=draft_kind_for(facts.payment_status),
        classification=classification,
        resolved=resolved,
        values=values,
        missing=tuple(missing_information(facts)),
    )


# ---- narrative substitution -----------------------------------------------------------------


def render_narrative_text(text: str, values: dict[Placeholder, str]) -> str:
    """Replace each ``[[name]]`` with its value. Plain lookup only: no formatting or evaluation.

    Raises ``DraftAssemblyError`` for an unknown or unavailable name. A validated narrative never
    triggers it. It is a second line of defence for a caller that skipped validation.
    """

    def take(match: re.Match[str]) -> str:
        try:
            return values[Placeholder(match.group(0)[2:-2])]
        except (ValueError, KeyError):
            raise DraftAssemblyError("placeholder_unavailable") from None

    rendered = _TOKEN.sub(take, text)
    if "[[" in rendered or "]]" in rendered:
        raise DraftAssemblyError("placeholder_malformed")
    return rendered


def template_narrative_for(basis: DraftBasis) -> Narrative:
    return t.template_narrative(
        basis.kind,
        basis.classification.primary_category,
        basis.language,
        basis.has_discrepancy,
    )


# ---- digest and staleness -------------------------------------------------------------------


def _money(value: Decimal | None) -> str | None:
    return None if value is None else str(value.quantize(Decimal("0.01")))


def facts_digest(basis: DraftBasis) -> str:
    """A stable SHA-256 of the facts a draft depends on, in a canonical form.

    Includes the draft language, the classification (primary and additional concerns), payment
    status, sensitive-sharing answers, problem list, normalised amounts, the intended amount's
    provenance, method and date. Excludes the free-text description, identifiers and any request
    metadata, so those can change without invalidating a draft and raw text is never hashed.
    """
    facts, resolved = basis.facts, basis.resolved
    payload = {
        "v": DIGEST_VERSION,
        "language": basis.language.value,
        "primary": basis.classification.primary_category.value,
        "concerns": sorted(c.category.value for c in basis.classification.concerns),
        "status": facts.payment_status.value,
        "sensitive": facts.sensitive_info_shared.value,
        "shared_types": sorted(x.value for x in facts.shared_info_types),
        "problems": sorted(x.value for x in facts.reported_problems),
        "reported": _money(resolved.reported_amount),
        "intended": _money(resolved.intended_amount),
        "intended_provenance": (
            resolved.intended_provenance.value if resolved.intended_provenance else None
        ),
        "currency": facts.currency,
        "method": facts.payment_method.value,
        "date": facts.incident_date.isoformat() if facts.incident_date else None,
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(canonical.encode("ascii")).hexdigest()


def is_stale(
    draft: DraftView,
    facts: CustomerFacts,
    context: IncidentContext,
    language: Language | None = None,
) -> bool:
    """True when the customer-confirmed facts no longer match the facts the draft was built from."""
    basis = prepare_draft(facts, context, language or draft.language)
    return facts_digest(basis) != draft.facts_digest


# ---- assembly -------------------------------------------------------------------------------


def _detail_rows(basis: DraftBasis) -> list[DetailRow]:
    facts, language, resolved = basis.facts, basis.language, basis.resolved
    labels = t.DETAIL_LABEL[language]
    rows: list[DetailRow] = []
    primary = basis.classification.primary_category
    rows.append(
        DetailRow(
            code="concern", label=labels["concern"], value=t.CATEGORY_LABEL[language][primary]
        )
    )
    others = [
        t.CATEGORY_LABEL[language][c.category] for c in basis.classification.additional_concerns
    ]
    if others:
        rows.append(
            DetailRow(
                code="other_concerns", label=labels["other_concerns"], value="; ".join(others)
            )
        )
    rows.append(
        DetailRow(
            code="payment_status",
            label=labels["payment_status"],
            value=t.STATUS_LABEL[language][facts.payment_status],
        )
    )
    if Placeholder.REPORTED_AMOUNT in basis.values and resolved.reported_amount is not None:
        rows.append(
            DetailRow(
                code="reported_amount",
                label=labels["reported_amount"],
                value=basis.values[Placeholder.REPORTED_AMOUNT],
                amount=resolved.reported_amount,
                currency="INR",
                provenance=Provenance.CUSTOMER_ENTERED,
                provenance_note=t.PROVENANCE_NOTE[language][Provenance.CUSTOMER_ENTERED],
            )
        )
    provenance = resolved.intended_provenance
    if Placeholder.INTENDED_AMOUNT in basis.values and provenance and resolved.intended_amount:
        rows.append(
            DetailRow(
                code="intended_amount",
                label=labels["intended_amount"],
                value=basis.values[Placeholder.INTENDED_AMOUNT],
                amount=resolved.intended_amount,
                currency="INR",
                provenance=provenance,
                provenance_note=t.PROVENANCE_NOTE[language][provenance],
            )
        )
    if Placeholder.INCIDENT_DATE in basis.values:
        rows.append(
            DetailRow(
                code="incident_date",
                label=labels["incident_date"],
                value=basis.values[Placeholder.INCIDENT_DATE],
            )
        )
    if Placeholder.PAYMENT_METHOD in basis.values:
        rows.append(
            DetailRow(
                code="payment_method",
                label=labels["payment_method"],
                value=basis.values[Placeholder.PAYMENT_METHOD],
            )
        )
    if facts.sensitive_info_shared is SensitiveSharing.YES:
        kinds = [t.SHARED_LABEL[language][x] for x in facts.shared_info_types]
        rows.append(
            DetailRow(
                code="shared_information",
                label=labels["shared_information"],
                value=", ".join(kinds)
                if kinds
                else t.CATEGORY_LABEL[language][IncidentCategory.SENSITIVE_INFORMATION_SHARED],
            )
        )
    if facts.reported_problems:
        rows.append(
            DetailRow(
                code="problems",
                label=labels["problems"],
                value=", ".join(t.PROBLEM_LABEL[language][p] for p in facts.reported_problems),
            )
        )
    return rows


def _discrepancy(basis: DraftBasis, narrative: Narrative) -> DraftDiscrepancy | None:
    resolved = basis.resolved
    found = resolved.discrepancy
    needed = (
        Placeholder.INTENDED_AMOUNT,
        Placeholder.REPORTED_AMOUNT,
        Placeholder.DIFFERENCE,
    )
    if (
        not basis.has_discrepancy
        or found is None
        or any(p not in basis.values for p in needed)
        or resolved.intended_amount is None
        or resolved.reported_amount is None
        or found.direction == "equal"
    ):
        return None
    description = (
        narrative.discrepancy_description
        or t.template_narrative(
            basis.kind, basis.classification.primary_category, basis.language, True
        ).discrepancy_description
    )
    assert description is not None
    return DraftDiscrepancy(
        intended_amount=resolved.intended_amount,
        reported_amount=resolved.reported_amount,
        difference=found.difference,
        direction=found.direction,  # type: ignore[arg-type]
        direction_text=t.DIRECTION_TEXT[basis.language][found.direction],
        text=render_narrative_text(description, basis.values),
    )


def _copy_text(
    *,
    language: Language,
    subject: str,
    summary: str,
    rows: list[DetailRow],
    discrepancy: DraftDiscrepancy | None,
    assistance: str,
    missing_text: list[str],
    evidence: list[str],
    notice: str,
    generation_notice: str,
) -> str:
    h = t.HEADING[language]
    lines = [f"{h['subject']}: {subject}", "", summary, "", f"{h['details']}:"]
    for row in rows:
        suffix = f" ({row.provenance_note})" if row.provenance_note else ""
        lines.append(f"- {row.label}: {row.value}{suffix}")
    if discrepancy is not None:
        lines += ["", discrepancy.text, discrepancy.direction_text]
    lines += ["", assistance]
    if missing_text:
        lines += ["", f"{h['missing']}:"] + [f"- {item}" for item in missing_text]
    lines += ["", f"{h['evidence']}:"] + [f"- {item}" for item in evidence]
    lines += ["", f"{h['notice']}: {notice}", generation_notice]
    return "\n".join(lines)


def assemble_draft(
    basis: DraftBasis, narrative: Narrative, generation: DraftGeneration, now: datetime
) -> DraftView:
    """Combine deterministic facts with a (validated or template) narrative into a ``DraftView``."""
    language = basis.language
    category = basis.classification.primary_category
    summary = render_narrative_text(narrative.summary, basis.values)
    assistance = render_narrative_text(narrative.requested_assistance, basis.values)
    group = t.narrative_group(basis.kind, category)
    subject = t.SUBJECT[language][group]
    rows = _detail_rows(basis)
    discrepancy = _discrepancy(basis, narrative)
    categories = [c.category for c in basis.classification.concerns] or [category]
    evidence = t.evidence_checklist(basis.kind, categories, language)
    missing_text = [t.MISSING_LABEL[language][m] for m in basis.missing]
    notice = t.REVIEW_NOTICE[language]
    generation_notice = t.GENERATION_NOTICE[language][generation.execution]
    return DraftView(
        language=language,
        draft_kind=basis.kind,
        subject=subject,
        summary=summary,
        confirmed_details=rows,
        discrepancy=discrepancy,
        requested_assistance=assistance,
        evidence_checklist=evidence,
        missing_information=list(basis.missing),
        missing_information_text=missing_text,
        copy_text=_copy_text(
            language=language,
            subject=subject,
            summary=summary,
            rows=rows,
            discrepancy=discrepancy,
            assistance=assistance,
            missing_text=missing_text,
            evidence=evidence,
            notice=notice,
            generation_notice=generation_notice,
        ),
        review_notice=notice,
        generation_notice=generation_notice,
        limitations=[
            DraftLimitationView(code=c, text=t.LIMITATION_TEXT[language][c])
            for c in t.ALL_LIMITATIONS
        ],
        generation=generation,
        facts_digest=facts_digest(basis),
        generated_at=now,
    )
