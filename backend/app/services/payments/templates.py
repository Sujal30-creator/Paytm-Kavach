"""Deterministic warning templates (version 1) in English and Hindi.

The structured reason codes and numbers are the source of truth. This module only turns them into
sentences, and every number in a sentence is read from the structured fields. Wording rules: never
say or imply that a payment is safe, a recipient is verified, a scam or fraud is confirmed, or that
a payment was blocked or cancelled.

Languages: ``en`` (default) and ``hi``. Each language is one catalogue of sentences with the same
keys, so the two cannot drift apart structurally (a test checks the keys and the placeholders). The
chosen language changes wording only. Signals, outcomes, reason codes, amounts, currency codes,
identifiers and action codes are identical in every language. Digits stay ASCII and the rupee sign
and Indian digit grouping are the same in both. Merchant names come from the synthetic directory and
are never translated. The Hindi text is a first draft written for the demonstration and has not
been reviewed by native speakers.
"""

from decimal import Decimal

from app.schemas.analysis import InputType
from app.schemas.payment import (
    AmountSource,
    AmountsView,
    AssessmentOutcome,
    LocalisedNote,
    RecipientStatus,
    RecipientView,
    RecommendedAction,
    RelatedAmount,
    RelatedAmountReason,
    Signal,
    SignalCode,
    SignalSeverity,
    WarningMessage,
)
from app.services.payments.context import PaymentContext

TEMPLATE_VERSION = "1"
SUPPORTED_LANGUAGES = ("en", "hi")

EN = {
    "source_message": "message",
    "source_screenshot": "screenshot",
    "closing": (
        "This check uses only the details provided. "
        "It does not verify the recipient or approve or block any payment."
    ),
    "headline_amount": "The amount is different from the one in your {source}",
    "headline_correction": "The amount you corrected is very different from what was read",
    "headline_recipient_mismatch": "The recipient is different from the one in your {source}",
    "headline_recipient_unclear": "The recipient could not be fully compared",
    "headline_confirm": "Please confirm the amount first",
    "headline_completed": "This {source} says a payment was already received",
    "headline_currency": "The currencies cannot be compared",
    "headline_insufficient": "Not enough information to compare this payment",
    "headline_no_mismatch": "No difference found in the details provided",
    "insufficient_unreadable_or_insufficient": (
        "The {source} could not be read well enough to find a payment amount."
    ),
    "insufficient_no_payment_request": "The {source} does not appear to ask for a payment.",
    "insufficient_no_amount_stated": "The {source} does not state an amount to pay.",
    "insufficient_unsupported_amount_only": (
        "The {source} does not clearly support the amount that was read, so it was not used."
    ),
    "you_confirmed": "You confirmed {amount}",
    "source_mentions": "Your {source} mentions {amount}",
    "lead": "{expected}, but you are about to pay {proposed}.",
    "over": "{lead} You may be paying {difference} extra. Review the amount before continuing.",
    "under": "{lead} That is {difference} less than {reference}.",
    "ref_confirmed": "the amount you confirmed",
    "ref_mentioned": "the amount mentioned",
    "mismatch_plain": (
        "The amount you entered ({proposed}) is different from the expected amount ({expected})."
    ),
    "asks_confirmed": "You confirmed {expected}.",
    "asks_requested": "It requests {expected}.",
    "related_total_due": (
        "The {source} lists a total due of {shown}{paid}. {asks} "
        "You appear to have entered the total due."
    ),
    "related_total_due_uncertain": (
        "The {source} appears to list a total due of {shown}{paid}. {asks} "
        "You appear to have entered the total due."
    ),
    "paid_clause": ", and says {amount} has already been paid",
    "paid_clause_uncertain": ", and appears to say {amount} has already been paid",
    "related_already_paid": (
        "The amount you entered matches an amount the {source} says was already paid. "
        "{asks} You may be repeating an earlier payment."
    ),
    "related_already_paid_uncertain": (
        "The amount you entered matches an amount the {source} appears to say was already paid. "
        "{asks} You may be repeating an earlier payment."
    ),
    "related_other_requested": (
        "The amount you entered matches another amount the {source} asks for. "
        "Confirm which amount you meant to pay."
    ),
    "related_other_requested_uncertain": (
        "The amount you entered matches another amount the {source} appears to ask for. "
        "Confirm which amount you meant to pay."
    ),
    "related_multiple": (
        "The amount you entered matches more than one amount in the {source} ({labels}), "
        "so the reason for the difference cannot be determined."
    ),
    "related_single": "The amount you entered matches the {label} listed in the {source}. {asks}",
    "role_total_due": "total due",
    "role_already_paid": "already-paid amount",
    "role_minimum_due": "minimum due",
    "role_late_fee": "late fee",
    "role_discount": "discount",
    "role_reference": "reference amount",
    "role_requested": "requested amount",
    "recipient_expected_missing": (
        "The {source} does not name a recipient, so the payee you chose could not be compared."
    ),
    "recipient_expected_masked": (
        "The recipient in the {source} is only partly visible, so it could not be compared "
        "with the payee you chose."
    ),
    "recipient_expected_ambiguous": (
        "The recipient details in the {source} are unclear, so the payee you chose could not "
        "be compared."
    ),
    "recipient_expected_missing_no_payee": (
        "The {source} does not name a recipient and no payee was entered, so the recipient "
        "could not be compared."
    ),
    "recipient_expected_masked_no_payee": (
        "The recipient in the {source} is only partly visible and no payee was entered, so it "
        "could not be compared."
    ),
    "recipient_expected_ambiguous_no_payee": (
        "The recipient details in the {source} are unclear and no payee was entered, so they "
        "could not be compared."
    ),
    "recipient_expected_unlisted": (
        "The recipient named in the {source} is not in the synthetic demo directory, so it "
        "could not be compared."
    ),
    "recipient_proposed_missing": "No payee was entered, so the recipient could not be compared.",
    "recipient_proposed_masked": (
        "The payee you entered is only partly shown, so it could not be compared."
    ),
    "recipient_proposed_ambiguous": (
        "The payee you entered is unclear, so it could not be compared."
    ),
    "recipient_proposed_unlisted": (
        "The payee you chose is not in the synthetic demo directory, so it could not be "
        "compared with the {source}."
    ),
    "recipient_unlisted_identifier_match": (
        "The payee identifier matches the one in the {source}, but it is not in the synthetic "
        "demo directory, so it could not be checked further."
    ),
    "recipient_name_only_match": (
        "The recipient name matches, but a name alone cannot show who will receive the payment."
    ),
    "recipient_not_evaluated": "The recipient could not be confirmed from the {source}.",
    "review_recipient": " Review who you are paying.",
    "recipient_mismatch": (
        "The {source} points to {expected}, but the payee you chose is {proposed}. "
        "Check who you are paying."
    ),
    "a_different_payee": "a different payee",
    "correction": (
        "You corrected the amount from {original} (as read from the {source}) to {corrected}."
    ),
    "correction_large": (
        "That is a large change from the original reading, so check the amount against "
        "your original {source} or bill before paying."
    ),
    "exact_match": "The amount you entered ({proposed}) matches {reference}{tail}.",
    "exact_match_tail": ", but the recipient check is incomplete",
    "confirm_first": "Please confirm which amount you were asked to pay before we compare it.",
    "completed": "This {source} says a payment was already received. Check before paying again.",
    "currency": "The amounts are in different currencies, so they cannot be compared.",
    "directory_match": "The recipient matches a synthetic demo directory entry.",
    "limit_amount_read_from_image": (
        "The amount was read from a screenshot and may contain reading errors."
    ),
    "limit_customer_corrected_amount": "The expected amount is the amount you entered yourself.",
    "limit_expected_currency_unstated": "The currency of the expected amount was not stated.",
    "limit_thresholds_not_validated": (
        "What counts as a significant difference is a demonstration setting, "
        "not a tested measure of risk."
    ),
    "limit_paid_amount_not_verified": (
        "The already-paid amount is only what the message or screenshot states. "
        "It has not been checked."
    ),
    "limit_recipient_not_verified": (
        "The recipient was not independently checked. A directory match means only that it "
        "matches a synthetic demo entry."
    ),
    "limit_directory_is_synthetic": (
        "The demo directory is synthetic. It contains fictional merchants only."
    ),
    "action_review_amount": "Review the amount",
    "action_review_recipient": "Review the recipient",
    "action_confirm_amount": "Confirm the amount",
    "action_check_official_source": "Check with the official source",
    "action_cancel_payment": "Consider cancelling this payment",
}

HI = {
    "source_message": "संदेश",
    "source_screenshot": "स्क्रीनशॉट",
    "closing": (
        "इस जाँच में केवल दी गई जानकारी का उपयोग हुआ है। "
        "यह प्राप्तकर्ता की पुष्टि नहीं करती और किसी भुगतान को मंज़ूर या रोकती नहीं है।"
    ),
    "headline_amount": "यह राशि आपके {source} में बताई गई राशि से अलग है",
    "headline_correction": "आपकी सुधारी हुई राशि, पढ़ी गई राशि से काफ़ी अलग है",
    "headline_recipient_mismatch": ("प्राप्तकर्ता आपके {source} में बताए गए प्राप्तकर्ता से अलग है"),
    "headline_recipient_unclear": "प्राप्तकर्ता की पूरी तुलना नहीं हो सकी",
    "headline_confirm": "पहले कृपया राशि की पुष्टि करें",
    "headline_completed": "इस {source} के अनुसार भुगतान पहले ही मिल चुका है",
    "headline_currency": "इन मुद्राओं की तुलना नहीं हो सकती",
    "headline_insufficient": "इस भुगतान की तुलना के लिए पर्याप्त जानकारी नहीं है",
    "headline_no_mismatch": "दी गई जानकारी में कोई अंतर नहीं मिला",
    "insufficient_unreadable_or_insufficient": (
        "इस {source} को इतना साफ़ नहीं पढ़ा जा सका कि भुगतान की राशि मिल सके।"
    ),
    "insufficient_no_payment_request": "यह {source} भुगतान माँगता हुआ नहीं लगता।",
    "insufficient_no_amount_stated": "इस {source} में भुगतान की कोई राशि नहीं बताई गई है।",
    "insufficient_unsupported_amount_only": (
        "इस {source} से पढ़ी गई राशि का पर्याप्त आधार नहीं मिला, इसलिए उसका उपयोग नहीं किया गया।"
    ),
    "you_confirmed": "आपने {amount} की पुष्टि की थी",
    "source_mentions": "आपके {source} में {amount} का उल्लेख है",
    "lead": "{expected}, लेकिन आप {proposed} का भुगतान करने वाले हैं।",
    "over": "{lead} आप {difference} अतिरिक्त भुगतान कर सकते हैं। आगे बढ़ने से पहले राशि जाँच लें।",
    "under": "{lead} यह {reference} से {difference} कम है।",
    "ref_confirmed": "आपके द्वारा पुष्टि की गई राशि",
    "ref_mentioned": "बताई गई राशि",
    "mismatch_plain": ("आपके द्वारा दर्ज की गई राशि ({proposed}) अपेक्षित राशि ({expected}) से अलग है।"),
    "asks_confirmed": "आपने {expected} की पुष्टि की थी।",
    "asks_requested": "इसमें {expected} माँगे गए हैं।",
    "related_total_due": (
        "इस {source} में कुल देय राशि {shown} लिखी है{paid}। {asks} "
        "ऐसा प्रतीत होता है कि आपने कुल देय राशि दर्ज की है।"
    ),
    "related_total_due_uncertain": (
        "इस {source} में कुल देय राशि {shown} लिखी प्रतीत होती है{paid}। {asks} "
        "ऐसा प्रतीत होता है कि आपने कुल देय राशि दर्ज की है।"
    ),
    "paid_clause": ", और {amount} पहले ही चुकाए जा चुके हैं",
    "paid_clause_uncertain": ", और {amount} पहले ही चुकाए जा चुके प्रतीत होते हैं",
    "related_already_paid": (
        "आपने जो राशि दर्ज की है, वह उस राशि से मेल खाती है जो इस {source} के अनुसार "
        "पहले ही चुकाई जा चुकी है। {asks} हो सकता है कि आप पहले किया गया भुगतान दोहरा रहे हों।"
    ),
    "related_already_paid_uncertain": (
        "आपने जो राशि दर्ज की है, वह उस राशि से मेल खाती है जो इस {source} के अनुसार "
        "पहले ही चुकाई जा चुकी प्रतीत होती है। {asks} "
        "हो सकता है कि आप पहले किया गया भुगतान दोहरा रहे हों।"
    ),
    "related_other_requested": (
        "आपने जो राशि दर्ज की है, वह इस {source} में माँगी गई दूसरी राशि से मेल खाती है। "
        "कृपया तय करें कि आप कौन-सी राशि चुकाना चाहते थे।"
    ),
    "related_other_requested_uncertain": (
        "आपने जो राशि दर्ज की है, वह इस {source} में माँगी गई प्रतीत होने वाली दूसरी राशि से "
        "मेल खाती है। कृपया तय करें कि आप कौन-सी राशि चुकाना चाहते थे।"
    ),
    "related_multiple": (
        "आपने जो राशि दर्ज की है, वह इस {source} की एक से अधिक राशियों ({labels}) से मेल "
        "खाती है, इसलिए अंतर का कारण तय नहीं किया जा सकता।"
    ),
    "related_single": ("आपने जो राशि दर्ज की है, वह इस {source} में दी गई {label} से मेल खाती है। {asks}"),
    "role_total_due": "कुल देय राशि",
    "role_already_paid": "पहले चुकाई गई राशि",
    "role_minimum_due": "न्यूनतम देय राशि",
    "role_late_fee": "विलंब शुल्क",
    "role_discount": "छूट",
    "role_reference": "संदर्भ राशि",
    "role_requested": "माँगी गई राशि",
    "recipient_expected_missing": (
        "इस {source} में प्राप्तकर्ता का नाम नहीं है, इसलिए आपके चुने हुए प्राप्तकर्ता से तुलना नहीं हो सकी।"
    ),
    "recipient_expected_masked": (
        "इस {source} में प्राप्तकर्ता की जानकारी केवल आंशिक रूप से दिख रही है, इसलिए आपके चुने "
        "हुए प्राप्तकर्ता से तुलना नहीं हो सकी।"
    ),
    "recipient_expected_ambiguous": (
        "इस {source} में प्राप्तकर्ता की जानकारी स्पष्ट नहीं है, इसलिए आपके चुने हुए "
        "प्राप्तकर्ता से तुलना नहीं हो सकी।"
    ),
    "recipient_expected_missing_no_payee": (
        "इस {source} में प्राप्तकर्ता का नाम नहीं है और कोई प्राप्तकर्ता दर्ज भी नहीं किया गया, "
        "इसलिए तुलना नहीं हो सकी।"
    ),
    "recipient_expected_masked_no_payee": (
        "इस {source} में प्राप्तकर्ता की जानकारी केवल आंशिक रूप से दिख रही है और कोई प्राप्तकर्ता "
        "दर्ज नहीं किया गया, इसलिए तुलना नहीं हो सकी।"
    ),
    "recipient_expected_ambiguous_no_payee": (
        "इस {source} में प्राप्तकर्ता की जानकारी स्पष्ट नहीं है और कोई प्राप्तकर्ता दर्ज नहीं "
        "किया गया, इसलिए तुलना नहीं हो सकी।"
    ),
    "recipient_expected_unlisted": (
        "इस {source} में बताया गया प्राप्तकर्ता सिंथेटिक डेमो निर्देशिका में नहीं है, इसलिए तुलना नहीं हो सकी।"
    ),
    "recipient_proposed_missing": "कोई प्राप्तकर्ता दर्ज नहीं किया गया, इसलिए तुलना नहीं हो सकी।",
    "recipient_proposed_masked": (
        "आपके दर्ज किए गए प्राप्तकर्ता की जानकारी केवल आंशिक रूप से दिख रही है, इसलिए तुलना नहीं हो सकी।"
    ),
    "recipient_proposed_ambiguous": (
        "आपके दर्ज किए गए प्राप्तकर्ता की जानकारी स्पष्ट नहीं है, इसलिए तुलना नहीं हो सकी।"
    ),
    "recipient_proposed_unlisted": (
        "आपका चुना हुआ प्राप्तकर्ता सिंथेटिक डेमो निर्देशिका में नहीं है, इसलिए इस {source} से "
        "उसकी तुलना नहीं हो सकी।"
    ),
    "recipient_unlisted_identifier_match": (
        "प्राप्तकर्ता का पहचानकर्ता इस {source} वाले पहचानकर्ता से मेल खाता है, लेकिन वह "
        "सिंथेटिक डेमो निर्देशिका में नहीं है, इसलिए आगे जाँच नहीं हो सकी।"
    ),
    "recipient_name_only_match": (
        "प्राप्तकर्ता का नाम मेल खाता है, लेकिन केवल नाम से यह पता नहीं चलता कि भुगतान किसे मिलेगा।"
    ),
    "recipient_not_evaluated": "इस {source} से प्राप्तकर्ता की पुष्टि नहीं हो सकी।",
    "review_recipient": " कृपया देखें कि आप किसे भुगतान कर रहे हैं।",
    "recipient_mismatch": (
        "इस {source} में {expected} का संकेत है, लेकिन आपने जो प्राप्तकर्ता चुना है वह "
        "{proposed} है। कृपया जाँच लें कि आप किसे भुगतान कर रहे हैं।"
    ),
    "a_different_payee": "कोई अलग प्राप्तकर्ता",
    "correction": ("आपने राशि {original} (इस {source} से पढ़ी गई) से बदलकर {corrected} कर दी है।"),
    "correction_large": (
        "यह मूल रूप से पढ़ी गई राशि से बड़ा बदलाव है, इसलिए भुगतान से पहले राशि को अपने मूल "
        "{source} या बिल से मिला लें।"
    ),
    "exact_match": "आपके द्वारा दर्ज की गई राशि ({proposed}) {reference} से मेल खाती है{tail}।",
    "exact_match_tail": ", लेकिन प्राप्तकर्ता की जाँच अधूरी है",
    "confirm_first": ("तुलना से पहले कृपया बताएँ कि आपसे किस राशि का भुगतान माँगा गया था।"),
    "completed": ("इस {source} के अनुसार भुगतान पहले ही मिल चुका है। दोबारा भुगतान करने से पहले जाँच लें।"),
    "currency": "राशियाँ अलग-अलग मुद्राओं में हैं, इसलिए उनकी तुलना नहीं हो सकती।",
    "directory_match": "प्राप्तकर्ता सिंथेटिक डेमो निर्देशिका की एक प्रविष्टि से मेल खाता है।",
    "limit_amount_read_from_image": ("यह राशि स्क्रीनशॉट से पढ़ी गई है, इसलिए पढ़ने में गलती हो सकती है।"),
    "limit_customer_corrected_amount": "अपेक्षित राशि वही है जो आपने खुद दर्ज की है।",
    "limit_expected_currency_unstated": "अपेक्षित राशि की मुद्रा नहीं बताई गई थी।",
    "limit_thresholds_not_validated": (
        "\u201cबड़े अंतर\u201d की सीमा केवल डेमो के लिए तय की गई है। "
        "यह जोखिम मापने का जाँचा-परखा तरीका नहीं है।"
    ),
    "limit_paid_amount_not_verified": (
        "पहले चुकाई गई राशि वही है जो संदेश या स्क्रीनशॉट में लिखी है। उसकी जाँच नहीं की गई है।"
    ),
    "limit_recipient_not_verified": (
        "प्राप्तकर्ता की स्वतंत्र रूप से जाँच नहीं की गई है। निर्देशिका से मेल का मतलब केवल इतना "
        "है कि वह एक सिंथेटिक डेमो प्रविष्टि से मिलता है।"
    ),
    "limit_directory_is_synthetic": ("डेमो निर्देशिका सिंथेटिक है और उसमें केवल काल्पनिक व्यापारी हैं।"),
    "action_review_amount": "राशि जाँचें",
    "action_review_recipient": "प्राप्तकर्ता जाँचें",
    "action_confirm_amount": "राशि की पुष्टि करें",
    "action_check_official_source": "आधिकारिक स्रोत से जाँच करें",
    "action_cancel_payment": "इस भुगतान को रद्द करने पर विचार करें",
}

CATALOGUES = {"en": EN, "hi": HI}
CLOSING = EN["closing"]  # kept for callers that import the English closing sentence

HEADLINE_KEYS = {
    SignalCode.SIGNIFICANT_OVERPAYMENT: "headline_amount",
    SignalCode.SIGNIFICANT_UNDERPAYMENT: "headline_amount",
    SignalCode.AMOUNT_MISMATCH: "headline_amount",
    SignalCode.SIGNIFICANT_CUSTOMER_CORRECTION: "headline_correction",
    SignalCode.RECIPIENT_MISMATCH: "headline_recipient_mismatch",
    SignalCode.RECIPIENT_UNKNOWN: "headline_recipient_unclear",
    SignalCode.RECIPIENT_NOT_COMPARABLE: "headline_recipient_unclear",
    SignalCode.AMOUNT_CONFIRMATION_REQUIRED: "headline_confirm",
    SignalCode.AMBIGUOUS_REQUESTED_AMOUNT: "headline_confirm",
    SignalCode.COMPLETED_PAYMENT_CONTEXT: "headline_completed",
    SignalCode.CURRENCY_MISMATCH: "headline_currency",
    SignalCode.INSUFFICIENT_PAYMENT_CONTEXT: "headline_insufficient",
}
RECIPIENT_REASONS = frozenset(
    {
        "expected_missing",
        "expected_masked",
        "expected_ambiguous",
        "expected_unlisted",
        "proposed_missing",
        "proposed_masked",
        "proposed_ambiguous",
        "proposed_unlisted",
        "unlisted_identifier_match",
        "name_only_match",
        "not_evaluated",
    }
)
INSUFFICIENT_REASONS = frozenset(
    {
        "unreadable_or_insufficient",
        "no_payment_request",
        "no_amount_stated",
        "unsupported_amount_only",
    }
)


def catalogue(language: str) -> dict[str, str]:
    if language not in CATALOGUES:
        raise ValueError("unsupported language")
    return CATALOGUES[language]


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


def source_word(context: PaymentContext, language: str = "en") -> str:
    key = "source_screenshot" if context.input_type is InputType.IMAGE else "source_message"
    return catalogue(language)[key]


def _is_confirmed(amounts: AmountsView) -> bool:
    return amounts.expected is not None and amounts.expected.source in (
        AmountSource.CUSTOMER_CONFIRMED,
        AmountSource.CUSTOMER_CORRECTED,
    )


def _expected_phrase(context: PaymentContext, amounts: AmountsView, t: dict, lang: str) -> str:
    assert amounts.expected is not None
    shown = format_inr(amounts.expected.amount)
    if _is_confirmed(amounts):
        return t["you_confirmed"].format(amount=shown)
    return t["source_mentions"].format(source=source_word(context, lang), amount=shown)


def _amount_sentence(
    code: SignalCode, context: PaymentContext, amounts: AmountsView, lang: str
) -> str:
    t = catalogue(lang)
    comparison = amounts.comparison
    assert comparison is not None and amounts.expected is not None
    proposed = format_inr(amounts.proposed.amount)
    difference = format_inr(comparison.difference)
    lead = t["lead"].format(expected=_expected_phrase(context, amounts, t, lang), proposed=proposed)
    if code is SignalCode.SIGNIFICANT_OVERPAYMENT:
        return t["over"].format(lead=lead, difference=difference)
    if code is SignalCode.SIGNIFICANT_UNDERPAYMENT:
        reference = t["ref_confirmed"] if _is_confirmed(amounts) else t["ref_mentioned"]
        return t["under"].format(lead=lead, difference=difference, reference=reference)
    expected = format_inr(amounts.expected.amount)
    return t["mismatch_plain"].format(proposed=proposed, expected=expected)


def _related_sentence(
    related: RelatedAmount, context: PaymentContext, amounts: AmountsView, lang: str = "en"
) -> str:
    t = catalogue(lang)
    source = source_word(context, lang)
    assert amounts.expected is not None
    expected = format_inr(amounts.expected.amount)
    asks = (t["asks_confirmed"] if _is_confirmed(amounts) else t["asks_requested"]).format(
        expected=expected
    )
    suffix = "_uncertain" if related.uncertain else ""
    shown = format_inr(related.amount)
    reason = related.reason
    if reason is RelatedAmountReason.TOTAL_DUE:
        paid = ""
        if related.paid_amount is not None:
            paid = t["paid_clause" + suffix].format(amount=format_inr(related.paid_amount))
        return t["related_total_due" + suffix].format(
            source=source, shown=shown, paid=paid, asks=asks
        )
    if reason is RelatedAmountReason.ALREADY_PAID:
        return t["related_already_paid" + suffix].format(source=source, asks=asks)
    if reason is RelatedAmountReason.OTHER_REQUESTED:
        return t["related_other_requested" + suffix].format(source=source)
    if reason is RelatedAmountReason.MULTIPLE:
        labels = ", ".join(t[f"role_{role.value}"] for role in related.roles)
        return t["related_multiple"].format(source=source, labels=labels)
    label = t[f"role_{related.roles[0].value}"]
    return t["related_single"].format(label=label, source=source, asks=asks)


def _recipient_sentence(
    signal: Signal, context: PaymentContext, view: RecipientView, lang: str
) -> str:
    t = catalogue(lang)
    source = source_word(context, lang)
    if signal.code is SignalCode.RECIPIENT_MISMATCH:
        expected = (view.expected.display_name if view.expected else None) or t["a_different_payee"]
        proposed = (view.proposed.display_name if view.proposed else None) or t["a_different_payee"]
        return t["recipient_mismatch"].format(source=source, expected=expected, proposed=proposed)
    reason = signal.reason if signal.reason in RECIPIENT_REASONS else "not_evaluated"
    # When no payee was entered, "the payee you chose" would be wrong: say so explicitly.
    if view.proposed is None and f"recipient_{reason}_no_payee" in t:
        reason = f"{reason}_no_payee"
    text = t[f"recipient_{reason}"].format(source=source)
    return text + t["review_recipient"] if signal.severity is SignalSeverity.REVIEW else text


def _correction_sentence(amounts: AmountsView, context: PaymentContext, lang: str) -> str | None:
    """Keeps a customer correction visible so it cannot conceal the original reading."""
    expected = amounts.expected
    if (
        expected is None
        or expected.source is not AmountSource.CUSTOMER_CORRECTED
        or expected.original_extracted_amount is None
        or expected.original_extracted_amount == expected.amount
    ):
        return None
    return catalogue(lang)["correction"].format(
        original=format_inr(expected.original_extracted_amount),
        source=source_word(context, lang),
        corrected=format_inr(expected.amount),
    )


def limitation_notes(limitations: list[str], language: str) -> list[LocalisedNote]:
    """Customer-facing text for each limitation code present, in order."""
    t = catalogue(language)
    return [
        LocalisedNote(code=code, text=t[f"limit_{code}"])
        for code in limitations
        if f"limit_{code}" in t
    ]


def action_labels(actions: list[RecommendedAction], language: str) -> list[LocalisedNote]:
    """Customer-facing labels for suggested actions, in order."""
    t = catalogue(language)
    return [LocalisedNote(code=a.value, text=t[f"action_{a.value}"]) for a in actions]


def render_warning(
    *,
    outcome: AssessmentOutcome,
    signals: list[Signal],
    context: PaymentContext,
    amounts: AmountsView,
    recipient: RecipientView,
    language: str = "en",
    limitations: list[str] | None = None,
    actions: list[RecommendedAction] | None = None,
) -> WarningMessage:
    """Build the headline and body from structured results. ``signals`` must already be sorted."""
    t = catalogue(language)  # raises ValueError for an unsupported language
    source = source_word(context, language)
    codes = {s.code for s in signals}
    comparison = amounts.comparison
    sentences: list[str] = []
    significant = codes & {SignalCode.SIGNIFICANT_OVERPAYMENT, SignalCode.SIGNIFICANT_UNDERPAYMENT}
    related = comparison.related_amount if comparison is not None else None
    correction = _correction_sentence(amounts, context, language)
    if correction:
        sentences.append(correction)
    if comparison is not None and comparison.exact_match:
        reference = t["ref_confirmed"] if _is_confirmed(amounts) else t["ref_mentioned"]
        incomplete = any(
            s.code in (SignalCode.RECIPIENT_UNKNOWN, SignalCode.RECIPIENT_NOT_COMPARABLE)
            and s.severity is SignalSeverity.REVIEW
            for s in signals
        )
        sentences.append(
            t["exact_match"].format(
                proposed=format_inr(amounts.proposed.amount),
                reference=reference,
                tail=t["exact_match_tail"] if incomplete else "",
            )
        )
    for signal in signals:
        code = signal.code
        is_amount_sentence = code in significant or (
            code is SignalCode.AMOUNT_MISMATCH and not significant
        )
        if is_amount_sentence:
            sentences.append(_amount_sentence(code, context, amounts, language))
            if related is not None:  # the related sentence follows the amount sentence it explains
                sentences.append(_related_sentence(related, context, amounts, language))
        elif code in (
            SignalCode.AMOUNT_CONFIRMATION_REQUIRED,
            SignalCode.AMBIGUOUS_REQUESTED_AMOUNT,
        ):
            sentences.append(t["confirm_first"])
        elif code is SignalCode.SIGNIFICANT_CUSTOMER_CORRECTION:
            sentences.append(t["correction_large"].format(source=source))
        elif code is SignalCode.COMPLETED_PAYMENT_CONTEXT:
            sentences.append(t["completed"].format(source=source))
        elif code is SignalCode.CURRENCY_MISMATCH:
            sentences.append(t["currency"])
        elif code is SignalCode.INSUFFICIENT_PAYMENT_CONTEXT:
            reason = signal.reason if signal.reason in INSUFFICIENT_REASONS else None
            if reason is None:
                raise ValueError("unknown insufficient-context reason")
            sentences.append(t[f"insufficient_{reason}"].format(source=source))
        elif code in (
            SignalCode.RECIPIENT_MISMATCH,
            SignalCode.RECIPIENT_UNKNOWN,
            SignalCode.RECIPIENT_NOT_COMPARABLE,
        ):
            sentences.append(_recipient_sentence(signal, context, recipient, language))
    if recipient.status is RecipientStatus.IDENTIFIER_MATCH:
        sentences.append(t["directory_match"])
    sentences = [s for s in sentences if s]
    headline = t["headline_no_mismatch"]
    if outcome is not AssessmentOutcome.NO_DETECTED_MISMATCH:
        top = next((s.code for s in signals if s.code in HEADLINE_KEYS), None)
        if top is not None:
            headline = t[HEADLINE_KEYS[top]].format(source=source)
    body = " ".join([*sentences, t["closing"]])
    return WarningMessage(
        headline=headline,
        body=body,
        language=language,  # type: ignore[arg-type]
        template_version=TEMPLATE_VERSION,
        limitation_notes=limitation_notes(limitations or [], language),
        action_labels=action_labels(actions or [], language),
    )
