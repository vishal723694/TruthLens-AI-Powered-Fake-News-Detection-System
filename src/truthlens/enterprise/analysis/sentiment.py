"""Sentiment analysis utilities for the TruthLens enterprise architecture."""

from __future__ import annotations

import logging
import re
from collections.abc import Iterable
from dataclasses import dataclass


@dataclass(frozen=True)
class SentimentResult:
    """Structured sentiment output returned by the analyzer."""

    label: str
    score: float
    confidence: float
    positive_score: float
    negative_score: float
    neutral_score: float
    positive_hits: int
    negative_hits: int


@dataclass
class SentimentConfig:
    """Configuration for the sentiment analyzer."""

    positive_words: set[str] | None = None
    negative_words: set[str] | None = None
    neutral_words: set[str] | None = None
    min_score_threshold: float = 0.15
    max_tokens_for_analysis: int = 500


class SentimentAnalyzer:
    """Lexical sentiment analyzer with positive, negative, and neutral detection."""

    DEFAULT_POSITIVE = {
        "good",
        "great",
        "support",
        "trusted",
        "strong",
        "positive",
        "benefit",
        "improve",
        "safe",
        "reliable",
        "fact",
        "verified",
        "accurate",
        "hope",
        "fair",
        "win",
        "success",
        "responsible",
        "clear",
        "effective",
        "confidence",
    }

    DEFAULT_NEGATIVE = {
        "fake",
        "lie",
        "scam",
        "destroy",
        "danger",
        "fraud",
        "risk",
        "hoax",
        "corrupt",
        "misleading",
        "bias",
        "untrue",
        "deceit",
        "panic",
        "harm",
        "attack",
        "failure",
        "shocking",
        "false",
        "threat",
        "broken",
        "severe",
    }

    DEFAULT_NEUTRAL = {
        "report",
        "statement",
        "analysis",
        "update",
        "source",
        "article",
        "news",
        "claim",
        "details",
        "context",
        "evidence",
        "official",
        "timeline",
        "document",
    }

    def __init__(self, config: SentimentConfig | None = None, logger: logging.Logger | None = None) -> None:
        self.config = config or SentimentConfig()
        self.logger = logger or logging.getLogger(__name__)
        self.positive_words = self.config.positive_words or self.DEFAULT_POSITIVE
        self.negative_words = self.config.negative_words or self.DEFAULT_NEGATIVE
        self.neutral_words = self.config.neutral_words or self.DEFAULT_NEUTRAL

    def _tokenize(self, text: str) -> list[str]:
        if not text:
            return []
        cleaned = re.sub(r"[^a-zA-Z\s]", " ", text.lower())
        tokens = cleaned.split()
        return tokens[: self.config.max_tokens_for_analysis]

    def _score_components(self, tokens: list[str]) -> tuple[int, int, int]:
        positive_hits = sum(1 for token in tokens if token in self.positive_words)
        negative_hits = sum(1 for token in tokens if token in self.negative_words)
        neutral_hits = sum(1 for token in tokens if token in self.neutral_words)
        return positive_hits, negative_hits, neutral_hits

    def analyze(self, text: str) -> SentimentResult:
        """Return the dominant sentiment label and confidence for a single text."""
        if text is None:
            raise ValueError("text cannot be None")

        tokens = self._tokenize(str(text))
        if not tokens:
            return SentimentResult(
                label="NEUTRAL",
                score=0.0,
                confidence=0.0,
                positive_score=0.0,
                negative_score=0.0,
                neutral_score=1.0,
                positive_hits=0,
                negative_hits=0,
            )

        positive_hits, negative_hits, neutral_hits = self._score_components(tokens)
        total_hits = max(1, positive_hits + negative_hits + neutral_hits)

        positive_score = positive_hits / total_hits
        negative_score = negative_hits / total_hits
        neutral_score = neutral_hits / total_hits

        sentiment_score = positive_score - negative_score
        if abs(sentiment_score) <= self.config.min_score_threshold:
            label = "NEUTRAL"
            confidence = max(neutral_score, 0.5)
        elif sentiment_score > 0:
            label = "POSITIVE"
            confidence = min(1.0, positive_score + abs(sentiment_score) * 0.5)
        else:
            label = "NEGATIVE"
            confidence = min(1.0, negative_score + abs(sentiment_score) * 0.5)

        return SentimentResult(
            label=label,
            score=round(float(sentiment_score), 4),
            confidence=round(float(confidence), 4),
            positive_score=round(float(positive_score), 4),
            negative_score=round(float(negative_score), 4),
            neutral_score=round(float(neutral_score), 4),
            positive_hits=positive_hits,
            negative_hits=negative_hits,
        )

    def analyze_batch(self, texts: Iterable[str]) -> list[SentimentResult]:
        """Analyze multiple texts and return a list of sentiment results."""
        results: list[SentimentResult] = []
        for text in texts:
            try:
                results.append(self.analyze(text))
            except Exception as exc:  # pragma: no cover - defensive coding
                self.logger.exception("Sentiment analysis failed for text: %s", exc)
                results.append(
                    SentimentResult(
                        label="NEUTRAL",
                        score=0.0,
                        confidence=0.0,
                        positive_score=0.0,
                        negative_score=0.0,
                        neutral_score=1.0,
                        positive_hits=0,
                        negative_hits=0,
                    )
                )
        return results

    def summarize(self, text: str) -> dict[str, float | str]:
        """Return a compact summary suitable for reporting or API output."""
        result = self.analyze(text)
        return {
            "label": result.label,
            "score": result.score,
            "confidence": result.confidence,
            "positive_score": result.positive_score,
            "negative_score": result.negative_score,
            "neutral_score": result.neutral_score,
        }
