import re


def validate_text(text):
    return isinstance(text, str) and len(text.strip()) > 5


def validate_url(url):
    pattern = r"^https?://"
    return re.match(pattern, url) is not None
