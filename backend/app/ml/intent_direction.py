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

# ---------------------------------------------------------------------------
# Clause-level direction rules (English, Hindi and Hinglish)
#
# Each message is split into clauses. In every clause we look for:
#   - an ACTIVE incoming expectation: the customer is told money is waiting for them and is
#     asked to act to receive it (claim, receive, scan, approve, enter PIN, "you won").
#   - a HISTORICAL credit: something already credited, processed, adjusted or refunded.
#   - a PROMOTIONAL reward attached to a payment (reward points, cashback offer, bonus period).
#   - an OUTGOING instruction: pay, bill, dues, recharge, EMI, premium, transfer.
# A negated clause ("you will not receive", "won't", "nahi milega") never counts as an
# incoming expectation. Words are matched on word boundaries, never as raw substrings.
# ---------------------------------------------------------------------------

_CLAUSE_SPLIT = re.compile(r"[.!?।\n;:]+|,\s*(?=(?:but|however|lekin|magar|par|पर|लेकिन)\b)")

_DEVA = "\u0900-\u0963\u0966-\u097f"  # Devanagari without the danda marks
_NEG_WORD = (
    r"(?:(?<![\w'])(?:not|never|no|cannot|can't|won't|wont|don't|dont|doesn't|isn't|"
    rf"without|nahi|nahin|mat)(?![\w'])|(?<![{_DEVA}])(?:नहीं|मत|न)(?![{_DEVA}]))"
)
_RECEIPT_WORD = (
    r"(?:receive|received|get|claim|credit|credited|refund|cashback|reward|prize|money|"
    r"milega|milenge|milegi|मिलेगा|मिलेंगे|मिलेगी|पाने|प्राप्त|रिफंड)"
)
# Negation that governs receiving money: "you will not receive", "no refund", "nahi milega".
_NEGATED_RECEIPT = re.compile(
    rf"{_NEG_WORD}(?:\s+\S+){{0,3}}?\s+{_RECEIPT_WORD}"
    rf"|{_RECEIPT_WORD}\s+(?:\S+\s+)?(?:nahi|nahin|नहीं)(?![\w{_DEVA}])"
)

_REFUND_WORD = re.compile(
    r"(?<![\w'])(?:refund|refunds|reimbursement|reversal|chargeback|tax return)(?![\w'])"
    r"|रिफंड|वापसी",
)
_REWARD_WORD = re.compile(
    r"(?<![\w'])(?:cashback|cash back|prize|prizes|reward|rewards|lottery|jackpot|winnings|"
    r"lucky draw|inaam|jeeta|jeete|jeeti)(?![\w'])|कैशबैक|इनाम|लॉटरी|जीता|जीते|जीती",
)
_WON = re.compile(
    r"(?<![\w'])(?:you(?: have|'ve)? won|you are (?:the )?winner|winner|jeeta|jeete|jeeti|"
    r"jeet gaye)(?![\w'])|जीता|जीते|जीती"
)

# Active framing: money is waiting and the customer is asked to act to get it.
_ACTIVE_RECEIPT = re.compile(
    r"(?<![\w'])(?:to (?:receive|get|claim|collect|unlock|release|redeem)|claim|redeem|"
    r"approved|sanctioned|pending|ready|waiting|on hold|initiated|unlocked|due to you|"
    r"will be credited|congratulations|receive karne|paane|milega|milenge|milne wala|"
    r"approve ho gaya|claim karne)(?![\w'])"
    r"|पाने के लिए|प्राप्त करने|स्वीकृत|मंज़ूर|मंजूर|लंबित|मिलेगा|मिलेंगे|बधाई",
)
_SALE_OR_COLLECT = re.compile(
    r"(?<![\w'])(?:buy(?:ing)? your|purchase your|interested in your|"
    r"i will (?:send|pay|transfer) (?:you|the money|the amount|the payment)|"
    r"scan (?:this |the )?(?:qr|code)[^.]*?(?:receive|get)|"
    r"(?:accept|approve) (?:the |this )?(?:payment |collect )?request[^.]*?(?:receive|get)|"
    r"enter (?:your )?(?:upi )?pin to (?:receive|get)|collect request|receive (?:the )?money|"
    r"receive (?:the )?payment|get paid)(?![\w'])"
    r"|पैसे पाने|पैसे प्राप्त",
)
_SALE = re.compile(
    r"(?<![\w'])(?:buy(?:ing)? your|purchase your|interested in your|want to buy|"
    r"khareedna|kharidna|kharid rahe)(?![\w'])|खरीदना|ख़रीदना"
)
_COLLECT_HINT = re.compile(r"collect|pin|scan|qr|accept|approve|code")
_HISTORICAL = re.compile(
    r"(?<![\w'])(?:has been|have been|was|were|already|got) (?:credited|processed|refunded|"
    r"adjusted|reversed|settled|added|deposited|completed)(?![\w'])"
    r"|(?<![\w'])(?:previous|earlier|last|old|past) (?:refund|cashback|credit)(?![\w'])"
    r"|(?<![\w'])adjust(?:ed|ing)? (?:the |your )?(?:previous |earlier )?(?:refund|credit)(?![\w'])"
    r"|(?<![\w'])(?:credit|adjust|refund|process) ho (?:gaya|chuka|gayi)(?![\w'])"
    r"|(?<![\w'])pichl[ae] (?:refund|cashback)(?![\w'])"
    r"|भेज दिया गया|जमा कर दिया गया|वापस कर दिया गया|समायोजित|क्रेडिट हो गया|जोड़ दिया गया|पिछले रिफंड",
)
_PROMOTIONAL = re.compile(
    r"(?<![\w'])(?:reward points|points|bonus period|cashback offer|offer period|"
    r"earn (?:up to )?(?:rs\.? ?|₹|inr ?)?\d*%? ?(?:cashback|rewards?|points|bonus)|"
    r"get (?:up to )?\d+% cashback|(?:\d+% )?cashback on)(?![\w'])",
)
_OUTGOING = re.compile(
    r"(?<![\w'])(?:pay|paying|payment due|due|overdue|dues|bill|bills|recharge|emi|premium|"
    r"transfer|send money|deposit|invoice|fee|fees|rent|bhejo|bhejein|bhej do|bhejna|bhejiye|"
    r"jama karo|"
    r"jama karein|bhugtan|pay karo|pay karein|pay kar)(?![\w'])"
    r"|भुगतान|बिल|बकाया|जमा करें|भेजें|भेजो|शुल्क",
)
_VERIFY = re.compile(
    r"(?<![\w'])(?:kyc|re-kyc|verify|verification|account update)(?![\w'])|सत्यापन|केवाईसी",
)


@dataclass(frozen=True)
class _ClauseSignals:
    incoming_kind: str | None  # REFUND | CASHBACK | RECEIVE | COLLECT
    historical: bool
    promotional: bool
    outgoing: bool
    verify: bool


def _normalise_for_rules(text: str) -> str:
    norm = unicodedata.normalize("NFC", text or "").replace("\u2019", "'").replace("\u2018", "'")
    return " ".join(norm.casefold().split())


def _clause_signals(clause: str) -> _ClauseSignals:
    negated = bool(_NEGATED_RECEIPT.search(clause))
    historical = bool(_HISTORICAL.search(clause))
    promotional = bool(_PROMOTIONAL.search(clause))
    outgoing = bool(_OUTGOING.search(clause))
    verify = bool(_VERIFY.search(clause))

    incoming: str | None = None
    if not negated and not historical:
        if _SALE.search(clause):
            incoming = "RECEIVE"  # sale proceeds from a buyer, whatever the payment trick
        elif _SALE_OR_COLLECT.search(clause):
            incoming = "COLLECT" if _COLLECT_HINT.search(clause) else "RECEIVE"
        elif _WON.search(clause):
            incoming = "CASHBACK"
        elif _REFUND_WORD.search(clause) and _ACTIVE_RECEIPT.search(clause):
            incoming = "REFUND"
        elif (
            _REWARD_WORD.search(clause)
            and not promotional
            and (
                _ACTIVE_RECEIPT.search(clause)
                or re.search(r"prize|lottery|jackpot|इनाम|लॉटरी", clause)
            )
        ):
            incoming = "CASHBACK"
    return _ClauseSignals(incoming, historical, promotional, outgoing, verify)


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
    """Return (detected_intent, expected_direction) from message text + extracted intent.

    Precedence: an active incoming expectation in any clause (CREDIT) > the extracted
    ``refund_or_reward_offer`` intent > an outgoing instruction (DEBIT) > the extracted
    ``payment_request`` intent > verification > UNKNOWN. Historical credits, promotional rewards
    and negated clauses never create an incoming expectation.
    """
    norm = _normalise_for_rules(text)
    clauses = [c.strip() for c in _CLAUSE_SPLIT.split(norm) if c and c.strip()]
    signals = [_clause_signals(c) for c in clauses]

    incoming = [s.incoming_kind for s in signals if s.incoming_kind]
    if incoming:
        for kind in ("REFUND", "CASHBACK", "RECEIVE", "COLLECT"):
            if kind in incoming:
                return kind, "CREDIT"

    has_outgoing = any(s.outgoing for s in signals)
    has_verify = any(s.verify for s in signals)

    if extracted_financial_intent == "refund_or_reward_offer" and not has_outgoing:
        return "REFUND", "CREDIT"
    if has_outgoing:
        return "PAY", "DEBIT"
    if extracted_financial_intent == "payment_request":
        return "PAY", "DEBIT"
    if extracted_financial_intent == "account_verification_request" or has_verify:
        return "VERIFY", "VERIFY"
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

    if expected_direction in ("VERIFY", "UNKNOWN"):
        # Unknown direction stays uncertain even when no debit action is selected.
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
            headline="Payment direction is not clear",
            headline_hi="भुगतान की दिशा स्पष्ट नहीं है",
            body=(
                "The message does not clearly say whether money should be sent or received, "
                "and no outgoing debit action has been established in this simulation."
            ),
            body_hi=(
                "संदेश से स्पष्ट नहीं है कि पैसा भेजना है या पाना है, और इस सिमुलेशन में "
                "कोई आउटगोइंग डेबिट कार्रवाई तय नहीं है।"
            ),
            guidance="Confirm what the request is for before taking any payment action.",
            guidance_hi="कोई भी भुगतान कार्रवाई करने से पहले पुष्टि करें कि अनुरोध किस लिए है।",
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
