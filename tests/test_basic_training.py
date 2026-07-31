from pathlib import Path

from src.train_basic import train_basic_model


def test_train_basic_model_creates_expected_files(tmp_path):
    output_dir = tmp_path / "models"
    result = train_basic_model(output_dir=output_dir)

    assert result["model_path"].exists()
    assert result["vectorizer_path"].exists()
    assert result["model_path"].name == "basic_model.pkl"
    assert result["vectorizer_path"].name == "tfidf_vectorizer.pkl"
