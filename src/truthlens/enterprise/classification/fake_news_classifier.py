"""Fake news classification service using ML and transformer strategy."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np


@dataclass
class ClassificationConfig:
    model_name: str = "tfidf_logistic_regression"
    threshold: float = 0.7


class FakeNewsClassifier:
    """Classification entry point for real and fake content."""

    def __init__(
        self, model: Any | None = None, vectorizer: Any | None = None, config: ClassificationConfig | None = None
    ) -> None:
        self.model = model
        self.vectorizer = vectorizer
        self.config = config or ClassificationConfig()

    def predict(self, text: str) -> tuple[str, float, float, float]:
        if self.model is None or self.vectorizer is None:
            raise ValueError("Classification model and vectorizer must be configured.")

        features = self.vectorizer.transform([text])
        probability = self.model.predict_proba(features)[0]
        prediction_index = int(np.argmax(probability))
        label = "FAKE" if prediction_index == 0 else "REAL"
        fake_prob = float(probability[0])
        real_prob = float(probability[1]) if len(probability) > 1 else 1.0 - fake_prob
        confidence = float(probability[prediction_index])
        return label, confidence, fake_prob, real_prob

    def predict_with_metadata(self, text: str) -> dict[str, Any]:
        label, confidence, fake_prob, real_prob = self.predict(text)
        return {
            "label": label,
            "confidence": confidence,
            "probability_fake": fake_prob,
            "probability_real": real_prob,
            "decision_threshold": self.config.threshold,
        }
