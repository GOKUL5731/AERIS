from __future__ import annotations

import json
import re
import sqlite3
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


SECRET_KEYS = {"password", "passcode", "pin", "token", "secret", "api_key", "apikey", "authorization"}
SECRET_TEXT = re.compile(r"(?i)\b(password|token|secret|api[_-]?key|authorization)\b\s*[:=]\s*\S+")
ALLOWED_CATEGORIES = {"SUCCESS", "FAILURE", "RECOVERED", "USER_CORRECTION", "DEMONSTRATION", "AMBIGUOUS"}


@dataclass(slots=True)
class ExperienceEpisode:
    goal: str
    category: str
    state_before: dict[str, Any]
    action: dict[str, Any]
    expected_result: str
    observed_result: dict[str, Any]
    verification: dict[str, Any]
    reward: float
    state_after: dict[str, Any] | None = None
    error_type: str = ""
    recovery_action: dict[str, Any] | None = None
    quality: str = "VERIFIED"
    metadata: dict[str, Any] | None = None


class ExperienceStore:
    """Durable, sanitized action-learning memory for verified computer episodes."""

    def __init__(self, database: Path) -> None:
        database.parent.mkdir(parents=True, exist_ok=True)
        self.database = database
        self._db = sqlite3.connect(database, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._db.execute(
            """CREATE TABLE IF NOT EXISTS experience_episodes(
            id INTEGER PRIMARY KEY,
            goal TEXT NOT NULL,
            category TEXT NOT NULL,
            state_before TEXT NOT NULL,
            action TEXT NOT NULL,
            expected_result TEXT NOT NULL,
            observed_result TEXT NOT NULL,
            verification TEXT NOT NULL,
            reward REAL NOT NULL,
            state_after TEXT NOT NULL,
            error_type TEXT NOT NULL,
            recovery_action TEXT NOT NULL,
            quality TEXT NOT NULL,
            metadata TEXT NOT NULL,
            created_at REAL NOT NULL
        )"""
        )
        self._db.commit()

    def close(self) -> None:
        self._db.close()

    def record(self, episode: ExperienceEpisode | dict[str, Any]) -> dict[str, Any]:
        payload = episode if isinstance(episode, dict) else asdict(episode)
        category = str(payload.get("category") or "AMBIGUOUS").upper()
        if category not in ALLOWED_CATEGORIES:
            category = "AMBIGUOUS"
        quality = str(payload.get("quality") or "UNVERIFIED").upper()
        verification = self._sanitize(payload.get("verification") or {})
        now = time.time()
        cur = self._db.execute(
            """INSERT INTO experience_episodes(
            goal, category, state_before, action, expected_result, observed_result, verification,
            reward, state_after, error_type, recovery_action, quality, metadata, created_at
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                self._sanitize_text(payload.get("goal") or ""),
                category,
                json.dumps(self._sanitize(payload.get("state_before") or {}), sort_keys=True),
                json.dumps(self._sanitize(payload.get("action") or {}), sort_keys=True),
                self._sanitize_text(payload.get("expected_result") or ""),
                json.dumps(self._sanitize(payload.get("observed_result") or {}), sort_keys=True),
                json.dumps(verification, sort_keys=True),
                float(payload.get("reward") or 0.0),
                json.dumps(self._sanitize(payload.get("state_after") or {}), sort_keys=True),
                self._sanitize_text(payload.get("error_type") or ""),
                json.dumps(self._sanitize(payload.get("recovery_action") or {}), sort_keys=True),
                quality,
                json.dumps(self._sanitize(payload.get("metadata") or {}), sort_keys=True),
                now,
            ),
        )
        self._db.commit()
        stored = self.get(int(cur.lastrowid))
        return {"ok": True, "episode": stored, "sanitized": True}

    def get(self, episode_id: int) -> dict[str, Any] | None:
        row = self._db.execute("SELECT * FROM experience_episodes WHERE id=?", (episode_id,)).fetchone()
        return self._row(row) if row else None

    def list(self, *, category: str = "", quality: str = "", limit: int = 50) -> list[dict[str, Any]]:
        clauses: list[str] = []
        values: list[Any] = []
        if category:
            clauses.append("category=?")
            values.append(category.upper())
        if quality:
            clauses.append("quality=?")
            values.append(quality.upper())
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        values.append(max(1, min(int(limit or 50), 200)))
        rows = self._db.execute(
            f"SELECT * FROM experience_episodes {where} ORDER BY created_at DESC LIMIT ?",
            values,
        ).fetchall()
        return [self._row(row) for row in rows]

    def status(self) -> dict[str, Any]:
        by_category = self._db.execute("SELECT category, COUNT(*) count FROM experience_episodes GROUP BY category").fetchall()
        by_quality = self._db.execute("SELECT quality, COUNT(*) count FROM experience_episodes GROUP BY quality").fetchall()
        return {
            "database": str(self.database),
            "categories": {row["category"]: row["count"] for row in by_category},
            "qualities": {row["quality"]: row["count"] for row in by_quality},
        }

    def _sanitize(self, value: Any) -> Any:
        if isinstance(value, dict):
            cleaned = {}
            for key, item in value.items():
                text_key = str(key)
                cleaned[text_key] = "[REDACTED]" if text_key.lower() in SECRET_KEYS else self._sanitize(item)
            return cleaned
        if isinstance(value, list):
            return [self._sanitize(item) for item in value]
        if isinstance(value, str):
            return self._sanitize_text(value)
        return value

    @staticmethod
    def _sanitize_text(value: Any) -> str:
        return SECRET_TEXT.sub(lambda match: f"{match.group(1)}=[REDACTED]", str(value))

    @staticmethod
    def _row(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "goal": row["goal"],
            "category": row["category"],
            "state_before": json.loads(row["state_before"]),
            "action": json.loads(row["action"]),
            "expected_result": row["expected_result"],
            "observed_result": json.loads(row["observed_result"]),
            "verification": json.loads(row["verification"]),
            "reward": row["reward"],
            "state_after": json.loads(row["state_after"]),
            "error_type": row["error_type"],
            "recovery_action": json.loads(row["recovery_action"]),
            "quality": row["quality"],
            "metadata": json.loads(row["metadata"]),
            "created_at": row["created_at"],
        }
