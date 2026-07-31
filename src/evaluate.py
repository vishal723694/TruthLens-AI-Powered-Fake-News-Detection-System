"""
Model evaluation utilities for TruthLens.
"""

from pathlib import Path
import json
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent
MODELS_DIR = BASE_DIR / "models"


def _load_metrics(filename):
    path = MODELS_DIR / filename
    if not path.exists():
        return {}

    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def load_basic_metrics():
    return _load_metrics("basic_metrics.json")


def load_roberta_metrics():
    return _load_metrics("roberta_metrics.json")


def get_comparison_table():
    basic = load_basic_metrics()
    roberta = load_roberta_metrics()

    rows = []

    if basic:
        rows.append({
            "Model": "Basic Model",
            "Accuracy": basic.get("accuracy", "-"),
            "Precision": basic.get("precision", "-"),
            "Recall": basic.get("recall", "-"),
            "F1-Score": basic.get("f1_score", "-"),
        })

    if roberta:
        rows.append({
            "Model": "RoBERTa",
            "Accuracy": roberta.get("accuracy", "-"),
            "Precision": roberta.get("precision", "-"),
            "Recall": roberta.get("recall", "-"),
            "F1-Score": roberta.get("f1_score", "-"),
        })

    return pd.DataFrame(rows)
