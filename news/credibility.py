"""Credibility scoring model for TruthLens article analysis."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from .source_checker import SourceReliabilityChecker


@dataclass
class CredibilityResult:
    """Final credibility result for a single article."""

    score: float
    label: str
    source_score: float
    content_score: float
    quality_score: float
    reasons: list[str]


class CredibilityCalculator:
    """Computes an overall credibility score from source and article qualities."""

    SENSATIONAL_WORDS = {
        "shocking", "outrageous", "bizarre", "explosive", "secret", "urgent", "must read",
        "viral", "unbelievable", "dramatic", "panic", "one weird trick", "scandal"
    }

    EVIDENCE_WORDS = {
        "report", "study", "official", "according to", "data", "analysis", "research",
        "document", "survey", "verified", "witness", "court", "agency", "statement"
    }

    def __init__(self, source_checker: SourceReliabilityChecker | None = None):
        self.source_checker = source_checker or SourceReliabilityChecker()

    def compute(self, article_text: str, url: str | None = None) -> CredibilityResult:
        text = (article_text or "").strip()
        source_score = self.source_checker.score_domain(url or "https://example.com") if url else 0.55
        content_score = self._content_quality_score(text)
        quality_score = self._quality_score(text)

        score = (0.45 * source_score) + (0.35 * content_score) + (0.20 * quality_score)
        score = max(0.0, min(1.0, score))

        reasons: list[str] = []
        if source_score >= 0.75:
            reasons.append("Source domain demonstrates above-average reliability.")
        elif source_score < 0.4:
            reasons.append("Source domain shows elevated risk or limited trust.")

        if content_score >= 0.7:
            reasons.append("Article includes strong factual language and evidence markers.")
        elif content_score < 0.4:
            reasons.append("Article wording is weakly sourced or highly sensational.")

        if quality_score < 0.5:
            reasons.append("Text structure is brief, fragmented, or highly emotional.")

        label = "high" if score >= 0.7 else "medium" if score >= 0.45 else "low"
        return CredibilityResult(
            score=round(score, 4),
            label=label,
            source_score=round(source_score, 4),
            content_score=round(content_score, 4),
            quality_score=round(quality_score, 4),
            reasons=reasons,
        )

    def _content_quality_score(self, text: str) -> float:
        if not text:
            return 0.0

        tokens = re.findall(r"\b[\w'-]+\b", text.lower())
        if not tokens:
            return 0.0

        sensational_hits = sum(1 for token in tokens if token in {word.lower() for word in self.SENSATIONAL_WORDS})
        evidence_hits = sum(1 for phrase in self.EVIDENCE_WORDS if phrase in text.lower())

        base = 0.5
        base += min(0.25, evidence_hits * 0.08)
        base -= min(0.25, sensational_hits * 0.08)
        return max(0.0, min(1.0, base))

    def _quality_score(self, text: str) -> float:
        if not text:
            return 0.0

        words = text.split()
        word_count = len(words)
        sentence_count = max(1, len(re.split(r"[.!?]+", text)))
        avg_sentence_length = word_count / sentence_count

        score = 0.5
        if word_count >= 120:
            score += 0.2
        elif word_count >= 60:
            score += 0.1
        if avg_sentence_length >= 12:
            score += 0.2
        elif avg_sentence_length < 7:
            score -= 0.1

        score = max(0.0, min(1.0, score))
        return round(score, 4)

    def evaluate(self, article_text: str, url: str | None = None) -> dict[str, Any]:
        result = self.compute(article_text, url=url)
        return {
            "score": result.score,
            "percentage": round(result.score * 100, 1),
            "label": result.label,
            "source_score": result.source_score,
            "content_score": result.content_score,
            "quality_score": result.quality_score,
            "reasons": result.reasons,
        }
