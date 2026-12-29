"""Persistent knowledge store with provenance and confidence metadata."""

from __future__ import annotations

import sqlite3
import time
import uuid
from pathlib import Path
from typing import Any

from ..core import DebugLogger, EventBus

_DDL = """
CREATE TABLE IF NOT EXISTS knowledge_items (
    id TEXT PRIMARY KEY,
    topic TEXT NOT NULL,
    concept TEXT NOT NULL,
    summary TEXT NOT NULL,
    source TEXT NOT NULL,
    confidence REAL NOT NULL,
    learned_at REAL NOT NULL,
    version TEXT NOT NULL,
    provenance TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_knowledge_topic ON knowledge_items (topic, learned_at DESC);
CREATE TABLE IF NOT EXISTS knowledge_links (
    id TEXT PRIMARY KEY,
    from_topic TEXT NOT NULL,
    to_topic TEXT NOT NULL,
    relation TEXT NOT NULL,
    confidence REAL NOT NULL,
    learned_at REAL NOT NULL
);
"""


class KnowledgeEngine:
    """Stores acquired knowledge distinctly from model-implied knowledge."""

    def __init__(self, database: Path, bus: EventBus) -> None:
        self.database = Path(database)
        self.database.parent.mkdir(parents=True, exist_ok=True)
        self.bus = bus
        self.log = DebugLogger("knowledge")
        self.conn = sqlite3.connect(str(self.database), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(_DDL)
        self.conn.commit()
        self.log.started(database=str(self.database))
        self.bus.publish("knowledge.started", {"database": str(self.database)}, source="knowledge")

    def store_concept(
        self,
        *,
        topic: str,
        concept: str,
        summary: str,
        source: str,
        confidence: float,
        provenance: str,
        version: str = "v1",
    ) -> str:
        item_id = uuid.uuid4().hex
        learned_at = time.time()
        self.conn.execute(
            """
            INSERT INTO knowledge_items (id, topic, concept, summary, source, confidence, learned_at, version, provenance)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (item_id, topic, concept, summary, source, confidence, learned_at, version, provenance),
        )
        self.conn.commit()
        payload = {
            "id": item_id,
            "topic": topic,
            "concept": concept,
            "source": source,
            "confidence": confidence,
            "provenance": provenance,
            "learned_at": learned_at,
            "version": version,
        }
        self.bus.publish("knowledge.concept.stored", payload, source="knowledge")
        self.log.response(topic=topic, concept=concept, confidence=confidence)
        return item_id

    def link_topics(self, *, from_topic: str, to_topic: str, relation: str, confidence: float) -> str:
        link_id = uuid.uuid4().hex
        learned_at = time.time()
        self.conn.execute(
            """
            INSERT INTO knowledge_links (id, from_topic, to_topic, relation, confidence, learned_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (link_id, from_topic, to_topic, relation, confidence, learned_at),
        )
        self.conn.commit()
        payload = {
            "id": link_id,
            "from_topic": from_topic,
            "to_topic": to_topic,
            "relation": relation,
            "confidence": confidence,
            "learned_at": learned_at,
        }
        self.bus.publish("knowledge.link.stored", payload, source="knowledge")
        self.log.response(link=relation, from_topic=from_topic, to_topic=to_topic)
        return link_id

    def search_topic(self, topic: str, limit: int = 25) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            """
            SELECT id, topic, concept, summary, source, confidence, learned_at, version, provenance
            FROM knowledge_items
            WHERE topic = ?
            ORDER BY learned_at DESC
            LIMIT ?
            """,
            (topic, limit),
        ).fetchall()
        return [dict(row) for row in rows]

    def close(self) -> None:
        self.conn.close()


__all__ = ["KnowledgeEngine"]
