#!/usr/bin/env bash
# Bootstrap a local TruthLens development environment.
set -euo pipefail

[ -d .venv ] || python3 -m venv .venv
# shellcheck disable=SC1091
source .venv/bin/activate

python -m pip install --upgrade pip -q
python -m pip install -e ".[api,ui,nlp,dev]" -q

python - <<'PY'
import nltk
for pkg in ("stopwords", "punkt"):
    nltk.download(pkg, quiet=True)
print("NLTK assets ready.")
PY

python -m truthlens.ml.training

cat <<'MSG'

Setup complete.
  Train on real data:  python -m truthlens.ml.training --data data/news.csv
  Run the UI:          streamlit run streamlit_app.py
  Run the API:         uvicorn truthlens.api.app:app --reload
  Run the tests:       pytest
MSG
