import json

import pytest

from truthlens.ml.training import load_csv_dataset, main, train_basic_model


def test_train_creates_artifacts(tmp_path):
    result = train_basic_model(output_dir=tmp_path)
    assert result["model_path"].name == "basic_model.pkl"
    assert result["vectorizer_path"].name == "tfidf_vectorizer.pkl"
    assert result["model_path"].exists() and result["vectorizer_path"].exists()
    assert "metrics_path" not in result  # sample is too small to hold out a test split


def _write_csv(path, rows):
    path.write_text("text,label\n" + "\n".join(f'"{text}",{label}' for text, label in rows), encoding="utf-8")


def test_load_csv_dataset_accepts_numeric_and_named_labels(tmp_path):
    csv_path = tmp_path / "data.csv"
    _write_csv(csv_path, [("real news story", 1), ("fake hoax story", "FAKE")])
    assert load_csv_dataset(csv_path) == [("real news story", 1), ("fake hoax story", 0)]


def test_load_csv_dataset_rejects_missing_columns(tmp_path):
    csv_path = tmp_path / "bad.csv"
    csv_path.write_text("body,label\nhello,1\n", encoding="utf-8")
    with pytest.raises(ValueError, match="text"):
        load_csv_dataset(csv_path)


def test_load_csv_dataset_rejects_single_class(tmp_path):
    csv_path = tmp_path / "one.csv"
    _write_csv(csv_path, [("a", 1), ("b", 1)])
    with pytest.raises(ValueError, match="both"):
        load_csv_dataset(csv_path)


def test_cli_trains_and_writes_metrics_for_large_dataset(tmp_path):
    rows = [(f"official verified report number {i} with evidence", 1) for i in range(30)]
    rows += [(f"shocking hoax conspiracy rumor number {i}", 0) for i in range(30)]
    csv_path = tmp_path / "data.csv"
    _write_csv(csv_path, rows)

    assert main(["--data", str(csv_path), "--output", str(tmp_path / "out")]) == 0
    metrics = json.loads((tmp_path / "out" / "basic_metrics.json").read_text())
    assert set(metrics) == {"accuracy", "precision", "recall", "f1_score"}
    assert metrics["accuracy"] > 0.9


def test_kaggle_format_is_supported(tmp_path):
    fake = tmp_path / "Fake.csv"
    true = tmp_path / "True.csv"
    fake.write_text("title,text\nShock claim,hoax rumor spreads\n", encoding="utf-8")
    true.write_text("title,text\nBudget,official report released\n", encoding="utf-8")
    from truthlens.ml.training import load_kaggle_dataset

    assert load_kaggle_dataset(fake, true) == [
        ("Shock claim hoax rumor spreads", 0),
        ("Budget official report released", 1),
    ]


def test_cli_requires_fake_and_true_together(tmp_path):
    with pytest.raises(SystemExit):
        main(["--fake", str(tmp_path / "Fake.csv")])
