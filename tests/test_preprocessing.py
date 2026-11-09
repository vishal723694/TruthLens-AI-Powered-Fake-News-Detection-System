from truthlens.ml.preprocessing import clean_text


def test_clean_text_returns_string():
    assert isinstance(clean_text("Hello World!"), str)


def test_clean_text_lowercases():
    assert clean_text("HELLO") == "hello"


def test_clean_text_empty():
    assert clean_text("") == ""


def test_clean_text_strips_urls_html_emails_numbers_and_punctuation():
    raw = "<p>Visit https://x.com or mail a@b.com, 2024!!</p>"
    cleaned = clean_text(raw)
    for fragment in ("http", "<p>", "@", "2024", "!", ","):
        assert fragment not in cleaned
