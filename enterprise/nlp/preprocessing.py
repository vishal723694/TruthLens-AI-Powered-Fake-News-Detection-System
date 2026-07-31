"""Production-grade NLP preprocessing for TruthLens."""

from __future__ import annotations

import re
import string
from typing import List

import nltk
from nltk.corpus import stopwords


class TextPreprocessor:
    """Clean, normalize, and tokenize article text for downstream AI pipelines."""

    def __init__(self, language: str = "en") -> None:
        self.language = language
        self.stopwords = self._load_stopwords(language)

    def _load_stopwords(self, language: str) -> set[str]:
        try:
            return set(stopwords.words(language))
        except LookupError:
            nltk.download("stopwords", quiet=True)
            return set(stopwords.words(language))

    def normalize_whitespace(self, text: str) -> str:
        return re.sub(r"\s+", " ", text).strip()

    def remove_urls(self, text: str) -> str:
        return re.sub(r"https?://\S+|www\.\S+", " ", text)

    def remove_html(self, text: str) -> str:
        return re.sub(r"<.*?>", " ", text)

    def remove_punctuation(self, text: str) -> str:
        translator = str.maketrans("", "", string.punctuation)
        return text.translate(translator)

    def lowercase(self, text: str) -> str:
        return text.lower()

    def tokenize(self, text: str) -> List[str]:
        return re.findall(r"\b[\w'-]+\b", text.lower())

    def remove_stopwords(self, tokens: List[str]) -> List[str]:
        return [token for token in tokens if token not in self.stopwords and len(token) > 1]

    def clean(self, text: str) -> str:
        cleaned = text or ""
        cleaned = self.lowercase(cleaned)
        cleaned = self.remove_html(cleaned)
        cleaned = self.remove_urls(cleaned)
        cleaned = self.remove_punctuation(cleaned)
        cleaned = self.normalize_whitespace(cleaned)
        tokens = self.tokenize(cleaned)
        tokens = self.remove_stopwords(tokens)
        return " ".join(tokens)

    def prepare_for_model(self, text: str) -> str:
        return self.clean(text)
