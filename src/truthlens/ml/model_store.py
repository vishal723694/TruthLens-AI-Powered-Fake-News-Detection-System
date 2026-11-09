"""Loading and saving of trained model artifacts."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import joblib

from truthlens import config


class ModelNotFoundError(FileNotFoundError):
    """Raised when a required model artifact has not been trained yet."""


def artifact_path(filename: str, directory: Path | None = None) -> Path:
    return (directory or config.models_dir()) / filename


def load_artifact(filename: str, directory: Path | None = None) -> Any:
    """Load a joblib artifact from the models directory."""
    path = artifact_path(filename, directory)
    if not path.exists():
        raise ModelNotFoundError(f"{path} not found. Train it first with: python -m truthlens.ml.training")
    return joblib.load(path)


def save_artifact(obj: Any, filename: str, directory: Path | None = None) -> Path:
    path = artifact_path(filename, directory)
    path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(obj, path)
    return path


def load_basic_model(directory: Path | None = None) -> tuple[Any, Any]:
    """Return the ``(classifier, vectorizer)`` pair for the TF-IDF model."""
    model = load_artifact(config.BASIC_MODEL_FILE, directory)
    vectorizer = load_artifact(config.VECTORIZER_FILE, directory)
    return model, vectorizer
