"""Claim extraction primitives for TruthLens verification."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Sequence

from enterprise.common.logging import get_logger

logger = get_logger(__name__)


@dataclass
class Claim:
    """A normalized factual claim extracted from article text."""

    text: str
    subject: str = ""
    claim_type: str = "assertion"
    confidence: float = 0.0
    source_span: tuple[int, int] = (0, 0)
    metadata: dict[str, object] = field(default_factory=dict)


class ClaimExtractor:
    """Extract atomic claims from raw article content using lightweight heuristics."""

    def __init__(self, logger: logging.Logger | None = None) -> None:
        self.logger = logger or logging.getLogger(__name__)

    def extract(self, text: str) -> list[Claim]:
        if not text or not text.strip():
            raise ValueError("text is required to extract claims")

        sentences = self._split_sentences(text)
        claims: list[Claim] = []
        for idx, sentence in enumerate(sentences):
            clean = sentence.strip()
            if not clean:
                continue
            if not self._looks_like_claim(clean):
                continue
            subject = self._extract_subject(clean)
            claim = Claim(
                text=clean,
                subject=subject,
                claim_type=self._infer_claim_type(clean),
                confidence=self._estimate_confidence(clean),
                source_span=(idx, idx + len(clean)),
                metadata={"sentence_index": idx},
            )
            claims.append(claim)

        if not claims:
            fallback = text.strip()[:500]
            claims.append(
                Claim(
                    text=fallback,
                    subject="article",
                    claim_type="assertion",
                    confidence=0.25,
                    source_span=(0, len(fallback)),
                    metadata={"fallback": True},
                )
            )

        self.logger.info("Extracted %s claims from article text.", len(claims))
        return claims

    @staticmethod
    def _split_sentences(text: str) -> list[str]:
        return [part.strip() for part in re.split(r"(?<=[.!?])\s+", text) if part.strip()]

    @staticmethod
    def _looks_like_claim(sentence: str) -> bool:
        lower = sentence.lower()
        assertion_markers = (
            "said", "claims", "reported", "according to", "evidence shows",
            "study shows", "official", "confirmed", "found", "analysis shows",
            "research indicates", "witness said", "document states", "data shows"
        )
        if any(marker in lower for marker in assertion_markers):
            return True
        if len(sentence.split()) < 6:
            return False
        return True

    @staticmethod
    def _infer_claim_type(sentence: str) -> str:
        lower = sentence.lower()
        if any(word in lower for word in ("study", "research", "report", "data", "analysis")):
            return "evidence_based"
        if any(word in lower for word in ("scam", "fraud", "fake", "hoax", "misleading", "conspiracy")):
            return "misinformation"
        return "assertion"

    @staticmethod
    def _extract_subject(sentence: str) -> str:
        match = re.match(r"^(?:The|A|An|This|These|Those|Officials|Experts|Researchers|Reporters|Scientists)?\s*([A-Z][A-Za-z0-9'\- ]{2,80})\b", sentence)
        if match:
            return match.group(1).strip()
        return "article"

    @staticmethod
    def _estimate_confidence(sentence: str) -> float:
        lower = sentence.lower()
        score = 0.25
        if any(marker in lower for marker in ("official", "confirmed", "verified", "study", "report", "data")):
            score += 0.35
        if any(marker in lower for marker in ("fake", "fraud", "hoax", "misleading", "conspiracy")):
            score += 0.15
        return max(0.0, min(1.0, round(score, 4)))
