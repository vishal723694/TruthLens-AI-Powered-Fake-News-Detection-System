from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class PredictionRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=20_000)
    model: Literal["basic"] = "basic"
    explain: bool = False


class WordWeight(BaseModel):
    word: str
    weight: float


class PredictionResponse(BaseModel):
    prediction: str
    confidence: float
    prob_fake: float
    prob_real: float
    model: str
    top_fake_words: list[WordWeight] | None = None
    top_real_words: list[WordWeight] | None = None


class HealthResponse(BaseModel):
    status: str
    version: str
    model_loaded: bool
