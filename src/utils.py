"""
Utility functions for TruthLens.
"""

from pathlib import Path
import json
from datetime import datetime
import joblib

BASE_DIR = Path(__file__).resolve().parent.parent
MODELS_DIR = BASE_DIR / "models"
HISTORY_DIR = BASE_DIR / "history"
HISTORY_FILE = HISTORY_DIR / "predictions.json"


def ensure_directories():
    MODELS_DIR.mkdir(exist_ok=True)
    HISTORY_DIR.mkdir(exist_ok=True)


ensure_directories()


def load_model(filename):
    path = MODELS_DIR / filename
    if not path.exists():
        raise FileNotFoundError(f"{filename} not found")
    return joblib.load(path)


def decode_label(label):
    return "FAKE" if int(label) == 0 else "REAL"


def label_color(label):
    return "#ef4444" if label == "FAKE" else "#22c55e"


def truncate_words(text, max_words=400):
    words = text.split()
    if len(words) <= max_words:
        return text
    return " ".join(words[:max_words])


def is_valid_input(text):
    if not text or not text.strip():
        return False, "Input cannot be empty."

    if len(text.split()) < 3:
        return False, "Please enter at least three words."

    return True, None


def load_history():
    if not HISTORY_FILE.exists():
        return []

    try:
        with open(HISTORY_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return []


def save_prediction(
    text,
    model_name,
    prediction,
    confidence,
    top_words=None,
    human_explanation=""
):
    history = load_history()

    record = {
        "timestamp": datetime.now().isoformat(),
        "text_preview": text[:200],
        "model": model_name,
        "prediction": prediction,
        "confidence": round(float(confidence), 4),
        "top_words": top_words or [],
        "human_explanation": human_explanation,
    }

    history.append(record)

    with open(HISTORY_FILE, "w", encoding="utf-8") as f:
        json.dump(history, f, indent=2, ensure_ascii=False)


def clear_history():
    with open(HISTORY_FILE, "w", encoding="utf-8") as f:
        json.dump([], f)
