"""The approved wording catalogue for complaint drafts, in English and Hindi.

This is the only place draft wording lives outside the model. Template mode uses the narratives
below directly. AI mode uses the same labels, notices and checklists and replaces only the three
narrative fields. Every narrative here also passes ``app.ai.draft_validation`` (a test enforces
that), so template and model text obey one contract.

Hindi is machine-authored and has not had independent human review.
"""

from typing import NamedTuple

from app.schemas.incident import (
    CustomerProblem,
    DraftExecution,
    DraftKind,
    DraftLimitation,
    IncidentCategory,
    Language,
    NeedsInfo,
    PaymentMethod,
    PaymentStatus,
    Provenance,
    SharedInfoType,
)

TEMPLATE_VERSION = "1"
C = IncidentCategory
EN, HI = Language.EN, Language.HI


class Narrative(NamedTuple):
    summary: str
    discrepancy_description: str | None
    requested_assistance: str


# ---- narratives (template mode) --------------------------------------------------------------

_SEE = {EN: "Please see the details below.", HI: "कृपया नीचे विवरण देखें।"}
_NARRATIVE: dict[Language, dict[str, tuple[str, str]]] = {
    EN: {
        "incorrect_amount": (
            "I am writing to request a review of a payment with an incorrect amount.",
            "Please review this payment and advise what steps are available to set the amount "
            "right.",
        ),
        "incorrect_recipient": (
            "I am writing to request help with a payment to an unintended recipient.",
            "Please advise what steps are available to review this payment and its recipient.",
        ),
        "duplicate_payment": (
            "I am writing to request a review of a payment that appears more than once.",
            "Please review the duplicate payment and advise what steps are available.",
        ),
        "unauthorised_transaction": (
            "I am writing to request a review of a transaction that I do not recognise.",
            "Please review this transaction and advise what steps are available to protect "
            "my account.",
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
    },
    HI: {
        "incorrect_amount": (
            "कृपया उस भुगतान की समीक्षा करें जिसकी राशि गलत है।",
            "कृपया इस भुगतान की समीक्षा करें और बताएँ कि राशि को ठीक करने के लिए कौन-से कदम उपलब्ध हैं।",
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
    },
}
_DISCREPANCY = {
    EN: "I intended an amount of [[intended_amount]], but the amount in my report is "
    "[[reported_amount]], a difference of [[difference]].",
    HI: "निवेदन है कि इच्छित राशि [[intended_amount]] और दर्ज राशि [[reported_amount]] के बीच "
    "का अंतर [[difference]] है।",
}


def narrative_group(kind: DraftKind, category: IncidentCategory) -> str:
    if category is C.SENSITIVE_INFORMATION_SHARED:
        return "sensitive_information_shared"
    if kind is DraftKind.REQUEST_ENQUIRY or (
        kind is DraftKind.PAYMENT_COMPLAINT
        and category in {C.IMPERSONATION, C.SUSPICIOUS_PAYMENT_REQUEST}
    ):
        return "request"
    if kind is DraftKind.INCIDENT_SUMMARY:
        return "other"
    return category.value if category.value in _NARRATIVE[EN] else "other"


def template_narrative(
    kind: DraftKind, category: IncidentCategory, language: Language, has_discrepancy: bool
) -> Narrative:
    summary, assistance = _NARRATIVE[language][narrative_group(kind, category)]
    return Narrative(
        summary=f"{summary} {_SEE[language]}",
        discrepancy_description=_DISCREPANCY[language] if has_discrepancy else None,
        requested_assistance=assistance,
    )


# ---- labels ----------------------------------------------------------------------------------

CATEGORY_LABEL = {
    EN: {
        C.SENSITIVE_INFORMATION_SHARED: "Sensitive information possibly shared",
        C.UNAUTHORISED_TRANSACTION: "Transaction I do not recognise",
        C.INCORRECT_RECIPIENT: "Payment to an unintended recipient",
        C.DUPLICATE_PAYMENT: "Duplicate payment",
        C.INCORRECT_AMOUNT: "Payment with an incorrect amount",
        C.IMPERSONATION: "Someone pretending to be another person or organisation",
        C.SUSPICIOUS_PAYMENT_REQUEST: "Suspicious payment request",
        C.OTHER: "Other payment-related concern",
    },
    HI: {
        C.SENSITIVE_INFORMATION_SHARED: "संवेदनशील जानकारी साझा हुई हो सकती है",
        C.UNAUTHORISED_TRANSACTION: "ऐसा लेन-देन जिसे मैं नहीं पहचानता/पहचानती",
        C.INCORRECT_RECIPIENT: "अनचाहे प्राप्तकर्ता को भुगतान",
        C.DUPLICATE_PAYMENT: "दोहरा भुगतान",
        C.INCORRECT_AMOUNT: "गलत राशि का भुगतान",
        C.IMPERSONATION: "किसी व्यक्ति या संस्था का रूप धरना",
        C.SUSPICIOUS_PAYMENT_REQUEST: "संदिग्ध भुगतान अनुरोध",
        C.OTHER: "भुगतान से जुड़ी अन्य चिंता",
    },
}
STATUS_LABEL = {
    EN: {
        PaymentStatus.NOT_MADE: "No payment was made, as I report",
        PaymentStatus.MADE_BY_CUSTOMER: "A payment was made by me, as I report",
        PaymentStatus.MADE_WITHOUT_CUSTOMER_AUTHORISATION: (
            "A payment was made without my authorisation, as I report"
        ),
        PaymentStatus.UNKNOWN: "I do not yet know whether a payment was made",
    },
    HI: {
        PaymentStatus.NOT_MADE: "मेरी जानकारी में कोई भुगतान नहीं हुआ",
        PaymentStatus.MADE_BY_CUSTOMER: "मेरी जानकारी में भुगतान मैंने किया",
        PaymentStatus.MADE_WITHOUT_CUSTOMER_AUTHORISATION: (
            "मेरी जानकारी में भुगतान मेरी अनुमति के बिना हुआ"
        ),
        PaymentStatus.UNKNOWN: "मुझे अभी नहीं पता कि भुगतान हुआ या नहीं",
    },
}
METHOD_LABEL = {
    EN: {
        PaymentMethod.UPI: "UPI",
        PaymentMethod.CARD: "Card",
        PaymentMethod.NET_BANKING: "Net banking",
        PaymentMethod.WALLET: "Wallet",
        PaymentMethod.CASH_OR_OTHER: "Cash or other",
        PaymentMethod.UNKNOWN: "Not known",
    },
    HI: {
        PaymentMethod.UPI: "UPI",
        PaymentMethod.CARD: "कार्ड",
        PaymentMethod.NET_BANKING: "नेट बैंकिंग",
        PaymentMethod.WALLET: "वॉलेट",
        PaymentMethod.CASH_OR_OTHER: "नकद या अन्य",
        PaymentMethod.UNKNOWN: "ज्ञात नहीं",
    },
}
SHARED_LABEL = {
    EN: {
        SharedInfoType.OTP: "an OTP",
        SharedInfoType.UPI_PIN: "a UPI PIN",
        SharedInfoType.CARD_DETAILS: "card details",
        SharedInfoType.PASSWORD: "a password",
        SharedInfoType.OTHER: "other sensitive information",
    },
    HI: {
        SharedInfoType.OTP: "OTP",
        SharedInfoType.UPI_PIN: "UPI PIN",
        SharedInfoType.CARD_DETAILS: "कार्ड विवरण",
        SharedInfoType.PASSWORD: "पासवर्ड",
        SharedInfoType.OTHER: "अन्य संवेदनशील जानकारी",
    },
}
PROBLEM_LABEL = {
    EN: {
        CustomerProblem.UNRECOGNISED_TRANSACTION: "a transaction I do not recognise",
        CustomerProblem.WRONG_AMOUNT: "a wrong amount",
        CustomerProblem.WRONG_RECIPIENT: "a wrong recipient",
        CustomerProblem.DUPLICATE_PAYMENT: "a duplicate payment",
        CustomerProblem.IMPERSONATION: "someone pretending to be another party",
        CustomerProblem.SUSPICIOUS_REQUEST: "a suspicious request",
    },
    HI: {
        CustomerProblem.UNRECOGNISED_TRANSACTION: "ऐसा लेन-देन जिसे मैं नहीं पहचानता/पहचानती",
        CustomerProblem.WRONG_AMOUNT: "गलत राशि",
        CustomerProblem.WRONG_RECIPIENT: "गलत प्राप्तकर्ता",
        CustomerProblem.DUPLICATE_PAYMENT: "दोहरा भुगतान",
        CustomerProblem.IMPERSONATION: "किसी का रूप धरना",
        CustomerProblem.SUSPICIOUS_REQUEST: "संदिग्ध अनुरोध",
    },
}
DETAIL_LABEL = {
    EN: {
        "concern": "Concern",
        "other_concerns": "Other concerns I reported",
        "payment_status": "Payment status",
        "reported_amount": "Amount I report paying",
        "intended_amount": "Amount I intended",
        "incident_date": "Date I report",
        "payment_method": "Payment method",
        "shared_information": "Information I may have shared (types only)",
        "problems": "Problems I selected",
    },
    HI: {
        "concern": "चिंता",
        "other_concerns": "मेरी बताई अन्य चिंताएँ",
        "payment_status": "भुगतान की स्थिति",
        "reported_amount": "मेरे बताए अनुसार भुगतान की राशि",
        "intended_amount": "मेरी इच्छित राशि",
        "incident_date": "मेरी बताई तारीख",
        "payment_method": "भुगतान का तरीका",
        "shared_information": "साझा हुई हो सकने वाली जानकारी (केवल प्रकार)",
        "problems": "मेरे चुने गए मुद्दे",
    },
}
PROVENANCE_NOTE = {
    EN: {
        Provenance.CUSTOMER_ENTERED: "Entered by me",
        Provenance.PREFILLED_FROM_ANALYSIS: (
            "Read from the message by Kavach, not independently verified"
        ),
        Provenance.PREFILLED_FROM_ASSESSMENT: (
            "The expected amount recorded earlier in Kavach, not independently verified"
        ),
        Provenance.PROPOSED_PAYMENT: "Entered in a payment screen",
    },
    HI: {
        Provenance.CUSTOMER_ENTERED: "मेरे द्वारा दर्ज",
        Provenance.PREFILLED_FROM_ANALYSIS: ("Kavach ने संदेश से पढ़ा, स्वतंत्र रूप से सत्यापित नहीं"),
        Provenance.PREFILLED_FROM_ASSESSMENT: (
            "Kavach में पहले दर्ज अपेक्षित राशि, स्वतंत्र रूप से सत्यापित नहीं"
        ),
        Provenance.PROPOSED_PAYMENT: "भुगतान स्क्रीन में दर्ज",
    },
}
MISSING_LABEL = {
    EN: {
        NeedsInfo.PAYMENT_STATUS: "Whether a payment was made",
        NeedsInfo.SENSITIVE_INFO_SHARED: "Whether sensitive information was shared",
        NeedsInfo.REPORTED_AMOUNT: "The amount paid",
        NeedsInfo.INTENDED_AMOUNT: "The amount I intended to pay",
        NeedsInfo.INCIDENT_DATE: "The date",
        NeedsInfo.PAYMENT_METHOD: "The payment method",
    },
    HI: {
        NeedsInfo.PAYMENT_STATUS: "भुगतान हुआ या नहीं",
        NeedsInfo.SENSITIVE_INFO_SHARED: "संवेदनशील जानकारी साझा हुई या नहीं",
        NeedsInfo.REPORTED_AMOUNT: "भुगतान की गई राशि",
        NeedsInfo.INTENDED_AMOUNT: "मेरी इच्छित राशि",
        NeedsInfo.INCIDENT_DATE: "तारीख",
        NeedsInfo.PAYMENT_METHOD: "भुगतान का तरीका",
    },
}
SUBJECT = {
    EN: {
        "incorrect_amount": "Request to review a payment with an incorrect amount",
        "incorrect_recipient": "Request for help with a payment to an unintended recipient",
        "duplicate_payment": "Request to review a duplicate payment",
        "unauthorised_transaction": "Request to review a transaction I do not recognise",
        "sensitive_information_shared": "Request for guidance on protecting my account",
        "request": "Request for guidance about a suspicious payment request",
        "other": "Request for help with a payment-related concern",
    },
    HI: {
        "incorrect_amount": "गलत राशि वाले भुगतान की समीक्षा का अनुरोध",
        "incorrect_recipient": "अनचाहे प्राप्तकर्ता को भुगतान में सहायता का अनुरोध",
        "duplicate_payment": "दोहरे भुगतान की समीक्षा का अनुरोध",
        "unauthorised_transaction": "ऐसे लेन-देन की समीक्षा का अनुरोध जिसे मैं नहीं पहचानता/पहचानती",
        "sensitive_information_shared": "खाते की सुरक्षा पर मार्गदर्शन का अनुरोध",
        "request": "संदिग्ध भुगतान अनुरोध पर मार्गदर्शन का अनुरोध",
        "other": "भुगतान से जुड़ी चिंता में सहायता का अनुरोध",
    },
}
DIRECTION_TEXT = {
    EN: {
        "over": "The amount in my report is higher than the amount I intended.",
        "under": "The amount in my report is lower than the amount I intended.",
    },
    HI: {
        "over": "मेरी बताई राशि मेरी इच्छित राशि से अधिक है।",
        "under": "मेरी बताई राशि मेरी इच्छित राशि से कम है।",
    },
}

# ---- evidence checklist ----------------------------------------------------------------------

_EVIDENCE_BASE = {
    EN: {
        DraftKind.PAYMENT_COMPLAINT: [
            "A screenshot or receipt of the payment, if you have one",
            "The date and time shown in your payment app or bank statement",
            "The message, call details or request connected to the payment, if any",
            "The transaction reference shown in your app, only if you already have it",
        ],
        DraftKind.REQUEST_ENQUIRY: [
            "A screenshot or copy of the request you received",
            "Who contacted you and how, as shown on your phone",
        ],
        DraftKind.INCIDENT_SUMMARY: [
            "Any screenshot, message or alert connected to the concern",
            "The date and time shown in your payment app or bank statement, if relevant",
        ],
    },
    HI: {
        DraftKind.PAYMENT_COMPLAINT: [
            "भुगतान का स्क्रीनशॉट या रसीद, यदि आपके पास है",
            "आपके पेमेंट ऐप या बैंक स्टेटमेंट में दिखने वाली तारीख और समय",
            "भुगतान से जुड़ा संदेश, कॉल का विवरण या अनुरोध, यदि कोई हो",
            "आपके ऐप में दिखने वाला लेन-देन संदर्भ, केवल यदि वह आपके पास पहले से है",
        ],
        DraftKind.REQUEST_ENQUIRY: [
            "मिले हुए अनुरोध का स्क्रीनशॉट या प्रति",
            "किसने और कैसे संपर्क किया, जैसा आपके फ़ोन में दिखता है",
        ],
        DraftKind.INCIDENT_SUMMARY: [
            "चिंता से जुड़ा कोई स्क्रीनशॉट, संदेश या अलर्ट",
            "यदि प्रासंगिक हो तो पेमेंट ऐप या बैंक स्टेटमेंट में दिखने वाली तारीख और समय",
        ],
    },
}
_EVIDENCE_EXTRA = {
    EN: {
        C.UNAUTHORISED_TRANSACTION: (
            "Any alert or message about the transaction you do not recognise"
        ),
        C.INCORRECT_RECIPIENT: "The recipient details exactly as your app shows them",
        C.DUPLICATE_PAYMENT: "Both entries as they appear in your statement",
        C.SENSITIVE_INFORMATION_SHARED: (
            "A short note of what kind of information you shared. Do not write the secret itself"
        ),
    },
    HI: {
        C.UNAUTHORISED_TRANSACTION: "उस लेन-देन से जुड़ा कोई अलर्ट या संदेश जिसे आप नहीं पहचानते",
        C.INCORRECT_RECIPIENT: "प्राप्तकर्ता का विवरण, ठीक वैसा जैसा आपका ऐप दिखाता है",
        C.DUPLICATE_PAYMENT: "दोनों प्रविष्टियाँ, जैसी वे आपके स्टेटमेंट में दिखती हैं",
        C.SENSITIVE_INFORMATION_SHARED: (
            "इसका संक्षिप्त नोट कि किस प्रकार की जानकारी साझा हुई। गोपनीय जानकारी खुद न लिखें"
        ),
    },
}


def evidence_checklist(
    kind: DraftKind, categories: list[IncidentCategory], language: Language
) -> list[str]:
    items = list(_EVIDENCE_BASE[language][kind])
    for category in categories:
        extra = _EVIDENCE_EXTRA[language].get(category)
        if extra and extra not in items:
            items.append(extra)
    return items


# ---- notices, limitations and copy_text headings --------------------------------------------

REVIEW_NOTICE = {
    EN: "This is a draft prepared by Kavach for you to review. It has not been sent to anyone. "
    "Kavach does not submit complaints, and this draft is not an official acknowledgement. "
    "Check every detail and change anything that is not right before you use it.",
    HI: "यह Kavach द्वारा आपकी समीक्षा के लिए तैयार किया गया मसौदा है। इसे किसी को भेजा नहीं गया है। "
    "Kavach शिकायतें दर्ज नहीं करता और यह मसौदा कोई आधिकारिक पावती नहीं है। उपयोग से पहले हर विवरण "
    "जाँचें और जो सही न हो उसे बदलें।",
}
GENERATION_NOTICE = {
    EN: {
        DraftExecution.TEMPLATE: (
            "The wording comes from Kavach's fixed templates. No AI was used."
        ),
        DraftExecution.MOCK: (
            "The introductory wording was produced by Kavach's offline mock generator, which is "
            "for development and testing. No external AI was used. Kavach added every fact from "
            "your answers."
        ),
        DraftExecution.LIVE: (
            "The introductory wording was suggested by an AI model (Gemini). It received only "
            "the language, the type of concern and the kind of draft, and none of your details. "
            "Kavach added every fact from your answers."
        ),
    },
    HI: {
        DraftExecution.TEMPLATE: ("शब्दावली Kavach के निश्चित टेम्पलेट से आती है। कोई AI उपयोग नहीं हुआ।"),
        DraftExecution.MOCK: (
            "प्रारंभिक शब्दावली Kavach के ऑफ़लाइन मॉक जनरेटर से बनी है, जो विकास और परीक्षण के "
            "लिए है। कोई बाहरी AI उपयोग नहीं हुआ। हर तथ्य Kavach ने आपके उत्तरों से जोड़ा है।"
        ),
        DraftExecution.LIVE: (
            "प्रारंभिक शब्दावली एक AI मॉडल (Gemini) ने सुझाई। उसे केवल भाषा, चिंता का प्रकार और "
            "मसौदे का प्रकार मिला, आपका कोई विवरण नहीं। हर तथ्य Kavach ने आपके उत्तरों से जोड़ा है।"
        ),
    },
}
LIMITATION_TEXT = {
    EN: {
        DraftLimitation.DRAFT_FOR_YOUR_REVIEW: "This draft needs your review before any use.",
        DraftLimitation.NOT_SUBMITTED: (
            "Nothing has been submitted to any bank, company or authority."
        ),
        DraftLimitation.NO_COMPLAINT_NUMBER: (
            "This draft has no complaint number. Any number is given by the organisation "
            "you contact."
        ),
        DraftLimitation.NOT_LEGAL_OR_FINANCIAL_ADVICE: "This is not legal or financial advice.",
    },
    HI: {
        DraftLimitation.DRAFT_FOR_YOUR_REVIEW: "किसी भी उपयोग से पहले इस मसौदे की आपकी समीक्षा ज़रूरी है।",
        DraftLimitation.NOT_SUBMITTED: "किसी बैंक, कंपनी या प्राधिकरण को कुछ भी नहीं भेजा गया है।",
        DraftLimitation.NO_COMPLAINT_NUMBER: (
            "इस मसौदे में कोई शिकायत संख्या नहीं है। कोई भी संख्या वही संस्था देती है जिससे आप संपर्क करें।"
        ),
        DraftLimitation.NOT_LEGAL_OR_FINANCIAL_ADVICE: "यह कानूनी या वित्तीय सलाह नहीं है।",
    },
}
HEADING = {
    EN: {
        "subject": "Subject",
        "details": "Details I am reporting",
        "missing": "Not provided yet",
        "evidence": "Evidence I can share",
        "notice": "Note",
    },
    HI: {
        "subject": "विषय",
        "details": "मेरे द्वारा बताए गए विवरण",
        "missing": "अभी उपलब्ध नहीं",
        "evidence": "मैं ये साक्ष्य दे सकता/सकती हूँ",
        "notice": "सूचना",
    },
}
ALL_LIMITATIONS = (
    DraftLimitation.DRAFT_FOR_YOUR_REVIEW,
    DraftLimitation.NOT_SUBMITTED,
    DraftLimitation.NO_COMPLAINT_NUMBER,
    DraftLimitation.NOT_LEGAL_OR_FINANCIAL_ADVICE,
)
