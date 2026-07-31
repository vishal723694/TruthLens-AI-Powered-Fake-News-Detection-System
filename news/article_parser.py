"""Article parsing utilities for TruthLens."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any


@dataclass
class ArticleMetadata:
    """Normalized metadata for a news article."""

    title: str = ""
    description: str = ""
    author: str = ""
    source: str = ""
    content: str = ""
    word_count: int = 0
    excerpt: str = ""
    language: str = "en"
    metadata: dict[str, Any] = field(default_factory=dict)


class ArticleParser:
    """Parses article text and metadata using lightweight heuristics."""

    @staticmethod
    def extract_title(text: str) -> str:
        if not text:
            return ""
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        if lines:
            return lines[0][:200]
        return text[:200]

    @staticmethod
    def normalize_text(text: str) -> str:
        if not text:
            return ""
        cleaned = re.sub(r"\s+", " ", text)
        return cleaned.strip()

    @staticmethod
    def parse_text(text: str, url: str | None = None, metadata: dict[str, Any] | None = None) -> ArticleMetadata:
        normalized = ArticleParser.normalize_text(text)
        title = ArticleParser.extract_title(normalized)
        return ArticleMetadata(
            title=title,
            description=(metadata or {}).get("description", ""),
            author=(metadata or {}).get("author", ""),
            source=(metadata or {}).get("source", ""),
            content=normalized,
            word_count=len(normalized.split()),
            excerpt=normalized[:500],
            language=(metadata or {}).get("language", "en"),
            metadata=metadata or {},
        )

    @staticmethod
    def parse_url(url: str, article_html: str | None = None) -> ArticleMetadata:
        fallback = article_html or ""
        metadata = {"source": url}
        return ArticleParser.parse_text(fallback, url=url, metadata=metadata)
