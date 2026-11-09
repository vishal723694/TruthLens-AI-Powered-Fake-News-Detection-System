"""SQLite database management utilities for TruthLens enterprise workflows."""

from __future__ import annotations

import csv
import json
import logging
import sqlite3
from pathlib import Path
from typing import Any


class DatabaseManager:
    """SQLite-backed persistence layer for articles, predictions, and verification data."""

    def __init__(self, db_path: str | Path = "truthlens.db", logger: logging.Logger | None = None) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.logger = logger or logging.getLogger(__name__)
        self.connection: sqlite3.Connection | None = None
        self.create_tables()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.db_path)
        connection.row_factory = sqlite3.Row
        return connection

    def create_tables(self) -> None:
        """Create the required SQLite tables if they do not already exist."""
        try:
            with self._connect() as conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS articles (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        article_id TEXT UNIQUE,
                        title TEXT,
                        content TEXT NOT NULL,
                        source_name TEXT,
                        source_url TEXT,
                        published_at TEXT,
                        language TEXT DEFAULT 'en',
                        metadata TEXT DEFAULT '{}'
                    )
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS predictions (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        article_id TEXT,
                        label TEXT,
                        confidence REAL,
                        probability_fake REAL,
                        probability_real REAL,
                        model_name TEXT,
                        credibility_score REAL,
                        sentiment_score REAL,
                        bias_score REAL,
                        explanation TEXT,
                        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                        FOREIGN KEY(article_id) REFERENCES articles(article_id)
                    )
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS source_checks (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        source_name TEXT,
                        source_url TEXT,
                        trust_score REAL,
                        is_verified INTEGER,
                        verification_notes TEXT,
                        created_at TEXT DEFAULT CURRENT_TIMESTAMP
                    )
                    """
                )
                conn.commit()
        except sqlite3.Error as exc:
            self.logger.exception("Failed to create database tables: %s", exc)
            raise

    def save_article(self, article: dict[str, Any]) -> str:
        """Insert or update an article record and return the article ID."""
        article_id = str(
            article.get("article_id")
            or article.get("id")
            or article.get("title", "") + "|" + str(len(article.get("content", "")))
        )
        metadata = json.dumps(article.get("metadata", {}), ensure_ascii=False)

        try:
            with self._connect() as conn:
                conn.execute(
                    """
                    INSERT INTO articles (article_id, title, content, source_name, source_url, published_at, language, metadata)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(article_id) DO UPDATE SET
                        title=excluded.title,
                        content=excluded.content,
                        source_name=excluded.source_name,
                        source_url=excluded.source_url,
                        published_at=excluded.published_at,
                        language=excluded.language,
                        metadata=excluded.metadata
                    """,
                    (
                        article_id,
                        article.get("title", ""),
                        article.get("content", ""),
                        article.get("source_name", "unknown"),
                        article.get("source_url", ""),
                        article.get("published_at"),
                        article.get("language", "en"),
                        metadata,
                    ),
                )
                conn.commit()
            return article_id
        except sqlite3.Error as exc:
            self.logger.exception("Failed to save article: %s", exc)
            raise

    def save_prediction(self, prediction: dict[str, Any]) -> int:
        """Save a prediction result and return its generated record ID."""
        try:
            with self._connect() as conn:
                cursor = conn.execute(
                    """
                    INSERT INTO predictions (
                        article_id, label, confidence, probability_fake, probability_real,
                        model_name, credibility_score, sentiment_score, bias_score, explanation
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        prediction.get("article_id"),
                        prediction.get("label"),
                        prediction.get("confidence"),
                        prediction.get("probability_fake"),
                        prediction.get("probability_real"),
                        prediction.get("model_name"),
                        prediction.get("credibility_score"),
                        prediction.get("sentiment_score"),
                        prediction.get("bias_score"),
                        json.dumps(prediction.get("explanation", {}), ensure_ascii=False),
                    ),
                )
                conn.commit()
                return int(cursor.lastrowid)
        except sqlite3.Error as exc:
            self.logger.exception("Failed to save prediction: %s", exc)
            raise

    def save_source_check(self, verification: dict[str, Any]) -> int:
        """Save the source verification result."""
        try:
            with self._connect() as conn:
                cursor = conn.execute(
                    """
                    INSERT INTO source_checks (source_name, source_url, trust_score, is_verified, verification_notes)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        verification.get("source_name"),
                        verification.get("url"),
                        verification.get("trust_score"),
                        int(bool(verification.get("is_verified"))),
                        json.dumps(verification.get("verification_notes", []), ensure_ascii=False),
                    ),
                )
                conn.commit()
                return int(cursor.lastrowid)
        except sqlite3.Error as exc:
            self.logger.exception("Failed to save source verification: %s", exc)
            raise

    def fetch_history(self, limit: int | None = None, offset: int = 0) -> list[dict[str, Any]]:
        """Fetch prediction history with optional pagination."""
        query = "SELECT * FROM predictions ORDER BY id DESC"
        params: tuple[Any, ...] = ()
        if limit is not None:
            query += " LIMIT ? OFFSET ?"
            params = (limit, offset)

        try:
            with self._connect() as conn:
                rows = conn.execute(query, params).fetchall()
        except sqlite3.Error as exc:
            self.logger.exception("Failed to fetch history: %s", exc)
            raise

        records: list[dict[str, Any]] = []
        for row in rows:
            records.append({key: row[key] for key in row.keys()})
        return records

    def fetch_articles(self) -> list[dict[str, Any]]:
        """Fetch all stored article records."""
        try:
            with self._connect() as conn:
                rows = conn.execute("SELECT * FROM articles ORDER BY id DESC").fetchall()
        except sqlite3.Error as exc:
            self.logger.exception("Failed to fetch articles: %s", exc)
            raise
        return [{key: row[key] for key in row.keys()} for row in rows]

    def delete_record(self, table_name: str, record_id: int) -> None:
        """Delete a record from a given table."""
        allowed = {"articles", "predictions", "source_checks"}
        if table_name not in allowed:
            raise ValueError(f"Unsupported table: {table_name}")

        try:
            with self._connect() as conn:
                conn.execute(f"DELETE FROM {table_name} WHERE id = ?", (record_id,))
                conn.commit()
        except sqlite3.Error as exc:
            self.logger.exception("Failed to delete record from %s: %s", table_name, exc)
            raise

    def export_data(self, output_path: str | Path, format: str = "json") -> Path:
        """Export all predictions to JSON or CSV."""
        output = Path(output_path)
        output.parent.mkdir(parents=True, exist_ok=True)

        history = self.fetch_history()
        if format.lower() == "json":
            output.write_text(json.dumps(history, ensure_ascii=False, indent=2), encoding="utf-8")
        elif format.lower() == "csv":
            with output.open("w", newline="", encoding="utf-8") as csv_file:
                fieldnames = (
                    list(history[0].keys())
                    if history
                    else [
                        "id",
                        "article_id",
                        "label",
                        "confidence",
                        "probability_fake",
                        "probability_real",
                        "model_name",
                        "credibility_score",
                        "sentiment_score",
                        "bias_score",
                        "explanation",
                        "created_at",
                    ]
                )
                writer = csv.DictWriter(csv_file, fieldnames=fieldnames)
                writer.writeheader()
                for record in history:
                    writer.writerow(record)
        else:
            raise ValueError("Unsupported export format. Use 'json' or 'csv'.")

        return output
