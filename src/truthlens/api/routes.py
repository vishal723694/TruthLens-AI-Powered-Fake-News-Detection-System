from __future__ import annotations

from functools import lru_cache

from fastapi import APIRouter, Depends, HTTPException, status

from truthlens import __version__
from truthlens.ml.explainability import explain_with_coefficients
from truthlens.ml.model_store import ModelNotFoundError
from truthlens.ml.predictor import Predictor
from truthlens.validation import is_valid_input

from .schemas import HealthResponse, PredictionRequest, PredictionResponse, WordWeight

router = APIRouter(tags=["Prediction"])


@lru_cache(maxsize=1)
def _cached_predictor() -> Predictor:
    return Predictor.from_store()


def get_predictor() -> Predictor:
    try:
        return _cached_predictor()
    except ModelNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc


def _model_available() -> bool:
    try:
        _cached_predictor()
    except ModelNotFoundError:
        return False
    return True


@router.get("/")
def home() -> dict[str, str]:
    return {"application": "TruthLens", "status": "running"}


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(status="healthy", version=__version__, model_loaded=_model_available())


@router.post("/predict", response_model=PredictionResponse)
def predict(request: PredictionRequest, predictor: Predictor = Depends(get_predictor)) -> PredictionResponse:
    ok, error = is_valid_input(request.text)
    if not ok:
        raise HTTPException(status_code=422, detail=error)

    result = predictor.predict(request.text)
    response = PredictionResponse(
        prediction=result.label,
        confidence=result.confidence,
        prob_fake=result.prob_fake,
        prob_real=result.prob_real,
        model=result.model_name,
    )
    if request.explain:
        explanation = explain_with_coefficients(request.text, predictor.model, predictor.vectorizer)
        response.top_fake_words = [WordWeight(word=w, weight=v) for w, v in explanation["top_fake_words"]]
        response.top_real_words = [WordWeight(word=w, weight=v) for w, v in explanation["top_real_words"]]
    return response
