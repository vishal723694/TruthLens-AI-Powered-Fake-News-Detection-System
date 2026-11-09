"""Train the default TruthLens TF-IDF + logistic regression model.

Usage::

    python -m truthlens.ml.training                     # tiny built-in sample
    python -m truthlens.ml.training --data news.csv     # your own dataset
    python -m truthlens.ml.training --fake Fake.csv --true True.csv   # Kaggle format

A CSV dataset needs a ``text`` column and a ``label`` column where
0 = FAKE and 1 = REAL (the strings "FAKE"/"REAL" are also accepted).
"""

from __future__ import annotations

import argparse
import csv
import json
from collections.abc import Sequence
from pathlib import Path

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score, precision_score, recall_score
from sklearn.model_selection import train_test_split

from truthlens import config
from truthlens.labels import FAKE, LABELS, REAL
from truthlens.ml.model_store import save_artifact
from truthlens.ml.preprocessing import clean_text

Sample = tuple[str, int]

# A deliberately tiny corpus so the app works out of the box. Train on a real
# dataset with --data for meaningful predictions.
DEFAULT_TRAINING_DATA: tuple[Sample, ...] = (
    ("This official report confirms the hospital released a verified update after the investigation.", 1),
    ("The study showed evidence and data support the policy change announced by the agency.", 1),
    ("The article is fake and misleading because it spreads a hoax and false conspiracy.", 0),
    ("A shocking scam claims the election was stolen without any verified evidence.", 0),
    ("Authorities confirmed the statement was accurate and supported by facts from the agency.", 1),
    ("The viral post is deceptive and contains a fake narrative intended to panic the public.", 0),
    ("The research report provides clear evidence that the new policy is working.", 1),
    ("This unbelievable story is a fraud and intentionally misleads readers with a sensational rumor.", 0),
    ("The court documents and official testimony show the claim has real support and evidence.", 1),
    ("The scandalous headline was designed to mislead people and push a false conspiracy theory.", 0),
    ("The analysis found credible evidence and trustworthy statements from independent witnesses.", 1),
    ("The article is filled with panic, deception, and fake claims without proof.", 0),
)

_LABEL_ALIASES = {"0": 0, "1": 1, FAKE: 0, REAL: 1}


def load_csv_dataset(path: str | Path) -> list[Sample]:
    """Read ``(text, label)`` rows from a CSV file with text/label columns."""
    samples: list[Sample] = []
    with open(path, newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        missing = {"text", "label"} - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"{path} is missing column(s): {', '.join(sorted(missing))}")
        for line, row in enumerate(reader, start=2):
            raw_label = str(row["label"]).strip().upper()
            if raw_label not in _LABEL_ALIASES:
                raise ValueError(f"{path}:{line}: unknown label {row['label']!r}")
            text = (row["text"] or "").strip()
            if text:
                samples.append((text, _LABEL_ALIASES[raw_label]))
    if len({label for _, label in samples}) < 2:
        raise ValueError(f"{path} must contain both FAKE and REAL examples")
    return samples


def load_kaggle_dataset(fake_csv: str | Path, true_csv: str | Path) -> list[Sample]:
    """Read the Kaggle "Fake and real news" files (title + text columns)."""
    samples: list[Sample] = []
    for path, label in ((fake_csv, 0), (true_csv, 1)):
        with open(path, newline="", encoding="utf-8") as handle:
            for row in csv.DictReader(handle):
                text = f"{row.get('title', '')} {row.get('text', '')}".strip()
                if text:
                    samples.append((text, label))
    return samples


def build_vectorizer() -> TfidfVectorizer:
    return TfidfVectorizer(lowercase=True, ngram_range=(1, 2), min_df=1, max_df=0.95, sublinear_tf=True)


def _metrics(y_true: Sequence[int], y_pred: Sequence[int]) -> dict[str, float]:
    return {
        "accuracy": round(float(accuracy_score(y_true, y_pred)), 4),
        "precision": round(float(precision_score(y_true, y_pred, zero_division=0)), 4),
        "recall": round(float(recall_score(y_true, y_pred, zero_division=0)), 4),
        "f1_score": round(float(f1_score(y_true, y_pred, zero_division=0)), 4),
    }


def train_basic_model(
    output_dir: str | Path | None = None,
    samples: Sequence[Sample] | None = None,
    test_size: float = 0.2,
) -> dict[str, Path]:
    """Train, evaluate and persist the TF-IDF + logistic regression classifier.

    A held-out split is only used when the dataset is large enough
    (at least 50 samples); the built-in sample is too small for that.
    """
    output_path = Path(output_dir) if output_dir is not None else config.models_dir()
    dataset = list(samples or DEFAULT_TRAINING_DATA)
    texts = [clean_text(text) for text, _ in dataset]
    labels = [int(label) for _, label in dataset]

    evaluate = len(dataset) >= 50
    if evaluate:
        x_train, x_test, y_train, y_test = train_test_split(
            texts, labels, test_size=test_size, random_state=42, stratify=labels
        )
    else:
        x_train, y_train = texts, labels

    vectorizer = build_vectorizer()
    model = LogisticRegression(max_iter=1000, random_state=42)
    model.fit(vectorizer.fit_transform(x_train), y_train)

    model_path = save_artifact(model, config.BASIC_MODEL_FILE, output_path)
    vectorizer_path = save_artifact(vectorizer, config.VECTORIZER_FILE, output_path)

    metadata = {
        "model_type": "tfidf_logistic_regression",
        "training_samples": len(x_train),
        "classes": sorted(LABELS),
        "labels": {str(k): v for k, v in LABELS.items()},
    }
    (output_path / "basic_model_metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")

    result = {"model_path": model_path, "vectorizer_path": vectorizer_path}
    if evaluate:
        metrics = _metrics(y_test, model.predict(vectorizer.transform(x_test)))
        metrics_path = output_path / "basic_metrics.json"
        metrics_path.write_text(json.dumps(metrics, indent=2), encoding="utf-8")
        result["metrics_path"] = metrics_path
    return result


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Train the TruthLens basic model.")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--data", type=Path, help="CSV file with text,label columns")
    source.add_argument("--fake", type=Path, help="Kaggle Fake.csv (use together with --true)")
    parser.add_argument("--true", type=Path, help="Kaggle True.csv (use together with --fake)")
    parser.add_argument("--output", type=Path, help="Directory for model artifacts")
    args = parser.parse_args(argv)

    if bool(args.fake) != bool(args.true):
        parser.error("--fake and --true must be given together")
    if args.data:
        samples = load_csv_dataset(args.data)
    elif args.fake:
        samples = load_kaggle_dataset(args.fake, args.true)
    else:
        samples = None
    result = train_basic_model(output_dir=args.output, samples=samples)
    for name, path in result.items():
        print(f"{name}: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
