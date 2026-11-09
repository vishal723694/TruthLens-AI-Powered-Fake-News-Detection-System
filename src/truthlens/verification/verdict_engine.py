"""Verdict engine for TruthLens fact-checking decisions."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from truthlens.enterprise.common.logging import get_logger

logger = get_logger(__name__)


@dataclass
class Verdict:
    """Structured outcome of claim verification."""

    verdict: str
    confidence: float
    evidence_score: float
    explanation: str
    metadata: dict[str, Any] = field(default_factory=dict)


class VerdictEngine:
    """Convert evidence matching and credibility signals into fact-check verdicts."""

    def __init__(self, logger: logging.Logger | None = None) -> None:
        self.logger = logger or logging.getLogger(__name__)

    def evaluate(self, claim_text: str, evidence_candidates: list[Any], source_score: float = 0.5) -> Verdict:
        if not claim_text or not claim_text.strip():
            raise ValueError("claim_text must not be empty")

        if not evidence_candidates:
            return Verdict(
                verdict="INSUFFICIENT_EVIDENCE",
                confidence=0.2,
                evidence_score=0.0,
                explanation="No evidence was found for the claim.",
                metadata={"source_score": source_score},
            )

        best_score = max(item.score for item in evidence_candidates)
        evidence_score = min(1.0, max(0.0, best_score * 0.8 + source_score * 0.2))

        if evidence_score >= 0.7:
            verdict = "SUPPORTED"
            confidence = 0.85
            explanation = "The claim has sufficiently relevant supporting evidence."
        elif evidence_score >= 0.45:
            verdict = "PARTIALLY_SUPPORTED"
            confidence = 0.62
            explanation = "The claim has some supporting evidence, but it remains weak or incomplete."
        else:
            verdict = "REFUTED"
            confidence = 0.8
            explanation = "The claim is not supported by strong evidence and should be treated with caution."

        result = Verdict(
            verdict=verdict,
            confidence=round(float(confidence), 4),
            evidence_score=round(float(evidence_score), 4),
            explanation=explanation,
            metadata={"source_score": source_score, "best_match_score": best_score},
        )
        self.logger.info("Verdict generated: %s (confidence=%s)", result.verdict, result.confidence)
        return result
