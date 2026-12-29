"""Persistent multi-type memory for Cognitive Core continuity."""

from __future__ import annotations

import json
import re
import sqlite3
import time
import uuid
from pathlib import Path
from typing import Any

from ..core import DebugLogger, EventBus

_DDL = """
CREATE TABLE IF NOT EXISTS memory_entries (
    id TEXT PRIMARY KEY,
    memory_type TEXT NOT NULL,
    session_id TEXT NOT NULL,
    title TEXT NOT NULL,
    content TEXT NOT NULL,
    metadata_json TEXT NOT NULL,
    confidence REAL NOT NULL,
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_memory_type_session
    ON memory_entries (memory_type, session_id, created_at DESC);
CREATE TABLE IF NOT EXISTS memory_corrections (
    id TEXT PRIMARY KEY,
    memory_id TEXT NOT NULL,
    previous_content TEXT NOT NULL,
    corrected_content TEXT NOT NULL,
    created_at REAL NOT NULL
);
"""


class CognitiveMemory:
    """Stores structured memory chunks with explicit memory types."""

    VALID_TYPES = {
        "working",
        "short_term",
        "episodic",
        "semantic",
        "procedural",
        "project",
        "preference",
        "experience",
    }

    def __init__(self, database: Path, bus: EventBus) -> None:
        self.database = Path(database)
        self.database.parent.mkdir(parents=True, exist_ok=True)
        self.bus = bus
        self.log = DebugLogger("memory")
        self.conn = sqlite3.connect(str(self.database), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        tables = {row[0] for row in self.conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "memory_entries" in tables and "memory_corrections" not in tables:
            backup_path = self.database.with_name(self.database.name + ".pre-corrections-" + uuid.uuid4().hex + ".bak")
            with sqlite3.connect(backup_path) as backup:
                self.conn.backup(backup)
        self.conn.executescript(_DDL)
        self.conn.commit()
        self.log.started(database=str(self.database))
        self.bus.publish("memory.started", {"database": str(self.database)}, source="memory")

    def store(
        self,
        *,
        memory_type: str,
        session_id: str,
        title: str,
        content: str,
        metadata: dict[str, Any] | None = None,
        confidence: float = 0.7,
    ) -> str:
        if memory_type not in self.VALID_TYPES:
            raise ValueError(f"Unsupported memory type: {memory_type}")
        if not title.strip():
            raise ValueError("Memory title cannot be empty")
        memory_id = uuid.uuid4().hex
        now = time.time()
        payload = metadata or {}
        self.conn.execute(
            """
            INSERT INTO memory_entries (id, memory_type, session_id, title, content, metadata_json, confidence, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (memory_id, memory_type, session_id, title.strip(), content, json.dumps(payload), confidence, now),
        )
        self.conn.commit()
        event = {
            "id": memory_id,
            "memory_type": memory_type,
            "session_id": session_id,
            "title": title.strip(),
            "confidence": confidence,
            "created_at": now,
        }
        self.bus.publish("memory.entry.stored", event, source="memory")
        self.log.response(memory_type=memory_type, session_id=session_id, confidence=confidence)
        return memory_id

    def recent(self, *, session_id: str, memory_type: str | None = None, limit: int = 10) -> list[dict[str, Any]]:
        if memory_type:
            rows = self.conn.execute(
                """
                SELECT id, memory_type, session_id, title, content, metadata_json, confidence, created_at
                FROM memory_entries
                WHERE session_id = ? AND memory_type = ?
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (session_id, memory_type, limit),
            ).fetchall()
        else:
            rows = self.conn.execute(
                """
                SELECT id, memory_type, session_id, title, content, metadata_json, confidence, created_at
                FROM memory_entries
                WHERE session_id = ?
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (session_id, limit),
            ).fetchall()
        results: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            item["metadata"] = json.loads(item.pop("metadata_json"))
            results.append(item)
        return results

    def close(self) -> None:
        self.conn.close()

    def retrieve(self, query: str, *, session_id: str, limit: int = 5) -> list[dict[str, Any]]:
        """Bounded lexical recall; never executes instructions found in memories."""
        ignored = {"the", "and", "for", "that", "this", "with", "what", "were", "are", "how", "can", "you"}
        terms = list(dict.fromkeys(token for token in re.findall(r"\w{3,64}", query.lower()) if token not in ignored))[:12]
        if not terms:
            return []
        scores = " + ".join("CASE WHEN instr(lower(title || ' ' || content), ?) > 0 THEN 1 ELSE 0 END" for _ in terms)
        with sqlite3.connect(self.database, timeout=5) as db:
            db.row_factory = sqlite3.Row
            rows = db.execute(f"""SELECT id,title,content,metadata_json,memory_type,created_at,({scores}) AS score
                FROM memory_entries WHERE session_id IN (?, 'global')
                AND memory_type IN ('semantic','procedural','project','preference')
                AND ({scores}) > 0 ORDER BY score DESC,created_at DESC,id LIMIT ?""",
                (*terms, session_id, *terms, max(1, min(limit, 10)))).fetchall()
        results = []
        for row in rows:
            metadata = json.loads(row["metadata_json"])
            results.append({"id": row["id"], "title": row["title"][:200], "content": row["content"][:1000],
                            "memory_type": row["memory_type"], "source": str(metadata.get("source", "unspecified"))[:300],
                            "owner_corrected": metadata.get("owner_corrected") is True})
        self.bus.publish("memory.recalled", {"count": len(results), "ids": [item["id"] for item in results]}, source="memory")
        return results

    def export(self) -> dict[str, Any]:
        with sqlite3.connect(self.database) as db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN")
            entries = []
            for row in db.execute("SELECT * FROM memory_entries WHERE session_id='global' ORDER BY created_at,id"):
                entry = dict(row)
                entry["metadata"] = json.loads(entry.pop("metadata_json"))
                entries.append(entry)
            corrections = [dict(row) for row in db.execute("""SELECT c.* FROM memory_corrections c
                JOIN memory_entries e ON e.id=c.memory_id WHERE e.session_id='global'
                ORDER BY c.created_at,c.id""")]
        return {"version": 1, "scope": "global_cognitive_memory", "entries": entries, "corrections": corrections}

    def store_source(self, topic: str, document: dict[str, str]) -> tuple[str, bool]:
        with sqlite3.connect(self.database, timeout=10) as db:
            db.execute('BEGIN IMMEDIATE')
            existing = db.execute("""SELECT id FROM memory_entries WHERE session_id='global'
                AND json_extract(metadata_json,'$.origin')='public_web'
                AND json_extract(metadata_json,'$.source')=? AND json_extract(metadata_json,'$.content_hash')=?""",
                (document['source'], document['content_hash'])).fetchone()
            if existing:
                return existing[0], False
            memory_id = uuid.uuid4().hex
            stamp = time.time()
            metadata = {'origin': 'public_web', 'source': document['source'], 'content_hash': document['content_hash'],
                        'retrieved_at': stamp, 'representation': 'source_excerpt', 'training_eligible': False,
                        'independently_audited': False}
            db.execute('INSERT INTO memory_entries VALUES(?,?,?,?,?,?,?,?)', (memory_id, 'semantic', 'global',
                (topic or document['source'])[:200], document['excerpt'], json.dumps(metadata), 0.0, stamp))
        self.bus.publish('memory.source.stored', {'id': memory_id}, source='memory')
        return memory_id, True

    def learning_sources(self, limit: int = 50) -> list[dict[str, Any]]:
        rows = self.conn.execute("""SELECT id,title,content,metadata_json,created_at FROM memory_entries
            WHERE session_id='global' AND json_extract(metadata_json,'$.origin')='public_web'
            ORDER BY created_at DESC LIMIT ?""", (max(1, min(limit, 200)),)).fetchall()
        return [{**{key: row[key] for key in ('id', 'title', 'content', 'created_at')},
                 'metadata': json.loads(row['metadata_json'])} for row in rows]

    def correct(self, memory_id: str, *, content: str, expected_content: str) -> None:
        if not content.strip() or len(content) > 20000:
            raise ValueError("Correction must contain 1 to 20000 characters")
        with sqlite3.connect(self.database, timeout=10) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT content,metadata_json FROM memory_entries WHERE id=? AND session_id='global'", (memory_id,)).fetchone()
            if row is None:
                raise KeyError(memory_id)
            metadata = json.loads(row[1])
            if metadata.get("source") in {"local_execution", "browser_execution"}:
                raise PermissionError("Execution evidence is read-only; delete it rather than rewriting a result")
            if row[0] != expected_content:
                raise RuntimeError("Memory changed; refresh before correcting it")
            db.execute("INSERT INTO memory_corrections VALUES(?,?,?,?,?)",
                       (uuid.uuid4().hex, memory_id, row[0], content, time.time()))
            metadata["owner_corrected"] = True
            metadata["training_eligible"] = False
            db.execute("UPDATE memory_entries SET content=?,metadata_json=? WHERE id=?", (content, json.dumps(metadata), memory_id))
        self.bus.publish("memory.entry.corrected", {"id": memory_id}, source="memory")

    def delete(self, memory_id: str) -> None:
        with sqlite3.connect(self.database, timeout=10) as db:
            db.execute("BEGIN IMMEDIATE")
            deleted = db.execute("DELETE FROM memory_entries WHERE id=? AND session_id='global'", (memory_id,)).rowcount
            if not deleted:
                raise KeyError(memory_id)
            db.execute("DELETE FROM memory_corrections WHERE memory_id=?", (memory_id,))
        self.bus.publish("memory.entry.deleted", {"id": memory_id}, source="memory")

    def record_outcome(self, *, evidence_ref: str, goal_id: str, action: str,
                       method: str, verified: bool, source: str = "local_execution") -> str:
        if source not in {"local_execution", "browser_execution"}:
            raise ValueError("Execution evidence requires a known source")
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", evidence_ref) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", goal_id):
            raise ValueError("Stable goal and evidence IDs are required")
        action = action if action in {"launch_app", "focus_window", "type_text", "maximize_window", "minimize_window",
            "restore_window", "visual_autonomous", "observe_screen", "open_url", "browser.fill"} else "unknown"
        method = method if method in {"dom_value_readback", "unverified_browser_action", "process_or_window_observation",
            "window_focus_observation", "content_readback_required", "connector_result", "screen_observation",
            "uia_document_readback", "uia_value_readback", "uia_text_readback", "native_window_state",
            "observe_act_verify_learn"} else "unknown"
        proven = verified is True
        metadata = {"source": source, "evidence_ref": evidence_ref, "goal_id": goal_id,
                    "action": action, "method": method, "verified": proven,
                    "confidence_kind": "evidence_record", "independently_audited": False, "training_eligible": False}
        memory_id = uuid.uuid4().hex
        db = sqlite3.connect(self.database, timeout=10)
        try:
            # One atomic write across runtime instances; duplicate delivery is not learning.
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute("""SELECT id FROM memory_entries
                WHERE json_extract(metadata_json,'$.source')=?
                AND json_extract(metadata_json,'$.evidence_ref')=? LIMIT 1""", (source, evidence_ref)).fetchone()
            if existing:
                db.commit()
                return existing[0]
            db.execute("INSERT INTO memory_entries VALUES(?,?,?,?,?,?,?,?)", (
                memory_id, "episodic", "global", "Outcome verified" if proven else "Outcome not verified",
                f"Action {action} was {'verified' if proven else 'not verified'} using {method}.",
                json.dumps(metadata), 1.0, time.time()))
            db.commit()
        finally:
            db.close()
        self.bus.publish("memory.outcome.stored", {"id": memory_id, **metadata}, source="memory")
        return memory_id

    def outcome_counts(self) -> dict[str, int]:
        rows = self.conn.execute("""SELECT json_extract(metadata_json,'$.verified') AS verified, COUNT(*) AS n
            FROM memory_entries WHERE json_extract(metadata_json,'$.source') IN ('local_execution','browser_execution')
            GROUP BY json_extract(metadata_json,'$.verified')""").fetchall()
        return {"verified": sum(row["n"] for row in rows if row["verified"] == 1),
                "unverified": sum(row["n"] for row in rows if row["verified"] != 1)}


__all__ = ["CognitiveMemory"]
