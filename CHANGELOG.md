# Changelog

## v1.1.0

### Changed
- Moved all code into one installable `truthlens` package under `src/`, with `pyproject.toml`.
- The UI and the API now share one `Predictor` class.
- History storage is a single `HistoryStore` with atomic writes.

### Fixed
- The app crashed on a fresh clone: it imported a `models` package that `.gitignore` excluded.
- `verification/verdict_engine.py` had been overwritten by a copy of the pipeline and imported itself.
- `POST /predict` returned a hard-coded "REAL, 0.91" instead of running the model.
- Explanations listed the first five words of the text instead of using the model.
- Refresh tokens issued within the same second collided and raised a database error.
- `requirements.txt` had a malformed `- joblib` line and listed python-jose although the code uses PyJWT.
- Token expiry ignored the configured settings.

### Removed
- 43 placeholder modules in `src/` that nothing imported.

### Added
- Kaggle and generic CSV training via `python -m truthlens.ml.training`, with held-out metrics.
- CI that runs ruff and pytest on Python 3.10 to 3.12.
- Tests for prediction, explanations, history, training and the API.
- Production guard that rejects the development JWT secret.

## v1.0.1

### Added
- Installation instructions
- Contributing guidelines
- License section
- Support section

### Improved
- Streamlit UI
- Prediction history
- News search guidance
