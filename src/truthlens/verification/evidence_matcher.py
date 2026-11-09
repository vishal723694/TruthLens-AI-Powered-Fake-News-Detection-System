"""Evidence matching layer for TruthLens claim verification."""

from __future__ import annotations

import logging
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any

from truthlens.enterprise.common.logging import get_logger

logger = get_logger(__name__)


@dataclass
class EvidenceCandidate:
    """Candidate evidence item matched against a claim."""

    text: str
    source: str
    score: float
    match_type: str
    metadata: dict[str, Any] = field(default_factory=dict)


class EvidenceMatcher:
    """Find candidate evidence using lexical similarity heuristics."""

    def __init__(self, logger: logging.Logger | None = None) -> None:
        self.logger = logger or logging.getLogger(__name__)

    def match(self, claim_text: str, evidence: Sequence[str] | Iterable[str]) -> list[EvidenceCandidate]:
        if not claim_text or not claim_text.strip():
            raise ValueError("claim_text must not be empty")

        claim_tokens = self._tokenize(claim_text)
        candidates: list[EvidenceCandidate] = []

        for source_text in evidence:
            if not source_text or not str(source_text).strip():
                continue
            evidence_tokens = self._tokenize(str(source_text))
            overlap = len(set(claim_tokens) & set(evidence_tokens))
            score = overlap / max(1, len(set(claim_tokens)))
            if overlap == 0:
                if any(
                    word in str(source_text).lower()
                    for word in ("official", "study", "report", "verified", "data", "research")
                ):
                    score = 0.15
            match_type = "strong" if score >= 0.5 else "weak" if score >= 0.2 else "none"
            candidates.append(
                EvidenceCandidate(
                    text=str(source_text),
                    source="evidence_source",
                    score=round(float(score), 4),
                    match_type=match_type,
                    metadata={"overlap": overlap},
                )
            )

        ordered = sorted(candidates, key=lambda item: item.score, reverse=True)
        self.logger.info("Matched %s evidence candidates for claim.", len(ordered))
        return ordered

    @staticmethod
    def _tokenize(text: str) -> set[str]:
        return {token.lower() for token in re.findall(r"[A-Za-z0-9]+", text) if len(token) > 2}
