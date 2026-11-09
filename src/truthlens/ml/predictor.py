"""Inference wrapper around the TF-IDF + logistic regression model."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import numpy as np

from truthlens.labels import decode_label
from truthlens.ml.model_store import load_basic_model
from truthlens.ml.preprocessing import clean_text

BASIC_MODEL_NAME = "Basic Model (TF-IDF + LR)"


@dataclass(frozen=True)
class Prediction:
    label: str
    confidence: float
    prob_fake: float
    prob_real: float
    model_name: str = BASIC_MODEL_NAME

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class Predictor:
    """Turn raw article text into a :class:`Prediction`."""

    def __init__(self, model: Any, vectorizer: Any) -> None:
        self.model = model
        self.vectorizer = vectorizer

    @classmethod
    def from_store(cls, directory: Path | None = None) -> Predictor:
        model, vectorizer = load_basic_model(directory)
        return cls(model, vectorizer)

    def predict(self, text: str) -> Prediction:
        features = self.vectorizer.transform([clean_text(text)])
        proba = self.model.predict_proba(features)[0]
        classes = list(self.model.classes_)
        prob_fake = float(proba[classes.index(0)])
        prob_real = float(proba[classes.index(1)])
        best = int(np.argmax(proba))
        return Prediction(
            label=decode_label(classes[best]),
            confidence=float(proba[best]),
            prob_fake=prob_fake,
            prob_real=prob_real,
        )

    def predict_batch(self, texts: Iterable[str]) -> list[Prediction]:
        return [self.predict(text) for text in texts]
