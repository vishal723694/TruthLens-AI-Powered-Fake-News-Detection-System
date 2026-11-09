"""Explanations for TruthLens predictions.

The default explainer is exact for a linear model: each term's contribution
to the decision function is its TF-IDF weight multiplied by the logistic
regression coefficient. Positive contributions push towards REAL (class 1),
negative ones towards FAKE (class 0). LIME is used when it is installed and
explicitly requested.
"""

from __future__ import annotations

from html import escape
from typing import Any

import numpy as np

from truthlens.labels import FAKE
from truthlens.ml.preprocessing import clean_text

WordWeights = list[tuple[str, float]]


def term_contributions(text: str, model: Any, vectorizer: Any) -> dict[str, float]:
    """Per-term contribution to the REAL-vs-FAKE decision function."""
    features = vectorizer.transform([clean_text(text)])
    coefficients = np.asarray(model.coef_).ravel()
    vocabulary = vectorizer.get_feature_names_out()
    row = features.tocoo()
    return {str(vocabulary[col]): float(value * coefficients[col]) for col, value in zip(row.col, row.data)}


def _split_top(contributions: dict[str, float], num_features: int) -> tuple[WordWeights, WordWeights]:
    ranked = sorted(contributions.items(), key=lambda item: item[1])
    top_fake = [(term, round(-weight, 4)) for term, weight in ranked if weight < 0][:num_features]
    top_real = [(term, round(weight, 4)) for term, weight in reversed(ranked) if weight > 0][:num_features]
    return top_fake, top_real


def highlight_html(text: str, contributions: dict[str, float]) -> str:
    """Wrap each word of ``text`` in a <mark> tinted by its contribution."""
    if not contributions:
        return escape(text)
    scale = max(abs(weight) for weight in contributions.values()) or 1.0
    pieces = []
    for word in text.split():
        weight = contributions.get(clean_text(word), 0.0)
        if weight == 0.0:
            pieces.append(escape(word))
            continue
        alpha = 0.15 + 0.6 * min(1.0, abs(weight) / scale)
        rgb = "34,197,94" if weight > 0 else "239,68,68"
        pieces.append(f'<mark style="background:rgba({rgb},{alpha:.2f})" title="{weight:+.3f}">{escape(word)}</mark>')
    return " ".join(pieces)


def explain_with_coefficients(text: str, model: Any, vectorizer: Any, num_features: int = 10) -> dict[str, Any]:
    contributions = term_contributions(text, model, vectorizer)
    top_fake, top_real = _split_top(contributions, num_features)
    return {
        "top_fake_words": top_fake,
        "top_real_words": top_real,
        "html_highlight": highlight_html(text, contributions),
        "method": "coefficients",
    }


def explain_with_lime(
    text: str, model: Any, vectorizer: Any, num_features: int = 10, num_samples: int = 500
) -> dict[str, Any]:
    from lime.lime_text import LimeTextExplainer  # optional dependency

    def classifier_fn(samples: list[str]) -> np.ndarray:
        return model.predict_proba(vectorizer.transform([clean_text(s) for s in samples]))

    explainer = LimeTextExplainer(class_names=["FAKE", "REAL"])
    explanation = explainer.explain_instance(text, classifier_fn, num_features=num_features, num_samples=num_samples)
    contributions = {clean_text(word): float(weight) for word, weight in explanation.as_list()}
    contributions.pop("", None)
    top_fake, top_real = _split_top(contributions, num_features)
    return {
        "top_fake_words": top_fake,
        "top_real_words": top_real,
        "html_highlight": highlight_html(text, contributions),
        "method": "lime",
    }


def explain_basic_model(
    text: str, model: Any, vectorizer: Any, num_features: int = 10, use_lime: bool = False
) -> dict[str, Any]:
    """Explain a basic-model prediction, preferring LIME when asked and available."""
    if use_lime:
        try:
            return explain_with_lime(text, model, vectorizer, num_features)
        except ImportError:
            pass
    return explain_with_coefficients(text, model, vectorizer, num_features)


def explain_roberta(text: str, model: Any, tokenizer: Any, num_samples: int = 100) -> dict[str, Any]:
    """Token attributions for RoBERTa are not implemented; return the text unmarked."""
    return {
        "top_fake_words": [],
        "top_real_words": [],
        "html_highlight": escape(text),
        "method": "none",
    }


def explain_prediction_text(
    text: str,
    prediction: str,
    lime_top_fake: WordWeights,
    lime_top_real: WordWeights,
    confidence: float,
) -> str:
    """Plain-language summary of why the model made its prediction."""
    summary = f"The model predicts this article is {prediction} with {confidence * 100:.1f}% confidence."
    drivers = lime_top_fake if prediction == FAKE else lime_top_real
    if drivers:
        words = ", ".join(f'"{word}"' for word, _ in drivers[:5])
        summary += f" The words that pushed it most towards {prediction} were {words}."
    return summary
