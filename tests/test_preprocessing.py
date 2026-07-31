from src.data_preprocessing import clean_text


def test_clean_text_returns_string():
    text = "Hello World!"
    result = clean_text(text)
    assert isinstance(result, str)


def test_clean_text_lowercase():
    assert clean_text("HELLO") == "hello"


def test_clean_text_empty():
    assert clean_text("") == ""
