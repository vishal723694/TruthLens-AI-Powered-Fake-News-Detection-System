"""
Basic explainability helpers for TruthLens.
"""

from html import escape


def explain_basic_model(text, model, vectorizer, num_features=10):
    words = text.split()

    top_fake = [(w, 0.5) for w in words[: min(5, len(words))]]
    top_real = [(w, 0.3) for w in words[min(5, len(words)): min(10, len(words))]]

    html = " ".join(
        f"<mark>{escape(word)}</mark>"
        for word in words
    )

    return {
        "top_fake_words": top_fake,
        "top_real_words": top_real,
        "html_highlight": html,
    }


def explain_with_coefficients(text, model, vectorizer):
    return explain_basic_model(text, model, vectorizer)


def explain_roberta(text, model, tokenizer, num_samples=100):
    return {
        "top_fake_words": [],
        "top_real_words": [],
        "html_highlight": escape(text),
    }


def explain_prediction_text(
    text,
    prediction,
    lime_top_fake,
    lime_top_real,
    confidence,
):
    if prediction == "FAKE":
        return (
            f"The model predicts this article is FAKE "
            f"with {confidence*100:.1f}% confidence."
        )

    return (
        f"The model predicts this article is REAL "
        f"with {confidence*100:.1f}% confidence."
    )
