import csv
import json
from datetime import datetime
from pathlib import Path
from typing import Dict, List


class HistoryService:
    """
    Handles prediction history storage,
    loading, searching and exporting.
    """

    def __init__(self, history_file="history/predictions.json"):
        self.history_file = Path(history_file)
        self.history_file.parent.mkdir(parents=True, exist_ok=True)

        if not self.history_file.exists():
            self.history_file.write_text("[]", encoding="utf-8")

    def load(self) -> List[Dict]:
        try:
            with open(self.history_file, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return []

    def save(
        self,
        text,
        prediction,
        confidence,
        model,
        explanation="",
        top_words=None,
    ):
        history = self.load()

        history.append(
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

        with open(self.history_file, "w", encoding="utf-8") as f:
            json.dump(history, f, indent=4)

    def clear(self):
        with open(self.history_file, "w", encoding="utf-8") as f:
            json.dump([], f)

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
