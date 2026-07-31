"""Source verification and trust scoring module."""

from __future__ import annotations

from typing import Dict, List


class SourceVerifier:
    """Evaluate source reliability signals and return trust scores."""

    def __init__(self, default_trust: float = 0.5) -> None:
        self.default_trust = default_trust

    def verify(self, source_name: str, source_url: str, metadata: Dict[str, object] | None = None) -> Dict[str, object]:
        metadata = metadata or {}
        trust = self.default_trust
        notes: List[str] = []

        if "trusted" in source_name.lower() or "official" in source_name.lower():
            trust += 0.2
            notes.append("Name suggests institutional credibility.")
        if source_url and source_url.startswith("https://"):
            trust += 0.1
            notes.append("Secure HTTPS source detected.")
        if metadata.get("is_verified"):
            trust += 0.2
            notes.append("Source was verified by internal checks.")

        trust = max(0.0, min(1.0, trust))
        return {
            "source_name": source_name,
            "url": source_url,
            "trust_score": round(trust, 4),
            "is_verified": trust >= 0.7,
            "verification_notes": notes,
        }

    def verify_batch(self, sources: List[Dict[str, object]]) -> List[Dict[str, object]]:
        return [self.verify(item.get("source_name", "unknown"), item.get("source_url", ""), item) for item in sources]
