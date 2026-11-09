"""User input validation helpers."""

from __future__ import annotations

from truthlens.config import MAX_INPUT_WORDS, MIN_INPUT_WORDS


def is_valid_input(text: str | None) -> tuple[bool, str | None]:
    """Return ``(ok, error_message)`` for a piece of user-submitted text."""
    if not text or not text.strip():
        return False, "Input cannot be empty."
    if len(text.split()) < MIN_INPUT_WORDS:
        return False, f"Please enter at least {MIN_INPUT_WORDS} words."
    return True, None


def truncate_words(text: str, max_words: int = MAX_INPUT_WORDS) -> str:
    """Keep at most ``max_words`` whitespace-separated words."""
    words = text.split()
    if len(words) <= max_words:
        return text
    return " ".join(words[:max_words])
