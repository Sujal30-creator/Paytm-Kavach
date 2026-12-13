"""Text normalisation tests."""

import pytest

from app.services.text_input import normalise_text


def test_nfc_composition():
    decomposed = "Cafe\u0301"
    assert normalise_text(decomposed) == "Caf\u00e9"


def test_devanagari_text_and_digits_are_preserved_exactly():
    text = "आपका बिजली बिल ₹ १,२०० बकाया है।"
    assert normalise_text(text) == text
    assert "१,२००" in normalise_text(text)  # digits are never converted


def test_zero_width_joiners_used_in_hindi_are_kept():
    text = "क्\u200dष"
    assert normalise_text(text) == text


def test_control_characters_are_removed_but_newline_and_tab_handled():
    assert normalise_text("a\x00b\x07c\x1bd") == "abcd"
    assert normalise_text("line1\r\nline2\rline3") == "line1\nline2\nline3"
    assert normalise_text("a\tb") == "a b"


def test_whitespace_is_collapsed_and_trimmed():
    assert normalise_text("  hello    world \t\t again  ") == "hello world again"
    assert normalise_text("a\n\n\n\n\nb") == "a\n\nb"
    assert normalise_text("a  \n  b") == "a\nb"


@pytest.mark.parametrize("raw", ["", "   ", "\n\t \r\n", "\x00\x01"])
def test_blank_input_normalises_to_empty(raw):
    assert normalise_text(raw) == ""


def test_hinglish_and_amounts_are_untouched():
    text = "Aapka bijli bill Rs 750 pending hai, aaj hi pay karo"
    assert normalise_text(text) == text
