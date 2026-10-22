from __future__ import annotations

import json
import sqlite3
import time
import uuid
import os
import psutil
from contextlib import contextmanager
from pathlib import Path
from typing import Any


class ExecutionLedger:
    """Durable checkpoints and exclusive resources; uncertain actions never replay."""

    def __init__(self, database: Path):
        self.database = database
        if database.exists():
            source = sqlite3.connect(database)
            try:
                exists = source.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='execution_runs'").fetchone()
                owners = source.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='execution_owners'").fetchone()
                if not exists or not owners:
                    backup = database.with_name(database.name + (".pre-execution-owners.bak" if exists else ".pre-execution-ledger.bak"))
                    if not backup.exists():
                        target = sqlite3.connect(backup)
                        try:
                            source.backup(target)
                        finally:
                            target.close()
            finally:
                source.close()
        with self.connection() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS execution_runs(
                    id TEXT PRIMARY KEY, goal_id TEXT NOT NULL, state TEXT NOT NULL,
                    plan TEXT NOT NULL, next_step INTEGER NOT NULL DEFAULT 0,
                    in_flight INTEGER, updated_at REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS execution_resources(
                    name TEXT PRIMARY KEY, run_id TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS execution_owners(
                    run_id TEXT PRIMARY KEY, pid INTEGER NOT NULL, process_started REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS execution_outbox(
                    cursor INTEGER PRIMARY KEY AUTOINCREMENT, event_id TEXT UNIQUE NOT NULL,
                    goal_id TEXT NOT NULL, run_id TEXT NOT NULL, phase TEXT NOT NULL,
                    state TEXT NOT NULL, step_index INTEGER, created_at REAL NOT NULL,
                    acknowledged INTEGER NOT NULL DEFAULT 0);
            """)

    @contextmanager
    def connection(self):
        self.database.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.database, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def _event(self, db, run, phase, state, index=None):
        db.execute("""INSERT INTO execution_outbox
            (event_id,goal_id,run_id,phase,state,step_index,created_at) VALUES(?,?,?,?,?,?,?)""",
            (uuid.uuid4().hex, run["goal_id"], run["id"], phase, state, index, time.time()))

    def create(self, goal_id: str, plan: list[dict[str, Any]], *, run_id: str | None = None) -> str:
        if not plan or not all(isinstance(action, dict) for action in plan):
            raise ValueError("A nonempty typed action plan is required")
        run_id = run_id or uuid.uuid4().hex
        with self.connection() as db:
            db.execute("INSERT INTO execution_runs VALUES(?,?,?, ?,0,NULL,?)",
                       (run_id, goal_id, "PENDING", json.dumps(plan), time.time()))
            self._event(db, {"id": run_id, "goal_id": goal_id}, "plan", "pending")
        return run_id

    def get(self, run_id: str) -> dict[str, Any]:
        with self.connection() as db:
            row = db.execute("SELECT * FROM execution_runs WHERE id=?", (run_id,)).fetchone()
            if not row:
                raise KeyError(run_id)
            result = dict(row)
            result["plan"] = json.loads(result["plan"])
            return result

    def acquire(self, run_id: str, resources: list[str]) -> bool:
        if not resources or any(not name or len(name) > 512 for name in resources):
            raise ValueError("Named resources are required")
        owner_pid = os.getpid()
        owner_started = psutil.Process(owner_pid).create_time()
        with self.connection() as db:
            run = db.execute("SELECT * FROM execution_runs WHERE id=?", (run_id,)).fetchone()
            if not run or run["state"] not in {"PENDING", "PAUSED", "RUNNING"}:
                raise ValueError("Run cannot acquire resources")
            previous = db.execute('SELECT pid,process_started FROM execution_owners WHERE run_id=?', (run_id,)).fetchone()
            if previous and (previous['pid'] != owner_pid or previous['process_started'] != owner_started):
                return False
            for name in sorted(set(resources)):
                owner = db.execute("SELECT run_id FROM execution_resources WHERE name=?", (name,)).fetchone()
                if owner and owner[0] != run_id:
                    return False
            for name in sorted(set(resources)):
                db.execute("INSERT OR IGNORE INTO execution_resources VALUES(?,?)", (name, run_id))
            db.execute('INSERT OR REPLACE INTO execution_owners VALUES(?,?,?)', (run_id, owner_pid, owner_started))
            db.execute("UPDATE execution_runs SET state='RUNNING',updated_at=? WHERE id=?", (time.time(), run_id))
            self._event(db, run, "resources", "observed")
            return True

    def before_action(self, run_id: str, index: int):
        with self.connection() as db:
            self._check_owner(db, run_id)
            run = db.execute("SELECT * FROM execution_runs WHERE id=?", (run_id,)).fetchone()
            if not run or run["state"] != "RUNNING" or run["in_flight"] is not None or run["next_step"] != index:
                raise ValueError("Action is not dispatchable")
            if index >= len(json.loads(run["plan"])):
                raise ValueError("Action index outside plan")
            db.execute("UPDATE execution_runs SET in_flight=?,updated_at=? WHERE id=?", (index, time.time(), run_id))
            self._event(db, run, "action", "pending", index)

    def after_action(self, run_id: str, index: int, verified: bool):
        with self.connection() as db:
            self._check_owner(db, run_id)
            run = db.execute("SELECT * FROM execution_runs WHERE id=?", (run_id,)).fetchone()
            if not run or run["in_flight"] != index:
                raise ValueError("No matching in-flight action")
            # Failed verification can mean the action happened: keep its cursor unresolved.
            next_step = index + 1 if verified is True else index
            state = "RUNNING" if verified is True else "UNCERTAIN"
            if verified is True and next_step == len(json.loads(run["plan"])):
                state = "COMPLETED"
            db.execute("UPDATE execution_runs SET state=?,next_step=?,in_flight=NULL,updated_at=? WHERE id=?",
                       (state, next_step, time.time(), run_id))
            self._event(db, run, "verification", "verified" if verified is True else "blocked", index)

    def suspend(self, run_id: str, cancelled: bool = False):
        with self.connection() as db:
            self._check_owner(db, run_id, required=False)
            run = db.execute("SELECT * FROM execution_runs WHERE id=?", (run_id,)).fetchone()
            if not run:
                raise KeyError(run_id)
            state = run["state"]
            if state != "COMPLETED":
                state = "UNCERTAIN" if run["in_flight"] is not None or state == "UNCERTAIN" else "CANCELLED" if cancelled else "PAUSED"
                db.execute("UPDATE execution_runs SET state=?,updated_at=? WHERE id=?", (state, time.time(), run_id))
            db.execute("DELETE FROM execution_resources WHERE run_id=?", (run_id,))
            db.execute('DELETE FROM execution_owners WHERE run_id=?', (run_id,))
            self._event(db, run, "checkpoint", "blocked" if state == "UNCERTAIN" else "observed")

    @staticmethod
    def _check_owner(db, run_id: str, *, required: bool = True):
        owner = db.execute('SELECT pid,process_started FROM execution_owners WHERE run_id=?', (run_id,)).fetchone()
        if owner is None:
            if required:
                raise ValueError('Execution has no active owner')
            return
        pid = os.getpid()
        if owner['pid'] != pid or owner['process_started'] != psutil.Process(pid).create_time():
            raise ValueError('Execution belongs to another process')

    @staticmethod
    def _owner_alive(pid: int, started: float) -> bool | None:
        try:
            process = psutil.Process(pid)
            return process.is_running() and process.create_time() == started
        except psutil.NoSuchProcess:
            return False
        except (psutil.AccessDenied, OSError):
            return None

    def recover_interrupted(self) -> list[dict[str, Any]]:
        recovered = []
        with self.connection() as db:
            rows = db.execute('''SELECT r.*,o.pid,o.process_started FROM execution_runs r
                JOIN execution_owners o ON o.run_id=r.id''').fetchall()
            for run in rows:
                if self._owner_alive(run['pid'], run['process_started']) is not False:
                    continue
                state = run['state']
                if state not in {'COMPLETED', 'CANCELLED'}:
                    state = 'UNCERTAIN' if run['in_flight'] is not None or state == 'UNCERTAIN' else 'PAUSED'
                    db.execute('UPDATE execution_runs SET state=?,updated_at=? WHERE id=?', (state, time.time(), run['id']))
                db.execute('DELETE FROM execution_resources WHERE run_id=?', (run['id'],))
                db.execute('DELETE FROM execution_owners WHERE run_id=?', (run['id'],))
                self._event(db, run, 'recovery', 'blocked' if state == 'UNCERTAIN' else 'observed')
                recovered.append({'run_id': run['id'], 'state': state})
        return recovered

    def details(self, goal_id: str) -> dict[str, Any]:
        with self.connection() as db:
            # Action payloads can contain document text; metadata endpoints never expose them.
            runs = [dict(row) for row in db.execute("""SELECT id,goal_id,state,next_step,in_flight,updated_at
                FROM execution_runs WHERE goal_id=? ORDER BY updated_at""", (goal_id,))]
            resources = [dict(row) for row in db.execute("""SELECT name,run_id FROM execution_resources
                WHERE run_id IN (SELECT id FROM execution_runs WHERE goal_id=?)""", (goal_id,))]
            return {"runs": runs, "resources": resources}

    def events(self, goal_id: str, after: int = 0, limit: int = 100):
        with self.connection() as db:
            return [dict(row) for row in db.execute("""SELECT * FROM execution_outbox
                WHERE goal_id=? AND cursor>? ORDER BY cursor LIMIT ?""", (goal_id, max(0, after), max(1, min(limit, 200))))]

    def latest_event(self, run_id: str):
        with self.connection() as db:
            row = db.execute("SELECT * FROM execution_outbox WHERE run_id=? ORDER BY cursor DESC LIMIT 1", (run_id,)).fetchone()
            return dict(row) if row else None
