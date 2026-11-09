"""Credibility scoring logic for article trust assessment."""

from __future__ import annotations


class CredibilityScorer:
    """Compute a normalized credibility score based on source and article signals."""

    def __init__(
        self, source_weight: float = 0.5, content_weight: float = 0.3, verification_weight: float = 0.2
    ) -> None:
        self.source_weight = source_weight
        self.content_weight = content_weight
        self.verification_weight = verification_weight

    def score(self, source_trust: float, content_quality: float, verification: float) -> float:
        score = (
            (source_trust * self.source_weight)
            + (content_quality * self.content_weight)
            + (verification * self.verification_weight)
        )
        return max(0.0, min(1.0, score))

    def score_article(
        self, article: dict[str, object], source_trust: float, verification_results: list[dict[str, object]]
    ) -> float:
        quality = article.get("quality_score", 0.5)
        verification = 0.0
        if verification_results:
            verification = sum(float(item.get("trust_score", 0.0)) for item in verification_results) / len(
                verification_results
            )
        return self.score(source_trust, float(quality), verification)
