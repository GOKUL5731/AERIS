"""Local execution journal, exclusive desktop access, and outcome-based method ranking."""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path


def sanitize(value):
    if isinstance(value, dict):
        return {str(k): ("[REDACTED]" if re.search(
            r"password|passcode|secret|token|authorization|api.?key|image_base64|data_url|^image$|^text$",
            str(k), re.I) else sanitize(v)) for k, v in value.items()
                if str(k) not in {"image", "image_base64", "data_url"}}
    if isinstance(value, list):
        return [sanitize(v) for v in value]
    if isinstance(value, str):
        return re.sub(r"(?i)\b(password|passcode|token|secret|api[_-]?key|authorization)\s*[:=]\s*\S+",
                      r"\1=[REDACTED]", value)[:12000]
    return value


class ResourceBusy(RuntimeError):
    pass


@contextmanager
def _file_lease(directory: Path, filename: str, busy_message: str):
    directory.mkdir(parents=True, exist_ok=True)
    handle = (directory / filename).open("a+b")
    handle.seek(0, 2)
    if handle.tell() == 0:
        handle.write(b"0")
        handle.flush()
    handle.seek(0)
    acquired = False
    try:
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            acquired = True
        except OSError as exc:
            raise ResourceBusy(busy_message) from exc
        yield
    finally:
        if acquired:
            handle.seek(0)
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_UN)
        handle.close()


def desktop_lease(directory: Path):
    """OS-owned task lock: released even when the connector crashes."""
    return _file_lease(directory, "desktop.lock", "Another AERIS task owns the desktop input lease.")


def connector_lease(directory: Path):
    """Keep exactly one cloud-polling Edge connector active for this workspace."""
    return _file_lease(directory, "connector.lock", "Another AERIS Edge connector is already running.")


class EdgeJournal:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, timeout=10)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS tasks (
                id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL,
                status TEXT NOT NULL, result TEXT, updated REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS steps (
                task_id TEXT NOT NULL, ordinal INTEGER NOT NULL,
                status TEXT NOT NULL, result TEXT,
                PRIMARY KEY(task_id, ordinal));
            CREATE TABLE IF NOT EXISTS methods (
                target TEXT NOT NULL, control TEXT NOT NULL, method TEXT NOT NULL,
                successes INTEGER NOT NULL DEFAULT 0, failures INTEGER NOT NULL DEFAULT 0,
                elapsed REAL NOT NULL DEFAULT 0,
                PRIMARY KEY(target, control, method));
            CREATE TABLE IF NOT EXISTS execution_events (
                sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id TEXT NOT NULL, ordinal INTEGER,
                topic TEXT NOT NULL, status TEXT NOT NULL,
                metadata TEXT NOT NULL, created_at REAL NOT NULL);
            CREATE INDEX IF NOT EXISTS execution_events_task ON execution_events(task_id, sequence);
            CREATE TABLE IF NOT EXISTS task_goals (
                task_id TEXT PRIMARY KEY, goal_id TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS goal_windows (
                goal_id TEXT NOT NULL, target TEXT NOT NULL, handle INTEGER NOT NULL,
                pid INTEGER NOT NULL, process_started REAL NOT NULL,
                PRIMARY KEY(goal_id,target));
        """)
        if "delivered" not in {row[1] for row in self.db.execute("PRAGMA table_info(tasks)")}:
            self.db.execute("ALTER TABLE tasks ADD COLUMN delivered INTEGER NOT NULL DEFAULT 0")
            self.db.commit()

    def close(self):
        self.db.close()

    def begin(self, task):
        task_id = task["task_id"]
        fingerprint = hashlib.sha256(json.dumps(task.get("actions", []), sort_keys=True).encode()).hexdigest()
        row = self.db.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
        binding = self.db.execute("SELECT goal_id FROM task_goals WHERE task_id=?", (task_id,)).fetchone()
        if binding and binding["goal_id"] != task.get("goal_id"):
            raise ValueError("Task goal binding changed; execution refused.")
        if task.get("goal_id") and not binding:
            if row:
                raise ValueError("Existing task cannot be rebound to a goal.")
            with self.db:
                self.db.execute("INSERT INTO task_goals VALUES(?,?)", (task_id, str(task["goal_id"])))
        if row:
            if row["fingerprint"] != fingerprint:
                raise ValueError("Task ID was reused with different actions; execution refused.")
            if row["result"]:
                result = json.loads(row["result"])
                if (result.get("status") == "BLOCKED"
                        and result.get("verification", {}).get("error_type") == "GOAL_PAUSED"):
                    with self.db:
                        self.db.execute("UPDATE tasks SET result=NULL,status='EXECUTING',delivered=0 WHERE id=?", (task_id,))
                    return None
                return result
        else:
            with self.db:
                self.db.execute("INSERT INTO tasks(id,fingerprint,status,result,updated) VALUES(?,?,'EXECUTING',NULL,?)",
                                (task_id, fingerprint, time.time()))
                self._event(task_id, None, "task.started", "observed")
        return None

    def step(self, task_id, ordinal):
        row = self.db.execute("SELECT status,result FROM steps WHERE task_id=? AND ordinal=?",
                              (task_id, ordinal)).fetchone()
        return dict(row) if row else None

    def start_step(self, task_id, ordinal):
        with self.db:
            self.db.execute("INSERT INTO steps VALUES(?,?,'EXECUTING',NULL)", (task_id, ordinal))
            self._event(task_id, ordinal, "action.started", "pending")

    def finish_step(self, task_id, ordinal, result):
        with self.db:
            self.db.execute("UPDATE steps SET status=?,result=? WHERE task_id=? AND ordinal=?",
                            ("SUCCESS" if verified(result) else "FAILED",
                             json.dumps(sanitize(result)), task_id, ordinal))
            self._event(task_id, ordinal, "action.verified" if verified(result) else "action.failed",
                        "verified" if verified(result) else "failed", result)

    def finish(self, task_id, result):
        with self.db:
            self._event(task_id, None, "task.finished", "verified" if verified(result) else "failed", result)
            result["brain_events"] = self.events(task_id=task_id)["events"]
            self.db.execute("UPDATE tasks SET status=?,result=?,updated=? WHERE id=?",
                            (result["status"], json.dumps(sanitize(result)), time.time(), task_id))

    def _event(self, task_id, ordinal, topic, status, result=None):
        result = result or {}
        verification = result.get("verification") or {}
        # Event replay contains identifiers and proof metadata, never window text or pixels.
        metadata = {"action": result.get("action"), "input_sent": result.get("input_sent"),
                    "observation_id": result.get("observation_id"),
                    "provider": result.get("provider"), "model": result.get("model"),
                    "latency_ms": result.get("latency_ms"),
                    "verified": verification.get("verified") is True,
                    "method": verification.get("method"), "error_type": verification.get("error_type")}
        self.db.execute("INSERT INTO execution_events(task_id,ordinal,topic,status,metadata,created_at) VALUES(?,?,?,?,?,?)",
                        (task_id, ordinal, topic, status, json.dumps(sanitize(metadata)), time.time()))

    def record_observation(self, task_id, ordinal, observation):
        captured = observation.get("screen", {}).get("ok") is True
        with self.db:
            self._event(task_id, ordinal, "observation.recorded", "observed" if captured else "blocked", {
                "action": "screen.observe", "observation_id": observation.get("observation_id"),
                "verification": {"verified": captured, "method": "screen_capture" if captured else "capture_unavailable"}})

    def record_inference(self, task_id, ordinal, metadata):
        with self.db:
            self._event(task_id, ordinal, "model.inference.completed" if metadata.get("model") else "model.unavailable",
                        "observed" if metadata.get("model") else "blocked", metadata)

    def events(self, after=0, limit=100, task_id=None):
        limit = max(1, min(int(limit), 200))
        params = [max(0, int(after))]
        query = "SELECT * FROM execution_events WHERE sequence>?"
        if task_id:
            query += " AND task_id=?"
            params.append(task_id)
        rows = self.db.execute(query + " ORDER BY sequence LIMIT ?", [*params, limit]).fetchall()
        events = [{**dict(row), "metadata": json.loads(row["metadata"]),
                   "goal_id": self._task_goal(row["task_id"])} for row in rows]
        return {"events": events, "next_cursor": events[-1]["sequence"] if events else max(0, int(after))}

    def _task_goal(self, task_id):
        row = self.db.execute("SELECT goal_id FROM task_goals WHERE task_id=?", (task_id,)).fetchone()
        return row[0] if row else None

    def bind_window(self, goal_id, target, observation):
        if not observation.get("ok") or not observation.get("pid") or not observation.get("process_started"):
            return
        with self.db:
            self.db.execute("""INSERT INTO goal_windows VALUES(?,?,?,?,?)
                ON CONFLICT(goal_id,target) DO UPDATE SET handle=excluded.handle,
                pid=excluded.pid,process_started=excluded.process_started""",
                (goal_id, target.casefold(), observation["native_handle"], observation["pid"], observation["process_started"]))

    def bound_window(self, goal_id, target):
        row = self.db.execute("SELECT * FROM goal_windows WHERE goal_id=? AND target=?", (goal_id, target.casefold())).fetchone()
        return dict(row) if row else None

    def outbox(self):
        rows = self.db.execute("SELECT result FROM tasks WHERE delivered=0 AND result IS NOT NULL AND substr(id,1,5)='task_' ORDER BY updated LIMIT 10")
        return [json.loads(row[0]) for row in rows]

    def acknowledge(self, task_id):
        with self.db:
            self.db.execute("UPDATE tasks SET delivered=1 WHERE id=?", (task_id,))

    def record_method(self, target, control, method, success, elapsed=0):
        with self.db:
            self.db.execute("""INSERT INTO methods VALUES(?,?,?,?,?,?)
                ON CONFLICT(target,control,method) DO UPDATE SET
                successes=successes+excluded.successes, failures=failures+excluded.failures,
                elapsed=elapsed+excluded.elapsed""",
                (target.casefold(), control.casefold(), method, int(success), int(not success), elapsed))

    def rank_methods(self, target, control, available):
        rows = self.db.execute("SELECT * FROM methods WHERE target=? AND control=?",
                               (target.casefold(), control.casefold())).fetchall()
        scores = {r["method"]: (r["successes"] + 1) / (r["successes"] + r["failures"] + 2) for r in rows}
        return sorted(available, key=lambda method: -scores.get(method, 0.5))

    def status(self):
        return {
            "tasks": [dict(r) for r in self.db.execute("SELECT id,status,updated FROM tasks ORDER BY updated DESC LIMIT 30")],
            "procedures": [{**dict(r), "state": "EXPERIMENTAL", "independently_audited": False, "training_eligible": False}
                           for r in self.db.execute("SELECT * FROM methods ORDER BY successes DESC LIMIT 100")],
            "learning": "Observed method success statistics; no neural model training",
        }


def verified(result):
    return result.get("ok") is True and result.get("verification", {}).get("verified") is True
