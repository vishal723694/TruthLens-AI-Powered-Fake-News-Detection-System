"""Translation helpers backed by deep-translator (Google Translate)."""

from __future__ import annotations

import re

SUPPORTED_LANGUAGES: dict[str, str] = {
    "English": "en",
    "Hindi": "hi",
    "French": "fr",
    "Spanish": "es",
    "German": "de",
}

_DEVANAGARI = re.compile(r"[ऀ-ॿ]")


class TranslationService:
    """Translate article text so the English-only models can classify it."""

    def translate(self, text: str, source: str = "auto", target: str = "en") -> str:
        if not text or not text.strip():
            return ""
        from deep_translator import GoogleTranslator  # network-backed, imported lazily

        return GoogleTranslator(source=source, target=target).translate(text)

    def translate_hindi(self, text: str) -> str:
        return self.translate(text, source="hi", target="en")

    def translate_to_hindi(self, text: str) -> str:
        return self.translate(text, source="en", target="hi")

    @staticmethod
    def looks_hindi(text: str, threshold: float = 0.3) -> bool:
        """True when a large share of letters are Devanagari script."""
        letters = [ch for ch in text if ch.isalpha()]
        if not letters:
            return False
        return sum(bool(_DEVANAGARI.match(ch)) for ch in letters) / len(letters) >= threshold

    @staticmethod
    def available_languages() -> list[str]:
        return list(SUPPORTED_LANGUAGES)
