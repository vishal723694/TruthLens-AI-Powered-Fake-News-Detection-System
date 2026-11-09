"""Claim normalizer for TruthLens verification."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Any

from truthlens.enterprise.common.logging import get_logger

logger = get_logger(__name__)


@dataclass
class NormalizedClaim:
    """Canonical, normalized representation of a extracted claim."""

    original_text: str
    normalized_text: str
    entities: list[str] = field(default_factory=list)
    keywords: list[str] = field(default_factory=list)
    claim_type: str = "assertion"
    metadata: dict[str, Any] = field(default_factory=dict)


class ClaimNormalizer:
    """Normalize text for matching against evidence and predictions."""

    def __init__(self, logger: logging.Logger | None = None) -> None:
        self.logger = logger or logging.getLogger(__name__)

    def normalize(self, claim_text: str, claim_type: str = "assertion") -> NormalizedClaim:
        if not claim_text or not claim_text.strip():
            raise ValueError("claim_text must not be empty")

        text = claim_text.strip()
        normalized = self._normalize_whitespace(text)
        normalized = self._remove_boilerplate(normalized)
        keywords = self._extract_keywords(normalized)
        entities = self._extract_entities(normalized)

        result = NormalizedClaim(
            original_text=text,
            normalized_text=normalized,
            entities=entities,
            keywords=keywords,
            claim_type=claim_type,
            metadata={"token_count": len(normalized.split())},
        )
        self.logger.info("Normalized claim into %s keywords and %s entities.", len(keywords), len(entities))
        return result

    @staticmethod
    def _normalize_whitespace(text: str) -> str:
        return re.sub(r"\s+", " ", text).strip()

    @staticmethod
    def _remove_boilerplate(text: str) -> str:
        replacements = {
            "According to": "",
            "Reports say": "",
            "It is claimed that": "",
            "Officials say": "",
            "Experts say": "",
        }
        normalized = text
        for old, new in replacements.items():
            normalized = normalized.replace(old, new)
        return normalized.strip(" .;")

    @staticmethod
    def _extract_keywords(text: str) -> list[str]:
        tokens = re.findall(r"[A-Za-z][A-Za-z0-9'-]{2,}", text.lower())
        stop_words = {
            "the",
            "a",
            "an",
            "this",
            "that",
            "is",
            "are",
            "was",
            "were",
            "for",
            "and",
            "or",
            "of",
            "to",
            "in",
        }
        return [token for token in tokens if token not in stop_words][:20]

    @staticmethod
    def _extract_entities(text: str) -> list[str]:
        entities = re.findall(r"\b(?:[A-Z][a-z]+(?:\s+[A-Z][a-z]+)*)\b", text)
        if not entities:
            entities = re.findall(r"\b[A-Za-z]{4,}\b", text)
        return entities[:10]
