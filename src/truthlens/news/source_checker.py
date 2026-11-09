"""Source reputation analysis for news articles.

This module started as a small heuristic domain-reputation checker and has
been expanded into a fuller toolkit for assessing the credibility of news
sources. The original public surface (``SourceAssessment`` and
``SourceReliabilityChecker.analyze_source`` / ``score_domain`` / ``evaluate``)
is preserved exactly as-is so that any existing callers keep working. Every
addition below is either a new method on the existing class, or a new class
that composes the original behavior rather than replacing it.

New capabilities added in this expansion:
    * Additional domain reputation tiers (satire, fact-checking outlets,
      state-affiliated media, academic/government sources).
    * Lightweight lexical/structural URL heuristics (entropy, digit ratio,
      hyphen count, subdomain depth, known URL shorteners, risky TLDs).
    * A configurable scoring policy (``ReliabilityConfig`` /
      ``ScoringWeights``) so callers can tune sensitivity without editing
      code.
    * Batch analysis across many URLs with aggregate statistics.
    * A simple in-memory history/trend tracker per domain.
    * A registry for adding/removing custom trusted or blocked domains at
      runtime.
    * Human-readable report generation and JSON/dict export helpers.
"""

from __future__ import annotations

import json
import math
import time
from collections import Counter, defaultdict, deque
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from .url_analyzer import URLAnalyzer

# --------------------------------------------------------------------------- #
# Enumerations
# --------------------------------------------------------------------------- #


class RiskLevel(str, Enum):
    """Canonical risk buckets used throughout the module."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    UNKNOWN = "unknown"

    @classmethod
    def from_score(cls, score: float) -> RiskLevel:
        if score < 0.4:
            return cls.HIGH
        if score < 0.7:
            return cls.MEDIUM
        return cls.LOW


class SourceCategory(str, Enum):
    """Coarse categorization of a domain's editorial nature."""

    MAINSTREAM = "mainstream"
    ESTABLISHED_MIXED = "established_mixed"
    LOW_TRUST = "low_trust"
    SATIRE = "satire"
    FACT_CHECK = "fact_check"
    STATE_AFFILIATED = "state_affiliated"
    ACADEMIC_OR_GOV = "academic_or_gov"
    UNVERIFIED = "unverified"
    UNKNOWN = "unknown"


# --------------------------------------------------------------------------- #
# Dataclasses
# --------------------------------------------------------------------------- #


@dataclass
class SourceAssessment:
    """Domain reputation analysis result."""

    domain: str
    score: float
    risk_level: str
    is_trusted: bool
    reasons: list[str]


@dataclass
class DomainMetadata:
    """Extra descriptive metadata attached to a domain during analysis."""

    category: SourceCategory
    is_satire: bool = False
    is_fact_checker: bool = False
    is_state_affiliated: bool = False
    is_institutional: bool = False
    heuristic_flags: list[str] = field(default_factory=list)


@dataclass
class ScoringWeights:
    """Tunable weights/penalties used by the extended heuristics.

    These do not alter :meth:`SourceReliabilityChecker.analyze_source`
    (which keeps its original fixed constants), but are used by the newer
    ``analyze_source_detailed`` pipeline so behavior can be tuned without
    touching the original method.
    """

    clickbait_penalty: float = 0.25
    institutional_bonus: float = 0.18
    satire_penalty: float = 0.35
    state_affiliated_penalty: float = 0.15
    fact_checker_bonus: float = 0.10
    shortener_penalty: float = 0.20
    risky_tld_penalty: float = 0.15
    high_entropy_penalty: float = 0.12
    excessive_hyphen_penalty: float = 0.08
    excessive_digit_penalty: float = 0.08
    deep_subdomain_penalty: float = 0.05
    no_https_penalty: float = 0.05


@dataclass
class ReliabilityConfig:
    """Top level configuration bundle for the extended checker pipeline."""

    weights: ScoringWeights = field(default_factory=ScoringWeights)
    low_risk_threshold: float = 0.7
    high_risk_threshold: float = 0.4
    trusted_threshold: float = 0.7
    enable_lexical_heuristics: bool = True
    enable_structural_heuristics: bool = True
    history_size_per_domain: int = 50


@dataclass
class BatchAssessmentResult:
    """Aggregate result for a batch of URLs."""

    assessments: list[SourceAssessment]
    average_score: float
    trusted_count: int
    untrusted_count: int
    risk_distribution: dict[str, int]

    def summary(self) -> str:
        total = len(self.assessments)
        return (
            f"{total} source(s) analyzed | avg score={self.average_score:.3f} | "
            f"trusted={self.trusted_count} | untrusted={self.untrusted_count} | "
            f"risk distribution={self.risk_distribution}"
        )


@dataclass
class HistoryEntry:
    """A single recorded analysis event for a domain."""

    timestamp: float
    url: str
    score: float
    risk_level: str


@dataclass
class ComparisonResult:
    """Result of comparing multiple sources against one another."""

    ranked: list[SourceAssessment]
    most_reliable: SourceAssessment | None
    least_reliable: SourceAssessment | None
    spread: float


# --------------------------------------------------------------------------- #
# Static reference domain sets (extensions beyond the original three tiers)
# --------------------------------------------------------------------------- #


SATIRE_DOMAINS = {
    "theonion.com",
    "babylonbee.com",
    "clickhole.com",
    "thedailymash.co.uk",
    "newsthump.com",
}

FACT_CHECK_DOMAINS = {
    "snopes.com",
    "politifact.com",
    "factcheck.org",
    "fullfact.org",
    "africacheck.org",
}

STATE_AFFILIATED_DOMAINS = {
    "rt.com",
    "sputniknews.com",
    "presstv.ir",
    "cgtn.com",
    "xinhuanet.com",
}

ACADEMIC_OR_GOV_SUFFIXES = (".gov", ".edu", ".mil", ".gov.uk", ".ac.uk")

KNOWN_URL_SHORTENERS = {
    "bit.ly",
    "tinyurl.com",
    "t.co",
    "goo.gl",
    "ow.ly",
    "is.gd",
    "buff.ly",
    "rebrand.ly",
}

RISKY_TLDS = {".xyz", ".info", ".click", ".top", ".loan", ".work", ".gq", ".tk"}

CLICKBAIT_TOKENS = (
    "click",
    "viral",
    "breaking",
    "update",
    "surprise",
    "daily",
    "shocking",
    "youwontbelieve",
    "exposed",
)


# --------------------------------------------------------------------------- #
# Lexical / structural URL heuristics
# --------------------------------------------------------------------------- #


class URLHeuristics:
    """Stateless helper functions that compute structural signals from a URL
    or bare domain string. These are intentionally independent of
    :class:`URLAnalyzer` so they degrade gracefully if that module changes.
    """

    @staticmethod
    def normalize_domain(domain: str) -> str:
        domain = domain.strip().lower()
        if domain.startswith("www."):
            domain = domain[4:]
        return domain

    @staticmethod
    def subdomain_depth(domain: str) -> int:
        parts = domain.split(".")
        # e.g. "news.example.co.uk" -> treat last two/three labels as the
        # registrable root and count everything before that as subdomains.
        if len(parts) <= 2:
            return 0
        return max(0, len(parts) - 2)

    @staticmethod
    def hyphen_count(domain: str) -> int:
        return domain.count("-")

    @staticmethod
    def digit_ratio(domain: str) -> float:
        stripped = domain.replace(".", "").replace("-", "")
        if not stripped:
            return 0.0
        digits = sum(1 for ch in stripped if ch.isdigit())
        return digits / len(stripped)

    @staticmethod
    def shannon_entropy(text: str) -> float:
        """Compute the Shannon entropy (bits/char) of a string. Randomly
        generated or algorithmically-produced domains (common in disposable
        spam/phishing infrastructure) tend to have higher entropy than
        ordinary brand names.
        """
        if not text:
            return 0.0
        counts = Counter(text)
        length = len(text)
        entropy = 0.0
        for count in counts.values():
            p = count / length
            entropy -= p * math.log2(p)
        return entropy

    @staticmethod
    def has_risky_tld(domain: str) -> bool:
        return any(domain.endswith(tld) for tld in RISKY_TLDS)

    @staticmethod
    def is_known_shortener(domain: str) -> bool:
        return domain in KNOWN_URL_SHORTENERS

    @staticmethod
    def is_institutional(domain: str) -> bool:
        return any(domain.endswith(suffix) for suffix in ACADEMIC_OR_GOV_SUFFIXES)

    @staticmethod
    def uses_https(url: str) -> bool:
        return url.strip().lower().startswith("https://")

    @staticmethod
    def has_clickbait_tokens(domain: str) -> list[str]:
        return [token for token in CLICKBAIT_TOKENS if token in domain]

    @classmethod
    def collect_flags(cls, url: str, domain: str) -> list[str]:
        """Return a list of short human-readable heuristic flags for a URL."""
        flags: list[str] = []
        if cls.is_known_shortener(domain):
            flags.append("known-url-shortener")
        if cls.has_risky_tld(domain):
            flags.append("risky-tld")
        if cls.subdomain_depth(domain) >= 3:
            flags.append("deep-subdomain-nesting")
        if cls.hyphen_count(domain) >= 3:
            flags.append("excessive-hyphens")
        if cls.digit_ratio(domain) > 0.3:
            flags.append("high-digit-ratio")
        if cls.shannon_entropy(domain) > 3.6:
            flags.append("high-entropy-domain-name")
        if not cls.uses_https(url):
            flags.append("no-https")
        clickbait = cls.has_clickbait_tokens(domain)
        if clickbait:
            flags.append(f"clickbait-tokens:{','.join(clickbait)}")
        return flags


# --------------------------------------------------------------------------- #
# Original checker (unmodified core, extended with new methods)
# --------------------------------------------------------------------------- #


class SourceReliabilityChecker:
    """Heuristic source credibility checker based on domain reputation."""

    HIGH_REPUTATION_DOMAINS = {
        "bbc.com",
        "reuters.com",
        "apnews.com",
        "nytimes.com",
        "washingtonpost.com",
        "npr.org",
        "theguardian.com",
        "wsj.com",
        "economist.com",
        "bloomberg.com",
        "aljazeera.com",
        "nasa.gov",
        "who.int",
        "un.org",
    }

    MEDIUM_REPUTATION_DOMAINS = {
        "cnn.com",
        "foxnews.com",
        "newsweek.com",
        "thehill.com",
        "nbcnews.com",
        "abcnews.go.com",
        "usatoday.com",
        "cbsnews.com",
        "forbes.com",
        "time.com",
    }

    LOW_REPUTATION_DOMAINS = {
        "breaking-now.com",
        "dailybuzz-now.com",
        "newsflash24x7.org",
        "viral-alerts.info",
        "express-updates.xyz",
        "credibilitywatch.net",
    }

    # ------------------------------------------------------------------ #
    # Original public API - left byte-for-byte equivalent in behavior
    # ------------------------------------------------------------------ #

    def analyze_source(self, url: str) -> SourceAssessment:
        domain = URLAnalyzer.extract_domain(url)
        root_domain = URLAnalyzer.extract_root_domain(url)
        score = 0.5
        reasons: list[str] = []

        if not domain:
            return SourceAssessment(
                domain="unknown", score=0.0, risk_level="unknown", is_trusted=False, reasons=["No usable domain found."]
            )

        if root_domain in self.HIGH_REPUTATION_DOMAINS or domain in self.HIGH_REPUTATION_DOMAINS:
            score = 0.95
            reasons.append("Recognized mainstream newsroom domain.")
        elif root_domain in self.MEDIUM_REPUTATION_DOMAINS or domain in self.MEDIUM_REPUTATION_DOMAINS:
            score = 0.72
            reasons.append("Established publication with mixed editorial reputation.")
        elif root_domain in self.LOW_REPUTATION_DOMAINS or domain in self.LOW_REPUTATION_DOMAINS:
            score = 0.18
            reasons.append("Domain is associated with low-trust or sensational reporting.")
        else:
            score = 0.55
            reasons.append("Domain is not in the trusted baseline list; reputation is unverified.")

        if any(token in domain for token in ("click", "viral", "breaking", "update", "surprise", "daily")):
            score = max(0.0, score - 0.25)
            reasons.append("Domain name suggests sensational or clickbait focus.")

        if domain.endswith(".gov") or domain.endswith(".edu"):
            score = min(0.99, score + 0.18)
            reasons.append("Institutional or government source improves trust score.")

        risk_level = "high" if score < 0.4 else "medium" if score < 0.7 else "low"
        return SourceAssessment(
            domain=domain,
            score=min(1.0, max(0.0, score)),
            risk_level=risk_level,
            is_trusted=score >= 0.7,
            reasons=reasons,
        )

    def score_domain(self, url: str) -> float:
        return self.analyze_source(url).score

    def evaluate(self, url: str) -> dict[str, Any]:
        assessment = self.analyze_source(url)
        return {
            "domain": assessment.domain,
            "score": round(assessment.score, 4),
            "risk_level": assessment.risk_level,
            "is_trusted": assessment.is_trusted,
            "reasons": assessment.reasons,
        }

    # ------------------------------------------------------------------ #
    # New: configuration-aware construction
    # ------------------------------------------------------------------ #

    def __init__(self, config: ReliabilityConfig | None = None) -> None:
        self.config = config or ReliabilityConfig()
        self._extra_trusted: set[str] = set()
        self._extra_blocked: set[str] = set()
        self._cache: dict[str, SourceAssessment] = {}
        self._history: dict[str, deque[HistoryEntry]] = defaultdict(
            lambda: deque(maxlen=self.config.history_size_per_domain)
        )
        self._call_count = 0

    # ------------------------------------------------------------------ #
    # New: domain categorization
    # ------------------------------------------------------------------ #

    def categorize_domain(self, domain: str) -> DomainMetadata:
        """Determine a richer category for a domain than the base three
        tiers used in :meth:`analyze_source`.
        """
        normalized = URLHeuristics.normalize_domain(domain)

        if normalized in SATIRE_DOMAINS:
            return DomainMetadata(category=SourceCategory.SATIRE, is_satire=True)
        if normalized in FACT_CHECK_DOMAINS:
            return DomainMetadata(category=SourceCategory.FACT_CHECK, is_fact_checker=True)
        if normalized in STATE_AFFILIATED_DOMAINS:
            return DomainMetadata(category=SourceCategory.STATE_AFFILIATED, is_state_affiliated=True)
        if URLHeuristics.is_institutional(normalized):
            return DomainMetadata(category=SourceCategory.ACADEMIC_OR_GOV, is_institutional=True)
        if normalized in self.HIGH_REPUTATION_DOMAINS:
            return DomainMetadata(category=SourceCategory.MAINSTREAM)
        if normalized in self.MEDIUM_REPUTATION_DOMAINS:
            return DomainMetadata(category=SourceCategory.ESTABLISHED_MIXED)
        if normalized in self.LOW_REPUTATION_DOMAINS:
            return DomainMetadata(category=SourceCategory.LOW_TRUST)
        if not normalized:
            return DomainMetadata(category=SourceCategory.UNKNOWN)
        return DomainMetadata(category=SourceCategory.UNVERIFIED)

    # ------------------------------------------------------------------ #
    # New: custom domain registry (runtime overrides)
    # ------------------------------------------------------------------ #

    def add_trusted_domain(self, domain: str) -> None:
        self._extra_trusted.add(URLHeuristics.normalize_domain(domain))
        self._extra_blocked.discard(URLHeuristics.normalize_domain(domain))

    def add_blocked_domain(self, domain: str) -> None:
        self._extra_blocked.add(URLHeuristics.normalize_domain(domain))
        self._extra_trusted.discard(URLHeuristics.normalize_domain(domain))

    def remove_custom_domain(self, domain: str) -> None:
        normalized = URLHeuristics.normalize_domain(domain)
        self._extra_trusted.discard(normalized)
        self._extra_blocked.discard(normalized)

    def list_custom_overrides(self) -> dict[str, list[str]]:
        return {
            "trusted": sorted(self._extra_trusted),
            "blocked": sorted(self._extra_blocked),
        }

    # ------------------------------------------------------------------ #
    # New: extended detailed analysis pipeline
    # ------------------------------------------------------------------ #

    def analyze_source_detailed(self, url: str, use_cache: bool = True) -> SourceAssessment:
        """A richer analysis pass that layers lexical/structural heuristics
        and custom overrides on top of the baseline :meth:`analyze_source`
        result. This method never mutates or replaces the original
        ``analyze_source`` - it calls it first and then augments the score.
        """
        self._call_count += 1

        if use_cache and url in self._cache:
            return self._cache[url]

        base = self.analyze_source(url)
        domain = base.domain
        normalized = URLHeuristics.normalize_domain(domain)
        weights = self.config.weights
        score = base.score
        reasons = list(base.reasons)

        if normalized in self._extra_trusted:
            score = min(1.0, score + 0.3)
            reasons.append("Domain manually marked as trusted by operator override.")
        if normalized in self._extra_blocked:
            score = max(0.0, score - 0.5)
            reasons.append("Domain manually marked as blocked by operator override.")

        metadata = self.categorize_domain(normalized)
        if metadata.is_satire:
            score = max(0.0, score - weights.satire_penalty)
            reasons.append("Domain is a known satire/parody publication, not real news.")
        if metadata.is_fact_checker:
            score = min(1.0, score + weights.fact_checker_bonus)
            reasons.append("Domain is a recognized independent fact-checking outlet.")
        if metadata.is_state_affiliated:
            score = max(0.0, score - weights.state_affiliated_penalty)
            reasons.append("Domain is flagged as state-affiliated media; consider potential bias.")
        if metadata.is_institutional and domain not in self.HIGH_REPUTATION_DOMAINS:
            score = min(1.0, score + weights.institutional_bonus * 0.5)

        if self.config.enable_structural_heuristics and domain != "unknown":
            flags = URLHeuristics.collect_flags(url, normalized)
            if "known-url-shortener" in flags:
                score = max(0.0, score - weights.shortener_penalty)
                reasons.append("URL uses a known link-shortening service, obscuring the real destination.")
            if "risky-tld" in flags:
                score = max(0.0, score - weights.risky_tld_penalty)
                reasons.append("Top-level domain is commonly associated with low-cost, disposable sites.")
            if "deep-subdomain-nesting" in flags:
                score = max(0.0, score - weights.deep_subdomain_penalty)
                reasons.append("Unusually deep subdomain nesting detected.")
            if "excessive-hyphens" in flags:
                score = max(0.0, score - weights.excessive_hyphen_penalty)
                reasons.append("Domain name contains an unusually high number of hyphens.")
            if "high-digit-ratio" in flags:
                score = max(0.0, score - weights.excessive_digit_penalty)
                reasons.append("Domain name contains an unusually high proportion of digits.")
            if "high-entropy-domain-name" in flags:
                score = max(0.0, score - weights.high_entropy_penalty)
                reasons.append("Domain name has high lexical entropy, consistent with auto-generated domains.")
            if "no-https" in flags:
                score = max(0.0, score - weights.no_https_penalty)
                reasons.append("Site is not served over HTTPS.")

        risk_level = RiskLevel.from_score(score).value
        result = SourceAssessment(
            domain=domain,
            score=round(min(1.0, max(0.0, score)), 4),
            risk_level=risk_level,
            is_trusted=score >= self.config.trusted_threshold,
            reasons=reasons,
        )

        if use_cache:
            self._cache[url] = result

        self._record_history(domain, url, result)
        return result

    # ------------------------------------------------------------------ #
    # New: history / trend tracking
    # ------------------------------------------------------------------ #

    def _record_history(self, domain: str, url: str, assessment: SourceAssessment) -> None:
        entry = HistoryEntry(
            timestamp=time.time(),
            url=url,
            score=assessment.score,
            risk_level=assessment.risk_level,
        )
        self._history[domain].append(entry)

    def get_domain_history(self, domain: str) -> list[HistoryEntry]:
        normalized = URLHeuristics.normalize_domain(domain)
        return list(self._history.get(normalized, [])) or list(self._history.get(domain, []))

    def get_domain_trend(self, domain: str) -> float | None:
        """Return the moving-average score for a domain based on recorded
        history, or ``None`` if no history exists yet.
        """
        history = self.get_domain_history(domain)
        if not history:
            return None
        return sum(entry.score for entry in history) / len(history)

    def clear_history(self) -> None:
        self._history.clear()

    def clear_cache(self) -> None:
        self._cache.clear()

    @property
    def call_count(self) -> int:
        return self._call_count

    # ------------------------------------------------------------------ #
    # New: batch processing
    # ------------------------------------------------------------------ #

    def analyze_many(self, urls: Sequence[str], detailed: bool = True) -> BatchAssessmentResult:
        assessments: list[SourceAssessment] = []
        for url in urls:
            if detailed:
                assessments.append(self.analyze_source_detailed(url))
            else:
                assessments.append(self.analyze_source(url))

        if not assessments:
            return BatchAssessmentResult(
                assessments=[],
                average_score=0.0,
                trusted_count=0,
                untrusted_count=0,
                risk_distribution={},
            )

        average = sum(a.score for a in assessments) / len(assessments)
        trusted = sum(1 for a in assessments if a.is_trusted)
        distribution = Counter(a.risk_level for a in assessments)

        return BatchAssessmentResult(
            assessments=assessments,
            average_score=round(average, 4),
            trusted_count=trusted,
            untrusted_count=len(assessments) - trusted,
            risk_distribution=dict(distribution),
        )

    # ------------------------------------------------------------------ #
    # New: comparison utilities
    # ------------------------------------------------------------------ #

    def compare_sources(self, urls: Sequence[str], detailed: bool = True) -> ComparisonResult:
        batch = self.analyze_many(urls, detailed=detailed)
        ranked = sorted(batch.assessments, key=lambda a: a.score, reverse=True)
        if not ranked:
            return ComparisonResult(ranked=[], most_reliable=None, least_reliable=None, spread=0.0)
        spread = ranked[0].score - ranked[-1].score
        return ComparisonResult(
            ranked=ranked,
            most_reliable=ranked[0],
            least_reliable=ranked[-1],
            spread=round(spread, 4),
        )

    # ------------------------------------------------------------------ #
    # New: reporting / export helpers
    # ------------------------------------------------------------------ #

    def generate_report(self, url: str, detailed: bool = True) -> str:
        assessment = self.analyze_source_detailed(url) if detailed else self.analyze_source(url)
        lines = [
            f"Source reliability report for: {assessment.domain}",
            f"  Overall score : {assessment.score:.3f} / 1.0",
            f"  Risk level    : {assessment.risk_level}",
            f"  Trusted       : {'yes' if assessment.is_trusted else 'no'}",
            "  Reasons:",
        ]
        lines.extend(f"    - {reason}" for reason in assessment.reasons)
        trend = self.get_domain_trend(assessment.domain)
        if trend is not None:
            lines.append(
                f"  Historical average score: {trend:.3f} "
                f"(over {len(self.get_domain_history(assessment.domain))} sample(s))"
            )
        return "\n".join(lines)

    def to_json(self, url: str, detailed: bool = True, indent: int = 2) -> str:
        assessment = self.analyze_source_detailed(url) if detailed else self.analyze_source(url)
        payload = {
            "domain": assessment.domain,
            "score": assessment.score,
            "risk_level": assessment.risk_level,
            "is_trusted": assessment.is_trusted,
            "reasons": assessment.reasons,
        }
        return json.dumps(payload, indent=indent)

    def batch_to_json(self, urls: Sequence[str], detailed: bool = True, indent: int = 2) -> str:
        batch = self.analyze_many(urls, detailed=detailed)
        payload = {
            "average_score": batch.average_score,
            "trusted_count": batch.trusted_count,
            "untrusted_count": batch.untrusted_count,
            "risk_distribution": batch.risk_distribution,
            "assessments": [
                {
                    "domain": a.domain,
                    "score": a.score,
                    "risk_level": a.risk_level,
                    "is_trusted": a.is_trusted,
                    "reasons": a.reasons,
                }
                for a in batch.assessments
            ],
        }
        return json.dumps(payload, indent=indent)

    def get_statistics(self) -> dict[str, Any]:
        """Return simple operational stats about how this checker instance
        has been used so far (cache hit surface, domains seen, etc).
        """
        domains_seen = set(self._history.keys())
        return {
            "total_calls": self._call_count,
            "cached_urls": len(self._cache),
            "distinct_domains_seen": len(domains_seen),
            "custom_trusted_overrides": len(self._extra_trusted),
            "custom_blocked_overrides": len(self._extra_blocked),
        }


# --------------------------------------------------------------------------- #
# Registry for shared/persistent custom domain lists
# --------------------------------------------------------------------------- #


class ReputationRegistry:
    """A small standalone registry for managing custom domain trust lists
    that can be shared across multiple :class:`SourceReliabilityChecker`
    instances, and optionally serialized to/from JSON.
    """

    def __init__(self) -> None:
        self._trusted: set[str] = set()
        self._blocked: set[str] = set()
        self._notes: dict[str, str] = {}

    def trust(self, domain: str, note: str = "") -> None:
        normalized = URLHeuristics.normalize_domain(domain)
        self._trusted.add(normalized)
        self._blocked.discard(normalized)
        if note:
            self._notes[normalized] = note

    def block(self, domain: str, note: str = "") -> None:
        normalized = URLHeuristics.normalize_domain(domain)
        self._blocked.add(normalized)
        self._trusted.discard(normalized)
        if note:
            self._notes[normalized] = note

    def forget(self, domain: str) -> None:
        normalized = URLHeuristics.normalize_domain(domain)
        self._trusted.discard(normalized)
        self._blocked.discard(normalized)
        self._notes.pop(normalized, None)

    def is_trusted(self, domain: str) -> bool:
        return URLHeuristics.normalize_domain(domain) in self._trusted

    def is_blocked(self, domain: str) -> bool:
        return URLHeuristics.normalize_domain(domain) in self._blocked

    def note_for(self, domain: str) -> str | None:
        return self._notes.get(URLHeuristics.normalize_domain(domain))

    def apply_to(self, checker: SourceReliabilityChecker) -> None:
        """Push this registry's contents into a checker's runtime overrides."""
        for domain in self._trusted:
            checker.add_trusted_domain(domain)
        for domain in self._blocked:
            checker.add_blocked_domain(domain)

    def to_dict(self) -> dict[str, Any]:
        return {
            "trusted": sorted(self._trusted),
            "blocked": sorted(self._blocked),
            "notes": dict(self._notes),
        }

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), indent=indent)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> ReputationRegistry:
        registry = cls()
        for domain in data.get("trusted", []):
            registry.trust(domain)
        for domain in data.get("blocked", []):
            registry.block(domain)
        for domain, note in data.get("notes", {}).items():
            registry._notes[URLHeuristics.normalize_domain(domain)] = note
        return registry

    @classmethod
    def from_json(cls, payload: str) -> ReputationRegistry:
        return cls.from_dict(json.loads(payload))


# --------------------------------------------------------------------------- #
# High-level facade tying everything together
# --------------------------------------------------------------------------- #


class NewsSourceAuditor:
    """A convenience facade combining a :class:`SourceReliabilityChecker`
    with a :class:`ReputationRegistry`, intended as the main entry point for
    application code that wants both baseline scoring and custom overrides
    without wiring the pieces together manually.
    """

    def __init__(
        self,
        config: ReliabilityConfig | None = None,
        registry: ReputationRegistry | None = None,
    ) -> None:
        self.checker = SourceReliabilityChecker(config=config)
        self.registry = registry or ReputationRegistry()
        self.registry.apply_to(self.checker)

    def trust(self, domain: str, note: str = "") -> None:
        self.registry.trust(domain, note=note)
        self.checker.add_trusted_domain(domain)

    def block(self, domain: str, note: str = "") -> None:
        self.registry.block(domain, note=note)
        self.checker.add_blocked_domain(domain)

    def audit(self, url: str) -> SourceAssessment:
        return self.checker.analyze_source_detailed(url)

    def audit_many(self, urls: Sequence[str]) -> BatchAssessmentResult:
        return self.checker.analyze_many(urls)

    def rank(self, urls: Sequence[str]) -> ComparisonResult:
        return self.checker.compare_sources(urls)

    def explain(self, url: str) -> str:
        return self.checker.generate_report(url)

    def export_state(self) -> dict[str, Any]:
        return {
            "registry": self.registry.to_dict(),
            "stats": self.checker.get_statistics(),
        }


# --------------------------------------------------------------------------- #
# Optional command-line smoke test
# --------------------------------------------------------------------------- #


def _demo(urls: Iterable[str]) -> None:  # pragma: no cover - manual utility
    auditor = NewsSourceAuditor()
    for url in urls:
        print(auditor.explain(url))
        print("-" * 60)


if __name__ == "__main__":  # pragma: no cover - manual utility
    _demo(
        [
            "https://www.bbc.com/news/some-article",
            "https://breaking-now.com/shocking-update",
            "https://example-blog.net/post",
        ]
    )
