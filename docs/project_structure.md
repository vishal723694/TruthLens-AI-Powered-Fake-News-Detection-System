# Project Structure

TruthLens uses a `src/` layout with a single installable package, `truthlens`.

| Package | Responsibility |
|---|---|
| `truthlens.ml` | Preprocessing, training, inference, explanations, metrics |
| `truthlens.news` | Article parsing, URL analysis, source and content credibility |
| `truthlens.verification` | Claim extraction, normalization, evidence matching, verdicts |
| `truthlens.enterprise` | Sentiment, bias, reporting and storage helpers |
| `truthlens.services` | Prediction history, translation, export |
| `truthlens.api` | FastAPI application and prediction routes |
| `truthlens.auth` | JWT authentication, SQLAlchemy models and repositories |

Rules the codebase follows:

- Modules never touch the filesystem at import time. Paths come from `truthlens.config`.
- The UI and the API both go through `truthlens.ml.predictor.Predictor`, so they always agree.
- Optional heavy dependencies (LIME, transformers, deep-translator) are imported lazily.
