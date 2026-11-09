"""Claim extraction primitives for TruthLens verification."""

from __future__ import annotations

import hashlib
import json
import logging
import math
import re
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum

from truthlens.enterprise.common.logging import get_logger

logger = get_logger(__name__)


@dataclass
class Claim:
    """A normalized factual claim extracted from article text."""

    text: str
    subject: str = ""
    claim_type: str = "assertion"
    confidence: float = 0.0
    source_span: tuple[int, int] = (0, 0)
    metadata: dict[str, object] = field(default_factory=dict)


class ClaimExtractor:
    """Extract atomic claims from raw article content using lightweight heuristics."""

    def __init__(self, logger: logging.Logger | None = None) -> None:
        self.logger = logger or logging.getLogger(__name__)

    def extract(self, text: str) -> list[Claim]:
        if not text or not text.strip():
            raise ValueError("text is required to extract claims")

        sentences = self._split_sentences(text)
        claims: list[Claim] = []
        for idx, sentence in enumerate(sentences):
            clean = sentence.strip()
            if not clean:
                continue
            if not self._looks_like_claim(clean):
                continue
            subject = self._extract_subject(clean)
            claim = Claim(
                text=clean,
                subject=subject,
                claim_type=self._infer_claim_type(clean),
                confidence=self._estimate_confidence(clean),
                source_span=(idx, idx + len(clean)),
                metadata={"sentence_index": idx},
            )
            claims.append(claim)

        if not claims:
            fallback = text.strip()[:500]
            claims.append(
                Claim(
                    text=fallback,
                    subject="article",
                    claim_type="assertion",
                    confidence=0.25,
                    source_span=(0, len(fallback)),
                    metadata={"fallback": True},
                )
            )

        self.logger.info("Extracted %s claims from article text.", len(claims))
        return claims

    @staticmethod
    def _split_sentences(text: str) -> list[str]:
        return [part.strip() for part in re.split(r"(?<=[.!?])\s+", text) if part.strip()]

    @staticmethod
    def _looks_like_claim(sentence: str) -> bool:
        lower = sentence.lower()
        assertion_markers = (
            "said",
            "claims",
            "reported",
            "according to",
            "evidence shows",
            "study shows",
            "official",
            "confirmed",
            "found",
            "analysis shows",
            "research indicates",
            "witness said",
            "document states",
            "data shows",
        )
        if any(marker in lower for marker in assertion_markers):
            return True
        if len(sentence.split()) < 6:
            return False
        return True

    @staticmethod
    def _infer_claim_type(sentence: str) -> str:
        lower = sentence.lower()
        if any(word in lower for word in ("study", "research", "report", "data", "analysis")):
            return "evidence_based"
        if any(word in lower for word in ("scam", "fraud", "fake", "hoax", "misleading", "conspiracy")):
            return "misinformation"
        return "assertion"

    @staticmethod
    def _extract_subject(sentence: str) -> str:
        match = re.match(
            r"^(?:The|A|An|This|These|Those|Officials|Experts|Researchers|Reporters|Scientists)?\s*([A-Z][A-Za-z0-9'\- ]{2,80})\b",
            sentence,
        )
        if match:
            return match.group(1).strip()
        return "article"

    @staticmethod
    def _estimate_confidence(sentence: str) -> float:
        lower = sentence.lower()
        score = 0.25
        if any(marker in lower for marker in ("official", "confirmed", "verified", "study", "report", "data")):
            score += 0.35
        if any(marker in lower for marker in ("fake", "fraud", "hoax", "misleading", "conspiracy")):
            score += 0.15
        return max(0.0, min(1.0, round(score, 4)))


# ---------------------------------------------------------------------------
# Entity extraction
# ---------------------------------------------------------------------------


class EntityType(str, Enum):
    """Enumerates the categories of entities the extractor recognizes."""

    PERSON = "person"
    ORGANIZATION = "organization"
    LOCATION = "location"
    DATE = "date"
    NUMBER = "number"
    PERCENTAGE = "percentage"
    MONEY = "money"


@dataclass
class Entity:
    """A single extracted entity with its position within source text."""

    text: str
    entity_type: EntityType
    span: tuple[int, int]
    normalized_value: str | None = None
    metadata: dict[str, object] = field(default_factory=dict)


class EntityExtractor:
    """Regex-driven entity extraction used to enrich claims with structured data."""

    _MONTHS = (
        "January",
        "February",
        "March",
        "April",
        "May",
        "June",
        "July",
        "August",
        "September",
        "October",
        "November",
        "December",
    )

    _DATE_PATTERN = re.compile(
        r"\b(?:"
        + "|".join(_MONTHS)
        + r")\s+\d{1,2}(?:st|nd|rd|th)?(?:,\s*\d{4})?\b"
        + r"|\b\d{1,2}/\d{1,2}/\d{2,4}\b"
        + r"|\b\d{4}-\d{2}-\d{2}\b"
    )
    _PERCENTAGE_PATTERN = re.compile(r"\b\d+(?:\.\d+)?\s?%")
    _MONEY_PATTERN = re.compile(
        r"[$€£¥]\s?\d[\d,]*(?:\.\d+)?\s?(?:million|billion|trillion)?"
        r"|\b\d[\d,]*(?:\.\d+)?\s?(?:USD|EUR|GBP|dollars|euros)\b"
    )
    _NUMBER_PATTERN = re.compile(r"\b\d[\d,]*(?:\.\d+)?\b")
    _ORG_SUFFIXES = (
        "Inc",
        "Inc.",
        "LLC",
        "Ltd",
        "Ltd.",
        "Corp",
        "Corp.",
        "Corporation",
        "Company",
        "Co.",
        "Agency",
        "Department",
        "Ministry",
        "University",
        "Institute",
        "Foundation",
        "Committee",
        "Bureau",
        "Council",
    )
    _ORG_PATTERN = re.compile(
        r"\b([A-Z][A-Za-z&.'\-]*(?:\s+[A-Z][A-Za-z&.'\-]*)*\s+(?:"
        + "|".join(re.escape(suffix) for suffix in _ORG_SUFFIXES)
        + r"))\b"
    )
    _PERSON_TITLE_PATTERN = re.compile(
        r"\b(?:Mr\.|Mrs\.|Ms\.|Dr\.|Prof\.|Senator|President|Governor|Officer|Detective|Judge)\s+"
        r"([A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2})"
    )
    _LOCATION_PREPOSITION_PATTERN = re.compile(
        r"\b(?:in|at|near|from|to)\s+([A-Z][a-zA-Z]+(?:\s+[A-Z][a-zA-Z]+){0,2})\b"
    )

    def extract_dates(self, text: str) -> list[Entity]:
        return [
            Entity(text=match.group(0), entity_type=EntityType.DATE, span=match.span())
            for match in self._DATE_PATTERN.finditer(text)
        ]

    def extract_percentages(self, text: str) -> list[Entity]:
        results = []
        for match in self._PERCENTAGE_PATTERN.finditer(text):
            normalized = match.group(0).replace(" ", "").rstrip("%")
            results.append(
                Entity(
                    text=match.group(0),
                    entity_type=EntityType.PERCENTAGE,
                    span=match.span(),
                    normalized_value=normalized,
                )
            )
        return results

    def extract_money(self, text: str) -> list[Entity]:
        return [
            Entity(text=match.group(0), entity_type=EntityType.MONEY, span=match.span())
            for match in self._MONEY_PATTERN.finditer(text)
        ]

    def extract_numbers(self, text: str, exclude_spans: Sequence[tuple[int, int]] = ()) -> list[Entity]:
        results = []
        for match in self._NUMBER_PATTERN.finditer(text):
            span = match.span()
            if any(span[0] >= start and span[1] <= end for start, end in exclude_spans):
                continue
            results.append(
                Entity(
                    text=match.group(0),
                    entity_type=EntityType.NUMBER,
                    span=span,
                    normalized_value=match.group(0).replace(",", ""),
                )
            )
        return results

    def extract_organizations(self, text: str) -> list[Entity]:
        return [
            Entity(text=match.group(1), entity_type=EntityType.ORGANIZATION, span=match.span(1))
            for match in self._ORG_PATTERN.finditer(text)
        ]

    def extract_people(self, text: str) -> list[Entity]:
        return [
            Entity(text=match.group(1), entity_type=EntityType.PERSON, span=match.span(1))
            for match in self._PERSON_TITLE_PATTERN.finditer(text)
        ]

    def extract_locations(self, text: str) -> list[Entity]:
        return [
            Entity(text=match.group(1), entity_type=EntityType.LOCATION, span=match.span(1))
            for match in self._LOCATION_PREPOSITION_PATTERN.finditer(text)
        ]

    def extract_all(self, text: str) -> list[Entity]:
        """Run every extractor and return a span-sorted, de-duplicated entity list."""
        dates = self.extract_dates(text)
        percentages = self.extract_percentages(text)
        money = self.extract_money(text)
        exclude_spans = [e.span for e in dates + percentages + money]
        numbers = self.extract_numbers(text, exclude_spans=exclude_spans)
        orgs = self.extract_organizations(text)
        people = self.extract_people(text)
        locations = self.extract_locations(text)

        combined = dates + percentages + money + numbers + orgs + people + locations
        combined.sort(key=lambda e: e.span[0])
        return self._deduplicate_by_span(combined)

    @staticmethod
    def _deduplicate_by_span(entities: list[Entity]) -> list[Entity]:
        seen_spans: set[tuple[int, int]] = set()
        deduped: list[Entity] = []
        for entity in entities:
            if entity.span in seen_spans:
                continue
            seen_spans.add(entity.span)
            deduped.append(entity)
        return deduped


@dataclass
class ClaimEntity:
    """Represents an entity linked back to the claim that contains it."""

    claim_index: int
    entity: Entity


class ClaimEntityLinker:
    """Associates extracted entities with the claims whose spans contain them."""

    def __init__(self, entity_extractor: EntityExtractor | None = None) -> None:
        self.entity_extractor = entity_extractor or EntityExtractor()

    def link(self, claims: Sequence[Claim], full_text: str) -> list[ClaimEntity]:
        entities = self.entity_extractor.extract_all(full_text)
        links: list[ClaimEntity] = []
        for idx, claim in enumerate(claims):
            claim_start, claim_end = self._resolve_char_span(claim, full_text)
            for entity in entities:
                if claim_start <= entity.span[0] and entity.span[1] <= claim_end:
                    links.append(ClaimEntity(claim_index=idx, entity=entity))
        return links

    @staticmethod
    def _resolve_char_span(claim: Claim, full_text: str) -> tuple[int, int]:
        start = full_text.find(claim.text)
        if start == -1:
            return (0, 0)
        return (start, start + len(claim.text))


# ---------------------------------------------------------------------------
# Normalization
# ---------------------------------------------------------------------------


class NormalizationUtils:
    """Static helpers for cleaning claim text prior to scoring or deduplication."""

    _WHITESPACE_PATTERN = re.compile(r"\s+")
    _SMART_QUOTES = {
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u2013": "-",
        "\u2014": "-",
    }
    _BOILERPLATE_PREFIXES = (
        "READ MORE:",
        "ADVERTISEMENT",
        "SUBSCRIBE NOW",
        "SPONSORED CONTENT",
    )

    @classmethod
    def normalize_whitespace(cls, text: str) -> str:
        return cls._WHITESPACE_PATTERN.sub(" ", text).strip()

    @classmethod
    def normalize_quotes(cls, text: str) -> str:
        for smart, plain in cls._SMART_QUOTES.items():
            text = text.replace(smart, plain)
        return text

    @classmethod
    def strip_boilerplate(cls, text: str) -> str:
        for prefix in cls._BOILERPLATE_PREFIXES:
            if text.upper().startswith(prefix):
                text = text[len(prefix) :].strip(" :-")
        return text

    @classmethod
    def clean(cls, text: str) -> str:
        return cls.strip_boilerplate(cls.normalize_quotes(cls.normalize_whitespace(text)))


class ClaimNormalizer:
    """Applies text normalization to claims produced by ClaimExtractor."""

    def __init__(self, utils: type[NormalizationUtils] = NormalizationUtils) -> None:
        self.utils = utils

    def normalize(self, claims: Sequence[Claim]) -> list[Claim]:
        normalized: list[Claim] = []
        for claim in claims:
            cleaned_text = self.utils.clean(claim.text)
            normalized.append(
                Claim(
                    text=cleaned_text,
                    subject=claim.subject,
                    claim_type=claim.claim_type,
                    confidence=claim.confidence,
                    source_span=claim.source_span,
                    metadata=dict(claim.metadata),
                )
            )
        return normalized


# ---------------------------------------------------------------------------
# Similarity and deduplication
# ---------------------------------------------------------------------------


class SimilarityUtils:
    """Lightweight text similarity measures with no external dependencies."""

    _TOKEN_PATTERN = re.compile(r"[a-z0-9]+")

    @classmethod
    def tokenize(cls, text: str) -> list[str]:
        return cls._TOKEN_PATTERN.findall(text.lower())

    @classmethod
    def jaccard_similarity(cls, a: str, b: str) -> float:
        tokens_a = set(cls.tokenize(a))
        tokens_b = set(cls.tokenize(b))
        if not tokens_a or not tokens_b:
            return 0.0
        intersection = tokens_a & tokens_b
        union = tokens_a | tokens_b
        return len(intersection) / len(union)

    @classmethod
    def cosine_similarity(cls, a: str, b: str) -> float:
        counts_a = Counter(cls.tokenize(a))
        counts_b = Counter(cls.tokenize(b))
        if not counts_a or not counts_b:
            return 0.0
        shared = set(counts_a) & set(counts_b)
        dot_product = sum(counts_a[token] * counts_b[token] for token in shared)
        magnitude_a = math.sqrt(sum(value**2 for value in counts_a.values()))
        magnitude_b = math.sqrt(sum(value**2 for value in counts_b.values()))
        if magnitude_a == 0 or magnitude_b == 0:
            return 0.0
        return dot_product / (magnitude_a * magnitude_b)


class ClaimDeduplicator:
    """Removes near-duplicate claims using a configurable similarity threshold."""

    def __init__(self, threshold: float = 0.85, metric: str = "cosine") -> None:
        if not 0.0 <= threshold <= 1.0:
            raise ValueError("threshold must be between 0 and 1")
        if metric not in ("cosine", "jaccard"):
            raise ValueError("metric must be 'cosine' or 'jaccard'")
        self.threshold = threshold
        self.metric = metric

    def dedupe(self, claims: Sequence[Claim]) -> list[Claim]:
        kept: list[Claim] = []
        for claim in claims:
            if not any(self._is_similar(claim, existing) for existing in kept):
                kept.append(claim)
        return kept

    def _is_similar(self, a: Claim, b: Claim) -> bool:
        score = (
            SimilarityUtils.cosine_similarity(a.text, b.text)
            if self.metric == "cosine"
            else SimilarityUtils.jaccard_similarity(a.text, b.text)
        )
        return score >= self.threshold


# ---------------------------------------------------------------------------
# Hedging and negation detection
# ---------------------------------------------------------------------------


class HedgeWordDetector:
    """Flags claims containing uncertainty language that should lower confidence."""

    HEDGE_WORDS = (
        "may",
        "might",
        "could",
        "allegedly",
        "reportedly",
        "possibly",
        "suggests",
        "appears",
        "seems",
        "unconfirmed",
        "rumored",
        "believed to",
    )

    @classmethod
    def hedge_count(cls, text: str) -> int:
        lower = text.lower()
        return sum(lower.count(word) for word in cls.HEDGE_WORDS)

    @classmethod
    def is_hedged(cls, text: str) -> bool:
        return cls.hedge_count(text) > 0


class NegationDetector:
    """Detects negated statements, which materially change a claim's meaning."""

    NEGATION_WORDS = ("not", "never", "no longer", "fails to", "denies", "disputes")

    @classmethod
    def is_negated(cls, text: str) -> bool:
        lower = text.lower()
        return any(word in lower for word in cls.NEGATION_WORDS)


# ---------------------------------------------------------------------------
# Scoring
# ---------------------------------------------------------------------------


@dataclass
class ScoringWeights:
    """Tunable weights for the advanced claim scorer."""

    source_marker_weight: float = 0.30
    misinformation_marker_weight: float = 0.15
    hedge_penalty: float = 0.08
    negation_penalty: float = 0.05
    entity_density_weight: float = 0.20
    length_weight: float = 0.10
    base_score: float = 0.20


class AdvancedClaimScorer:
    """Produces a richer confidence score than the extractor's built-in heuristic."""

    _SOURCE_MARKERS = (
        "official",
        "confirmed",
        "verified",
        "study",
        "report",
        "data",
        "according to",
        "peer-reviewed",
        "published",
    )
    _MISINFO_MARKERS = ("fake", "fraud", "hoax", "misleading", "conspiracy", "debunked")

    def __init__(self, weights: ScoringWeights | None = None) -> None:
        self.weights = weights or ScoringWeights()

    def score(self, claim: Claim, entity_count: int = 0) -> float:
        lower = claim.text.lower()
        score = self.weights.base_score

        if any(marker in lower for marker in self._SOURCE_MARKERS):
            score += self.weights.source_marker_weight
        if any(marker in lower for marker in self._MISINFO_MARKERS):
            score += self.weights.misinformation_marker_weight
        if HedgeWordDetector.is_hedged(claim.text):
            score -= self.weights.hedge_penalty
        if NegationDetector.is_negated(claim.text):
            score -= self.weights.negation_penalty

        word_count = max(len(claim.text.split()), 1)
        entity_density = entity_count / word_count
        score += min(entity_density, 1.0) * self.weights.entity_density_weight

        length_bonus = min(word_count / 40.0, 1.0) * self.weights.length_weight
        score += length_bonus

        return max(0.0, min(1.0, round(score, 4)))

    def rescore_all(self, claims: Sequence[Claim], entity_links: Sequence[ClaimEntity] = ()) -> list[Claim]:
        counts_by_index: Counter[int] = Counter(link.claim_index for link in entity_links)
        rescored: list[Claim] = []
        for idx, claim in enumerate(claims):
            new_confidence = self.score(claim, entity_count=counts_by_index.get(idx, 0))
            rescored.append(
                Claim(
                    text=claim.text,
                    subject=claim.subject,
                    claim_type=claim.claim_type,
                    confidence=new_confidence,
                    source_span=claim.source_span,
                    metadata=dict(claim.metadata),
                )
            )
        return rescored


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------


class ClaimValidationError(str, Enum):
    """Enumerates reasons a claim might fail validation."""

    EMPTY_TEXT = "empty_text"
    TEXT_TOO_LONG = "text_too_long"
    INVALID_CONFIDENCE = "invalid_confidence"
    INVALID_SPAN = "invalid_span"
    MISSING_SUBJECT = "missing_subject"


class ClaimValidator:
    """Validates claims for structural correctness before downstream use."""

    def __init__(self, max_length: int = 1000) -> None:
        self.max_length = max_length

    def validate(self, claim: Claim) -> list[ClaimValidationError]:
        issues: list[ClaimValidationError] = []
        if not claim.text or not claim.text.strip():
            issues.append(ClaimValidationError.EMPTY_TEXT)
        if len(claim.text) > self.max_length:
            issues.append(ClaimValidationError.TEXT_TOO_LONG)
        if not 0.0 <= claim.confidence <= 1.0:
            issues.append(ClaimValidationError.INVALID_CONFIDENCE)
        start, end = claim.source_span
        if start < 0 or end < start:
            issues.append(ClaimValidationError.INVALID_SPAN)
        if not claim.subject:
            issues.append(ClaimValidationError.MISSING_SUBJECT)
        return issues

    def validate_all(self, claims: Sequence[Claim]) -> dict[int, list[ClaimValidationError]]:
        report: dict[int, list[ClaimValidationError]] = {}
        for idx, claim in enumerate(claims):
            issues = self.validate(claim)
            if issues:
                report[idx] = issues
        return report

    def filter_valid(self, claims: Sequence[Claim]) -> list[Claim]:
        return [claim for claim in claims if not self.validate(claim)]


# ---------------------------------------------------------------------------
# Pipeline configuration and results
# ---------------------------------------------------------------------------


@dataclass
class ExtractionConfig:
    """Configuration controlling the enhanced extraction pipeline."""

    enable_normalization: bool = True
    enable_entity_linking: bool = True
    enable_dedup: bool = True
    enable_rescoring: bool = True
    enable_validation: bool = True
    dedupe_threshold: float = 0.85
    dedupe_metric: str = "cosine"
    max_claim_length: int = 1000


@dataclass
class ExtractionResult:
    """Aggregate output of running the enhanced extraction pipeline on a document."""

    claims: list[Claim]
    entity_links: list[ClaimEntity] = field(default_factory=list)
    validation_report: dict[int, list[ClaimValidationError]] = field(default_factory=dict)
    generated_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    document_hash: str = ""


class EnhancedClaimExtractor:
    """Wraps ClaimExtractor with normalization, entity linking, dedup, and scoring."""

    def __init__(
        self,
        config: ExtractionConfig | None = None,
        base_extractor: ClaimExtractor | None = None,
        entity_linker: ClaimEntityLinker | None = None,
        scorer: AdvancedClaimScorer | None = None,
        validator: ClaimValidator | None = None,
    ) -> None:
        self.config = config or ExtractionConfig()
        self.base_extractor = base_extractor or ClaimExtractor()
        self.normalizer = ClaimNormalizer()
        self.entity_linker = entity_linker or ClaimEntityLinker()
        self.dedupe = ClaimDeduplicator(threshold=self.config.dedupe_threshold, metric=self.config.dedupe_metric)
        self.scorer = scorer or AdvancedClaimScorer()
        self.validator = validator or ClaimValidator(max_length=self.config.max_claim_length)

    def run(self, text: str) -> ExtractionResult:
        claims = self.base_extractor.extract(text)

        if self.config.enable_normalization:
            claims = self.normalizer.normalize(claims)

        entity_links: list[ClaimEntity] = []
        if self.config.enable_entity_linking:
            entity_links = self.entity_linker.link(claims, text)

        if self.config.enable_dedup:
            claims = self.dedupe.dedupe(claims)

        if self.config.enable_rescoring:
            claims = self.scorer.rescore_all(claims, entity_links)

        validation_report: dict[int, list[ClaimValidationError]] = {}
        if self.config.enable_validation:
            validation_report = self.validator.validate_all(claims)

        return ExtractionResult(
            claims=claims,
            entity_links=entity_links,
            validation_report=validation_report,
            document_hash=self._hash_text(text),
        )

    @staticmethod
    def _hash_text(text: str) -> str:
        return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


# ---------------------------------------------------------------------------
# Batch processing
# ---------------------------------------------------------------------------


@dataclass
class BatchExtractionSummary:
    """Summary statistics across a batch of extraction results."""

    document_count: int
    total_claims: int
    average_claims_per_document: float
    average_confidence: float
    claim_type_counts: dict[str, int]


class BatchClaimExtractor:
    """Runs the enhanced extraction pipeline across many documents at once."""

    def __init__(self, extractor: EnhancedClaimExtractor | None = None) -> None:
        self.extractor = extractor or EnhancedClaimExtractor()

    def run_batch(self, documents: Iterable[str]) -> list[ExtractionResult]:
        results: list[ExtractionResult] = []
        for document in documents:
            try:
                results.append(self.extractor.run(document))
            except ValueError:
                logger.warning("Skipping empty or invalid document in batch.")
                continue
        return results

    def summarize(self, results: Sequence[ExtractionResult]) -> BatchExtractionSummary:
        all_claims = [claim for result in results for claim in result.claims]
        type_counts: Counter[str] = Counter(claim.claim_type for claim in all_claims)
        document_count = len(results)
        total_claims = len(all_claims)
        average_claims = total_claims / document_count if document_count else 0.0
        average_confidence = sum(claim.confidence for claim in all_claims) / total_claims if total_claims else 0.0
        return BatchExtractionSummary(
            document_count=document_count,
            total_claims=total_claims,
            average_claims_per_document=round(average_claims, 4),
            average_confidence=round(average_confidence, 4),
            claim_type_counts=dict(type_counts),
        )


# ---------------------------------------------------------------------------
# Serialization
# ---------------------------------------------------------------------------


class ClaimSerializer:
    """Converts Claim and ExtractionResult objects to and from plain dictionaries."""

    @staticmethod
    def claim_to_dict(claim: Claim) -> dict[str, object]:
        return asdict(claim)

    @staticmethod
    def claim_from_dict(data: dict[str, object]) -> Claim:
        return Claim(
            text=str(data.get("text", "")),
            subject=str(data.get("subject", "")),
            claim_type=str(data.get("claim_type", "assertion")),
            confidence=float(data.get("confidence", 0.0)),
            source_span=tuple(data.get("source_span", (0, 0))),
            metadata=dict(data.get("metadata", {})),
        )

    @classmethod
    def claims_to_json(cls, claims: Sequence[Claim]) -> str:
        return json.dumps([cls.claim_to_dict(claim) for claim in claims], indent=2)

    @classmethod
    def claims_from_json(cls, payload: str) -> list[Claim]:
        data = json.loads(payload)
        return [cls.claim_from_dict(item) for item in data]

    @classmethod
    def result_to_dict(cls, result: ExtractionResult) -> dict[str, object]:
        return {
            "claims": [cls.claim_to_dict(c) for c in result.claims],
            "entity_links": [
                {
                    "claim_index": link.claim_index,
                    "entity_text": link.entity.text,
                    "entity_type": link.entity.entity_type.value,
                    "span": link.entity.span,
                }
                for link in result.entity_links
            ],
            "validation_report": {
                str(idx): [issue.value for issue in issues] for idx, issues in result.validation_report.items()
            },
            "generated_at": result.generated_at,
            "document_hash": result.document_hash,
        }


# ---------------------------------------------------------------------------
# Filtering and querying
# ---------------------------------------------------------------------------


@dataclass
class ClaimQuery:
    """Declarative filter criteria for narrowing a list of claims."""

    claim_types: tuple[str, ...] | None = None
    min_confidence: float | None = None
    max_confidence: float | None = None
    subject_contains: str | None = None
    exclude_hedged: bool = False
    exclude_negated: bool = False


class ClaimFilter:
    """Applies ClaimQuery criteria to a list of claims."""

    def apply(self, claims: Sequence[Claim], query: ClaimQuery) -> list[Claim]:
        results = list(claims)
        if query.claim_types is not None:
            results = [c for c in results if c.claim_type in query.claim_types]
        if query.min_confidence is not None:
            results = [c for c in results if c.confidence >= query.min_confidence]
        if query.max_confidence is not None:
            results = [c for c in results if c.confidence <= query.max_confidence]
        if query.subject_contains:
            needle = query.subject_contains.lower()
            results = [c for c in results if needle in c.subject.lower()]
        if query.exclude_hedged:
            results = [c for c in results if not HedgeWordDetector.is_hedged(c.text)]
        if query.exclude_negated:
            results = [c for c in results if not NegationDetector.is_negated(c.text)]
        return results


# ---------------------------------------------------------------------------
# Statistics
# ---------------------------------------------------------------------------


@dataclass
class ClaimStatistics:
    """Descriptive statistics computed over a collection of claims."""

    count: int
    average_confidence: float
    median_confidence: float
    min_confidence: float
    max_confidence: float
    type_distribution: dict[str, int]
    hedged_count: int
    negated_count: int

    @classmethod
    def compute(cls, claims: Sequence[Claim]) -> ClaimStatistics:
        if not claims:
            return cls(
                count=0,
                average_confidence=0.0,
                median_confidence=0.0,
                min_confidence=0.0,
                max_confidence=0.0,
                type_distribution={},
                hedged_count=0,
                negated_count=0,
            )

        confidences = sorted(claim.confidence for claim in claims)
        count = len(confidences)
        mid = count // 2
        median = confidences[mid] if count % 2 == 1 else (confidences[mid - 1] + confidences[mid]) / 2

        return cls(
            count=count,
            average_confidence=round(sum(confidences) / count, 4),
            median_confidence=round(median, 4),
            min_confidence=round(confidences[0], 4),
            max_confidence=round(confidences[-1], 4),
            type_distribution=dict(Counter(claim.claim_type for claim in claims)),
            hedged_count=sum(1 for claim in claims if HedgeWordDetector.is_hedged(claim.text)),
            negated_count=sum(1 for claim in claims if NegationDetector.is_negated(claim.text)),
        )


# ---------------------------------------------------------------------------
# Convenience entry point
# ---------------------------------------------------------------------------


def extract_and_analyze(text: str, config: ExtractionConfig | None = None) -> tuple[ExtractionResult, ClaimStatistics]:
    """Runs the full pipeline on a single document and returns result plus stats."""
    pipeline = EnhancedClaimExtractor(config=config)
    result = pipeline.run(text)
    stats = ClaimStatistics.compute(result.claims)
    return result, stats


if __name__ == "__main__":
    sample_text = (
        "Officials confirmed that the new water treatment plant will serve "
        "40,000 residents starting January 15, 2027. Local activists have "
        "claimed the project is a fraud designed to raise property taxes. "
        "The Department of Public Works reported that construction is 60% "
        "complete as of last month."
    )
    extraction_result, statistics = extract_and_analyze(sample_text)
    print(ClaimSerializer.claims_to_json(extraction_result.claims))
    print(statistics)
