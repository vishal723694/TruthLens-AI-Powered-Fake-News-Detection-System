import pytest

from truthlens.labels import FAKE, REAL, decode_label, label_color
from truthlens.validation import is_valid_input, truncate_words


def test_decode_label():
    assert decode_label(0) == FAKE
    assert decode_label(1) == REAL


def test_decode_label_rejects_unknown_index():
    with pytest.raises(ValueError):
        decode_label(7)


def test_label_color_has_fallback():
    assert label_color(FAKE) != label_color(REAL)
    assert label_color("OTHER") == "#9ca3af"


@pytest.mark.parametrize("text", ["", "   ", "two words"])
def test_invalid_input(text):
    ok, message = is_valid_input(text)
    assert not ok and message


def test_valid_input():
    assert is_valid_input("three whole words") == (True, None)


def test_truncate_words():
    assert truncate_words("a b c d", max_words=2) == "a b"
    assert truncate_words("a b", max_words=5) == "a b"
