"""
Utility functions for TruthLens.
"""

from pathlib import Path
import json
from datetime import datetime
import joblib

from src.history_store import HistoryStore
from src.history_store.paths import HISTORY_DIR as _SHARED_HISTORY_DIR
from src.history_store.paths import HISTORY_FILE as _SHARED_HISTORY_FILE

BASE_DIR = Path(__file__).resolve().parent.parent
MODELS_DIR = BASE_DIR / "models"

# History I/O is now owned by the shared, retention-aware store; these
# names stay for backwards compatibility and point at the same file the
# store uses so every writer agrees on one location.
HISTORY_DIR = _SHARED_HISTORY_DIR
HISTORY_FILE = _SHARED_HISTORY_FILE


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


def _history_store():
    return HistoryStore(HISTORY_FILE)


def load_history():
    return _history_store().read()


def save_prediction(
    text,
    model_name,
    prediction,
    confidence,
    top_words=None,
    human_explanation=""
):
    record = {
        "timestamp": datetime.now().isoformat(),
        "text_preview": text[:200],
        "model": model_name,
        "prediction": prediction,
        "confidence": round(float(confidence), 4),
        "top_words": top_words or [],
        "human_explanation": human_explanation,
    }

    # The shared store appends the record, then trims the file back down
    # to the retention limits (record count and record age) before
    # writing it atomically.
    _history_store().append(record)


def clear_history():
    _history_store().clear()
