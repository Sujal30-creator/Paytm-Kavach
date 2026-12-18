"""Feature 5 — AI Payment Intent and Collect-Request Detection.

Identifies inconsistencies between what a customer expects to happen (e.g. receive a refund or
sale proceeds) and what the explicitly selected simulated payment action would actually do
(authorise an outgoing payment / DEBIT).

Strict rule (spec page 11):
  The application must only claim an action is a debit when the simulated payment action
  explicitly establishes this.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from decimal import Decimal

# Explicit simulated payment actions (the UI / caller states which one is selected)
SIMULATED_ACTION_PAY_DEBIT = "pay_debit"
SIMULATED_ACTION_COLLECT_DEBIT = "approve_collect_debit"
SIMULATED_ACTION_CHECK_ONLY = "check_only"

_EXPLICIT_DEBIT_ACTIONS = frozenset({SIMULATED_ACTION_PAY_DEBIT, SIMULATED_ACTION_COLLECT_DEBIT})

_REFUND_RE = re.compile(
    r"\b(refund|reimburse|reimbursement|reversal|chargeback)\b|रिफंड|वापसी",
    re.IGNORECASE,
)
_CASHBACK_RE = re.compile(
    r"\b(cashback|prize|reward|lottery|won|winnings|bonus)\b|कैशबैक|इनाम",
    re.IGNORECASE,
)
_RECEIVE_SALE_RE = re.compile(
    r"\b(buying your|buy your|receive (?:the )?money|receive payment|to receive|"
    r"credit to your|credited to your|get paid|accept payment|olx|quikr|marketplace)\b"
    r"|पैसे पाने|प्राप्त करने",
    re.IGNORECASE,
)
_COLLECT_TRICK_RE = re.compile(
    r"\b(enter(?: your)? (?:upi )?pin to receive|scan (?:this )?qr(?: code)?.*receive|"
    r"approve (?:the )?request to receive|accept (?:this )?payment request.*receive|"
    r"collect request)\b",
    re.IGNORECASE,
)
_VERIFY_RE = re.compile(
    r"\b(kyc|verify|verification|account update)\b|सत्यापन|केवाईसी",
    re.IGNORECASE,
)
_PAY_RE = re.compile(
    r"\b(pay|bill|due|overdue|fee|premium|emi|recharge|subscription|transfer)\b|बिल|भुगतान",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class IntentDirectionResult:
    detected_intent: str  # PAY | RECEIVE | REFUND | CASHBACK | COLLECT | VERIFY | UNKNOWN
    expected_direction: str  # CREDIT | DEBIT | VERIFY | UNKNOWN
    proposed_direction: str  # DEBIT | NOT_ESTABLISHED
    intent_mismatch: str  # "mismatch" | "consistent" | "uncertain"
    concern_level: str  # "NONE" | "MEDIUM" | "HIGH"
    expected_action_label: str
    expected_action_label_hi: str
    proposed_action_label: str
    proposed_action_label_hi: str
    headline: str
    headline_hi: str
    body: str
    body_hi: str
    guidance: str
    guidance_hi: str


def _format_inr(amount: Decimal | None) -> str:
    if amount is None:
        return "money"
    q = amount.quantize(Decimal("0.01"))
    s = str(int(q))
    if len(s) > 3:
        last3 = s[-3:]
        rest = s[:-3]
        groups = []
        while len(rest) > 2:
            groups.append(rest[-2:])
            rest = rest[:-2]
        if rest:
            groups.append(rest)
        s = ",".join(reversed(groups)) + "," + last3
    frac = f"{q:.2f}".split(".")[1]
    return f"₹{s}" if frac == "00" else f"₹{s}.{frac}"


def classify_message_intent(
    text: str,
    *,
    extracted_financial_intent: str | None = None,
) -> tuple[str, str]:
    """Return (detected_intent, expected_direction) from message text + extracted intent."""
    norm = " ".join(unicodedata.normalize("NFC", text or "").split())

    has_collect_trick = bool(_COLLECT_TRICK_RE.search(norm))
    has_refund = bool(_REFUND_RE.search(norm))
    has_cashback = bool(_CASHBACK_RE.search(norm))
    has_receive_sale = bool(_RECEIVE_SALE_RE.search(norm))
    has_verify = bool(_VERIFY_RE.search(norm))
    has_pay = bool(_PAY_RE.search(norm))

    if has_refund:
        return "REFUND", "CREDIT"
    if has_cashback:
        return "CASHBACK", "CREDIT"
    if has_receive_sale:
        return "RECEIVE", "CREDIT"
    if has_collect_trick:
        return "COLLECT", "CREDIT"

    # Reuse Gemini / mock extracted financial_intent when wording didn't trigger explicit rules
    if extracted_financial_intent == "refund_or_reward_offer":
        return "REFUND", "CREDIT"
    if extracted_financial_intent == "account_verification_request":
        return "VERIFY", "VERIFY"
    if extracted_financial_intent == "payment_request":
        return "PAY", "DEBIT"

    if has_verify and not has_pay:
        return "VERIFY", "VERIFY"
    if has_pay:
        return "PAY", "DEBIT"
    return "UNKNOWN", "UNKNOWN"


def assess_intent_direction(
    *,
    message_text: str = "",
    extracted_financial_intent: str | None = None,
    amount: Decimal | None = None,
    simulated_action: str = SIMULATED_ACTION_PAY_DEBIT,
) -> IntentDirectionResult:
    """Compare expected money direction against the explicitly selected simulated action."""
    detected_intent, expected_direction = classify_message_intent(
        message_text, extracted_financial_intent=extracted_financial_intent
    )

    is_explicit_debit = simulated_action in _EXPLICIT_DEBIT_ACTIONS
    proposed_direction = "DEBIT" if is_explicit_debit else "NOT_ESTABLISHED"
    amt_str = _format_inr(amount)

    if expected_direction == "CREDIT":
        expected_label = f"Receive {amt_str}"
        expected_label_hi = f"{amt_str} प्राप्त करना"
    elif expected_direction == "DEBIT":
        expected_label = f"Pay {amt_str}"
        expected_label_hi = f"{amt_str} का भुगतान करना"
    elif expected_direction == "VERIFY":
        expected_label = "Account verification"
        expected_label_hi = "खाता सत्यापन"
    else:
        expected_label = "Unclear from message"
        expected_label_hi = "संदेश से स्पष्ट नहीं"

    if is_explicit_debit:
        proposed_label = f"Pay {amt_str}"
        proposed_label_hi = f"{amt_str} का भुगतान (DEBIT)"
    else:
        proposed_label = "No debit action selected"
        proposed_label_hi = "कोई डेबिट कार्रवाई नहीं चुनी गई"

    # Comparison table (architecture page 10):
    # CREDIT expected vs DEBIT proposed -> Strong Warning (mismatch)
    # VERIFY / UNKNOWN expected vs DEBIT proposed -> Ask Customer to Confirm (uncertain)
    # DEBIT expected vs DEBIT proposed (or not a debit action) -> Consistent / No mismatch
    if expected_direction == "CREDIT" and is_explicit_debit:
        return IntentDirectionResult(
            detected_intent=detected_intent,
            expected_direction=expected_direction,
            proposed_direction=proposed_direction,
            intent_mismatch="mismatch",
            concern_level="HIGH",
            expected_action_label=expected_label,
            expected_action_label_hi=expected_label_hi,
            proposed_action_label=proposed_label,
            proposed_action_label_hi=proposed_label_hi,
            headline="You expected to receive money",
            headline_hi="आप पैसे प्राप्त करने की उम्मीद कर रहे थे",
            body="This action would authorise an outgoing payment.",
            body_hi="यह कार्रवाई आपके खाते से बाहर जाने वाले भुगतान (DEBIT) को मंज़ूरी देगी।",
            guidance=(
                "Review this request carefully before continuing. "
                "You never need to enter your UPI PIN or approve a debit to receive money."
            ),
            guidance_hi=(
                "आगे बढ़ने से पहले इस अनुरोध को सावधानी से जाँचें। "
                "पैसे प्राप्त करने के लिए कभी भी UPI PIN डालने या डेबिट मंज़ूर करने की ज़रूरत नहीं होती।"
            ),
        )

    if expected_direction in ("VERIFY", "UNKNOWN") and is_explicit_debit:
        return IntentDirectionResult(
            detected_intent=detected_intent,
            expected_direction=expected_direction,
            proposed_direction=proposed_direction,
            intent_mismatch="uncertain",
            concern_level="MEDIUM",
            expected_action_label=expected_label,
            expected_action_label_hi=expected_label_hi,
            proposed_action_label=proposed_label,
            proposed_action_label_hi=proposed_label_hi,
            headline="Confirm whether you intend to send money",
            headline_hi="पुष्टि करें कि क्या आप वास्तव में पैसे भेजना चाहते हैं",
            body=(
                "The message does not clearly ask for an outgoing payment, "
                "but this simulated action would authorise a debit."
            ),
            body_hi=("संदेश स्पष्ट रूप से भुगतान नहीं माँगता, लेकिन चुनी गई कार्रवाई से पैसा बाहर जाएगा।"),
            guidance="Confirm why money is being debited before proceeding.",
            guidance_hi="आगे बढ़ने से पहले पुष्टि करें कि पैसा क्यों कट रहा है।",
        )

    if expected_direction == "CREDIT" and not is_explicit_debit:
        return IntentDirectionResult(
            detected_intent=detected_intent,
            expected_direction=expected_direction,
            proposed_direction=proposed_direction,
            intent_mismatch="uncertain",
            concern_level="NONE",
            expected_action_label=expected_label,
            expected_action_label_hi=expected_label_hi,
            proposed_action_label=proposed_label,
            proposed_action_label_hi=proposed_label_hi,
            headline="Simulated action does not confirm payment direction",
            headline_hi="चुनी गई सिमुलेशन कार्रवाई से भुगतान की दिशा तय नहीं है",
            body=(
                "The message appears to promise incoming money, and no outgoing debit action "
                "has been established yet."
            ),
            body_hi=("संदेश पैसे आने का वादा करता दिखता है, और अभी कोई आउटगोइंग डेबिट कार्रवाई तय नहीं है।"),
            guidance=(
                "Check carefully before entering any UPI PIN or approving any request on an "
                "expected refund or sale."
            ),
            guidance_hi=(
                "अपेक्षित रिफंड या बिक्री पर कोई UPI PIN डालने या अनुरोध स्वीकार करने से पहले सावधानी से जाँचें।"
            ),
        )

    return IntentDirectionResult(
        detected_intent=detected_intent,
        expected_direction=expected_direction,
        proposed_direction=proposed_direction,
        intent_mismatch="consistent",
        concern_level="NONE",
        expected_action_label=expected_label,
        expected_action_label_hi=expected_label_hi,
        proposed_action_label=proposed_label,
        proposed_action_label_hi=proposed_label_hi,
        headline="Payment direction matches your expectation",
        headline_hi="भुगतान की दिशा आपकी अपेक्षा के अनुरूप है",
        body=(
            "The expected payment direction aligns with the selected action."
            if is_explicit_debit
            else "No outgoing debit action has been established in this simulation."
        ),
        body_hi=(
            "अपेक्षित भुगतान दिशा चुनी गई कार्रवाई के अनुरूप है।"
            if is_explicit_debit
            else "इस सिमुलेशन में अभी कोई आउटगोइंग डेबिट कार्रवाई तय नहीं है।"
        ),
        guidance="Still verify the amount and recipient before confirming any real payment.",
        guidance_hi="फिर भी किसी भी भुगतान से पहले राशि और प्राप्तकर्ता की जाँच करें।",
    )
