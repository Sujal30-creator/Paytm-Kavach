"""Feature 4 — AI-Powered Recipient Impersonation & Lookalike Detection.

Combines deterministic string-similarity and homoglyph techniques:
  - Unicode confusable / homoglyph detection (Cyrillic/Greek/leet/fullwidth normalisation)
  - Levenshtein edit distance & normalised similarity
  - Jaro-Winkler similarity
  - Character n-gram similarity

A lookalike match is always presented as a reason to verify independently, never as proof
of impersonation.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass

from app.core.textutil import match_key
from app.services.payments.merchants import MerchantDirectory, load_directory

# Curated reference targets beyond the 8 synthetic directory entries (from Feature 4 spec)
_EXTRA_REFERENCE_TARGETS: tuple[tuple[str, str], ...] = (
    ("ref_paytm_support", "Paytm Support"),
    ("ref_amazon", "Amazon"),
    ("ref_flipkart", "Flipkart"),
    ("ref_ujala_electricity", "Ujala Electricity"),
)

# Common visual homoglyph and leet-speak substitutions used in lookalike scams
_CONFUSABLE_CHAR_MAP: dict[str, str] = {
    # Digits / punctuation mimicking letters
    "0": "o",
    "1": "l",
    "3": "e",
    "4": "a",
    "5": "s",
    "7": "t",
    "8": "b",
    "@": "a",
    "$": "s",
    # Cyrillic lookalikes
    "\u0430": "a",  # а
    "\u0435": "e",  # е
    "\u043e": "o",  # о
    "\u0440": "p",  # р
    "\u0441": "c",  # с
    "\u0443": "y",  # у
    "\u0445": "x",  # х
    "\u0456": "i",  # і
    "\u0458": "j",  # ј
    "\u04bb": "h",  # һ
    "\u0410": "a",  # А
    "\u0412": "b",  # В
    "\u0415": "e",  # Е
    "\u041a": "k",  # К
    "\u041c": "m",  # М
    "\u041d": "h",  # Н
    "\u041e": "o",  # О
    "\u0420": "p",  # Р
    "\u0421": "c",  # С
    "\u0422": "t",  # Т
    "\u0425": "x",  # Х
    # Greek lookalikes
    "\u03b1": "a",  # α
    "\u03bf": "o",  # ο
    "\u03c1": "p",  # ρ
    "\u03b5": "e",  # ε
    "\u03b9": "i",  # ι
    "\u03ba": "k",  # κ
}


@dataclass(frozen=True)
class ImpersonationResult:
    status: str  # "lookalike_detected" | "no_lookalike_detected"
    concern_level: str  # "NONE" | "MEDIUM" | "HIGH"
    expected_recipient: str | None
    selected_recipient: str
    matched_reference: str | None
    techniques_triggered: tuple[str, ...]
    levenshtein_edits: int | None
    headline: str
    headline_hi: str
    body: str
    body_hi: str
    guidance: str
    guidance_hi: str


def _strip_handle_domain(text: str) -> str:
    cleaned = text.strip()
    if "@" in cleaned:
        cleaned = cleaned.split("@", 1)[0]
    return cleaned


def _has_non_ascii_confusable(text: str) -> bool:
    for ch in text:
        if ord(ch) > 127 and ch in _CONFUSABLE_CHAR_MAP:
            return True
    return False


def _confusable_skeleton(text: str) -> str:
    """Normalise NFKC, fold case, map visual homoglyphs/leet chars, and collapse separators."""
    nfkc = unicodedata.normalize("NFKC", text)
    out: list[str] = []
    for ch in nfkc:
        mapped = _CONFUSABLE_CHAR_MAP.get(ch, ch.casefold())
        if mapped.isalnum():
            out.append(mapped)
        elif mapped in (" ", ".", "_", "-"):
            out.append(" ")
    collapsed = " ".join("".join(out).split())
    # Common multi-char visual confusables and uppercase-I-for-l tricks
    collapsed = collapsed.replace("rn", "m").replace("vv", "w")
    return collapsed


def _ambiguous_il_skeleton(text: str) -> str:
    """Fold uppercase 'I' / lowercase 'l' / '1' together for visual-similarity checks."""
    # Check raw text BEFORE casefold so 'UjaIa' vs 'Ujala' is caught as uppercase I mimicking l!
    out: list[str] = []
    for ch in unicodedata.normalize("NFKC", text):
        if ch in ("I", "l", "1", "|", "\u0456"):
            out.append("l")
        else:
            out.append(_CONFUSABLE_CHAR_MAP.get(ch, ch.casefold()))
    joined = "".join(ch if ch.isalnum() else " " for ch in out)
    return " ".join(joined.split()).replace("rn", "m").replace("vv", "w")


def levenshtein_distance(a: str, b: str) -> int:
    """Classic Wagner-Fischer edit distance."""
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    if len(a) < len(b):
        a, b = b, a
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, start=1):
        curr = [i]
        for j, cb in enumerate(b, start=1):
            cost = 0 if ca == cb else 1
            curr.append(min(curr[j - 1] + 1, prev[j] + 1, prev[j - 1] + cost))
        prev = curr
    return prev[-1]


def levenshtein_similarity(a: str, b: str) -> float:
    max_len = max(len(a), len(b))
    if max_len == 0:
        return 1.0
    return 1.0 - (levenshtein_distance(a, b) / max_len)


def jaro_winkler_similarity(s1: str, s2: str, prefix_weight: float = 0.1) -> float:
    """Jaro-Winkler string similarity in [0.0, 1.0]."""
    if s1 == s2:
        return 1.0
    len1, len2 = len(s1), len(s2)
    if len1 == 0 or len2 == 0:
        return 0.0

    match_dist = max(0, (max(len1, len2) // 2) - 1)
    s1_matches = [False] * len1
    s2_matches = [False] * len2
    matches = 0
    transpositions = 0

    for i in range(len1):
        start = max(0, i - match_dist)
        end = min(i + match_dist + 1, len2)
        for j in range(start, end):
            if s2_matches[j] or s1[i] != s2[j]:
                continue
            s1_matches[i] = True
            s2_matches[j] = True
            matches += 1
            break

    if matches == 0:
        return 0.0

    k = 0
    for i in range(len1):
        if not s1_matches[i]:
            continue
        while not s2_matches[k]:
            k += 1
        if s1[i] != s2[k]:
            transpositions += 1
        k += 1

    jaro = ((matches / len1) + (matches / len2) + ((matches - transpositions / 2) / matches)) / 3.0

    prefix = 0
    for c1, c2 in zip(s1[:4], s2[:4], strict=False):
        if c1 == c2:
            prefix += 1
        else:
            break
    return jaro + prefix * prefix_weight * (1.0 - jaro)


def char_ngram_similarity(a: str, b: str, n: int = 3) -> float:
    """Dice-Sorensen similarity over character n-grams."""
    if not a or not b:
        return 0.0
    if len(a) < n or len(b) < n:
        return 1.0 if a == b else 0.0
    grams_a = {a[i : i + n] for i in range(len(a) - n + 1)}
    grams_b = {b[i : i + n] for i in range(len(b) - n + 1)}
    if not grams_a or not grams_b:
        return 0.0
    return (2.0 * len(grams_a & grams_b)) / (len(grams_a) + len(grams_b))


def _reference_candidates(
    directory: MerchantDirectory,
    expected_recipient: str | None,
) -> list[tuple[str, str]]:
    """Return list of (display_label, comparison_form) to check for lookalikes."""
    refs: list[tuple[str, str]] = []
    if expected_recipient and expected_recipient.strip():
        clean = expected_recipient.strip()
        refs.append((clean, _strip_handle_domain(clean)))
    for m in directory.merchants:
        refs.append((m.display_name, m.display_name))
        for alias in m.aliases:
            refs.append((m.display_name, alias))
        refs.append((m.display_name, _strip_handle_domain(m.synthetic_payment_handle)))
    for _, label in _EXTRA_REFERENCE_TARGETS:
        refs.append((label, label))
    return refs


def detect_recipient_impersonation(
    selected_recipient: str,
    *,
    expected_recipient: str | None = None,
    directory: MerchantDirectory | None = None,
) -> ImpersonationResult:
    """Detect whether ``selected_recipient`` visually resembles a known or expected recipient."""
    dir_obj = directory or load_directory()
    selected_clean = selected_recipient.strip()
    if not selected_clean:
        return ImpersonationResult(
            status="no_lookalike_detected",
            concern_level="NONE",
            expected_recipient=expected_recipient,
            selected_recipient=selected_clean,
            matched_reference=None,
            techniques_triggered=(),
            levenshtein_edits=None,
            headline="No lookalike spelling detected",
            headline_hi="कोई मिलता-जुलता नाम नहीं मिला",
            body="No recipient name or handle was provided to check for lookalikes.",
            body_hi="मिलते-जुलते नाम की जाँच के लिए कोई प्राप्तकर्ता नहीं दिया गया।",
            guidance="Verify the payment handle independently before proceeding.",
            guidance_hi="आगे बढ़ने से पहले भुगतान हैंडल की स्वतंत्र रूप से जाँच करें।",
        )

    # Exact synthetic directory handle or name match is NOT a lookalike
    if dir_obj.find_by_handle(selected_clean) or dir_obj.find_by_name(selected_clean):
        return ImpersonationResult(
            status="no_lookalike_detected",
            concern_level="NONE",
            expected_recipient=expected_recipient,
            selected_recipient=selected_clean,
            matched_reference=None,
            techniques_triggered=(),
            levenshtein_edits=0,
            headline="No lookalike spelling detected",
            headline_hi="कोई मिलता-जुलता नाम नहीं मिला",
            body=(
                "The selected recipient matches a synthetic directory entry "
                "without lookalike alterations."
            ),
            body_hi="चुने गए प्राप्तकर्ता में किसी नकली मिलती-जुलती वर्तनी के संकेत नहीं मिले।",
            guidance=(
                "Still confirm the payment handle independently; "
                "a directory match is not verification."
            ),
            guidance_hi="फिर भी भुगतान हैंडल की जाँच करें; निर्देशिका मिलान प्रमाण नहीं है।",
        )

    selected_base = _strip_handle_domain(selected_clean)
    selected_norm = match_key(selected_base)
    selected_skel = _confusable_skeleton(selected_base)
    selected_il = _ambiguous_il_skeleton(selected_base)
    non_ascii_confusable = _has_non_ascii_confusable(selected_clean)

    best_match: tuple[float, str, tuple[str, ...], int] | None = None

    for display_label, ref_raw in _reference_candidates(dir_obj, expected_recipient):
        ref_norm = match_key(ref_raw)
        if not ref_norm or ref_norm == selected_norm:
            # Exact text match to expected_recipient or reference -> not a lookalike
            if (
                expected_recipient
                and match_key(_strip_handle_domain(expected_recipient)) == selected_norm
            ):
                return ImpersonationResult(
                    status="no_lookalike_detected",
                    concern_level="NONE",
                    expected_recipient=expected_recipient,
                    selected_recipient=selected_clean,
                    matched_reference=None,
                    techniques_triggered=(),
                    levenshtein_edits=0,
                    headline="No lookalike spelling detected",
                    headline_hi="कोई मिलता-जुलता नाम नहीं मिला",
                    body="The entered recipient spelling matches the expected recipient exactly.",
                    body_hi="दर्ज प्राप्तकर्ता की वर्तनी अपेक्षित प्राप्तकर्ता से पूरी तरह मेल खाती है।",
                    guidance="Verify the payment handle independently before proceeding.",
                    guidance_hi="आगे बढ़ने से पहले भुगतान हैंडल की स्वतंत्र रूप से जाँच करें।",
                )
            continue

        ref_skel = _confusable_skeleton(ref_raw)
        ref_il = _ambiguous_il_skeleton(ref_raw)

        edits = levenshtein_distance(selected_norm, ref_norm)
        lev_sim = levenshtein_similarity(selected_norm, ref_norm)
        jw_sim = jaro_winkler_similarity(selected_norm, ref_norm)
        ng_sim = char_ngram_similarity(selected_norm, ref_norm, n=3)

        triggers: list[str] = []
        # A confusable character only matters when it makes the name resemble this reference.
        # Folding homoglyphs must give the reference's skeleton, or something within a small
        # edit distance of it. An unrelated name written in Cyrillic or Greek is not a lookalike.
        skeleton_match = (selected_skel == ref_skel) or (selected_il == ref_il)
        skeleton_close = (
            non_ascii_confusable
            and bool(ref_skel)
            and levenshtein_distance(selected_skel, ref_skel) <= 2
            and jaro_winkler_similarity(selected_skel, ref_skel) >= 0.88
        )
        if skeleton_match or skeleton_close:
            triggers.append("unicode_confusable")
        if edits <= 2 and lev_sim >= 0.72:
            triggers.append("levenshtein_close")
        if jw_sim >= 0.86:
            triggers.append("jaro_winkler_similar")
        if ng_sim >= 0.58:
            triggers.append("char_ngram_similar")

        # Require either confusable skeleton match OR strong combined fuzzy similarity
        is_hit = "unicode_confusable" in triggers or (
            len(triggers) >= 2 and (lev_sim >= 0.75 or jw_sim >= 0.88)
        )
        if not is_hit:
            continue

        rank_score = (1.0 if "unicode_confusable" in triggers else 0.0) + jw_sim + lev_sim + ng_sim
        if best_match is None or rank_score > best_match[0]:
            best_match = (rank_score, display_label, tuple(triggers), edits)

    if best_match is None:
        return ImpersonationResult(
            status="no_lookalike_detected",
            concern_level="NONE",
            expected_recipient=expected_recipient,
            selected_recipient=selected_clean,
            matched_reference=None,
            techniques_triggered=(),
            levenshtein_edits=None,
            headline="No lookalike spelling detected",
            headline_hi="कोई मिलता-जुलता नाम नहीं मिला",
            body="The entered recipient does not closely resemble a known directory entry.",
            body_hi="दर्ज प्राप्तकर्ता किसी ज्ञात निर्देशिका प्रविष्टि से मिलता-जुलता नहीं दिखता।",
            guidance=(
                "Because this recipient is unconfirmed, "
                "verify the handle independently before paying."
            ),
            guidance_hi="क्योंकि यह प्राप्तकर्ता अपुष्ट है, भुगतान से पहले हैंडल की स्वतंत्र जाँच करें।",
        )

    _, matched_label, triggers, edits = best_match
    expected_shown = expected_recipient.strip() if expected_recipient else matched_label
    concern = "HIGH" if ("unicode_confusable" in triggers or edits <= 2) else "MEDIUM"

    return ImpersonationResult(
        status="lookalike_detected",
        concern_level=concern,
        expected_recipient=expected_shown,
        selected_recipient=selected_clean,
        matched_reference=matched_label,
        techniques_triggered=triggers,
        levenshtein_edits=edits,
        headline="Possible lookalike recipient",
        headline_hi="संभावित मिलता-जुलता नकली प्राप्तकर्ता",
        body=(
            f"The selected name ({selected_clean}) contains a visually similar spelling to "
            f"{matched_label}."
        ),
        body_hi=(
            f"चुना गया नाम ({selected_clean}) देखने में {matched_label} जैसा लगता है "
            "लेकिन इसकी वर्तनी अलग है।"
        ),
        guidance=(
            "Verify the payment handle independently before proceeding. "
            "A lookalike match is a reason to verify, not proof of impersonation."
        ),
        guidance_hi=(
            "आगे बढ़ने से पहले भुगतान हैंडल की स्वतंत्र रूप से जाँच करें। "
            "यह केवल सावधानी का संकेत है, धोखाधड़ी का अंतिम प्रमाण नहीं।"
        ),
    )
