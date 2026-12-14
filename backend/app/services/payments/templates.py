"""Deterministic English warning templates (version 1).

The structured reason codes and numbers are the source of truth. This module only turns them into
sentences, and every number in a sentence is read from the structured fields. Wording rules: never
say or imply that a payment is safe, a recipient is verified, a scam or fraud is confirmed, or that
a payment was blocked or cancelled. Hindi arrives in Milestone 2.5. English is the only language.
"""

from decimal import Decimal

from app.schemas.analysis import AmountRole, InputType
from app.schemas.payment import (
    AmountSource,
    AmountsView,
    AssessmentOutcome,
    RecipientStatus,
    RecipientView,
    RelatedAmount,
    RelatedAmountReason,
    Signal,
    SignalCode,
    SignalSeverity,
    WarningMessage,
)
from app.services.payments.context import PaymentContext

TEMPLATE_VERSION = "1"
SUPPORTED_LANGUAGES = ("en",)

CLOSING = (
    "This check uses only the details provided. "
    "It does not verify the recipient or approve or block any payment."
)

ROLE_LABELS = {
    AmountRole.TOTAL_DUE: "total due",
    AmountRole.ALREADY_PAID: "already-paid amount",
    AmountRole.MINIMUM_DUE: "minimum due",
    AmountRole.LATE_FEE: "late fee",
    AmountRole.DISCOUNT: "discount",
    AmountRole.REFERENCE: "reference amount",
    AmountRole.REQUESTED: "requested amount",
}

HEADLINES = {
    SignalCode.SIGNIFICANT_OVERPAYMENT: "The amount is different from the one in your {source}",
    SignalCode.SIGNIFICANT_UNDERPAYMENT: "The amount is different from the one in your {source}",
    SignalCode.AMOUNT_MISMATCH: "The amount is different from the one in your {source}",
    SignalCode.SIGNIFICANT_CUSTOMER_CORRECTION: (
        "The amount you corrected is very different from what was read"
    ),
    SignalCode.RECIPIENT_MISMATCH: "The recipient is different from the one in your {source}",
    SignalCode.RECIPIENT_UNKNOWN: "The recipient could not be fully compared",
    SignalCode.RECIPIENT_NOT_COMPARABLE: "The recipient could not be fully compared",
    SignalCode.AMOUNT_CONFIRMATION_REQUIRED: "Please confirm the amount first",
    SignalCode.AMBIGUOUS_REQUESTED_AMOUNT: "Please confirm the amount first",
    SignalCode.COMPLETED_PAYMENT_CONTEXT: "This {source} says a payment was already received",
    SignalCode.CURRENCY_MISMATCH: "The currencies cannot be compared",
    SignalCode.INSUFFICIENT_PAYMENT_CONTEXT: "Not enough information to compare this payment",
}
NO_MISMATCH_HEADLINE = "No difference found in the details provided"

INSUFFICIENT_SENTENCES = {
    "unreadable_or_insufficient": (
        "The {source} could not be read well enough to find a payment amount."
    ),
    "no_payment_request": "The {source} does not appear to ask for a payment.",
    "no_amount_stated": "The {source} does not state an amount to pay.",
    "unsupported_amount_only": (
        "The {source} does not clearly support the amount that was read, so it was not used."
    ),
}


def format_inr(amount: Decimal) -> str:
    """``₹4,999``, ``₹1,250.50``. Indian digit grouping. Whole rupees have no decimals."""
    whole, _, paise = f"{amount:.2f}".partition(".")
    head, tail = (whole[:-3], whole[-3:]) if len(whole) > 3 else ("", whole)
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    digits = ",".join([*groups, tail]) if groups else tail
    return f"₹{digits}" if paise == "00" else f"₹{digits}.{paise}"


def source_word(context: PaymentContext) -> str:
    return "screenshot" if context.input_type is InputType.IMAGE else "message"


def _expected_phrase(context: PaymentContext, amounts: AmountsView) -> str:
    assert amounts.expected is not None
    shown = format_inr(amounts.expected.amount)
    if amounts.expected.source in (
        AmountSource.CUSTOMER_CONFIRMED,
        AmountSource.CUSTOMER_CORRECTED,
    ):
        return f"You confirmed {shown}"
    return f"Your {source_word(context)} mentions {shown}"


def _amount_sentence(code: SignalCode, context: PaymentContext, amounts: AmountsView) -> str:
    comparison = amounts.comparison
    assert comparison is not None and amounts.expected is not None
    proposed = format_inr(amounts.proposed.amount)
    difference = format_inr(comparison.difference)
    lead = f"{_expected_phrase(context, amounts)}, but you are about to pay {proposed}."
    if code is SignalCode.SIGNIFICANT_OVERPAYMENT:
        return f"{lead} You may be paying {difference} extra. Review the amount before continuing."
    if code is SignalCode.SIGNIFICANT_UNDERPAYMENT:
        confirmed = amounts.expected.source in (
            AmountSource.CUSTOMER_CONFIRMED,
            AmountSource.CUSTOMER_CORRECTED,
        )
        reference = "the amount you confirmed" if confirmed else "the amount mentioned"
        return f"{lead} That is {difference} less than {reference}."
    expected = format_inr(amounts.expected.amount)
    return (
        f"The amount you entered ({proposed}) is different from the expected amount ({expected})."
    )


def _related_sentence(related: RelatedAmount, context: PaymentContext, amounts: AmountsView) -> str:
    source = source_word(context)
    assert amounts.expected is not None
    expected = format_inr(amounts.expected.amount)
    confirmed = amounts.expected.source in (
        AmountSource.CUSTOMER_CONFIRMED,
        AmountSource.CUSTOMER_CORRECTED,
    )
    asks = f"You confirmed {expected}." if confirmed else f"It requests {expected}."
    hedge = "appears to " if related.uncertain else ""
    shown = format_inr(related.amount)
    reason = related.reason
    if reason is RelatedAmountReason.TOTAL_DUE:
        lists = "appears to list" if related.uncertain else "lists"
        says = "appears to say" if related.uncertain else "says"
        paid = ""
        if related.paid_amount is not None:
            paid = f", and {says} {format_inr(related.paid_amount)} has already been paid"
        return (
            f"The {source} {lists} a total due of {shown}{paid}. {asks} "
            "You appear to have entered the total due."
        )
    if reason is RelatedAmountReason.ALREADY_PAID:
        says = "appears to say" if related.uncertain else "says"
        return (
            f"The amount you entered matches an amount the {source} {says} was already paid. "
            f"{asks} You may be repeating an earlier payment."
        )
    if reason is RelatedAmountReason.OTHER_REQUESTED:
        return (
            f"The amount you entered matches another amount the {source} {hedge}asks for. "
            "Confirm which amount you meant to pay."
        )
    if reason is RelatedAmountReason.MULTIPLE:
        labels = ", ".join(ROLE_LABELS[role] for role in related.roles)
        return (
            f"The amount you entered matches more than one amount in the {source} ({labels}), "
            "so the reason for the difference cannot be determined."
        )
    label = ROLE_LABELS[related.roles[0]]
    return f"The amount you entered matches the {label} listed in the {source}. {asks}"


RECIPIENT_REASON_SENTENCES = {
    "expected_missing": (
        "The {source} does not name a recipient, so the payee you chose could not be compared."
    ),
    "expected_masked": (
        "The recipient in the {source} is only partly visible, so it could not be compared "
        "with the payee you chose."
    ),
    "expected_ambiguous": (
        "The recipient details in the {source} are unclear, so the payee you chose could not "
        "be compared."
    ),
    "expected_unlisted": (
        "The recipient named in the {source} is not in the synthetic demo directory, so it "
        "could not be compared."
    ),
    "proposed_missing": "No payee was entered, so the recipient could not be compared.",
    "proposed_masked": "The payee you entered is only partly shown, so it could not be compared.",
    "proposed_ambiguous": "The payee you entered is unclear, so it could not be compared.",
    "proposed_unlisted": (
        "The payee you chose is not in the synthetic demo directory, so it could not be "
        "compared with the {source}."
    ),
    "unlisted_identifier_match": (
        "The payee identifier matches the one in the {source}, but it is not in the synthetic "
        "demo directory, so it could not be checked further."
    ),
    "name_only_match": (
        "The recipient name matches, but a name alone cannot show who will receive the payment."
    ),
    "not_evaluated": "The recipient could not be confirmed from the {source}.",
}
REVIEW_RECIPIENT = " Review who you are paying."


def _recipient_sentence(signal: Signal, context: PaymentContext, view: RecipientView) -> str:
    source = source_word(context)
    if signal.code is SignalCode.RECIPIENT_MISMATCH:
        expected = (view.expected.display_name if view.expected else None) or "a different payee"
        proposed = (view.proposed.display_name if view.proposed else None) or "a different payee"
        return (
            f"The {source} points to {expected}, but the payee you chose is {proposed}. "
            "Check who you are paying."
        )
    text = RECIPIENT_REASON_SENTENCES.get(signal.reason)
    if text is None:
        text = RECIPIENT_REASON_SENTENCES["not_evaluated"]
    text = text.format(source=source)
    return text + REVIEW_RECIPIENT if signal.severity is SignalSeverity.REVIEW else text


def _correction_sentence(amounts: AmountsView, context: PaymentContext) -> str | None:
    """Keeps a customer correction visible so it cannot conceal the original reading."""
    expected = amounts.expected
    if (
        expected is None
        or expected.source is not AmountSource.CUSTOMER_CORRECTED
        or expected.original_extracted_amount is None
        or expected.original_extracted_amount == expected.amount
    ):
        return None
    original = format_inr(expected.original_extracted_amount)
    return (
        f"You corrected the amount from {original} (as read from the {source_word(context)}) "
        f"to {format_inr(expected.amount)}."
    )


def render_warning(
    *,
    outcome: AssessmentOutcome,
    signals: list[Signal],
    context: PaymentContext,
    amounts: AmountsView,
    recipient: RecipientView,
    language: str = "en",
) -> WarningMessage:
    """Build the headline and body from structured results. ``signals`` must already be sorted."""
    if language not in SUPPORTED_LANGUAGES:
        raise ValueError("unsupported language")
    source = source_word(context)
    codes = {s.code for s in signals}
    comparison = amounts.comparison

    sentences: list[str] = []
    significant = codes & {SignalCode.SIGNIFICANT_OVERPAYMENT, SignalCode.SIGNIFICANT_UNDERPAYMENT}
    related = comparison.related_amount if comparison is not None else None
    correction = _correction_sentence(amounts, context)
    if correction:
        sentences.append(correction)
    if comparison is not None and comparison.exact_match:
        proposed = format_inr(amounts.proposed.amount)
        confirmed = amounts.expected is not None and amounts.expected.source in (
            AmountSource.CUSTOMER_CONFIRMED,
            AmountSource.CUSTOMER_CORRECTED,
        )
        reference = "the amount you confirmed" if confirmed else "the amount mentioned"
        incomplete = any(
            s.code in (SignalCode.RECIPIENT_UNKNOWN, SignalCode.RECIPIENT_NOT_COMPARABLE)
            and s.severity is SignalSeverity.REVIEW
            for s in signals
        )
        tail = ", but the recipient check is incomplete" if incomplete else ""
        sentences.append(f"The amount you entered ({proposed}) matches {reference}{tail}.")
    for signal in signals:
        code = signal.code
        is_amount_sentence = code in significant or (
            code is SignalCode.AMOUNT_MISMATCH and not significant
        )
        if is_amount_sentence:
            sentences.append(_amount_sentence(code, context, amounts))
            if related is not None:  # the related sentence follows the amount sentence it explains
                sentences.append(_related_sentence(related, context, amounts))
        elif code in (
            SignalCode.AMOUNT_CONFIRMATION_REQUIRED,
            SignalCode.AMBIGUOUS_REQUESTED_AMOUNT,
        ):
            sentences.append(
                "Please confirm which amount you were asked to pay before we compare it."
            )
        elif code is SignalCode.SIGNIFICANT_CUSTOMER_CORRECTION:
            sentences.append(
                "That is a large change from the original reading, so check the amount against "
                f"your original {source} or bill before paying."
            )
        elif code is SignalCode.COMPLETED_PAYMENT_CONTEXT:
            sentences.append(
                f"This {source} says a payment was already received. Check before paying again."
            )
        elif code is SignalCode.CURRENCY_MISMATCH:
            sentences.append("The amounts are in different currencies, so they cannot be compared.")
        elif code is SignalCode.INSUFFICIENT_PAYMENT_CONTEXT:
            sentences.append(INSUFFICIENT_SENTENCES[signal.reason].format(source=source))
        elif code in (
            SignalCode.RECIPIENT_MISMATCH,
            SignalCode.RECIPIENT_UNKNOWN,
            SignalCode.RECIPIENT_NOT_COMPARABLE,
        ):
            sentences.append(_recipient_sentence(signal, context, recipient))
    if recipient.status is RecipientStatus.IDENTIFIER_MATCH:
        sentences.append("The recipient matches a synthetic demo directory entry.")

    sentences = [s for s in sentences if s]
    headline = NO_MISMATCH_HEADLINE
    if outcome is not AssessmentOutcome.NO_DETECTED_MISMATCH:
        top = next((s.code for s in signals if s.code in HEADLINES), None)
        headline = HEADLINES[top].format(source=source) if top else NO_MISMATCH_HEADLINE
    body = " ".join([*sentences, CLOSING])
    return WarningMessage(
        headline=headline, body=body, language="en", template_version=TEMPLATE_VERSION
    )
