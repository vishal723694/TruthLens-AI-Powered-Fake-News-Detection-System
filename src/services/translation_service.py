from typing import Optional

from deep_translator import GoogleTranslator


class TranslationService:
    """
    Handles language translation for TruthLens.
    """

    def __init__(self):
        self.supported_languages = {
            "Hindi": "hi",
            "English": "en",
            "French": "fr",
            "Spanish": "es",
            "German": "de",
        }

    def translate(
        self,
        text: str,
        source: str = "auto",
        target: str = "en",
    ) -> str:
        if not text.strip():
            return ""

        return GoogleTranslator(
            source=source,
            target=target,
        ).translate(text)

    def translate_hindi(self, text: str):
        return self.translate(
            text=text,
            source="hi",
            target="en",
        )

    def translate_to_hindi(self, text: str):
        return self.translate(
            text=text,
            source="en",
            target="hi",
        )

    def detect_language(self, text: str) -> Optional[str]:
        for name, code in self.supported_languages.items():
            try:
                translated = GoogleTranslator(
                    source=code,
                    target="en",
                ).translate(text)

                if translated:
                    return name
            except Exception:
                continue

        return None

    def available_languages(self):
        return list(self.supported_languages.keys())
