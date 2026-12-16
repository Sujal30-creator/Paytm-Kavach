"""Deterministic offline complaint narratives for the mock provider.

They obey the same contract as live output (``app.ai.draft_validation``): request-form sentences,
no digits or values, only approved placeholders. The text depends only on the enum inputs of
``DraftInput``, never on any customer text. It is for development and tests only.
"""

from app.ai.provider import DraftInput
from app.ai.wire import ModelDraft
from app.schemas.incident import DraftKind, IncidentCategory, Language, Placeholder

C = IncidentCategory

# (summary, requested_assistance) per language and group.
_EN: dict[str, tuple[str, str]] = {
    "incorrect_amount": (
        "I am writing to request a review of a payment with an incorrect amount.",
        "Please review this payment and advise what steps are available to correct it.",
    ),
    "incorrect_recipient": (
        "I am writing to request help with a payment to an unintended recipient.",
        "Please advise what steps are available to review this payment and the recipient details.",
    ),
    "duplicate_payment": (
        "I am writing to request a review of a payment that appears more than once.",
        "Please review the duplicate payment and advise what steps are available.",
    ),
    "unauthorised_transaction": (
        "I am writing to request a review of a transaction that I do not recognise.",
        "Please review this transaction and advise what steps are available to protect my account.",
    ),
    "sensitive_information_shared": (
        "I am writing to request guidance on protecting my account.",
        "Please advise what steps are available to protect my account.",
    ),
    "request": (
        "I am writing to ask for guidance about a payment request that looks suspicious.",
        "Please advise how I can check this request through official channels.",
    ),
    "other": (
        "I am writing to ask for help with a payment-related concern.",
        "Please advise what information you need and what steps are available.",
    ),
}
_HI: dict[str, tuple[str, str]] = {
    "incorrect_amount": (
        "कृपया उस भुगतान की समीक्षा करें जिसकी राशि गलत है।",
        "कृपया इस भुगतान की समीक्षा करें और बताएँ कि इसे ठीक करने के लिए कौन-से कदम उपलब्ध हैं।",
    ),
    "incorrect_recipient": (
        "कृपया अनचाहे प्राप्तकर्ता वाले भुगतान की समीक्षा करें।",
        "कृपया बताएँ कि इस भुगतान की समीक्षा के लिए कौन-से कदम उपलब्ध हैं।",
    ),
    "duplicate_payment": (
        "कृपया उस भुगतान की समीक्षा करें जो दोबारा दिख रहा है।",
        "कृपया इस भुगतान की समीक्षा करें और बताएँ कि कौन-से कदम उपलब्ध हैं।",
    ),
    "unauthorised_transaction": (
        "कृपया ऐसे लेन-देन की समीक्षा करें जो मेरे लिए अनधिकृत है।",
        "कृपया इस लेन-देन की समीक्षा करें और खाते की सुरक्षा के लिए उपलब्ध कदम बताएँ।",
    ),
    "sensitive_information_shared": (
        "कृपया मेरे खाते की सुरक्षा के लिए मार्गदर्शन दें।",
        "कृपया बताएँ कि खाते की सुरक्षा के लिए कौन-से कदम उपलब्ध हैं।",
    ),
    "request": (
        "कृपया ऐसे भुगतान अनुरोध पर मार्गदर्शन दें जो संदिग्ध लगता है।",
        "कृपया आधिकारिक माध्यमों से इस अनुरोध की जाँच का तरीका बताएँ।",
    ),
    "other": (
        "कृपया भुगतान से जुड़ी मेरी चिंता पर सहायता करें।",
        "कृपया बताएँ कि आपको कौन-सी जानकारी चाहिए और कौन-से कदम उपलब्ध हैं।",
    ),
}
_EN_DISCREPANCY = (
    "I intended an amount of [[intended_amount]] but the amount in my report is "
    "[[reported_amount]], a difference of [[difference]]."
)
_HI_DISCREPANCY = (
    "निवेदन है कि इच्छित राशि [[intended_amount]] और दर्ज राशि [[reported_amount]] के बीच "
    "का अंतर [[difference]] है।"
)


def _group(draft_input: DraftInput) -> str:
    kind, category = draft_input.draft_kind, draft_input.category
    if category is C.SENSITIVE_INFORMATION_SHARED:
        return "sensitive_information_shared"
    if kind is DraftKind.REQUEST_ENQUIRY:
        return "request"
    if kind is DraftKind.INCIDENT_SUMMARY:
        return "other"
    if category in {C.IMPERSONATION, C.SUSPICIOUS_PAYMENT_REQUEST}:
        return "request"
    return category.value if category.value in _EN else "other"


def mock_draft(draft_input: DraftInput) -> ModelDraft:
    table = _HI if draft_input.language is Language.HI else _EN
    summary, assistance = table[_group(draft_input)]
    has_discrepancy = {
        Placeholder.INTENDED_AMOUNT,
        Placeholder.REPORTED_AMOUNT,
        Placeholder.DIFFERENCE,
    } <= set(draft_input.placeholders_available)
    discrepancy = None
    if has_discrepancy:
        discrepancy = _HI_DISCREPANCY if draft_input.language is Language.HI else _EN_DISCREPANCY
    return ModelDraft(
        summary=summary, discrepancy_description=discrepancy, requested_assistance=assistance
    )
