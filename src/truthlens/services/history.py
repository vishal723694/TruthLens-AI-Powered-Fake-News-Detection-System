"""Persistent prediction history stored as a JSON file."""

from __future__ import annotations

import csv
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from truthlens import config
from truthlens.labels import FAKE, REAL

PREVIEW_CHARS = 200


class HistoryStore:
    """Append-only list of prediction records with atomic writes."""

    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path) if path is not None else config.history_file()

    def load(self) -> list[dict[str, Any]]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            return []
        return data if isinstance(data, list) else []

    def _write(self, records: list[dict[str, Any]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(records, handle, indent=2, ensure_ascii=False)
        os.replace(tmp, self.path)

    def add(
        self,
        text: str,
        model_name: str,
        prediction: str,
        confidence: float,
        top_words: list[Any] | None = None,
        human_explanation: str = "",
    ) -> dict[str, Any]:
        record = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "text_preview": text[:PREVIEW_CHARS],
            "model": model_name,
            "prediction": prediction,
            "confidence": round(float(confidence), 4),
            "top_words": top_words or [],
            "human_explanation": human_explanation,
        }
        self._write([*self.load(), record])
        return record

    def clear(self) -> None:
        self._write([])

    def latest(self, limit: int = 10) -> list[dict[str, Any]]:
        return self.load()[-limit:]

    def search(self, keyword: str) -> list[dict[str, Any]]:
        needle = keyword.lower()
        return [r for r in self.load() if needle in r.get("text_preview", "").lower()]

    def summary(self) -> dict[str, Any]:
        records = self.load()
        total = len(records)
        return {
            "total": total,
            "fake": sum(r.get("prediction") == FAKE for r in records),
            "real": sum(r.get("prediction") == REAL for r in records),
            "average_confidence": (sum(r.get("confidence", 0.0) for r in records) / total) if total else 0.0,
        }

    def export_csv(self, destination: str | Path) -> Path:
        destination = Path(destination)
        records = self.load()
        fields = ["timestamp", "text_preview", "model", "prediction", "confidence", "human_explanation"]
        with open(destination, "w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(records)
        return destination
