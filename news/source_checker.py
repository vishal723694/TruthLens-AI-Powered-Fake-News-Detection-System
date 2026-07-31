"""Source reputation analysis for news articles."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .url_analyzer import URLAnalyzer


@dataclass
class SourceAssessment:
    """Domain reputation analysis result."""

    domain: str
    score: float
    risk_level: str
    is_trusted: bool
    reasons: list[str]


class SourceReliabilityChecker:
    """Heuristic source credibility checker based on domain reputation."""

    HIGH_REPUTATION_DOMAINS = {
        "bbc.com", "reuters.com", "apnews.com", "nytimes.com", "washingtonpost.com",
        "npr.org", "theguardian.com", "wsj.com", "economist.com", "bloomberg.com",
        "aljazeera.com", "nasa.gov", "who.int", "un.org"
    }

    MEDIUM_REPUTATION_DOMAINS = {
        "cnn.com", "foxnews.com", "newsweek.com", "thehill.com", "nbcnews.com",
        "abcnews.go.com", "usatoday.com", "cbsnews.com", "forbes.com", "time.com"
    }

    LOW_REPUTATION_DOMAINS = {
        "breaking-now.com", "dailybuzz-now.com", "newsflash24x7.org", "viral-alerts.info",
        "express-updates.xyz", "credibilitywatch.net"
    }

    def analyze_source(self, url: str) -> SourceAssessment:
        domain = URLAnalyzer.extract_domain(url)
        root_domain = URLAnalyzer.extract_root_domain(url)
        score = 0.5
        reasons: list[str] = []

        if not domain:
            return SourceAssessment(domain="unknown", score=0.0, risk_level="unknown", is_trusted=False, reasons=["No usable domain found."])

        if root_domain in self.HIGH_REPUTATION_DOMAINS or domain in self.HIGH_REPUTATION_DOMAINS:
            score = 0.95
            reasons.append("Recognized mainstream newsroom domain.")
        elif root_domain in self.MEDIUM_REPUTATION_DOMAINS or domain in self.MEDIUM_REPUTATION_DOMAINS:
            score = 0.72
            reasons.append("Established publication with mixed editorial reputation.")
        elif root_domain in self.LOW_REPUTATION_DOMAINS or domain in self.LOW_REPUTATION_DOMAINS:
            score = 0.18
            reasons.append("Domain is associated with low-trust or sensational reporting.")
        else:
            score = 0.55
            reasons.append("Domain is not in the trusted baseline list; reputation is unverified.")

        if any(token in domain for token in ("click", "viral", "breaking", "update", "surprise", "daily")):
            score = max(0.0, score - 0.25)
            reasons.append("Domain name suggests sensational or clickbait focus.")

        if domain.endswith(".gov") or domain.endswith(".edu"):
            score = min(0.99, score + 0.18)
            reasons.append("Institutional or government source improves trust score.")

        risk_level = "high" if score < 0.4 else "medium" if score < 0.7 else "low"
        return SourceAssessment(
            domain=domain,
            score=min(1.0, max(0.0, score)),
            risk_level=risk_level,
            is_trusted=score >= 0.7,
            reasons=reasons,
        )

    def score_domain(self, url: str) -> float:
        return self.analyze_source(url).score

    def evaluate(self, url: str) -> dict[str, Any]:
        assessment = self.analyze_source(url)
        return {
            "domain": assessment.domain,
            "score": round(assessment.score, 4),
            "risk_level": assessment.risk_level,
            "is_trusted": assessment.is_trusted,
            "reasons": assessment.reasons,
        }
