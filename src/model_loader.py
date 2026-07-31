from pathlib import Path

MODELS = Path("models")


def available_models():
    if not MODELS.exists():
        return []
    return [f.name for f in MODELS.iterdir()]
