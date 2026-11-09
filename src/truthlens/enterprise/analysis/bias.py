"""Bias detection package for TruthLens enterprise analysis."""

from __future__ import annotations

import logging
import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class BiasResult:
    label: str
    political_bias: str
    emotional_score: float
    sensational_score: float
    bias_score: float
    confidence: float
    details: dict[str, Any]


@dataclass
class BiasConfig:
    left_terms: set[str] | None = None
    right_terms: set[str] | None = None
    emotional_terms: set[str] | None = None
    sensational_terms: set[str] | None = None
    certainty_terms: set[str] | None = None
    min_hits_for_signal: int = 1


class BiasDetector:
    """Detect political, emotional, and sensational bias in article text."""

    DEFAULT_LEFT_TERMS = {
        "equity",
        "justice",
        "community",
        "progressive",
        "inclusion",
        "solidarity",
        "public health",
        "workers",
        "collective",
        "rights",
        "reform",
        "supportive",
    }

    DEFAULT_RIGHT_TERMS = {
        "sovereignty",
        "tradition",
        "patriotism",
        "tax relief",
        "security",
        "law",
        "individual",
        "liberty",
        "freedom",
        "enterprise",
        "strict",
        "conservative",
        "national",
        "authority",
    }

    DEFAULT_EMOTIONAL_TERMS = {
        "outrage",
        "shocked",
        "furious",
        "devastating",
        "heartbreaking",
        "terrified",
        "angry",
        "sad",
        "joyful",
        "horrific",
        "panic",
        "betrayed",
        "excited",
        "rage",
    }

    DEFAULT_SENSATIONAL_TERMS = {
        "shocking",
        "explosive",
        "bizarre",
        "unbelievable",
        "scandal",
        "bombshell",
        "dramatic",
        "stunning",
        "panic",
        "sudden",
        "wild",
        "crazy",
        "alarming",
    }

    DEFAULT_CERTAINTY_TERMS = {
        "clearly",
        "obviously",
        "always",
        "never",
        "everyone knows",
        "must",
        "without doubt",
    }

    def __init__(self, config: BiasConfig | None = None, logger: logging.Logger | None = None) -> None:
        self.config = config or BiasConfig()
        self.logger = logger or logging.getLogger(__name__)
        self.left_terms = self.config.left_terms or self.DEFAULT_LEFT_TERMS
        self.right_terms = self.config.right_terms or self.DEFAULT_RIGHT_TERMS
        self.emotional_terms = self.config.emotional_terms or self.DEFAULT_EMOTIONAL_TERMS
        self.sensational_terms = self.config.sensational_terms or self.DEFAULT_SENSATIONAL_TERMS
        self.certainty_terms = self.config.certainty_terms or self.DEFAULT_CERTAINTY_TERMS

    def _tokenize(self, text: str) -> list[str]:
        if not text:
            return []
        cleaned = re.sub(r"[^a-zA-Z\s]", " ", text.lower())
        return cleaned.split()

    def detect_political_bias(self, text: str) -> tuple[str, float, dict[str, int]]:
        tokens = self._tokenize(text)
        text_blob = " ".join(tokens)
        left_hits = sum(1 for term in self.left_terms if term in text_blob)
        right_hits = sum(1 for term in self.right_terms if term in text_blob)

        if left_hits == right_hits == 0:
            return "NEUTRAL", 0.0, {"left_hits": 0, "right_hits": 0}

        if left_hits > right_hits:
            score = min(1.0, left_hits / max(1, left_hits + right_hits))
            return "LEFT", round(score, 4), {"left_hits": left_hits, "right_hits": right_hits}

        score = min(1.0, right_hits / max(1, left_hits + right_hits))
        return "RIGHT", round(score, 4), {"left_hits": left_hits, "right_hits": right_hits}

    def detect_emotional_language(self, text: str) -> tuple[float, dict[str, int]]:
        tokens = self._tokenize(text)
        hits = sum(1 for token in tokens if token in self.emotional_terms)
        certainty_hits = sum(1 for token in tokens if token in self.certainty_terms)
        total = max(1, len(tokens))
        score = min(1.0, (hits + certainty_hits) / total)
        return round(score, 4), {"emotional_hits": hits, "certainty_hits": certainty_hits}

    def detect_sensational_wording(self, text: str) -> tuple[float, dict[str, int]]:
        tokens = self._tokenize(text)
        hits = sum(1 for token in tokens if token in self.sensational_terms)
        total = max(1, len(tokens))
        score = min(1.0, hits / total)
        return round(score, 4), {"sensational_hits": hits}

    def analyze(self, text: str) -> BiasResult:
        """Analyze political, emotional, and sensational bias for a single text."""
        if text is None:
            raise ValueError("text cannot be None")

        political_bias, political_score, political_details = self.detect_political_bias(text)
        emotional_score, emotional_details = self.detect_emotional_language(text)
        sensational_score, sensational_details = self.detect_sensational_wording(text)

        bias_score = min(
            1.0,
            0.45 * political_score + 0.35 * emotional_score + 0.20 * sensational_score,
        )
        confidence = min(1.0, bias_score + 0.15)

        label = "HIGH" if bias_score >= 0.6 else "MEDIUM" if bias_score >= 0.3 else "LOW"
        details = {
            "political": political_details,
            "emotional": emotional_details,
            "sensational": sensational_details,
            "political_bias": political_bias,
        }

        return BiasResult(
            label=label,
            political_bias=political_bias,
            emotional_score=round(float(emotional_score), 4),
            sensational_score=round(float(sensational_score), 4),
            bias_score=round(float(bias_score), 4),
            confidence=round(float(confidence), 4),
            details=details,
        )

    def analyze_batch(self, texts: Iterable[str]) -> list[BiasResult]:
        """Analyze a batch of texts and return a list of bias results."""
        results: list[BiasResult] = []
        for text in texts:
            try:
                results.append(self.analyze(text))
            except Exception as exc:  # pragma: no cover - defensive coding
                self.logger.exception("Bias detection failed for text: %s", exc)
                results.append(
                    BiasResult(
                        label="LOW",
                        political_bias="NEUTRAL",
                        emotional_score=0.0,
                        sensational_score=0.0,
                        bias_score=0.0,
                        confidence=0.0,
                        details={"error": str(exc)},
                    )
                )
        return results

    def summarize(self, text: str) -> dict[str, Any]:
        """Return a compact report structure suitable for API output or logging."""
        result = self.analyze(text)
        return {
            "label": result.label,
            "political_bias": result.political_bias,
            "bias_score": result.bias_score,
            "confidence": result.confidence,
            "emotional_score": result.emotional_score,
            "sensational_score": result.sensational_score,
        }
