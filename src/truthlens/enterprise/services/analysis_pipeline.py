"""End-to-end analysis pipeline for TruthLens enterprise fake-news assessment."""

from __future__ import annotations

import logging
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from truthlens.enterprise.analysis.bias import BiasDetector
from truthlens.enterprise.analysis.credibility import CredibilityScorer
from truthlens.enterprise.analysis.sentiment import SentimentAnalyzer
from truthlens.enterprise.classification.fake_news_classifier import FakeNewsClassifier
from truthlens.enterprise.nlp.preprocessing import TextPreprocessor
from truthlens.enterprise.source_verification.verify_source import SourceVerifier


@dataclass
class PipelineConfig:
    """Runtime configuration for the analysis pipeline."""

    model_name: str = "tfidf_logistic_regression"
    min_confidence_threshold: float = 0.7
    credibility_weight: float = 0.5


class AnalysisPipeline:
    """Coordinate preprocessing, classification, sentiment, bias, and credibility analysis."""

    def __init__(
        self,
        classifier: FakeNewsClassifier,
        preprocessor: TextPreprocessor | None = None,
        sentiment_analyzer: SentimentAnalyzer | None = None,
        bias_detector: BiasDetector | None = None,
        credibility_scorer: CredibilityScorer | None = None,
        source_verifier: SourceVerifier | None = None,
        config: PipelineConfig | None = None,
        logger: logging.Logger | None = None,
    ) -> None:
        self.classifier = classifier
        self.preprocessor = preprocessor or TextPreprocessor()
        self.sentiment_analyzer = sentiment_analyzer or SentimentAnalyzer()
        self.bias_detector = bias_detector or BiasDetector()
        self.credibility_scorer = credibility_scorer or CredibilityScorer()
        self.source_verifier = source_verifier or SourceVerifier()
        self.config = config or PipelineConfig()
        self.logger = logger or logging.getLogger(__name__)

    def _build_result(
        self,
        cleaned_text: str,
        source_name: str,
        source_url: str,
        label: str,
        confidence: float,
        fake_prob: float,
        real_prob: float,
        sentiment_result: Any,
        bias_result: Any,
        source_verification: dict[str, Any],
    ) -> dict[str, Any]:
        source_score = float(source_verification.get("trust_score", 0.0))
        content_quality = max(0.0, min(1.0, (confidence + 0.2) / 1.2))
        credibility = self.credibility_scorer.score(
            source_trust=source_score,
            content_quality=content_quality,
            verification=source_score,
        )

        risk_score = 1.0 - credibility
        overall_verdict = "LOW_RISK" if risk_score < 0.35 else "MEDIUM_RISK" if risk_score < 0.65 else "HIGH_RISK"

        final_result = {
            "label": label,
            "confidence": round(float(confidence), 4),
            "probability_fake": round(float(fake_prob), 4),
            "probability_real": round(float(real_prob), 4),
            "model_name": self.config.model_name,
            "credibility_score": round(float(credibility), 4),
            "sentiment_score": round(float(sentiment_result.score), 4),
            "sentiment_label": sentiment_result.label,
            "bias_score": round(float(bias_result.bias_score), 4),
            "bias_label": bias_result.label,
            "political_bias": bias_result.political_bias,
            "source_verification": source_verification,
            "overall_verdict": overall_verdict,
            "risk_score": round(float(risk_score), 4),
            "cleaned_text": cleaned_text,
            "explanation": {
                "source": source_verification,
                "sentiment": {
                    "label": sentiment_result.label,
                    "score": sentiment_result.score,
                    "confidence": sentiment_result.confidence,
                },
                "bias": {
                    "label": bias_result.label,
                    "bias_score": bias_result.bias_score,
                    "political_bias": bias_result.political_bias,
                },
            },
        }
        return final_result

    def process_article(self, article_text: str, source_name: str = "unknown", source_url: str = "") -> dict[str, Any]:
        """Process a single article from raw input to a final structured verdict."""
        if article_text is None:
            raise ValueError("article_text cannot be None")

        cleaned_text = self.preprocessor.clean(str(article_text))
        label, confidence, fake_prob, real_prob = self.classifier.predict(cleaned_text)
        sentiment_result = self.sentiment_analyzer.analyze(cleaned_text)
        bias_result = self.bias_detector.analyze(cleaned_text)
        source_verification = self.source_verifier.verify(source_name, source_url)

        result = self._build_result(
            cleaned_text=cleaned_text,
            source_name=source_name,
            source_url=source_url,
            label=label,
            confidence=confidence,
            fake_prob=fake_prob,
            real_prob=real_prob,
            sentiment_result=sentiment_result,
            bias_result=bias_result,
            source_verification=source_verification,
        )

        self.logger.info(
            "Processed article with verdict=%s label=%s confidence=%s", result["overall_verdict"], label, confidence
        )
        return result

    def process_batch(self, articles: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
        """Process a batch of article records and return a list of final results."""
        return [
            self.process_article(
                article.get("content", ""),
                str(article.get("source_name", "unknown")),
                str(article.get("source_url", "")),
            )
            for article in articles
        ]

    def process_single_text(self, text: str, source_name: str = "unknown", source_url: str = "") -> dict[str, Any]:
        """Compatibility wrapper for direct content processing."""
        return self.process_article(text, source_name=source_name, source_url=source_url)
