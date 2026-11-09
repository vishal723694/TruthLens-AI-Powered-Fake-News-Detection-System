"""End-to-end claim verification pipeline for TruthLens.

This module coordinates the full lifecycle of verifying a piece of
news content: extracting discrete claims, normalizing them into a
canonical form, matching them against available evidence, scoring
source credibility, and producing a final verdict.

The pipeline is intentionally composed of small, swappable
components (extractor, normalizer, matcher, verdict engine, source
checker, credibility calculator) so that each stage can be tested
and replaced independently.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable, Iterable, Sequence
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any

from truthlens.enterprise.classification.fake_news_classifier import FakeNewsClassifier
from truthlens.enterprise.common.logging import get_logger
from truthlens.news.credibility import CredibilityCalculator
from truthlens.news.source_checker import SourceReliabilityChecker
from truthlens.verification.claim_extractor import Claim, ClaimExtractor
from truthlens.verification.claim_normalizer import ClaimNormalizer, NormalizedClaim
from truthlens.verification.evidence_matcher import EvidenceCandidate, EvidenceMatcher
from truthlens.verification.verdict_engine import Verdict, VerdictEngine

logger = get_logger(__name__)

# ---------------------------------------------------------------------------
# Default fallback evidence used when the caller does not supply any evidence
# snippets. Kept as a module-level constant so it can be reused/inspected
# without re-instantiating a pipeline.
# ---------------------------------------------------------------------------
DEFAULT_EVIDENCE: tuple[str, ...] = (
    "This report is backed by official statements and verified data.",
    "Research proves the claim with documented evidence.",
    "The article contains a misleading fraud narrative without proof.",
)

# Default score assigned when no URL is provided and source scoring cannot
# be performed.
DEFAULT_SOURCE_SCORE: float = 0.55


@dataclass
class VerificationResult:
    """Final structured result of the verification pipeline."""

    claim: str
    verdict: Verdict
    claim_count: int
    normalized_claims: list[NormalizedClaim] = field(default_factory=list)
    evidence: list[EvidenceCandidate] = field(default_factory=list)
    credibility_score: float = 0.0
    metadata: dict[str, Any] = field(default_factory=dict)
    generated_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    duration_ms: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable representation of this result."""
        data = asdict(self)
        # Verdict / normalized_claims / evidence may contain nested
        # dataclasses or enums; fall back to str() for anything that
        # json can't natively encode.
        return json.loads(json.dumps(data, default=str))

    def to_json(self, indent: int | None = 2) -> str:
        """Serialize this result to a JSON string."""
        return json.dumps(self.to_dict(), indent=indent, default=str)

    def is_credible(self, threshold: float = 0.6) -> bool:
        """Convenience check: does this result meet a credibility bar?"""
        return self.credibility_score >= threshold

    def summary(self) -> str:
        """One-line human readable summary, useful for logs/CLIs."""
        return (
            f"[{self.verdict.verdict}] claims={self.claim_count} "
            f"credibility={self.credibility_score:.2f} "
            f"({self.duration_ms:.1f}ms)"
        )


@dataclass
class PipelineConfig:
    """Tunable knobs for :class:`VerificationPipeline`.

    Keeping configuration in a dedicated dataclass makes it easy to
    load settings from a config file / environment and pass them
    into the pipeline without changing the constructor signature.
    """

    default_evidence: Sequence[str] = field(default_factory=lambda: list(DEFAULT_EVIDENCE))
    default_source_score: float = DEFAULT_SOURCE_SCORE
    max_claims: int | None = None
    enable_cache: bool = True
    cache_size: int = 256
    retry_attempts: int = 1
    retry_backoff_seconds: float = 0.5
    raise_on_empty_claims: bool = False


class PipelineError(Exception):
    """Base class for errors raised explicitly by the pipeline."""


class NoClaimsExtractedError(PipelineError):
    """Raised when claim extraction yields no claims and strict mode is on."""


class _SimpleLRUCache:
    """A minimal, dependency-free LRU cache for evidence-match results.

    This avoids re-running the (potentially expensive) evidence matcher
    for identical (claim_text, evidence) pairs seen earlier in a batch
    or across repeated calls within the same process.
    """

    def __init__(self, max_size: int = 256) -> None:
        self._max_size = max_size
        self._store: dict[tuple[str, tuple[str, ...]], list[EvidenceCandidate]] = {}
        self._order: list[tuple[str, tuple[str, ...]]] = []

    def get(self, key: tuple[str, tuple[str, ...]]) -> list[EvidenceCandidate] | None:
        return self._store.get(key)

    def set(self, key: tuple[str, tuple[str, ...]], value: list[EvidenceCandidate]) -> None:
        if key not in self._store and len(self._order) >= self._max_size:
            oldest = self._order.pop(0)
            self._store.pop(oldest, None)
        if key not in self._store:
            self._order.append(key)
        self._store[key] = value

    def clear(self) -> None:
        self._store.clear()
        self._order.clear()

    def __len__(self) -> int:
        return len(self._store)


@dataclass
class PipelineStats:
    """Running counters describing pipeline usage since construction."""

    total_runs: int = 0
    total_errors: int = 0
    total_claims_extracted: int = 0
    total_duration_ms: float = 0.0
    cache_hits: int = 0
    cache_misses: int = 0

    @property
    def average_duration_ms(self) -> float:
        if self.total_runs == 0:
            return 0.0
        return self.total_duration_ms / self.total_runs

    def as_dict(self) -> dict[str, Any]:
        return {
            "total_runs": self.total_runs,
            "total_errors": self.total_errors,
            "total_claims_extracted": self.total_claims_extracted,
            "average_duration_ms": round(self.average_duration_ms, 3),
            "cache_hits": self.cache_hits,
            "cache_misses": self.cache_misses,
        }


class VerificationPipeline:
    """Coordinate claim extraction, normalization, evidence matching, and verdict generation."""

    def __init__(
        self,
        claim_extractor: ClaimExtractor | None = None,
        claim_normalizer: ClaimNormalizer | None = None,
        evidence_matcher: EvidenceMatcher | None = None,
        verdict_engine: VerdictEngine | None = None,
        source_checker: SourceReliabilityChecker | None = None,
        credibility_calculator: CredibilityCalculator | None = None,
        classifier: FakeNewsClassifier | None = None,
        logger: logging.Logger | None = None,
        config: PipelineConfig | None = None,
    ) -> None:
        self.claim_extractor = claim_extractor or ClaimExtractor()
        self.claim_normalizer = claim_normalizer or ClaimNormalizer()
        self.evidence_matcher = evidence_matcher or EvidenceMatcher()
        self.verdict_engine = verdict_engine or VerdictEngine()
        self.source_checker = source_checker or SourceReliabilityChecker()
        self.credibility_calculator = credibility_calculator or CredibilityCalculator(self.source_checker)
        self.classifier = classifier
        self.logger = logger or logging.getLogger(__name__)
        self.config = config or PipelineConfig()

        self._cache = _SimpleLRUCache(self.config.cache_size) if self.config.enable_cache else None
        self.stats = PipelineStats()
        self._history: list[VerificationResult] = []

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def verify(
        self, article_text: str, url: str | None = None, evidence: Sequence[str] | None = None
    ) -> VerificationResult:
        """Run the full verification pipeline on a single article.

        Parameters
        ----------
        article_text:
            Raw article body to analyze. Must be non-empty.
        url:
            Optional source URL, used for source-reliability and
            credibility scoring.
        evidence:
            Optional list of evidence snippets to match claims
            against. Falls back to ``self.config.default_evidence``
            when omitted.
        """
        self._validate_article_text(article_text)
        start = time.monotonic()

        try:
            result = self._run_with_retries(article_text, url, evidence)
        except Exception:
            self.stats.total_errors += 1
            raise
        finally:
            elapsed_ms = (time.monotonic() - start) * 1000
            self.stats.total_runs += 1
            self.stats.total_duration_ms += elapsed_ms

        result.duration_ms = (time.monotonic() - start) * 1000
        self._history.append(result)
        return result

    def verify_batch(
        self,
        articles: Iterable[tuple[str, str | None, Sequence[str] | None]],
        stop_on_error: bool = False,
    ) -> list[VerificationResult | None]:
        """Verify multiple articles sequentially.

        Each item in ``articles`` is a ``(article_text, url, evidence)``
        tuple. Returns a list of results in the same order; failed
        items are ``None`` unless ``stop_on_error`` is True, in which
        case the first exception propagates.
        """
        results: list[VerificationResult | None] = []
        for article_text, url, evidence in articles:
            try:
                results.append(self.verify(article_text, url=url, evidence=evidence))
            except Exception as exc:  # noqa: BLE001 - intentional broad catch for batch mode
                self.logger.warning("Batch verification failed for an item: %s", exc)
                if stop_on_error:
                    raise
                results.append(None)
        return results

    def history(self) -> list[VerificationResult]:
        """Return all results produced by this pipeline instance so far."""
        return list(self._history)

    def clear_history(self) -> None:
        """Drop stored history (does not reset stats)."""
        self._history.clear()

    def reset_stats(self) -> None:
        """Reset running statistics counters."""
        self.stats = PipelineStats()

    def clear_cache(self) -> None:
        """Clear the internal evidence-match cache, if enabled."""
        if self._cache is not None:
            self._cache.clear()

    def get_stats(self) -> dict[str, Any]:
        """Return a snapshot of pipeline usage statistics."""
        return self.stats.as_dict()

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _validate_article_text(self, article_text: str | None) -> None:
        if article_text is None or not article_text.strip():
            raise ValueError("article_text is required")

    def _run_with_retries(
        self,
        article_text: str,
        url: str | None,
        evidence: Sequence[str] | None,
    ) -> VerificationResult:
        attempts = max(1, self.config.retry_attempts)
        last_exc: Exception | None = None

        for attempt in range(1, attempts + 1):
            try:
                return self._verify_once(article_text, url, evidence)
            except Exception as exc:  # noqa: BLE001 - deliberate retry boundary
                last_exc = exc
                self.logger.warning("Verification attempt %s/%s failed: %s", attempt, attempts, exc)
                if attempt < attempts:
                    time.sleep(self.config.retry_backoff_seconds)

        assert last_exc is not None
        raise last_exc

    def _verify_once(
        self,
        article_text: str,
        url: str | None,
        evidence: Sequence[str] | None,
    ) -> VerificationResult:
        claims = self._extract_claims(article_text)
        normalized_claims = self._normalize_claims(claims)

        evidence_list = self._resolve_evidence(evidence)
        best_match = self._match_evidence(normalized_claims, evidence_list)

        source_score = self._score_source(url)
        verdict = self.verdict_engine.evaluate(article_text, best_match, source_score=source_score)
        credibility = self.credibility_calculator.compute(article_text, url=url)

        result = VerificationResult(
            claim=article_text[:250],
            verdict=verdict,
            claim_count=len(claims),
            normalized_claims=normalized_claims,
            evidence=best_match,
            credibility_score=credibility.score,
            metadata=self._build_metadata(url, source_score, credibility),
        )
        self.logger.info(
            "Verification completed with verdict=%s and credibility=%s",
            verdict.verdict,
            credibility.score,
        )
        return result

    def _extract_claims(self, article_text: str) -> list[Claim]:
        claims = self.claim_extractor.extract(article_text)
        if self.config.max_claims is not None:
            claims = claims[: self.config.max_claims]
        if not claims and self.config.raise_on_empty_claims:
            raise NoClaimsExtractedError("No claims could be extracted from the article text")
        self.stats.total_claims_extracted += len(claims)
        return claims

    def _normalize_claims(self, claims: Sequence[Claim]) -> list[NormalizedClaim]:
        return [self.claim_normalizer.normalize(claim.text, claim.claim_type) for claim in claims]

    def _resolve_evidence(self, evidence: Sequence[str] | None) -> list[str]:
        evidence_list = list(evidence or [])
        if not evidence_list:
            evidence_list = list(self.config.default_evidence)
        return evidence_list

    def _match_evidence(
        self,
        normalized_claims: Sequence[NormalizedClaim],
        evidence_list: list[str],
    ) -> list[EvidenceCandidate]:
        best_match: list[EvidenceCandidate] = []
        evidence_key_part = tuple(evidence_list)

        for claim in normalized_claims:
            cache_key = (claim.normalized_text, evidence_key_part)
            cached = self._cache.get(cache_key) if self._cache is not None else None

            if cached is not None:
                self.stats.cache_hits += 1
                matches = cached
            else:
                self.stats.cache_misses += 1
                matches = self.evidence_matcher.match(claim.normalized_text, evidence_list)
                if self._cache is not None:
                    self._cache.set(cache_key, matches)

            best_match.extend(matches)
        return best_match

    def _score_source(self, url: str | None) -> float:
        if url:
            return self.source_checker.score_domain(url)
        return self.config.default_source_score

    def _build_metadata(
        self,
        url: str | None,
        source_score: float,
        credibility: Any,
    ) -> dict[str, Any]:
        return {
            "url": url,
            "source_score": source_score,
            "credibility_label": credibility.label,
            "source_reliability": self.source_checker.evaluate(url) if url else {},
        }

    # ------------------------------------------------------------------
    # Dunder / debugging helpers
    # ------------------------------------------------------------------

    def __repr__(self) -> str:  # pragma: no cover - cosmetic
        return (
            f"VerificationPipeline(runs={self.stats.total_runs}, "
            f"errors={self.stats.total_errors}, "
            f"cache_enabled={self._cache is not None})"
        )


def build_default_pipeline(
    on_result: Callable[[VerificationResult], None] | None = None,
) -> VerificationPipeline:
    """Factory for a pipeline with default components.

    ``on_result`` is an optional hook invoked after every successful
    ``verify()`` call, useful for wiring up metrics/telemetry without
    subclassing the pipeline.
    """
    pipeline = VerificationPipeline()
    if on_result is not None:
        original_verify = pipeline.verify

        def _wrapped_verify(
            article_text: str, url: str | None = None, evidence: Sequence[str] | None = None
        ) -> VerificationResult:
            result = original_verify(article_text, url=url, evidence=evidence)
            on_result(result)
            return result

        pipeline.verify = _wrapped_verify  # type: ignore[method-assign]
    return pipeline
