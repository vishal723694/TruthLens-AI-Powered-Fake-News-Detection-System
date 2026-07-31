from pydantic import BaseModel
from typing import Optional


class PredictionRequest(BaseModel):
    text: str
    model: Optional[str] = "basic"


class PredictionResponse(BaseModel):
    prediction: str
    confidence: float
    model: str


class HealthResponse(BaseModel):
    status: str
    version: str
