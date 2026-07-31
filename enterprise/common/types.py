"""Common data structures used across enterprise services."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class ArticleRecord:
    article_id: str
    title: str
    content: str
    source_name: str
    source_url: str
    published_at: Optional[str] = None
    language: str = "en"
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class PredictionResult:
    article_id: str
    label: str
    confidence: float
    probability_fake: float
    probability_real: float
    model_name: str
    credibility_score: float
    sentiment_score: float
    bias_score: float
    explanation: Dict[str, Any] = field(default_factory=dict)


@dataclass
class SourceVerificationResult:
    source_name: str
    url: str
    trust_score: float
    is_verified: bool
    verification_notes: List[str] = field(default_factory=list)
