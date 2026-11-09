import pytest

from truthlens.ml.model_store import ModelNotFoundError
from truthlens.ml.predictor import Predictor


def test_prediction_probabilities_are_consistent(predictor):
    result = predictor.predict("Authorities confirmed the official report with verified evidence.")
    assert result.label in {"FAKE", "REAL"}
    assert result.prob_fake + result.prob_real == pytest.approx(1.0)
    assert result.confidence == pytest.approx(max(result.prob_fake, result.prob_real))


def test_obvious_examples_are_classified(predictor):
    assert predictor.predict("official verified report with evidence from the agency").label == "REAL"
    assert predictor.predict("fake hoax conspiracy scam designed to mislead and panic").label == "FAKE"


def test_predict_batch(predictor):
    assert len(predictor.predict_batch(["one two three", "four five six"])) == 2


def test_missing_model_raises_clear_error(tmp_path):
    with pytest.raises(ModelNotFoundError, match="truthlens.ml.training"):
        Predictor.from_store(tmp_path)
