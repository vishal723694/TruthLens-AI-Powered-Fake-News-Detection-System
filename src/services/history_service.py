import csv
import json
from datetime import datetime
from pathlib import Path
from typing import Dict, List

from src.history_store import HistoryStore


class HistoryService:
    """
    Handles prediction history storage,
    loading, searching and exporting.
    """

    def __init__(self, history_file="history/predictions.json"):
        self.history_file = Path(history_file)
        self.history_file.parent.mkdir(parents=True, exist_ok=True)

        # All reads and writes go through the shared retention-aware
        # store so this service and ``src.utils`` cannot diverge.
        self._store = HistoryStore(self.history_file)

        if not self.history_file.exists():
            self._store.clear()

    def load(self) -> List[Dict]:
        return self._store.read()

    def save(
        self,
        text,
        prediction,
        confidence,
        model,
        explanation="",
        top_words=None,
    ):
        # The record shape recorded here is unchanged; the store only
        # appends it and then enforces the count and age retention
        # limits on the whole file before writing it atomically.
        self._store.append(
            {
                "timestamp": datetime.now().isoformat(),
                "text": text,
                "prediction": prediction,
                "confidence": confidence,
                "model": model,
                "explanation": explanation,
                "top_words": top_words or [],
            }
        )

    def clear(self):
        self._store.clear()

    def total(self):
        return len(self.load())

    def fake_count(self):
        return len(
            [
                h
                for h in self.load()
                if h["prediction"] == "FAKE"
            ]
        )

    def real_count(self):
        return len(
            [
                h
                for h in self.load()
                if h["prediction"] == "REAL"
            ]
        )

    def average_confidence(self):
        history = self.load()

        if not history:
            return 0

        return sum(
            item["confidence"] for item in history
        ) / len(history)

    def latest(self, limit=10):
        return self.load()[-limit:]

    def search(self, keyword):
        keyword = keyword.lower()

        return [
            item
            for item in self.load()
            if keyword in item["text"].lower()
        ]

    def export_csv(self, filename):
        history = self.load()

        if not history:
            return

        with open(
            filename,
            "w",
            newline="",
            encoding="utf-8",
        ) as csvfile:
            writer = csv.DictWriter(
                csvfile,
                fieldnames=history[0].keys(),
            )

            writer.writeheader()

            writer.writerows(history)
