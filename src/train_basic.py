"""Train the default TruthLens TF-IDF + Logistic Regression model."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Sequence

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import joblib
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression

from src.data_preprocessing import clean_text


DEFAULT_TRAINING_DATA = [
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
]


def _build_training_data(samples: Sequence[tuple[str, int]] | None = None) -> tuple[list[str], list[int]]:
    dataset = list(samples or DEFAULT_TRAINING_DATA)
    texts = [clean_text(text) for text, _ in dataset]
    labels = [int(label) for _, label in dataset]
    return texts, labels


def train_basic_model(output_dir: str | Path | None = None) -> dict[str, Path]:
    """Train and persist a basic TF-IDF + logistic regression fake-news classifier."""
    project_root = Path(__file__).resolve().parent.parent
    output_path = Path(output_dir) if output_dir is not None else project_root / "models"
    output_path.mkdir(parents=True, exist_ok=True)

    texts, labels = _build_training_data()
    vectorizer = TfidfVectorizer(
        lowercase=True,
        ngram_range=(1, 2),
        min_df=1,
        max_df=0.95,
        sublinear_tf=True,
    )
    model = LogisticRegression(max_iter=1000, random_state=42)

    X = vectorizer.fit_transform(texts)
    model.fit(X, labels)

    model_path = output_path / "basic_model.pkl"
    vectorizer_path = output_path / "tfidf_vectorizer.pkl"
    joblib.dump(model, model_path)
    joblib.dump(vectorizer, vectorizer_path)

    metadata = {
        "model_type": "tfidf_logistic_regression",
        "training_samples": len(texts),
        "classes": [0, 1],
        "labels": {"0": "FAKE", "1": "REAL"},
    }
    (output_path / "basic_model_metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")

    return {"model_path": model_path, "vectorizer_path": vectorizer_path}


if __name__ == "__main__":
    train_basic_model()
    print("Basic model training completed.")
