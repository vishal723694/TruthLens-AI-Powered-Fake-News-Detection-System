"""Runtime paths and application-wide constants.

All filesystem locations can be overridden with environment variables so
the package works the same from a checkout, a container, or Streamlit Cloud.
Nothing in this module touches the filesystem at import time.
"""

from __future__ import annotations

import os
from pathlib import Path

from truthlens import __version__

APP_NAME = "TruthLens"
APP_VERSION = __version__

PROJECT_ROOT = Path(__file__).resolve().parents[2]

MAX_INPUT_WORDS = 400
MIN_INPUT_WORDS = 3
LOW_CONFIDENCE_THRESHOLD = 0.70

BASIC_MODEL_FILE = "basic_model.pkl"
VECTORIZER_FILE = "tfidf_vectorizer.pkl"


def models_dir() -> Path:
    """Directory holding trained model artifacts."""
    return Path(os.environ.get("TRUTHLENS_MODELS_DIR", PROJECT_ROOT / "models"))


def history_file() -> Path:
    """JSON file used to persist prediction history."""
    default = PROJECT_ROOT / "history" / "predictions.json"
    return Path(os.environ.get("TRUTHLENS_HISTORY_FILE", default))
