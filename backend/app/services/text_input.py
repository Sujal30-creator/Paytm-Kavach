"""Input text normalisation."""

import re
import unicodedata

_SPACES = re.compile(r"[ \t]+")
_AROUND_NEWLINE = re.compile(r" *\n *")
_MANY_NEWLINES = re.compile(r"\n{3,}")


def normalise_text(raw: str) -> str:
    """Normalise submitted text without altering its script or digits.

    Unicode NFC, line endings to ``\\n``, control characters other than newline and tab removed,
    runs of spaces and tabs collapsed, runs of three or more newlines collapsed, trimmed.
    No transliteration, translation or digit conversion is performed.
    """
    text = unicodedata.normalize("NFC", raw)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = "".join(ch for ch in text if ch in "\n\t" or unicodedata.category(ch) != "Cc")
    text = _SPACES.sub(" ", text)
    text = _AROUND_NEWLINE.sub("\n", text)
    text = _MANY_NEWLINES.sub("\n\n", text)
    return text.strip()
