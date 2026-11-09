"""Load stored evaluation metrics and build the model comparison table."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd

from truthlens import config

_COLUMNS = {"accuracy": "Accuracy", "precision": "Precision", "recall": "Recall", "f1_score": "F1-Score"}


def _load_metrics(filename: str, directory: Path | None = None) -> dict[str, Any]:
    path = (directory or config.models_dir()) / filename
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def load_basic_metrics(directory: Path | None = None) -> dict[str, Any]:
    return _load_metrics("basic_metrics.json", directory)


def load_roberta_metrics(directory: Path | None = None) -> dict[str, Any]:
    return _load_metrics("roberta_metrics.json", directory)


def get_comparison_table(directory: Path | None = None) -> pd.DataFrame:
    rows = []
    for name, metrics in (("Basic Model", load_basic_metrics(directory)), ("RoBERTa", load_roberta_metrics(directory))):
        if metrics:
            rows.append({"Model": name, **{label: metrics.get(key, "-") for key, label in _COLUMNS.items()}})
    return pd.DataFrame(rows, columns=["Model", *_COLUMNS.values()])
