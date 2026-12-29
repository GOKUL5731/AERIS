from __future__ import annotations

import json
import sqlite3
import time
import uuid
from pathlib import Path
from typing import Any


ALLOWED_STATES = {"RESEARCHING", "BLOCKED", "READY", "COMPLETED"}


class ResearchStore:
    """Local, provenance-first research task ledger.

    This deliberately stores source metadata and summaries, not downloaded
    pages or screenshots.  Web content remains untrusted until an owner or a
    capability-specific verifier reviews it.
    """

    def __init__(self, database: Path) -> None:
        database.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(database, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._db.execute("""CREATE TABLE IF NOT EXISTS research_goals(
            id TEXT PRIMARY KEY, question TEXT NOT NULL, state TEXT NOT NULL,
            required_capability TEXT NOT NULL, owner_approved INTEGER NOT NULL,
            sources TEXT NOT NULL, result TEXT NOT NULL, created_at REAL NOT NULL,
            updated_at REAL NOT NULL
        )""")
        self._db.commit()

    def close(self):
        self._db.close()

    def create(self, question: str, *, required_capability: str = "", owner_approved: bool = False) -> dict[str, Any]:
        now = time.time()
        goal_id = f"research_{uuid.uuid4().hex[:16]}"
        state = "RESEARCHING" if owner_approved else "BLOCKED"
        self._db.execute(
            "INSERT INTO research_goals VALUES(?,?,?,?,?,?,?,?,?)",
            (goal_id, question.strip(), state, required_capability.strip(), int(owner_approved), "[]", "", now, now),
        )
        self._db.commit()
        return self.get(goal_id) or {"id": goal_id, "state": state}

    def add_source(self, goal_id: str, source: dict[str, Any]) -> dict[str, Any]:
        row = self._db.execute("SELECT sources FROM research_goals WHERE id=?", (goal_id,)).fetchone()
        if not row:
            return {"ok": False, "error": "research_goal_not_found"}
        url = str(source.get("url") or "").strip()
        if not url.startswith(("https://", "http://")):
            return {"ok": False, "error": "trusted_source_url_required"}
        sources = json.loads(row["sources"])
        sources.append({"url": url, "title": str(source.get("title") or ""),
                        "license": str(source.get("license") or "UNREVIEWED"),
                        "reviewed": bool(source.get("reviewed", False)), "untrusted": True})
        if source.get("excerpt"):
            sources[-1]["excerpt"] = str(source["excerpt"])[:1700]
        now = time.time()
        self._db.execute("UPDATE research_goals SET sources=?, updated_at=? WHERE id=?", (json.dumps(sources), now, goal_id))
        self._db.commit()
        return {"ok": True, "goal": self.get(goal_id)}

    def complete(self, goal_id: str, result: str, *, state: str = "COMPLETED") -> dict[str, Any]:
        state = state.upper()
        if state not in ALLOWED_STATES:
            return {"ok": False, "error": "invalid_research_state"}
        self._db.execute("UPDATE research_goals SET state=?, result=?, updated_at=? WHERE id=?", (state, result, time.time(), goal_id))
        self._db.commit()
        return {"ok": self.get(goal_id) is not None, "goal": self.get(goal_id)}

    def get(self, goal_id: str) -> dict[str, Any] | None:
        row = self._db.execute("SELECT * FROM research_goals WHERE id=?", (goal_id,)).fetchone()
        return self._row(row) if row else None

    def list(self, limit: int = 100) -> list[dict[str, Any]]:
        rows = self._db.execute("SELECT * FROM research_goals ORDER BY updated_at DESC LIMIT ?", (max(1, min(limit, 500)),)).fetchall()
        return [self._row(row) for row in rows]

    @staticmethod
    def _row(row: sqlite3.Row) -> dict[str, Any]:
        return {"id": row["id"], "question": row["question"], "state": row["state"],
                "required_capability": row["required_capability"], "owner_approved": bool(row["owner_approved"]),
                "sources": json.loads(row["sources"]), "result": row["result"],
                "created_at": row["created_at"], "updated_at": row["updated_at"]}
