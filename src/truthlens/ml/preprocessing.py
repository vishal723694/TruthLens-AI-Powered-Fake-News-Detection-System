"""
Text preprocessing utilities for TruthLens.
"""

import re
import string

try:
    from nltk.corpus import stopwords

    STOP_WORDS = set(stopwords.words("english"))
except Exception:
    STOP_WORDS = set()


def remove_urls(text: str) -> str:
    """Remove URLs from text."""
    return re.sub(r"http\S+|www\S+", "", text)


def remove_html(text: str) -> str:
    """Remove HTML tags."""
    return re.sub(r"<.*?>", "", text)


def remove_emails(text: str) -> str:
    """Remove email addresses."""
    return re.sub(r"\S+@\S+", "", text)


def remove_numbers(text: str) -> str:
    """Remove numeric characters."""
    return re.sub(r"\d+", "", text)


def remove_punctuation(text: str) -> str:
    """Remove punctuation."""
    return text.translate(str.maketrans("", "", string.punctuation))


def normalize_spaces(text: str) -> str:
    """Replace multiple spaces with one."""
    return re.sub(r"\s+", " ", text).strip()


def remove_stopwords(text: str) -> str:
    """Remove English stopwords."""
    if not STOP_WORDS:
        return text

    words = text.split()
    words = [w for w in words if w not in STOP_WORDS]
    return " ".join(words)


def clean_text(text: str) -> str:
    """
    Main preprocessing pipeline.
    """

    if not text:
        return ""

    text = str(text)
    text = text.lower()

    text = remove_urls(text)
    text = remove_html(text)
    text = remove_emails(text)
    text = remove_numbers(text)
    text = remove_punctuation(text)
    text = normalize_spaces(text)
    text = remove_stopwords(text)

    return text
