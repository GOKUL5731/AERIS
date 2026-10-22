"""
conversation.py
---------------
Conversation Memory module for the Jarvis / Nexora-OS project.

Persists dialogue turns to a local SQLite database and exposes helpers
for retrieving session history, building LLM-ready context strings, and
publishing lifecycle events to the shared EventBus.
"""

from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path
from typing import Any

from ..core.event_bus import EventBus

# ---------------------------------------------------------------------------
# Schema
# ---------------------------------------------------------------------------
_DDL = """
CREATE TABLE IF NOT EXISTS turns (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id  TEXT    NOT NULL,
    role        TEXT    NOT NULL,
    content     TEXT    NOT NULL,
    language    TEXT    NOT NULL DEFAULT 'en',
    timestamp   REAL    NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_turns_session
    ON turns (session_id, timestamp);
"""

# Role labels used when building human-readable context strings
_ROLE_LABELS: dict[str, str] = {
    "user": "User",
    "assistant": "Jarvis",
    "system": "System",
}


class ConversationMemory:
    """
    Manages per-session conversation history backed by a SQLite database.

    Parameters
    ----------
    database:
        Filesystem path to the SQLite file.  The file (and any parent
        directories) is created automatically if it does not exist.
    bus:
        Shared :class:`EventBus` instance.  Events are published after
        every mutating operation so other subsystems can react in real time.
    max_turns:
        Soft cap on the number of turns kept **per session**.  After each
        :meth:`add_turn` call the oldest surplus turns are pruned.
        Defaults to ``200``.
    """

    # ------------------------------------------------------------------
    # Construction
    # ------------------------------------------------------------------

    def __init__(
        self,
        database: Path,
        bus: EventBus,
        max_turns: int = 200,
    ) -> None:
        self._database = Path(database)
        self._bus = bus
        self._max_turns = max_turns

        # Ensure parent directories exist
        self._database.parent.mkdir(parents=True, exist_ok=True)

        # Single persistent connection (safe for single-threaded use;
        # check_same_thread=False allows use from an async executor thread)
        self._conn = sqlite3.connect(
            str(self._database),
            check_same_thread=False,
        )
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(_DDL)
        self._conn.commit()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def add_turn(
        self,
        session_id: str,
        role: str,
        content: str,
        language: str = "en",
    ) -> int:
        """
        Insert a new dialogue turn and return its auto-assigned row *id*.

        After the insert the session is pruned to :attr:`max_turns` turns
        (oldest removed first) and a ``conversation.turn`` event is
        published on the bus.

        Parameters
        ----------
        session_id:
            Opaque string that groups turns into a logical conversation.
        role:
            Speaker role – typically ``"user"``, ``"assistant"``, or
            ``"system"``.
        content:
            The raw text of the turn.
        language:
            BCP-47 language code, e.g. ``"en"``, ``"fr"``.

        Returns
        -------
        int
            The ``id`` of the newly inserted row.
        """
        ts = time.time()

        cursor = self._conn.execute(
            """
            INSERT INTO turns (session_id, role, content, language, timestamp)
            VALUES (?, ?, ?, ?, ?)
            """,
            (session_id, role, content, language, ts),
        )
        turn_id: int = cursor.lastrowid  # type: ignore[assignment]
        self._conn.commit()

        # Prune excess turns for this session
        self._prune_session(session_id)

        # Notify subscribers
        self._bus.publish(
            "conversation.turn",
            {
                "id": turn_id,
                "session_id": session_id,
                "role": role,
                "content": content,
                "language": language,
                "timestamp": ts,
            },
        )

        return turn_id

    def get_session(
        self,
        session_id: str,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        """
        Return up to *limit* turns for *session_id*, ordered oldest-first.

        Parameters
        ----------
        session_id:
            Target conversation session.
        limit:
            Maximum number of rows to return.  Pass ``0`` or a negative
            value to retrieve all turns without a cap.

        Returns
        -------
        list[dict]
            Each dict contains keys: ``id``, ``session_id``, ``role``,
            ``content``, ``language``, ``timestamp``.
        """
        if limit and limit > 0:
            rows = self._conn.execute(
                """
                SELECT id, session_id, role, content, language, timestamp
                FROM turns
                WHERE session_id = ?
                ORDER BY timestamp ASC, id ASC
                LIMIT ?
                """,
                (session_id, limit),
            ).fetchall()
        else:
            rows = self._conn.execute(
                """
                SELECT id, session_id, role, content, language, timestamp
                FROM turns
                WHERE session_id = ?
                ORDER BY timestamp ASC, id ASC
                """,
                (session_id,),
            ).fetchall()

        return [dict(row) for row in rows]

    def get_recent(
        self,
        session_id: str,
        n: int = 6,
    ) -> list[dict[str, Any]]:
        """
        Return the *n* most-recent turns for *session_id*, oldest-first.

        Parameters
        ----------
        session_id:
            Target conversation session.
        n:
            Number of turns to retrieve.

        Returns
        -------
        list[dict]
            Ordered chronologically (oldest turn first).
        """
        rows = self._conn.execute(
            """
            SELECT id, session_id, role, content, language, timestamp
            FROM (
                SELECT id, session_id, role, content, language, timestamp
                FROM turns
                WHERE session_id = ?
                ORDER BY timestamp DESC, id DESC
                LIMIT ?
            )
            ORDER BY timestamp ASC, id ASC
            """,
            (session_id, n),
        ).fetchall()

        return [dict(row) for row in rows]

    def build_context_string(
        self,
        session_id: str,
        n: int = 6,
    ) -> str:
        """
        Build a human-readable, newline-separated context block from the
        last *n* turns.

        Each line is formatted as ``"<Label>: <content>"`` where *Label* is
        derived from the role (``User``, ``Jarvis``, or ``System``).
        Unknown roles are title-cased verbatim.

        Example output::

            User: What is the weather today?
            Jarvis: It is sunny with a high of 28 °C.

        Parameters
        ----------
        session_id:
            Target conversation session.
        n:
            Number of recent turns to include.

        Returns
        -------
        str
            Formatted context string, or an empty string when the session
            has no history.
        """
        turns = self.get_recent(session_id, n=n)
        if not turns:
            return ""

        lines: list[str] = []
        for turn in turns:
            role = turn["role"]
            label = _ROLE_LABELS.get(role, role.title())
            lines.append(f"{label}: {turn['content']}")

        return "\n".join(lines) + "\n"

    def clear_session(self, session_id: str) -> int:
        """
        Delete all turns belonging to *session_id*.

        A ``conversation.cleared`` event is published after the deletion.

        Parameters
        ----------
        session_id:
            Target conversation session.

        Returns
        -------
        int
            Number of rows deleted.
        """
        cursor = self._conn.execute(
            "DELETE FROM turns WHERE session_id = ?",
            (session_id,),
        )
        deleted: int = cursor.rowcount
        self._conn.commit()

        self._bus.publish(
            "conversation.cleared",
            {
                "session_id": session_id,
                "turns_deleted": deleted,
            },
        )

        return deleted

    def list_sessions(self) -> list[dict[str, Any]]:
        """
        Return a summary of all distinct sessions.

        Returns
        -------
        list[dict]
            Each dict contains ``session_id`` (str) and ``turn_count``
            (int), sorted by the timestamp of the most-recent turn
            (newest session first).
        """
        rows = self._conn.execute(
            """
            SELECT
                session_id,
                COUNT(*)        AS turn_count,
                MAX(timestamp)  AS last_active
            FROM turns
            GROUP BY session_id
            ORDER BY last_active DESC
            """
        ).fetchall()

        return [
            {
                "session_id": row["session_id"],
                "turn_count": row["turn_count"],
                "last_active": row["last_active"],
            }
            for row in rows
        ]

    def count(self) -> int:
        """
        Return the total number of turns stored across all sessions.

        Returns
        -------
        int
            Aggregate row count in the ``turns`` table.
        """
        row = self._conn.execute("SELECT COUNT(*) AS n FROM turns").fetchone()
        return int(row["n"])

    # ------------------------------------------------------------------
    # Context-manager support
    # ------------------------------------------------------------------

    def close(self) -> None:
        """Cleanly close the underlying SQLite connection."""
        self._conn.close()

    def __enter__(self) -> "ConversationMemory":
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _prune_session(self, session_id: str) -> None:
        """
        Remove the oldest turns for *session_id* when the turn count
        exceeds :attr:`max_turns`.

        Uses a single DELETE statement to avoid a separate SELECT round-trip.
        """
        self._conn.execute(
            """
            DELETE FROM turns
            WHERE session_id = ?
              AND id NOT IN (
                  SELECT id
                  FROM turns
                  WHERE session_id = ?
                  ORDER BY timestamp DESC, id DESC
                  LIMIT ?
              )
            """,
            (session_id, session_id, self._max_turns),
        )
        self._conn.commit()
