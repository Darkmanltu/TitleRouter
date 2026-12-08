from __future__ import annotations

import sqlite3
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


class ReviewStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    def initialize(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.path, timeout=5) as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS reviews (
                    review_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    predicted_label TEXT NOT NULL,
                    confidence REAL NOT NULL,
                    review_threshold REAL NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending',
                    corrected_label TEXT,
                    created_at TEXT NOT NULL,
                    completed_at TEXT
                )
                """
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS reviews_status_idx ON reviews(status)"
            )

    def enqueue(
        self,
        title: str,
        predicted_label: str,
        confidence: float,
        review_threshold: float,
    ) -> str:
        review_id = str(uuid.uuid4())
        created_at = datetime.now(UTC).isoformat()
        with sqlite3.connect(self.path, timeout=5) as connection:
            connection.execute(
                """
                INSERT INTO reviews (
                    review_id, title, predicted_label, confidence,
                    review_threshold, created_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    review_id,
                    title,
                    predicted_label,
                    confidence,
                    review_threshold,
                    created_at,
                ),
            )
        return review_id

    def pending(self) -> list[dict[str, Any]]:
        with sqlite3.connect(self.path, timeout=5) as connection:
            connection.row_factory = sqlite3.Row
            rows = connection.execute(
                """
                SELECT review_id, title, predicted_label, confidence,
                       review_threshold, created_at
                FROM reviews
                WHERE status = 'pending'
                ORDER BY created_at, review_id
                """
            ).fetchall()
        return [dict(row) for row in rows]

    def correct(self, review_id: str, corrected_label: str) -> str:
        with sqlite3.connect(self.path, timeout=5) as connection:
            row = connection.execute(
                "SELECT status FROM reviews WHERE review_id = ?", (review_id,)
            ).fetchone()
            if row is None:
                return "not_found"
            if row[0] != "pending":
                return "already_reviewed"
            completed_at = datetime.now(UTC).isoformat()
            updated = connection.execute(
                """
                UPDATE reviews
                SET status = 'completed', corrected_label = ?, completed_at = ?
                WHERE review_id = ? AND status = 'pending'
                """,
                (corrected_label, completed_at, review_id),
            )
            if updated.rowcount == 0:
                return "already_reviewed"
        return "completed"
