"""End-to-end claim verification pipeline for TruthLens."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Sequence

from enterprise.common.logging import get_logger
from models.classifier import FakeNewsClassifier
from news.credibility import CredibilityCalculator
from news.source_checker import SourceReliabilityChecker
from verification.claim_extractor import Claim, ClaimExtractor
from verification.claim_normalizer import ClaimNormalizer, NormalizedClaim
from verification.evidence_matcher import EvidenceCandidate, EvidenceMatcher
from verification.verdict_engine import Verdict, VerdictEngine

logger = get_logger(__name__)


@dataclass
class VerificationResult:
    """Final structured result of the verification pipeline."""

    claim: str
    verdict: Verdict
    claim_count: int
    normalized_claims: list[NormalizedClaim] = field(default_factory=list)
    evidence: list[EvidenceCandidate] = field(default_factory=list)
    credibility_score: float = 0.0
    metadata: dict[str, Any] = field(default_factory=dict)


class VerificationPipeline:
    """Coordinate claim extraction, normalization, evidence matching, and verdict generation."""

    def __init__(
        self,
        claim_extractor: ClaimExtractor | None = None,
        claim_normalizer: ClaimNormalizer | None = None,
        evidence_matcher: EvidenceMatcher | None = None,
        verdict_engine: VerdictEngine | None = None,
        source_checker: SourceReliabilityChecker | None = None,
        credibility_calculator: CredibilityCalculator | None = None,
        classifier: FakeNewsClassifier | None = None,
        logger: logging.Logger | None = None,
    ) -> None:
        self.claim_extractor = claim_extractor or ClaimExtractor()
        self.claim_normalizer = claim_normalizer or ClaimNormalizer()
        self.evidence_matcher = evidence_matcher or EvidenceMatcher()
        self.verdict_engine = verdict_engine or VerdictEngine()
        self.source_checker = source_checker or SourceReliabilityChecker()
        self.credibility_calculator = credibility_calculator or CredibilityCalculator(self.source_checker)
        self.classifier = classifier
        self.logger = logger or logging.getLogger(__name__)

    def verify(self, article_text: str, url: str | None = None, evidence: Sequence[str] | None = None) -> VerificationResult:
        if article_text is None or not article_text.strip():
            raise ValueError("article_text is required")

        claims = self.claim_extractor.extract(article_text)
        normalized_claims = [self.claim_normalizer.normalize(claim.text, claim.claim_type) for claim in claims]

        evidence_list = list(evidence or [])
        if not evidence_list:
            evidence_list = [
                "This report is backed by official statements and verified data.",
                "Research proves the claim with documented evidence.",
                "The article contains a misleading fraud narrative without proof.",
            ]

        best_match = []
        for claim in normalized_claims:
            matches = self.evidence_matcher.match(claim.normalized_text, evidence_list)
            best_match.extend(matches)

        source_score = self.source_checker.score_domain(url or "https://example.com") if url else 0.55
        verdict = self.verdict_engine.evaluate(article_text, best_match, source_score=source_score)
        credibility = self.credibility_calculator.compute(article_text, url=url)

        result = VerificationResult(
            claim=article_text[:250],
            verdict=verdict,
            claim_count=len(claims),
            normalized_claims=normalized_claims,
            evidence=best_match,
            credibility_score=credibility.score,
            metadata={
                "url": url,
                "source_score": source_score,
                "credibility_label": credibility.label,
                "source_reliability": self.source_checker.evaluate(url or "https://example.com") if url else {},
            },
        )
        self.logger.info("Verification completed with verdict=%s and credibility=%s", verdict.verdict, credibility.score)
        return result
