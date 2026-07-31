from fastapi import APIRouter
from .schemas import PredictionRequest

router = APIRouter()


@router.get("/")
def home():
    return {
        "application": "TruthLens",
        "status": "running"
    }


@router.get("/health")
def health():
    return {
        "status": "healthy",
        "version": "1.0.1"
    }


@router.post("/predict")
def predict(request: PredictionRequest):

    text = request.text

    prediction = "REAL"

    confidence = 0.91

    return {
        "prediction": prediction,
        "confidence": confidence,
        "model": request.model
    }
