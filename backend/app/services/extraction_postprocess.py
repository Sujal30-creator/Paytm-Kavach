"""Deterministic post-processing of a validated provider output.

Everything here is plain Python. The model proposes roles and text. Python decides the
requested amount, its grounding, the ambiguity flag, the status, and what is stored. The order
is: convert, ground, derive, check evidence, then redact, then truncate (redaction first so that
truncation can never leave part of a sensitive value visible).
"""

from decimal import Decimal

from app.ai.errors import ProviderOutputInvalid
from app.ai.wire import ModelExtraction, WireAmount
from app.core.redaction import redact_text
from app.core.textutil import match_key
from app.schemas.analysis import (
    SERVER_ONLY_INDICATORS,
    AmbiguityIndicator,
    AmountRole,
    AnalysisResult,
    AnalysisStatus,
    ClaimedRecipient,
    Currency,
    Evidence,
    ExtractedAmount,
    FinancialIntent,
    Grounding,
    InputType,
    ManipulationSignal,
    MessageCategory,
    Money,
    ScamAnalysis,
    ScamConcernLevel,
    SemanticPatternMatch,
    SignalStrength,
)
from app.services.money import (
    AmountError,
    check_currency,
    count_amount_mentions,
    ground_amount,
    parse_amount,
)

MAX_AMOUNTS = 10
MAX_EVIDENCE = 8
MAX_EVIDENCE_CHARS = 200
MAX_FACTS, MAX_FACT_CHARS = 8, 200
MAX_CONCERNS, MAX_CONCERN_CHARS = 6, 240
MAX_MISSING, MAX_MISSING_CHARS = 6, 200
MAX_STEPS, MAX_STEP_CHARS = 5, 200
MAX_PHRASES, MAX_PHRASE_CHARS = 5, 100
MAX_EXPLANATION_CHARS = 600
MAX_ORG_CHARS, MAX_PURPOSE_CHARS, MAX_NAME_CHARS = 120, 200, 120

MAX_EVIDENCE_WORDS = 4
MAX_SIGNAL_LABEL_CHARS = 60
MAX_RECOMMENDED_ACTION_CHARS = 400


def _run_scam_detection(source_text: str) -> ScamAnalysis | None:
    """Run the ML scam detector on normalised text. Returns None on any failure.

    This is called only for text input with sufficient content. It never raises: a classifier
    error degrades gracefully to no scam analysis rather than failing the whole request.
    """
    try:
        from app.ml.scam_detector import detect

        detection = detect(source_text)
        signals = []
        for sig in detection.signals:
            evidence = [
                w[:MAX_SIGNAL_LABEL_CHARS] for w in sig.matched_evidence[:MAX_EVIDENCE_WORDS]
            ]
            signals.append(
                ManipulationSignal(
                    kind=sig.kind,
                    label=sig.label[:MAX_SIGNAL_LABEL_CHARS],
                    strength=SignalStrength(sig.strength),
                    matched_evidence=evidence,
                )
            )
        action = (
            detection.recommended_action[:MAX_RECOMMENDED_ACTION_CHARS]
            if detection.recommended_action
            else None
        )
        return ScamAnalysis(
            concern_level=ScamConcernLevel(detection.risk_level),
            signals=signals,
            recommended_action=action,
        )
    except Exception:  # pragma: no cover – classifier failures must never break analysis
        return None


def _run_semantic_matching(source_text: str) -> list[SemanticPatternMatch]:
    """Match normalised text semantically against the curated scam pattern library."""
    try:
        from app.ml.semantic_matcher import match_semantic_patterns

        matches = match_semantic_patterns(source_text)
        return [
            SemanticPatternMatch(
                pattern_id=m.pattern.pattern_id,
                pattern_title=m.pattern.pattern_title,
                pattern_title_hi=m.pattern.pattern_title_hi,
                category=m.pattern.category,
                match_strength=SignalStrength(m.strength),
                common_characteristics=list(m.pattern.common_characteristics),
                common_characteristics_hi=list(m.pattern.common_characteristics_hi),
                matched_cues=list(m.matched_cues),
                guidance=m.pattern.guidance,
                guidance_hi=m.pattern.guidance_hi,
            )
            for m in matches
        ]
    except Exception:  # pragma: no cover – semantic matcher failures must never break analysis
        return []


def run_local_pattern_checks(text: str) -> tuple[ScamAnalysis | None, list[SemanticPatternMatch]]:
    """Run both local ML checks (Feature 1 + Feature 3) on arbitrary normalised text."""
    return _run_scam_detection(text), _run_semantic_matching(text)


REQUESTED_AMOUNT_MISSING = "The requested amount is not stated."
INSUFFICIENT_MISSING = "The input did not contain enough readable financial information."
INSUFFICIENT_EXPLANATION = (
    "There was not enough readable information to extract payment details. "
    "Nothing in this result says the request is safe or unsafe."
)
DEFAULT_EXPLANATION = (
    "The input was analysed. This analysis cannot confirm that the sender or recipient is genuine."
)


def _clean(value: str | None, limit: int) -> str | None:
    """Strip, redact, then truncate. Blank becomes ``None``."""
    if value is None:
        return None
    value = redact_text(value.strip())[:limit].rstrip()
    return value or None


def _clean_list(values: list[str], max_items: int, limit: int) -> list[str]:
    cleaned: list[str] = []
    for value in values:
        item = _clean(value, limit)
        if item and item not in cleaned:
            cleaned.append(item)
        if len(cleaned) == max_items:
            break
    return cleaned


def _currency(raw: str | None) -> Currency | None:
    if raw is None:
        return None
    value = raw.strip()
    if value.upper() == "INR":
        return Currency.INR
    if value.lower() == "other":
        return Currency.OTHER
    return None  # anything else is not a recognised currency: unknown stays null


def _convert_amount(
    wire: WireAmount, *, source_text: str | None, input_type: InputType, max_amount: Decimal
) -> ExtractedAmount:
    try:
        value = parse_amount(wire.value, max_amount=max_amount)
    except AmountError as exc:
        raise ProviderOutputInvalid(f"amount_{exc.reason}") from None
    snippet = (wire.evidence_text or "").strip() or None
    if (
        snippet is not None
        and input_type == InputType.TEXT
        and source_text is not None
        and match_key(snippet) not in match_key(source_text)
    ):
        snippet = None  # not a verbatim excerpt: keep the amount, drop the unverifiable quote
    grounding = ground_amount(
        value, evidence_text=snippet, source_text=source_text, input_type=input_type
    )
    return ExtractedAmount(
        amount=value,
        currency=check_currency(
            _currency(wire.currency), source_text=source_text, input_type=input_type
        ),
        role=wire.role,
        evidence_text=_clean(snippet, MAX_EVIDENCE_CHARS),
        grounding=grounding,
    )


def _same_mention_evidence(group: list[ExtractedAmount], source_key: str | None) -> bool:
    """True if every entry cites the same verbatim quote and that quote occurs only once."""
    if source_key is None:
        return False
    quotes = {match_key(a.evidence_text) for a in group if a.evidence_text}
    if len(quotes) != 1 or any(not a.evidence_text for a in group):
        return False
    return source_key.count(next(iter(quotes))) == 1


def _mention_capacity(
    group: list[ExtractedAmount], source_text: str | None, source_key: str | None
) -> int:
    """How many separate mentions the evidence can support for a group of identical entries."""
    first = group[0]
    if first.grounding == Grounding.NOT_GROUNDED:
        return 1  # the number is not in the text, so there is no mention to count
    if _same_mention_evidence(group, source_key):
        return 1  # every entry points at one located quote
    if first.grounding == Grounding.GROUNDED and source_text is not None:
        return max(1, count_amount_mentions(source_text, first.amount))
    return len(group)  # images, amounts in words, missing quotes: the evidence cannot tell


def _dedupe(amounts: list[ExtractedAmount], source_text: str | None) -> list[ExtractedAmount]:
    """Collapse repeated extractions of ONE mention, never separate mentions.

    Entries are only candidates for collapsing when amount, currency and role are identical. Then
    the original evidence decides how many real mentions there can be:

    * the entries cite one quote that occurs once in the text, or the number occurs once in the
      text: they are one mention extracted twice, and are collapsed;
    * the number occurs several times and the quotes do not settle it ("pay INR 500 for rent and
      INR 500 for water"): the entries are kept as separate obligations. Several requested entries
      are then reported as an ambiguous amount, and amounts are never added together;
    * images, amounts written in words and missing quotes cannot be counted: the entries are kept
      and the uncertainty is preserved.

    Different amounts, different currencies and different roles are never merged.
    """
    source_key = match_key(source_text) if source_text is not None else None
    groups: dict[tuple[object, ...], list[ExtractedAmount]] = {}
    for amount in amounts:
        groups.setdefault((amount.amount, amount.currency, amount.role), []).append(amount)
    keep: set[int] = set()
    for group in groups.values():
        capacity = _mention_capacity(group, source_text, source_key)
        keep.update(id(entry) for entry in group[:capacity])
    return [amount for amount in amounts if id(amount) in keep]


def _derive_amounts(
    amounts: list[ExtractedAmount],
) -> tuple[ExtractedAmount | None, bool, bool]:
    """Return (requested amount, ambiguity, a requested amount was demoted as ungrounded).

    Roles come from the model. Nothing here compares amounts by position or size.
    """
    demoted_requested = False
    adjusted: list[ExtractedAmount] = []
    for amount in amounts:
        if amount.grounding == Grounding.NOT_GROUNDED:
            demoted_requested = demoted_requested or amount.role == AmountRole.REQUESTED
            amount = amount.model_copy(update={"role": AmountRole.UNCLEAR})
        adjusted.append(amount)
    amounts[:] = adjusted

    requested = [a for a in amounts if a.role == AmountRole.REQUESTED]
    unclear = [a for a in amounts if a.role == AmountRole.UNCLEAR]
    if len(requested) == 1:
        return requested[0], False, demoted_requested
    if len(requested) >= 2 or unclear:
        return None, True, demoted_requested
    return None, False, demoted_requested


def _evidence(
    wire: ModelExtraction, *, source_text: str | None, input_type: InputType
) -> list[Evidence]:
    items: list[Evidence] = []
    seen: set[str] = set()
    source_key = match_key(source_text) if source_text is not None else None
    for snippet in wire.evidence:
        snippet = snippet.strip()
        if not snippet:
            continue
        if input_type == InputType.TEXT and source_key is not None:
            if match_key(snippet) not in source_key:
                continue  # not a verbatim excerpt of the submitted text
            found: bool | None = True
        else:
            found = None
        cleaned = _clean(snippet, MAX_EVIDENCE_CHARS)
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            items.append(Evidence(text=cleaned, found_in_input=found))
        if len(items) == MAX_EVIDENCE:
            break
    return items


def postprocess(
    wire: ModelExtraction,
    *,
    input_type: InputType,
    source_text: str | None,
    max_money_amount: Decimal,
) -> tuple[AnalysisResult, AnalysisStatus]:
    """Turn a validated provider output into the stored, minimised result and its status.

    ``source_text`` is the normalised submitted text for text input, ``None`` for images.
    Raises ``ProviderOutputInvalid`` for amounts that cannot be accepted.
    """
    sufficient = wire.sufficient_input
    status = AnalysisStatus.COMPLETED if sufficient else AnalysisStatus.INSUFFICIENT_INPUT

    model_indicators = [
        i for i in dict.fromkeys(wire.ambiguity_indicators) if i not in SERVER_ONLY_INDICATORS
    ]
    missing = _clean_list(wire.missing_information, MAX_MISSING, MAX_MISSING_CHARS)
    steps = _clean_list(wire.suggested_next_steps, MAX_STEPS, MAX_STEP_CHARS)

    if not sufficient:
        # Insufficient input: no payment details survive, whatever the provider returned.
        explanation = _clean(wire.explanation, MAX_EXPLANATION_CHARS) or INSUFFICIENT_EXPLANATION
        result = AnalysisResult(
            detected_language=wire.detected_language,
            financial_intent=FinancialIntent.CANNOT_DETERMINE,
            message_category=MessageCategory.CANNOT_DETERMINE,
            missing_information=missing or [INSUFFICIENT_MISSING],
            ambiguity_indicators=model_indicators,
            explanation=explanation,
            suggested_next_steps=steps,
        )
        return result, status

    amounts = [
        _convert_amount(
            wire_amount,
            source_text=source_text,
            input_type=input_type,
            max_amount=max_money_amount,
        )
        for wire_amount in wire.amounts[:MAX_AMOUNTS]
    ]
    amounts = _dedupe(amounts, source_text)
    requested, ambiguous, demoted = _derive_amounts(amounts)

    indicators = list(model_indicators)
    if ambiguous:
        indicators.append(AmbiguityIndicator.AMOUNT_AMBIGUOUS)
    if demoted:
        indicators.append(AmbiguityIndicator.REQUESTED_AMOUNT_UNGROUNDED)

    if (
        requested is None
        and not ambiguous
        and wire.financial_intent == FinancialIntent.PAYMENT_REQUEST
        and REQUESTED_AMOUNT_MISSING not in missing
    ):
        missing = [*missing[: MAX_MISSING - 1], REQUESTED_AMOUNT_MISSING]

    name = _clean(wire.claimed_recipient_name, MAX_NAME_CHARS)
    handle = _clean(wire.claimed_recipient_handle, MAX_NAME_CHARS)  # masks non-synthetic handles
    recipient = ClaimedRecipient(name=name, handle=handle) if (name or handle) else None

    result = AnalysisResult(
        detected_language=wire.detected_language,
        financial_intent=wire.financial_intent,
        message_category=wire.message_category,
        claimed_organisation=_clean(wire.claimed_organisation, MAX_ORG_CHARS),
        claimed_recipient=recipient,
        payment_purpose=_clean(wire.payment_purpose, MAX_PURPOSE_CHARS),
        requested_amount=(
            Money(amount=requested.amount, currency=requested.currency) if requested else None
        ),
        requested_amount_grounding=requested.grounding if requested else None,
        amount_ambiguity=ambiguous,
        amounts=amounts,
        deadlines=_clean_list(wire.deadlines, MAX_PHRASES, MAX_PHRASE_CHARS),
        urgency_indicators=_clean_list(wire.urgency_indicators, MAX_PHRASES, MAX_PHRASE_CHARS),
        evidence=_evidence(wire, source_text=source_text, input_type=input_type),
        observed_facts=_clean_list(wire.observed_facts, MAX_FACTS, MAX_FACT_CHARS),
        inferred_concerns=_clean_list(wire.inferred_concerns, MAX_CONCERNS, MAX_CONCERN_CHARS),
        missing_information=missing,
        ambiguity_indicators=indicators,
        explanation=_clean(wire.explanation, MAX_EXPLANATION_CHARS) or DEFAULT_EXPLANATION,
        suggested_next_steps=steps,
        scam_analysis=(
            _run_scam_detection(source_text)
            if input_type == InputType.TEXT and source_text
            else None
        ),
        semantic_patterns=(
            _run_semantic_matching(source_text)
            if input_type == InputType.TEXT and source_text
            else []
        ),
    )
    return result, status
