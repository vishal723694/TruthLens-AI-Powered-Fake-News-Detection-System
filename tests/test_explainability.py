from truthlens.ml.explainability import (
    explain_basic_model,
    explain_prediction_text,
    highlight_html,
    term_contributions,
)


def test_contributions_follow_model_coefficients(predictor):
    contributions = term_contributions("hoax evidence", predictor.model, predictor.vectorizer)
    assert contributions["hoax"] < 0 < contributions["evidence"]


def test_explanation_ranks_fake_and_real_words(predictor):
    text = "The fake hoax was refuted by the official verified evidence."
    result = explain_basic_model(text, predictor.model, predictor.vectorizer, num_features=5)
    fake_words = [w for w, _ in result["top_fake_words"]]
    real_words = [w for w, _ in result["top_real_words"]]
    assert "hoax" in fake_words and "evidence" in real_words
    assert not set(fake_words) & set(real_words)
    assert all(weight > 0 for _, weight in result["top_fake_words"] + result["top_real_words"])


def test_explanation_ignores_word_position(predictor):
    # The old stub labelled the first five words as "fake" regardless of content.
    result = explain_basic_model("evidence official verified report confirmed", predictor.model, predictor.vectorizer)
    assert "evidence" not in [w for w, _ in result["top_fake_words"]]


def test_highlight_escapes_html():
    html = highlight_html("<script>alert(1)</script> hoax", {"hoax": -1.0})
    assert "<script>" not in html and "&lt;script&gt;" in html
    assert "rgba(239,68,68" in html


def test_human_summary_mentions_driving_words():
    text = explain_prediction_text("x", "FAKE", [("hoax", 0.4)], [("evidence", 0.2)], 0.81)
    assert "81.0%" in text and '"hoax"' in text and "evidence" not in text
