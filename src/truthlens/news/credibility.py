"""Credibility scoring model for TruthLens article analysis.

Combines three signals into a single 0-1 score: source reliability
(delegated to ``SourceReliabilityChecker``), content quality (evidence
markers vs. sensational vocabulary), and structural quality (length /
sentence-length heuristics), blended via a fixed 45/35/20 weighted average
and bucketed into "low"/"medium"/"high".

Everything below the original ``CredibilityCalculator`` class is additive:
analyzers, config objects, batch helpers, and validation utilities a
caller can opt into. None of it changes the default behavior of
``CredibilityCalculator.compute`` / ``.evaluate`` — those retain their
original formulas so existing callers keep working unmodified.
"""

from __future__ import annotations

import logging
import math
import re
import statistics
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from .source_checker import SourceReliabilityChecker

logger = logging.getLogger(__name__)

# --- Original result container (unchanged) ---


@dataclass
class CredibilityResult:
    """Final credibility result for a single article."""

    score: float
    label: str
    source_score: float
    content_score: float
    quality_score: float
    reasons: list[str]


# --- Supporting enums / small value objects (additive) ---


class CredibilityLabel(str, Enum):
    """Enum mirror of the string labels produced by ``CredibilityCalculator``.

    ``CredibilityCalculator`` itself still returns plain strings so its
    public return type is unchanged; use this enum for typed comparisons.
    """

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"

    @classmethod
    def from_score(cls, score: float, low_cut: float = 0.45, high_cut: float = 0.7) -> CredibilityLabel:
        """Bucket a raw score using the same thresholds as the default calculator."""
        if score >= high_cut:
            return cls.HIGH
        if score >= low_cut:
            return cls.MEDIUM
        return cls.LOW


@dataclass(frozen=True)
class ScoringWeights:
    """Weights applied to the three sub-scores. Defaults match the fixed
    weights used inside ``CredibilityCalculator.compute`` (0.45/0.35/0.20).
    Used by ``WeightedCredibilityScorer`` for experimentation only.
    """

    source: float = 0.45
    content: float = 0.35
    quality: float = 0.20

    def __post_init__(self) -> None:
        total = self.source + self.content + self.quality
        if not math.isclose(total, 1.0, abs_tol=1e-6):
            raise ValueError(f"ScoringWeights must sum to 1.0, got {total!r}")


@dataclass
class ThresholdConfig:
    """Label-bucketing thresholds, mirroring the calculator's defaults."""

    high_cutoff: float = 0.7
    medium_cutoff: float = 0.45

    def label_for(self, score: float) -> str:
        if score >= self.high_cutoff:
            return "high"
        if score >= self.medium_cutoff:
            return "medium"
        return "low"


# --- Original calculator (logic untouched) ---


class CredibilityCalculator:
    """Computes an overall credibility score from source and article qualities."""

    SENSATIONAL_WORDS = {
        "shocking",
        "outrageous",
        "bizarre",
        "explosive",
        "secret",
        "urgent",
        "must read",
        "viral",
        "unbelievable",
        "dramatic",
        "panic",
        "one weird trick",
        "scandal",
    }

    EVIDENCE_WORDS = {
        "report",
        "study",
        "official",
        "according to",
        "data",
        "analysis",
        "research",
        "document",
        "survey",
        "verified",
        "witness",
        "court",
        "agency",
        "statement",
    }

    def __init__(self, source_checker: SourceReliabilityChecker | None = None):
        self.source_checker = source_checker or SourceReliabilityChecker()

    def compute(self, article_text: str, url: str | None = None) -> CredibilityResult:
        text = (article_text or "").strip()
        source_score = self.source_checker.score_domain(url or "https://example.com") if url else 0.55
        content_score = self._content_quality_score(text)
        quality_score = self._quality_score(text)

        score = (0.45 * source_score) + (0.35 * content_score) + (0.20 * quality_score)
        score = max(0.0, min(1.0, score))

        reasons: list[str] = []
        if source_score >= 0.75:
            reasons.append("Source domain demonstrates above-average reliability.")
        elif source_score < 0.4:
            reasons.append("Source domain shows elevated risk or limited trust.")

        if content_score >= 0.7:
            reasons.append("Article includes strong factual language and evidence markers.")
        elif content_score < 0.4:
            reasons.append("Article wording is weakly sourced or highly sensational.")

        if quality_score < 0.5:
            reasons.append("Text structure is brief, fragmented, or highly emotional.")

        label = "high" if score >= 0.7 else "medium" if score >= 0.45 else "low"
        return CredibilityResult(
            score=round(score, 4),
            label=label,
            source_score=round(source_score, 4),
            content_score=round(content_score, 4),
            quality_score=round(quality_score, 4),
            reasons=reasons,
        )

    def _content_quality_score(self, text: str) -> float:
        if not text:
            return 0.0

        tokens = re.findall(r"\b[\w'-]+\b", text.lower())
        if not tokens:
            return 0.0

        sensational_hits = sum(1 for token in tokens if token in {word.lower() for word in self.SENSATIONAL_WORDS})
        evidence_hits = sum(1 for phrase in self.EVIDENCE_WORDS if phrase in text.lower())

        base = 0.5
        base += min(0.25, evidence_hits * 0.08)
        base -= min(0.25, sensational_hits * 0.08)
        return max(0.0, min(1.0, base))

    def _quality_score(self, text: str) -> float:
        if not text:
            return 0.0

        words = text.split()
        word_count = len(words)
        sentence_count = max(1, len(re.split(r"[.!?]+", text)))
        avg_sentence_length = word_count / sentence_count

        score = 0.5
        if word_count >= 120:
            score += 0.2
        elif word_count >= 60:
            score += 0.1
        if avg_sentence_length >= 12:
            score += 0.2
        elif avg_sentence_length < 7:
            score -= 0.1

        score = max(0.0, min(1.0, score))
        return round(score, 4)

    def evaluate(self, article_text: str, url: str | None = None) -> dict[str, Any]:
        result = self.compute(article_text, url=url)
        return {
            "score": result.score,
            "percentage": round(result.score * 100, 1),
            "label": result.label,
            "source_score": result.source_score,
            "content_score": result.content_score,
            "quality_score": result.quality_score,
            "reasons": result.reasons,
        }


# --- Additional analyzers (additive, opt-in, never called by default) ---


@dataclass
class PunctuationProfile:
    """Summary of punctuation usage that can hint at sensational writing."""

    exclamation_count: int
    question_count: int
    ellipsis_count: int
    all_caps_word_count: int
    total_words: int

    @property
    def exclamation_ratio(self) -> float:
        if self.total_words == 0:
            return 0.0
        return self.exclamation_count / self.total_words

    @property
    def all_caps_ratio(self) -> float:
        if self.total_words == 0:
            return 0.0
        return self.all_caps_word_count / self.total_words


class PunctuationAnalyzer:
    """Extracts punctuation- and capitalization-based signals (exclamation
    points, ALL CAPS words, "..." teasers) often seen in sensational
    writing. Not wired into ``CredibilityCalculator`` by default; use
    ``ExtendedCredibilityCalculator`` to include this signal.
    """

    _WORD_RE = re.compile(r"\b[\w'-]+\b")
    _ALL_CAPS_RE = re.compile(r"^[A-Z]{2,}$")

    def analyze(self, text: str) -> PunctuationProfile:
        words = self._WORD_RE.findall(text)
        all_caps = [w for w in words if self._ALL_CAPS_RE.match(w)]
        return PunctuationProfile(
            exclamation_count=text.count("!"),
            question_count=text.count("?"),
            ellipsis_count=text.count("..."),
            all_caps_word_count=len(all_caps),
            total_words=len(words),
        )


@dataclass
class ReadabilityProfile:
    """A coarse Flesch-style readability summary."""

    word_count: int
    sentence_count: int
    syllable_count: int
    avg_sentence_length: float
    avg_syllables_per_word: float
    flesch_reading_ease: float


class ReadabilityAnalyzer:
    """Lightweight Flesch Reading Ease approximation using vowel-group
    syllable counting. Independent from
    ``CredibilityCalculator._quality_score``; never touches its output.
    """

    _SENTENCE_SPLIT_RE = re.compile(r"[.!?]+")
    _WORD_RE = re.compile(r"\b[\w'-]+\b")
    _VOWEL_GROUP_RE = re.compile(r"[aeiouy]+", re.IGNORECASE)

    def _count_syllables(self, word: str) -> int:
        word = word.lower().strip("'-")
        if not word:
            return 0
        groups = self._VOWEL_GROUP_RE.findall(word)
        count = len(groups)
        if word.endswith("e") and count > 1:
            count -= 1
        return max(1, count)

    def analyze(self, text: str) -> ReadabilityProfile:
        words = self._WORD_RE.findall(text)
        word_count = len(words)
        sentence_count = max(1, len([s for s in self._SENTENCE_SPLIT_RE.split(text) if s.strip()]))
        syllable_count = sum(self._count_syllables(w) for w in words)

        if word_count == 0:
            return ReadabilityProfile(0, sentence_count, 0, 0.0, 0.0, 0.0)

        avg_sentence_length = word_count / sentence_count
        avg_syllables_per_word = syllable_count / word_count

        flesch = 206.835 - (1.015 * avg_sentence_length) - (84.6 * avg_syllables_per_word)
        flesch = max(0.0, min(100.0, flesch))

        return ReadabilityProfile(
            word_count=word_count,
            sentence_count=sentence_count,
            syllable_count=syllable_count,
            avg_sentence_length=round(avg_sentence_length, 2),
            avg_syllables_per_word=round(avg_syllables_per_word, 2),
            flesch_reading_ease=round(flesch, 2),
        )


@dataclass
class VocabularyProfile:
    """Lexical diversity and top-word summary for an article."""

    unique_word_ratio: float
    top_words: list[tuple[str, int]]
    sensational_hits: int
    evidence_hits: int


class VocabularyAnalyzer:
    """Lexical diversity + word-frequency analyzer. Reuses the same
    sensational/evidence word lists as ``CredibilityCalculator`` (passed in
    explicitly) so a caller can inspect why the content score landed
    where it did.
    """

    _WORD_RE = re.compile(r"\b[\w'-]+\b")
    _STOPWORDS = {
        "the",
        "a",
        "an",
        "and",
        "or",
        "but",
        "is",
        "are",
        "was",
        "were",
        "to",
        "of",
        "in",
        "on",
        "for",
        "with",
        "as",
        "at",
        "by",
        "it",
        "this",
        "that",
        "be",
        "has",
        "have",
        "had",
        "not",
        "from",
        "its",
        "their",
        "his",
        "her",
    }

    def analyze(
        self,
        text: str,
        sensational_words: Iterable[str],
        evidence_words: Iterable[str],
        top_n: int = 10,
    ) -> VocabularyProfile:
        tokens = self._WORD_RE.findall(text.lower())
        if not tokens:
            return VocabularyProfile(0.0, [], 0, 0)

        unique_ratio = len(set(tokens)) / len(tokens)
        filtered = [t for t in tokens if t not in self._STOPWORDS]
        counts = Counter(filtered)
        top_words = counts.most_common(top_n)

        sensational_set = {w.lower() for w in sensational_words}
        sensational_hits = sum(1 for t in tokens if t in sensational_set)

        text_lower = text.lower()
        evidence_hits = sum(1 for phrase in evidence_words if phrase in text_lower)

        return VocabularyProfile(
            unique_word_ratio=round(unique_ratio, 4),
            top_words=top_words,
            sensational_hits=sensational_hits,
            evidence_hits=evidence_hits,
        )


@dataclass
class QuoteDensityProfile:
    """How much of the article is direct quotation vs. paraphrase/narration."""

    quoted_char_count: int
    total_char_count: int
    quote_spans: int

    @property
    def quote_ratio(self) -> float:
        if self.total_char_count == 0:
            return 0.0
        return self.quoted_char_count / self.total_char_count


class QuoteDensityAnalyzer:
    """Estimates how much of an article is direct quotation. Measures the
    raw ratio only; interpretation (too much vs. too little) is left to
    the caller.
    """

    _QUOTE_RE = re.compile(r'"([^"]{2,})"')

    def analyze(self, text: str) -> QuoteDensityProfile:
        spans = self._QUOTE_RE.findall(text)
        quoted_chars = sum(len(s) for s in spans)
        return QuoteDensityProfile(
            quoted_char_count=quoted_chars,
            total_char_count=len(text),
            quote_spans=len(spans),
        )


# --- Validation helpers (additive) ---


class ArticleValidationError(ValueError):
    """Raised when article input fails basic sanity checks."""


@dataclass
class ArticleValidationResult:
    is_valid: bool
    problems: list[str] = field(default_factory=list)


class ArticleValidator:
    """Optional pre-flight checks a caller may run before scoring.
    ``CredibilityCalculator.compute`` already tolerates empty/None text
    gracefully, so this exists only for callers that want a clearer
    rejection message at an API boundary.
    """

    MIN_LENGTH = 20
    MAX_LENGTH = 200_000

    def validate(self, article_text: str | None, url: str | None = None) -> ArticleValidationResult:
        problems: list[str] = []
        text = (article_text or "").strip()

        if not text:
            problems.append("Article text is empty.")
        elif len(text) < self.MIN_LENGTH:
            problems.append(f"Article text is shorter than the minimum of {self.MIN_LENGTH} characters.")
        elif len(text) > self.MAX_LENGTH:
            problems.append(f"Article text exceeds the maximum of {self.MAX_LENGTH} characters.")

        if url is not None and url.strip():
            if not re.match(r"^https?://", url.strip(), re.IGNORECASE):
                problems.append("URL does not start with http:// or https://.")

        return ArticleValidationResult(is_valid=not problems, problems=problems)

    def validate_or_raise(self, article_text: str | None, url: str | None = None) -> None:
        result = self.validate(article_text, url=url)
        if not result.is_valid:
            raise ArticleValidationError("; ".join(result.problems))


# --- Extended calculator (additive; wraps the original without altering it) ---


@dataclass
class ExtendedCredibilityResult:
    """Bundles the original ``CredibilityResult`` with extra analyzer
    output for callers wanting deeper diagnostics.
    """

    base: CredibilityResult
    punctuation: PunctuationProfile
    readability: ReadabilityProfile
    vocabulary: VocabularyProfile
    quotes: QuoteDensityProfile

    def to_dict(self) -> dict[str, Any]:
        return {
            "score": self.base.score,
            "label": self.base.label,
            "source_score": self.base.source_score,
            "content_score": self.base.content_score,
            "quality_score": self.base.quality_score,
            "reasons": list(self.base.reasons),
            "punctuation": {
                "exclamation_count": self.punctuation.exclamation_count,
                "question_count": self.punctuation.question_count,
                "ellipsis_count": self.punctuation.ellipsis_count,
                "all_caps_word_count": self.punctuation.all_caps_word_count,
                "exclamation_ratio": round(self.punctuation.exclamation_ratio, 4),
                "all_caps_ratio": round(self.punctuation.all_caps_ratio, 4),
            },
            "readability": {
                "word_count": self.readability.word_count,
                "sentence_count": self.readability.sentence_count,
                "avg_sentence_length": self.readability.avg_sentence_length,
                "avg_syllables_per_word": self.readability.avg_syllables_per_word,
                "flesch_reading_ease": self.readability.flesch_reading_ease,
            },
            "vocabulary": {
                "unique_word_ratio": self.vocabulary.unique_word_ratio,
                "top_words": list(self.vocabulary.top_words),
                "sensational_hits": self.vocabulary.sensational_hits,
                "evidence_hits": self.vocabulary.evidence_hits,
            },
            "quotes": {
                "quote_spans": self.quotes.quote_spans,
                "quote_ratio": round(self.quotes.quote_ratio, 4),
            },
        }


class ExtendedCredibilityCalculator:
    """Wraps ``CredibilityCalculator`` with the extra analyzers above.
    Never re-implements the original scoring logic — it calls
    ``CredibilityCalculator.compute`` and attaches supplementary
    diagnostics. Existing callers of ``CredibilityCalculator`` are
    unaffected.
    """

    def __init__(
        self,
        calculator: CredibilityCalculator | None = None,
        punctuation_analyzer: PunctuationAnalyzer | None = None,
        readability_analyzer: ReadabilityAnalyzer | None = None,
        vocabulary_analyzer: VocabularyAnalyzer | None = None,
        quote_analyzer: QuoteDensityAnalyzer | None = None,
        validator: ArticleValidator | None = None,
    ):
        self.calculator = calculator or CredibilityCalculator()
        self.punctuation_analyzer = punctuation_analyzer or PunctuationAnalyzer()
        self.readability_analyzer = readability_analyzer or ReadabilityAnalyzer()
        self.vocabulary_analyzer = vocabulary_analyzer or VocabularyAnalyzer()
        self.quote_analyzer = quote_analyzer or QuoteDensityAnalyzer()
        self.validator = validator or ArticleValidator()

    def compute(self, article_text: str, url: str | None = None, validate: bool = False) -> ExtendedCredibilityResult:
        if validate:
            self.validator.validate_or_raise(article_text, url=url)

        text = (article_text or "").strip()
        base_result = self.calculator.compute(article_text, url=url)

        punctuation = self.punctuation_analyzer.analyze(text)
        readability = self.readability_analyzer.analyze(text)
        vocabulary = self.vocabulary_analyzer.analyze(
            text,
            sensational_words=self.calculator.SENSATIONAL_WORDS,
            evidence_words=self.calculator.EVIDENCE_WORDS,
        )
        quotes = self.quote_analyzer.analyze(text)

        return ExtendedCredibilityResult(
            base=base_result,
            punctuation=punctuation,
            readability=readability,
            vocabulary=vocabulary,
            quotes=quotes,
        )

    def evaluate(self, article_text: str, url: str | None = None, validate: bool = False) -> dict[str, Any]:
        return self.compute(article_text, url=url, validate=validate).to_dict()


# --- Alternate weighted scorer (additive; separate from the fixed-weight default) ---


class WeightedCredibilityScorer:
    """Scores an article using custom ``ScoringWeights`` and thresholds.
    ``CredibilityCalculator`` hardcodes 0.45/0.35/0.20 weighting and
    0.7/0.45 thresholds since production depends on them; this class
    recomputes the same sub-scores but lets a caller override weights for
    experimentation (e.g. A/B testing) without touching production code.
    """

    def __init__(
        self,
        calculator: CredibilityCalculator | None = None,
        weights: ScoringWeights | None = None,
        thresholds: ThresholdConfig | None = None,
    ):
        self.calculator = calculator or CredibilityCalculator()
        self.weights = weights or ScoringWeights()
        self.thresholds = thresholds or ThresholdConfig()

    def score(self, article_text: str, url: str | None = None) -> CredibilityResult:
        text = (article_text or "").strip()
        source_score = self.calculator.source_checker.score_domain(url or "https://example.com") if url else 0.55
        content_score = self.calculator._content_quality_score(text)
        quality_score = self.calculator._quality_score(text)

        score = (
            self.weights.source * source_score
            + self.weights.content * content_score
            + self.weights.quality * quality_score
        )
        score = max(0.0, min(1.0, score))
        label = self.thresholds.label_for(score)

        reasons: list[str] = []
        if source_score >= 0.75:
            reasons.append("Source domain demonstrates above-average reliability.")
        elif source_score < 0.4:
            reasons.append("Source domain shows elevated risk or limited trust.")
        if content_score >= 0.7:
            reasons.append("Article includes strong factual language and evidence markers.")
        elif content_score < 0.4:
            reasons.append("Article wording is weakly sourced or highly sensational.")
        if quality_score < 0.5:
            reasons.append("Text structure is brief, fragmented, or highly emotional.")

        return CredibilityResult(
            score=round(score, 4),
            label=label,
            source_score=round(source_score, 4),
            content_score=round(content_score, 4),
            quality_score=round(quality_score, 4),
            reasons=reasons,
        )


# --- Batch processing helpers (additive) ---


@dataclass
class BatchArticle:
    """A single article submitted for batch scoring."""

    id: str
    text: str
    url: str | None = None


@dataclass
class BatchScoringSummary:
    """Aggregate statistics across a batch of scored articles."""

    count: int
    mean_score: float
    median_score: float
    stdev_score: float
    label_counts: dict[str, int]


class BatchCredibilityScorer:
    """Scores many articles at once and produces aggregate statistics,
    using ``CredibilityCalculator`` under the hood for every score.
    """

    def __init__(self, calculator: CredibilityCalculator | None = None):
        self.calculator = calculator or CredibilityCalculator()

    def score_all(self, articles: Sequence[BatchArticle]) -> dict[str, CredibilityResult]:
        results: dict[str, CredibilityResult] = {}
        for article in articles:
            try:
                results[article.id] = self.calculator.compute(article.text, url=article.url)
            except Exception:  # pragma: no cover - defensive, logs and continues
                logger.exception("Failed to score article id=%s", article.id)
        return results

    def summarize(self, results: dict[str, CredibilityResult]) -> BatchScoringSummary:
        if not results:
            return BatchScoringSummary(count=0, mean_score=0.0, median_score=0.0, stdev_score=0.0, label_counts={})

        scores = [r.score for r in results.values()]
        labels = [r.label for r in results.values()]
        label_counts = dict(Counter(labels))

        return BatchScoringSummary(
            count=len(scores),
            mean_score=round(statistics.fmean(scores), 4),
            median_score=round(statistics.median(scores), 4),
            stdev_score=round(statistics.pstdev(scores), 4) if len(scores) > 1 else 0.0,
            label_counts=label_counts,
        )

    def rank(
        self, results: dict[str, CredibilityResult], descending: bool = True
    ) -> list[tuple[str, CredibilityResult]]:
        """Return (article_id, result) pairs sorted by score."""
        return sorted(results.items(), key=lambda pair: pair[1].score, reverse=descending)

    def lowest_scoring(self, results: dict[str, CredibilityResult], n: int = 5) -> list[tuple[str, CredibilityResult]]:
        return self.rank(results, descending=False)[:n]

    def highest_scoring(self, results: dict[str, CredibilityResult], n: int = 5) -> list[tuple[str, CredibilityResult]]:
        return self.rank(results, descending=True)[:n]


# --- Comparison / diffing helpers (additive) ---


@dataclass
class CredibilityComparison:
    """A side-by-side comparison of two scored articles or two scoring runs."""

    score_delta: float
    source_delta: float
    content_delta: float
    quality_delta: float
    label_changed: bool


def compare_results(a: CredibilityResult, b: CredibilityResult) -> CredibilityComparison:
    """Compute the deltas between two ``CredibilityResult`` instances.

    Useful for regression-testing changes to the underlying source checker,
    or for comparing the same article scored before/after an edit.
    """
    return CredibilityComparison(
        score_delta=round(b.score - a.score, 4),
        source_delta=round(b.source_score - a.source_score, 4),
        content_delta=round(b.content_score - a.content_score, 4),
        quality_delta=round(b.quality_score - a.quality_score, 4),
        label_changed=a.label != b.label,
    )


# --- Human-readable report formatting (additive) ---


class CredibilityReportFormatter:
    """Formats a result as a short, human-readable text report."""

    LABEL_ICONS = {"high": "✅", "medium": "⚠️", "low": "❌"}

    def format_result(self, result: CredibilityResult, title: str | None = None) -> str:
        icon = self.LABEL_ICONS.get(result.label, "")
        lines = []
        if title:
            lines.append(title)
            lines.append("-" * len(title))
        lines.append(f"{icon} Overall score: {result.score:.2f} ({result.label.upper()})")
        lines.append(f"  Source reliability:  {result.source_score:.2f}")
        lines.append(f"  Content quality:      {result.content_score:.2f}")
        lines.append(f"  Structural quality:   {result.quality_score:.2f}")
        if result.reasons:
            lines.append("  Reasons:")
            for reason in result.reasons:
                lines.append(f"    - {reason}")
        return "\n".join(lines)

    def format_extended(self, extended: ExtendedCredibilityResult, title: str | None = None) -> str:
        base_report = self.format_result(extended.base, title=title)
        extra_lines = [
            "",
            f"  Flesch reading ease:  {extended.readability.flesch_reading_ease}",
            f"  Avg sentence length:  {extended.readability.avg_sentence_length}",
            f"  Unique word ratio:    {extended.vocabulary.unique_word_ratio}",
            f"  Exclamation ratio:    {round(extended.punctuation.exclamation_ratio, 4)}",
            f"  Quote ratio:          {round(extended.quotes.quote_ratio, 4)}",
        ]
        return base_report + "\n" + "\n".join(extra_lines)

    def format_batch_summary(self, summary: BatchScoringSummary) -> str:
        lines = [
            f"Scored {summary.count} article(s).",
            f"  Mean score:   {summary.mean_score}",
            f"  Median score: {summary.median_score}",
            f"  Std dev:      {summary.stdev_score}",
            "  Label distribution:",
        ]
        for label, count in sorted(summary.label_counts.items()):
            lines.append(f"    {label}: {count}")
        return "\n".join(lines)


# --- Convenience factory functions (additive) ---


def build_default_calculator() -> CredibilityCalculator:
    """Convenience factory for the default, unmodified calculator."""
    return CredibilityCalculator()


def build_extended_calculator() -> ExtendedCredibilityCalculator:
    """Convenience factory for the calculator + extra diagnostics."""
    return ExtendedCredibilityCalculator()


def build_batch_scorer() -> BatchCredibilityScorer:
    """Convenience factory for a batch scorer backed by a fresh calculator."""
    return BatchCredibilityScorer()


def quick_score(article_text: str, url: str | None = None) -> float:
    """One-line helper: score an article and return just the numeric score."""
    return CredibilityCalculator().compute(article_text, url=url).score


def quick_label(article_text: str, url: str | None = None) -> str:
    """One-line helper: score an article and return just the label."""
    return CredibilityCalculator().compute(article_text, url=url).label


__all__ = [
    "CredibilityResult",
    "CredibilityCalculator",
    "CredibilityLabel",
    "ScoringWeights",
    "ThresholdConfig",
    "PunctuationProfile",
    "PunctuationAnalyzer",
    "ReadabilityProfile",
    "ReadabilityAnalyzer",
    "VocabularyProfile",
    "VocabularyAnalyzer",
    "QuoteDensityProfile",
    "QuoteDensityAnalyzer",
    "ArticleValidationError",
    "ArticleValidationResult",
    "ArticleValidator",
    "ExtendedCredibilityResult",
    "ExtendedCredibilityCalculator",
    "WeightedCredibilityScorer",
    "BatchArticle",
    "BatchScoringSummary",
    "BatchCredibilityScorer",
    "CredibilityComparison",
    "compare_results",
    "CredibilityReportFormatter",
    "build_default_calculator",
    "build_extended_calculator",
    "build_batch_scorer",
    "quick_score",
    "quick_label",
]
