"""URL analysis utilities for TruthLens."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlparse


class URLAnalyzer:
    """Normalize URLs and derive metadata for credibility analysis."""

    @staticmethod
    def normalize_url(url: str) -> str:
        if not url:
            return ""
        normalized = url.strip()
        if not normalized.startswith(("http://", "https://")):
            normalized = f"https://{normalized}"
        return normalized

    @staticmethod
    def extract_domain(url: str) -> str:
        normalized = URLAnalyzer.normalize_url(url)
        parsed = urlparse(normalized)
        host = parsed.netloc.lower().replace("www.", "")
        return host.split(":")[0] if host else ""

    @staticmethod
    def extract_root_domain(url: str) -> str:
        domain = URLAnalyzer.extract_domain(url)
        if not domain:
            return ""
        parts = domain.split(".")
        if len(parts) >= 2:
            return ".".join(parts[-2:])
        return domain

    @staticmethod
    def analyze_url(url: str) -> dict[str, Any]:
        normalized = URLAnalyzer.normalize_url(url)
        parsed = urlparse(normalized)
        domain = URLAnalyzer.extract_domain(normalized)
        root_domain = URLAnalyzer.extract_root_domain(normalized)

        return {
            "url": normalized,
            "scheme": parsed.scheme,
            "domain": domain,
            "root_domain": root_domain,
            "path": parsed.path,
            "query": parsed.query,
            "is_news_domain": bool(
                re.search(
                    r"(news|media|times|post|watch|daily|herald|journal|tribune|cnn|bbc|reuters)", domain, re.IGNORECASE
                )
            ),
        }
