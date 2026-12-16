"""Validation of a model-written complaint narrative. Pure, offline and deterministic.

Why this lives in ``app.ai``: the provider must reject an invalid narrative inside its own
``_parse`` so the existing bounded invalid-output retry applies, and the ``ai`` layer cannot import
services. This module needs only ``DraftInput`` and the shared vocabulary in ``app.schemas``.

Strategy (layered, so it does not rest on a deny-list alone):

1. Structure: exactly the three expected keys, bounded lengths, no blank or control characters.
2. A character allow-list. Letters, combining marks, spaces and ``. , ; ' - ( ) ? ! |`` only.
   That alone removes digits in any script, currency symbols, URLs, emails, handles, markdown,
   HTML, braces and every placeholder syntax except the one approved form.
3. Placeholders: only ``[[name]]`` for an available name, matched exactly (no attribute access,
   indexing, format specifiers or expressions). Per-field occurrence rules. Substitution is a plain
   token replacement in ``app.services.incidents.draft``. Nothing is evaluated.
4. Sentence shape: at most a few sentences, and every sentence starts with an approved
   request form (``I am writing to``, ``Please``, ``कृपया`` ...). A past-tense or reporting sentence
   such as "I already contacted my bank" has no approved opener and is rejected.
5. Tense and vocabulary: past and perfect tense markers, number words, date and time words,
   currency words, organisation and proper nouns, submission and response claims, legal and
   liability words, outcome promises, accusation words, secret-related words, and category-gated
   words are rejected.
6. Consistency with the deterministic facts: discrepancy wording is rejected when no discrepancy
   exists, and payment-event words are rejected when no payment is confirmed.

An invalid narrative is rejected as a whole. Nothing is stripped, repaired or partly accepted.

Known limits: this cannot prove that a sentence is true or well written. A bland, slightly off
request that passes every check is possible. That is why the draft is shown to the customer as an
unreviewed draft and why every fact is written by Python. Hindi vocabulary checks are
machine-authored and have not had independent human review.
"""

import json
import re
import unicodedata
from dataclasses import dataclass

from pydantic import ValidationError

from app.ai.errors import ProviderOutputInvalid
from app.ai.provider import DraftInput
from app.ai.wire import ModelDraft
from app.schemas.incident import (
    PLACEHOLDER_PATTERN,
    DraftKind,
    IncidentCategory,
    Language,
    Placeholder,
)

EXPECTED_KEYS = frozenset({"summary", "discrepancy_description", "requested_assistance"})
MAX_SENTENCES = {"summary": 3, "discrepancy_description": 2, "requested_assistance": 3}
SUMMARY_PLACEHOLDERS = frozenset(
    {Placeholder.REPORTED_AMOUNT, Placeholder.INCIDENT_DATE, Placeholder.PAYMENT_METHOD}
)
DISCREPANCY_PLACEHOLDERS = frozenset(
    {Placeholder.INTENDED_AMOUNT, Placeholder.REPORTED_AMOUNT, Placeholder.DIFFERENCE}
)

_TOKEN = re.compile(PLACEHOLDER_PATTERN)
_ALLOWED_PUNCTUATION = frozenset(".,;'’-()?!।")
_SENTENCE_END = re.compile(r"[.!?।]+")
_EN_WORD = re.compile(r"[A-Za-z][A-Za-z']*")
_DEVANAGARI_WORD = re.compile(r"[\u0900-\u097F]+")
_INTERNAL_DOT = re.compile(r"[^\W\d_]\.[^\W\d_]")
_PLACEHOLDER_STAND_IN = "\u2063"  # replaced before the character check, never in output


class DraftRejected(ValueError):
    """The narrative is not acceptable. ``code`` is a short tag. It never contains the text.

    ``field`` is the schema field that was being checked (one of the three fixed names), set by
    ``_validate_field``. Both are finite values and are safe to log.
    """

    def __init__(self, code: str, field: str | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.field = field


# ---- English vocabulary --------------------------------------------------------------------------

EN_OPENERS = (
    "i am writing to",
    "i would like to",
    "i would like help",
    "i would be grateful",
    "i am asking",
    "i am requesting",
    "i am seeking",
    "i request",
    "i kindly request",
    "i intended",
    "i need",
    "please",
    "kindly",
    "this message",
    "this is a request",
    "thank you",
)
EN_NUMBER_WORDS = frozenset(
    """zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen
    fifteen sixteen seventeen eighteen nineteen twenty thirty forty fifty sixty seventy eighty
    ninety hundred hundreds thousand thousands lakh lakhs lac lacs crore crores million millions
    billion half double triple dozen""".split()
)
EN_CURRENCY_WORDS = frozenset(
    "rupee rupees rs inr paise paisa dollar dollars usd cent cents currency".split()
)
EN_TIME_WORDS = frozenset(
    """today yesterday tomorrow tonight ago recently earlier previously already lately week weeks
    month months year years day days hour hours minute minutes morning evening night monday tuesday
    wednesday thursday friday saturday sunday january february march april june july august
    september october november december""".split()
)
EN_TENSE_WORDS = frozenset(
    """has have had was were been did done gone taken given made paid sent lost told spoke went got
    took gave found said saw heard knew began left came kept wrote bought sold used""".split()
)
# Words ending in "ed" that are adjectives and carry no claim about what happened.
EN_ED_ALLOWED = frozenset(
    "unauthorised unauthorized unrecognised unrecognized unintended intended related detailed "
    "concerned involved attached".split()
)
EN_STEMS_NEVER = (
    # submission and response claims
    "submit",
    "filed",
    "lodg",
    "register",
    "acknowledg",
    "respond",
    "ticket",
    "reference",
    # legal, liability and blame
    "legal",
    "illegal",
    "law",
    "court",
    "liab",
    "negligen",
    "responsib",
    "fault",
    "blame",
    "guilt",
    "violat",
    "breach",
    "entitl",
    "damages",
    "lawsuit",
    "sue",
    "ombudsman",
    "authorit",
    "police",
    "regulat",
    # outcome promises and recovery
    "refund",
    "reimburs",
    "recover",
    "compensat",
    "guarant",
    "assur",
    "promis",
    "definite",
    "certain",
    "surely",
    "must",
    "demand",
    # accusation
    "fraud",
    "scam",
    "cheat",
    "steal",
    "stole",
    "theft",
    "thie",
    "hack",
    "crimin",
    "deliberat",
    "intentional",
    "deceiv",
    "mislead",
    "malicious",
    "attack",
    "victim",
    # loss and money movement
    "loss",
    "lose",
    "deduct",
    "debit",
    "charg",
    "withdraw",
    # secrets and cards
    "otp",
    "pin",
    "cvv",
    "password",
    "passcode",
    "card",
    "share",
    "disclos",
    # organisations
    "paytm",
    "phonepe",
    "gpay",
    "google",
    "sbi",
    "hdfc",
    "icici",
    "axis",
    "npci",
    "rbi",
    "amazon",
    "flipkart",
    "merchant",
    "shop",
    "store",
    # contact details spoken aloud
    "email",
    "phone",
    "mobile",
    "website",
    "link",
    "http",
    "whatsapp",
)
# Contact details spelled out in words ("name at example dot com"). The character allow-list already
# rejects "@", "/", ":" and digits. These phrases close the spelled-out form.
EN_CONTACT_PHRASES = (" dot com", " dot in", " dot org", " dot net", " at the rate ", " at gmail")
EN_GATED = {
    # word stem: categories that may use it
    "unauthori": {IncidentCategory.UNAUTHORISED_TRANSACTION},
    "unrecogni": {IncidentCategory.UNAUTHORISED_TRANSACTION},
    "duplicate": {IncidentCategory.DUPLICATE_PAYMENT},
    "twice": {IncidentCategory.DUPLICATE_PAYMENT},
    "recipient": {IncidentCategory.INCORRECT_RECIPIENT},
    "receiver": {IncidentCategory.INCORRECT_RECIPIENT},
    "beneficiar": {IncidentCategory.INCORRECT_RECIPIENT},
    "payee": {IncidentCategory.INCORRECT_RECIPIENT},
    "wrong": {IncidentCategory.INCORRECT_AMOUNT, IncidentCategory.INCORRECT_RECIPIENT},
    "incorrect": {IncidentCategory.INCORRECT_AMOUNT, IncidentCategory.INCORRECT_RECIPIENT},
}
EN_DISCREPANCY = ("discrepan", "differ", "mismatch", "excess", "overpa", "underpa", "extra")
EN_PAYMENT_EVENT = ("transaction", "paid", "deduct", "debit")

# ---- Hindi vocabulary ----------------------------------------------------------------------------

HI_OPENERS = ("कृपया", "निवेदन है", "अनुरोध है", "यह संदेश", "धन्यवाद", "मुझे सहायता", "मुझे जानकारी")
HI_NUMBER_WORDS = frozenset(
    """एक दो तीन चार पाँच पांच छह छः सात आठ नौ दस ग्यारह बारह तेरह चौदह पंद्रह पन्द्रह सोलह सत्रह
    अठारह उन्नीस बीस तीस चालीस पचास साठ सत्तर अस्सी नब्बे सौ हज़ार हजार लाख करोड़ करोड रुपये रुपए
    रुपया रु पैसे पैसा आधा दुगना तिगुना""".split()
)
HI_TENSE_WORDS = frozenset(
    """था थी थे थीं गया गयी गई गए गये किया ली लिया दिया मिला मिली मिले भेजा भेजी भेजे हुआ हुई हुए
    चुका चुकी चुके पहले कल आज परसों""".split()
)
HI_STEMS_NEVER = (
    "धोखा",
    "धोखाधड़ी",
    "घोटाल",
    "चोरी",
    "ठग",
    "जालसाज",
    "जानबूझ",
    "वापस",
    "रिफंड",
    "मुआवज",
    "गारंटी",
    "निश्चित",
    "अदालत",
    "कानून",
    "ज़िम्मेदार",
    "जिम्मेदार",
    "दोषी",
    "पुलिस",
    "संदर्भ",
    "टिकट",
    "स्वीकार",
    "जवाब",
    "प्रतिक्रिया",
    "दर्ज कर",
    "जमा कर",
    "नुकसान",
    "हानि",
    "कटौती",
    "निकासी",
    "ओटीपी",
    "पिन",
    "पासवर्ड",
    "कार्ड",
    "साझा",
    "ईमेल",
    "फोन",
    "मोबाइल",
    "वेबसाइट",
    "लिंक",
    "पेटीएम",
    "डॉट",
    "बैंक का नाम",
    "दुकान",
    "व्यापारी",
)
HI_GATED = {
    "अनधिकृत": {IncidentCategory.UNAUTHORISED_TRANSACTION},
    "दोबारा": {IncidentCategory.DUPLICATE_PAYMENT},
    "दुबारा": {IncidentCategory.DUPLICATE_PAYMENT},
    "डुप्लिकेट": {IncidentCategory.DUPLICATE_PAYMENT},
    "प्राप्तकर्ता": {IncidentCategory.INCORRECT_RECIPIENT},
    "गलत": {IncidentCategory.INCORRECT_AMOUNT, IncidentCategory.INCORRECT_RECIPIENT},
}
HI_DISCREPANCY = ("अंतर", "फर्क", "फ़र्क", "भिन्न", "असमान")
HI_PAYMENT_EVENT = ("लेन-देन", "लेनदेन")


# ---- checks --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Context:
    language: Language
    category: IncidentCategory
    kind: DraftKind
    available: frozenset[Placeholder]

    @property
    def has_discrepancy(self) -> bool:
        return DISCREPANCY_PLACEHOLDERS <= self.available


def _check_characters(text: str) -> None:
    for char in text:
        if char == _PLACEHOLDER_STAND_IN:
            continue
        if char == " " or char in _ALLOWED_PUNCTUATION:
            continue
        category = unicodedata.category(char)
        if category[0] in {"L", "M"}:
            continue
        if category[0] == "N":
            raise DraftRejected("numeral_character")
        if category == "Sc":
            raise DraftRejected("currency_symbol")
        if category[0] == "C" or category in {"Zl", "Zp", "Zs"}:
            raise DraftRejected("control_or_space_character")
        raise DraftRejected("disallowed_character")
    if _INTERNAL_DOT.search(text):
        raise DraftRejected("address_like_text")


def _check_scripts(text: str, language: Language) -> None:
    for char in text:
        if not char.isalpha():
            continue
        name = unicodedata.name(char, "")
        if language is Language.EN:
            if not name.startswith("LATIN"):
                raise DraftRejected("script_mismatch")
        elif not name.startswith("DEVANAGARI"):
            raise DraftRejected("script_mismatch")
    if language is Language.HI and not _DEVANAGARI_WORD.search(text):
        raise DraftRejected("script_mismatch")


def _split_placeholders(text: str, ctx: _Context) -> tuple[str, list[Placeholder]]:
    """Return the text with each valid token replaced by a stand-in, and the tokens used."""
    used: list[Placeholder] = []

    def take(match: re.Match[str]) -> str:
        token = match.group(0)
        name = token[2:-2]
        try:
            placeholder = Placeholder(name)
        except ValueError:
            raise DraftRejected("unknown_or_malformed_placeholder") from None
        if placeholder not in ctx.available:
            raise DraftRejected("unavailable_placeholder")
        used.append(placeholder)
        return _PLACEHOLDER_STAND_IN

    stripped = _TOKEN.sub(take, text)
    if "[" in stripped or "]" in stripped:
        raise DraftRejected("unbalanced_placeholder")
    return stripped, used


def _check_placeholder_rules(field: str, used: list[Placeholder], ctx: _Context) -> None:
    if len(set(used)) != len(used):
        raise DraftRejected("repeated_placeholder")
    if field == "summary":
        if not set(used) <= SUMMARY_PLACEHOLDERS:
            raise DraftRejected("placeholder_not_allowed_here")
    elif field == "discrepancy_description":
        if set(used) != DISCREPANCY_PLACEHOLDERS:
            raise DraftRejected("discrepancy_placeholders_required")
    elif used:
        raise DraftRejected("placeholder_not_allowed_here")


def _sentences(text: str) -> list[str]:
    return [part.strip() for part in _SENTENCE_END.split(text) if part.strip()]


def _check_sentences(field: str, text: str, ctx: _Context) -> None:
    sentences = _sentences(text)
    if not sentences or len(sentences) > MAX_SENTENCES[field]:
        raise DraftRejected("sentence_count")
    openers = EN_OPENERS if ctx.language is Language.EN else HI_OPENERS
    for sentence in sentences:
        lowered = sentence.lower() if ctx.language is Language.EN else sentence
        if not any(lowered.startswith(opener) for opener in openers):
            raise DraftRejected("sentence_opener_not_approved")


def _check_english(text: str, ctx: _Context) -> None:
    lowered = text.lower()
    words = _EN_WORD.findall(lowered)
    for word in words:
        bare = word.strip("'")
        if bare in EN_NUMBER_WORDS:
            raise DraftRejected("number_word")
        if bare in EN_CURRENCY_WORDS:
            raise DraftRejected("currency_word")
        if bare in EN_TIME_WORDS:
            raise DraftRejected("date_or_time_word")
        if bare in EN_TENSE_WORDS or bare.endswith("n't"):
            raise DraftRejected("past_or_perfect_tense")
        if len(bare) >= 5 and bare.endswith("ed") and bare not in EN_ED_ALLOWED:
            raise DraftRejected("past_tense_or_participle")
        if any(bare.startswith(stem) for stem in EN_STEMS_NEVER if " " not in stem):
            raise DraftRejected("unsupported_claim_word")
        for stem, categories in EN_GATED.items():
            if bare.startswith(stem) and ctx.category not in categories:
                raise DraftRejected("category_inconsistent_word")
        if not ctx.has_discrepancy and bare.startswith(EN_DISCREPANCY):
            raise DraftRejected("discrepancy_wording_without_discrepancy")
        if ctx.kind is not DraftKind.PAYMENT_COMPLAINT and bare.startswith(EN_PAYMENT_EVENT):
            raise DraftRejected("payment_claim_without_confirmed_payment")
    if "complaint number" in lowered:
        raise DraftRejected("unsupported_claim_word")
    padded = f" {' '.join(words)} "
    if any(phrase in padded for phrase in EN_CONTACT_PHRASES):
        raise DraftRejected("contact_detail_words")
    # Proper nouns: a capital letter anywhere except the first word of a sentence, and "I", "UPI".
    for sentence in _sentences(text):
        for index, word in enumerate(_EN_WORD.findall(sentence)):
            if word in {"I", "UPI"} or word.startswith("I'"):
                continue
            if index > 0 and (word[0].isupper() or word.isupper()):
                raise DraftRejected("proper_noun")


def _check_hindi(text: str, ctx: _Context) -> None:
    if any(stem in text for stem in HI_STEMS_NEVER):
        raise DraftRejected("unsupported_claim_word")
    words = _DEVANAGARI_WORD.findall(text)
    for word in words:
        if word in HI_NUMBER_WORDS:
            raise DraftRejected("number_word")
        if word in HI_TENSE_WORDS:
            raise DraftRejected("past_or_perfect_tense")
        for stem, categories in HI_GATED.items():
            if stem in word and ctx.category not in categories:
                raise DraftRejected("category_inconsistent_word")
        if not ctx.has_discrepancy and any(stem in word for stem in HI_DISCREPANCY):
            raise DraftRejected("discrepancy_wording_without_discrepancy")
    if ctx.kind is not DraftKind.PAYMENT_COMPLAINT and any(
        stem in text for stem in HI_PAYMENT_EVENT
    ):
        raise DraftRejected("payment_claim_without_confirmed_payment")


def _validate_field(field: str, value: str | None, ctx: _Context) -> str | None:
    try:
        return _validate_field_unlabelled(field, value, ctx)
    except DraftRejected as exc:
        exc.field = field
        raise


def _validate_field_unlabelled(field: str, value: str | None, ctx: _Context) -> str | None:
    if value is None:
        if field == "discrepancy_description":
            return None
        raise DraftRejected("missing_field")
    if not isinstance(value, str) or not value.strip():
        raise DraftRejected("blank_value")
    text = unicodedata.normalize("NFC", value).strip()
    if field == "discrepancy_description" and not ctx.has_discrepancy:
        raise DraftRejected("discrepancy_text_without_discrepancy")
    stripped, used = _split_placeholders(text, ctx)
    _check_characters(stripped)
    _check_placeholder_rules(field, used, ctx)
    plain = stripped.replace(_PLACEHOLDER_STAND_IN, " ")
    if ctx.language is Language.HI:
        plain = re.sub(r"\bUPI\b", " ", plain)
    _check_scripts(plain, ctx.language)
    _check_sentences(field, stripped.replace(_PLACEHOLDER_STAND_IN, "X"), ctx)
    if ctx.language is Language.EN:
        _check_english(plain, ctx)
    else:
        _check_hindi(plain, ctx)
    return text


def _context(draft_input: DraftInput) -> _Context:
    return _Context(
        language=draft_input.language,
        category=draft_input.category,
        kind=draft_input.draft_kind,
        available=frozenset(draft_input.placeholders_available),
    )


def validate_model_draft(draft: ModelDraft, draft_input: DraftInput) -> ModelDraft:
    """Return an equivalent draft with trimmed text, or raise ``DraftRejected``.

    The same function checks live Gemini output, mock output and (in tests) the template catalogue,
    so all three obey one contract.
    """
    ctx = _context(draft_input)
    summary = _validate_field("summary", draft.summary, ctx)
    discrepancy = _validate_field("discrepancy_description", draft.discrepancy_description, ctx)
    assistance = _validate_field("requested_assistance", draft.requested_assistance, ctx)
    assert summary is not None and assistance is not None
    return ModelDraft(
        summary=summary, discrepancy_description=discrepancy, requested_assistance=assistance
    )


_SCHEMA_TYPES = {
    "string_too_long": "string_too_long",
    "string_too_short": "string_too_short",
    "string_type": "string_type",
    "missing": "missing",
}


def _schema_rejection(exc: ValidationError) -> ProviderOutputInvalid:
    """Only error types and field names from the fixed schema survive. Never the input values."""
    errors = exc.errors(include_url=False, include_context=False, include_input=False)
    fields = {str(e["loc"][0]) for e in errors if e.get("loc")}
    types_seen = {_SCHEMA_TYPES.get(str(e.get("type")), "schema_other") for e in errors}
    return ProviderOutputInvalid(
        f"draft_schema_invalid:{exc.error_count()}",
        stage="schema",
        field=next(iter(fields)) if len(fields) == 1 else None,
        rejection=next(iter(types_seen)) if len(types_seen) == 1 else "schema_other",
        error_count=exc.error_count(),
    )


def parse_model_draft(text: str, draft_input: DraftInput) -> ModelDraft:
    """Parse and validate raw provider JSON. Raises ``ProviderOutputInvalid`` with a safe tag.

    The tag never contains model text. It is retried at most once by the existing retry budget.
    The structured diagnostics (stage, field, reason) are allow-listed in ``app.ai.errors``.
    """
    try:
        raw = json.loads(text)
    except (ValueError, RecursionError):
        raise ProviderOutputInvalid(
            "draft_not_json", stage="json_parse", rejection="not_json"
        ) from None
    if not isinstance(raw, dict):
        raise ProviderOutputInvalid("draft_not_object", stage="structure", rejection="not_object")
    keys = set(raw)
    if keys - EXPECTED_KEYS:
        # The unexpected key names are model-supplied, so only their count is kept.
        raise ProviderOutputInvalid(
            "draft_unknown_fields",
            stage="structure",
            rejection="unknown_fields",
            error_count=len(keys - EXPECTED_KEYS),
        )
    missing = {"summary", "requested_assistance"} - keys
    if missing:
        raise ProviderOutputInvalid(
            "draft_missing_fields",
            stage="structure",
            field=next(iter(missing)) if len(missing) == 1 else None,
            rejection="missing_fields",
            error_count=len(missing),
        )
    try:
        draft = ModelDraft.model_validate(raw)
    except ValidationError as exc:
        raise _schema_rejection(exc) from None
    return check_model_draft(draft, draft_input)


def check_model_draft(
    draft: ModelDraft, draft_input: DraftInput, *, stage: str = "semantic_validation"
) -> ModelDraft:
    """``validate_model_draft`` that raises the typed provider error instead."""
    try:
        return validate_model_draft(draft, draft_input)
    except DraftRejected as exc:
        raise ProviderOutputInvalid(
            f"draft_invalid:{exc.code}", stage=stage, field=exc.field, rejection=exc.code
        ) from None
