"""Deterministic message-context rules shared by the scam classifier (F1) and the semantic
pattern matcher (F3).

Statistical text models react to words. Some legitimate messages contain the words of a scam
without making its demand:

- **advisory** messages warn about scams and often quote them ("we will never ask for your
  OTP", "scammers say 'your KYC expired'");
- **informational** messages report something already done or planned ("refund credited",
  "cashback added", "nothing to pay", "scheduled maintenance").

``assess_context`` reports these framings and whether the message makes a **risky demand**: in
one clause, an un-negated request to act (pay, send, share, enter, click, install...) on money,
a credential, a link or an app. The guard suppresses the local scam signals only when an
advisory or informational framing is present **and** there is no risky demand. A genuine scam
asks for something, so a benign word inside a scam ("do not share this with anyone") never
suppresses it. Matching is on word boundaries, in English, Devanagari Hindi and Hinglish.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

_DEVA = "\u0900-\u0963\u0966-\u097f"  # Devanagari without the danda marks
_W = rf"[\w{_DEVA}]"


def _words(*alternatives: str) -> str:
    """Alternation matched as whole words (Latin or Devanagari)."""
    return rf"(?<!{_W})(?:{'|'.join(alternatives)})(?!{_W})"


_CLAUSE_SPLIT = re.compile(r"[.!?।\n;:]+|,\s+(?=(?:but|however|lekin|magar|par|पर|लेकिन)\b)|,")

_NEGATION = re.compile(
    _words(
        "not",
        "never",
        "no",
        "don't",
        "dont",
        "do not",
        "doesn't",
        "cannot",
        "can't",
        "won't",
        "mat",
        "nahi",
        "nahin",
        "kabhi nahi",
        "na",
        "नहीं",
        "मत",
        "न",
        "कभी नहीं",
    )
)

_DEMAND_VERB = re.compile(
    _words(
        "pay",
        "send",
        "transfer",
        "share",
        "tell",
        "give",
        "reply",
        "enter",
        "type",
        "click",
        "open",
        "visit",
        "download",
        "install",
        "deposit",
        "invest",
        "join",
        "claim",
        "scan",
        "accept",
        "approve",
        "confirm",
        "submit",
        "upload",
        "read",
        "provide",
        "update",
        "complete",
        "top up",
        "lagao",
        "bhejo",
        "bhejein",
        "bhej",
        "bhejiye",
        "bhejna",
        "batao",
        "batayein",
        "bataiye",
        "batana",
        "daalein",
        "dalo",
        "daalo",
        "karo",
        "karein",
        "kijiye",
        "jama",
        "share karo",
        "install karke",
        "भेजें",
        "भेजो",
        "भेज",
        "बताएं",
        "बताएँ",
        "बताइए",
        "बताओ",
        "दें",
        "दीजिए",
        "भरें",
        "डालें",
        "दर्ज",
        "खोलें",
        "खोलकर",
        "डाउनलोड",
        "साझा",
        "लगाएँ",
        "लगाएं",
        "जुड़ें",
        "कराएँ",
        "जमा",
    )
)

# Verbs that move money. Only with one of these does a bare number ("send 6000") count as money;
# a helpline number in "report it on 1930" is not a payment.
_MONEY_VERB = re.compile(
    _words(
        "pay",
        "send",
        "transfer",
        "deposit",
        "invest",
        "top up",
        "lagao",
        "bhejo",
        "bhejein",
        "bhej",
        "bhejiye",
        "bhejna",
        "jama",
        "भेजें",
        "भेजो",
        "भेज",
        "जमा",
        "लगाएँ",
        "लगाएं",
    )
)
_BARE_NUMBER = re.compile(r"(?<![\w.])\d[\d,]*k?(?![\w])")

_RISKY_OBJECT = re.compile(
    _words(
        r"rs\.?",
        "inr",
        "rupees?",
        "rupaye",
        "rupay",
        "fee",
        "fees",
        "charge",
        "charges",
        "fine",
        "penalty",
        "deposit",
        "amount",
        "money",
        "paisa",
        "paise",
        "payment",
        "otp",
        "pin",
        "mpin",
        "cvv",
        "password",
        "passcode",
        "code",
        "card",
        "link",
        "app",
        "apk",
        "anydesk",
        "teamviewer",
        "quicksupport",
        "qr",
        "upi",
        "details",
        "aadhaar",
        "pan",
        "executive",
        "agent",
        "officer",
        "caller",
        "रुपये",
        "रुपए",
        "शुल्क",
        "जुर्माना",
        "राशि",
        "पैसे",
        "ओटीपी",
        "पिन",
        "सीवीवी",
        "पासवर्ड",
        "कोड",
        "कार्ड",
        "लिंक",
        "ऐप",
        "यूपीआई",
        "जानकारी",
        "भुगतान",
    )
    + r"|₹"
)

_ADVISORY = re.compile(
    _words(
        "never ask",
        "never asks",
        "will never",
        "never call",
        "never calls",
        "never share",
        "never need",
        "beware",
        "be careful",
        "be alert",
        "scam",
        "scams",
        "scammer",
        "scammers",
        "fraudster",
        "fraudsters",
        "fraud alert",
        "awareness",
        "advisory",
        "stay safe",
        "safety tip",
        "cyber tip",
        "cyber safety",
        "security reminder",
        "security advice",
        "tip of the week",
        "remember",
        "watch for",
        "report such",
        "report it",
        "do not respond",
        "savdhaan",
        "savdhan",
        "dhyan rahe",
        "yaad rakhein",
        "thag",
        "kabhi bhi",
        "kabhi nahi",
        "nahi maangta",
        "nahi poochta",
        "सावधान",
        "ठग",
        "धोखेबाज़",
        "धोखेबाज",
        "जागरूकता",
        "सलाह",
        "कभी भी",
        "कभी नहीं",
        "धोखा",
    )
)

_INFORMATIONAL = re.compile(
    _words(
        "has been credited",
        "have been credited",
        "credited to your",
        "has been processed",
        "have processed",
        "has been refunded",
        "have refunded",
        "we have refunded",
        "added to your",
        "has been added",
        "nothing to pay",
        "nothing is due",
        "no payment is due",
        "no payment is required",
        "no payment is needed",
        "no action is needed",
        "no action is required",
        "no action needed",
        "no further action",
        "do not need to do anything",
        "payment successful",
        "successfully",
        "out for delivery",
        "will be delivered",
        "will arrive",
        "shipped",
        "is prepaid",
        "scheduled",
        "planned shutdown",
        "maintenance",
        "will be interrupted",
        "units allotted",
        "renewed",
        "receipt",
        "credit ho gaya",
        "credit ho gayi",
        "aa gaya hai",
        "aa gayi hai",
        "add ho gaya",
        "koi payment nahi",
        "koi action nahi",
        "kuch karne ki zarurat nahi",
        "kuch nahi karna",
        "invest ho gaya",
        "renew ho chuka",
        "process ho chuka",
        "deliver hoga",
        "bijli band rahegi",
        "light nahi rahegi",
        "at no extra cost",
        "free of charge",
        "no extra charge",
        "is complete",
        "no further documents",
        "valid for",
        "expires in",
        "this code expires",
        "जमा कर दिया गया",
        "जमा हो गया",
        "भेज दिया गया",
        "जोड़ दिया गया",
        "कट गई है",
        "कोई भुगतान बाकी नहीं",
        "कोई भुगतान आवश्यक नहीं",
        "कोई कार्रवाई आवश्यक नहीं",
        "सफल रहा",
        "पहुँचेगा",
        "पहुँच जाएगा",
        "रखरखाव",
        "मरम्मत",
        "निवेश कर दी गई",
        "शुरू कर दिया गया",
        "बंद रहेगी",
        "बाधित रहेगी",
    )
)


@dataclass(frozen=True)
class MessageContext:
    advisory: bool
    informational: bool
    risky_demand: bool

    @property
    def suppress_scam_signals(self) -> bool:
        """True for advisory or informational messages that ask for nothing risky."""
        return (self.advisory or self.informational) and not self.risky_demand


def _fold(text: str) -> str:
    norm = unicodedata.normalize("NFC", text).replace("\u2019", "'").replace("\u2018", "'")
    return " ".join(norm.casefold().split())


def _clause_has_risky_demand(clause: str) -> bool:
    verb = _DEMAND_VERB.search(clause)
    if verb is None:
        return False
    money_amount = bool(_MONEY_VERB.search(clause) and _BARE_NUMBER.search(clause))
    if not (_RISKY_OBJECT.search(clause) or money_amount):
        return False
    # A negation before the demand verb in the same clause ("do not share", "never enter",
    # "mat batana") or right after a Hindi/Hinglish verb ("भेजें नहीं") cancels the demand.
    before = clause[: verb.start()]
    after = clause[verb.end() : verb.end() + 12]
    if _NEGATION.search(before[-40:]) or re.match(r"\s*(?:nahi|nahin|नहीं|मत)", after):
        return False
    return True


# A one-time code being delivered to its owner ("Your OTP is 482913", "आपका ओटीपी 552910 है").
_OTP_DELIVERY = re.compile(
    r"(?:otp|one[- ]time (?:code|password)|code|ओटीपी)\D{0,24}\d{4,8}|\b\d{4,8}\b\D{0,12}"
    r"(?:is your|is the) (?:otp|one[- ]time|code|login code)|use \d{4,8} to"
)
# Quoted text inside an advisory is an example of what scammers say, not a demand.
_QUOTED = re.compile(r"\"[^\"]{3,}\"|“[^”]{3,}”|‘[^’]{3,}’|(?<![\w])'[^']{3,}'(?![\w])")


def assess_context(text: str) -> MessageContext:
    folded = _fold(text or "")
    advisory = bool(_ADVISORY.search(folded))
    informational = bool(_INFORMATIONAL.search(folded) or _OTP_DELIVERY.search(folded))
    demand_text = _QUOTED.sub(" ", folded) if advisory else folded
    clauses = [c for c in _CLAUSE_SPLIT.split(demand_text) if c.strip()]
    return MessageContext(
        advisory=advisory,
        informational=informational,
        risky_demand=any(_clause_has_risky_demand(c) for c in clauses),
    )
