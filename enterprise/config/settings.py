"""Central configuration and environment settings for TruthLens Enterprise."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List


BASE_DIR = Path(__file__).resolve().parents[1]
PROJECT_ROOT = BASE_DIR.parent


@dataclass(frozen=True)
class ModelSettings:
    max_sequence_length: int = 512
    batch_size: int = 16
    learning_rate: float = 2e-5
    num_epochs: int = 3
    device: str = "cuda" if False else "cpu"


@dataclass(frozen=True)
class DatabaseSettings:
    url: str = "sqlite:///truthlens.db"
    echo: bool = False
    pool_size: int = 10


@dataclass(frozen=True)
class NLPSettings:
    language: str = "en"
    min_token_length: int = 2
    max_tokens: int = 512
    supported_languages: List[str] = field(default_factory=lambda: ["en", "hi", "es"])


@dataclass(frozen=True)
class SourceVerificationSettings:
    fact_check_api_timeout: int = 20
    trust_threshold: float = 0.7
    max_sources_per_article: int = 10


@dataclass
class EnterpriseSettings:
    project_root: Path = PROJECT_ROOT
    data_dir: Path = PROJECT_ROOT / "data"
    models_dir: Path = PROJECT_ROOT / "models"
    cache_dir: Path = PROJECT_ROOT / ".cache"
    logs_dir: Path = PROJECT_ROOT / "logs"
    model: ModelSettings = ModelSettings()
    database: DatabaseSettings = DatabaseSettings()
    nlp: NLPSettings = NLPSettings()
    source_verification: SourceVerificationSettings = SourceVerificationSettings()
    features: Dict[str, Any] = field(
        default_factory=lambda: {
            "fake_news_detection": True,
            "credibility_scoring": True,
            "source_verification": True,
            "bias_detection": True,
            "sentiment_analysis": True,
            "reporting": True,
        }
    )


SETTINGS = EnterpriseSettings()
