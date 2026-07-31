from src.utils import decode_label


def test_decode_fake():
    assert decode_label(0) == "FAKE"


def test_decode_real():
    assert decode_label(1) == "REAL"
