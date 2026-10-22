from __future__ import annotations

import secrets
import sqlite3
import time
from pathlib import Path
from typing import Any

from ..core.event_bus import EventBus
from ..memory.engine import MemoryEngine


class CompanionManager:
    """Local companion-device pairing and sync ledger.

    This is intentionally local and truthful: it records issued pairing tokens
    and sync payload metadata, but it does not claim a live mobile bridge exists.
    """

    def __init__(self, database: Path, bus: EventBus, memory: MemoryEngine | None = None) -> None:
        self.database = database
        self.bus = bus
        self.memory = memory
        self.database.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.database)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS companion_devices (
                    device_id TEXT PRIMARY KEY,
                    token TEXT NOT NULL,
                    label TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    last_seen REAL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS companion_sync (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    device_id TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    created_at REAL NOT NULL
                )
                """
            )

    def pair_device(self, label: str = "companion") -> dict[str, Any]:
        device_id = f"device_{int(time.time() * 1000)}"
        token = secrets.token_urlsafe(24)
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO companion_devices(device_id, token, label, created_at, last_seen) VALUES (?, ?, ?, ?, ?)",
                (device_id, token, label, time.time(), None),
            )
        result = {"ok": True, "device_id": device_id, "token": token, "label": label}
        self.bus.publish("companion.device_paired", {"device_id": device_id, "label": label}, "companion")
        return result

    def verify_token(self, device_id: str, token: str) -> bool:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT token FROM companion_devices WHERE device_id = ?",
                (device_id,),
            ).fetchone()
            if row and row["token"] == token:
                conn.execute("UPDATE companion_devices SET last_seen = ? WHERE device_id = ?", (time.time(), device_id))
                return True
        return False

    def sync_data(self, device_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        import json

        with self._connect() as conn:
            exists = conn.execute("SELECT 1 FROM companion_devices WHERE device_id = ?", (device_id,)).fetchone()
            if not exists:
                return {"ok": False, "error": "Unknown companion device"}
            conn.execute(
                "INSERT INTO companion_sync(device_id, payload, created_at) VALUES (?, ?, ?)",
                (device_id, json.dumps(payload, ensure_ascii=False), time.time()),
            )
            conn.execute("UPDATE companion_devices SET last_seen = ? WHERE device_id = ?", (time.time(), device_id))
        return {"ok": True, "device_id": device_id}

    def status(self) -> dict[str, Any]:
        with self._connect() as conn:
            devices = conn.execute(
                "SELECT device_id, label, created_at, last_seen FROM companion_devices ORDER BY created_at DESC"
            ).fetchall()
            sync_count = conn.execute("SELECT COUNT(*) FROM companion_sync").fetchone()[0]
        return {
            "configured": False,
            "message": "Local companion ledger is available; no live companion transport is configured.",
            "devices": [dict(row) for row in devices],
            "sync_events": int(sync_count),
        }


__all__ = ["CompanionManager"]
