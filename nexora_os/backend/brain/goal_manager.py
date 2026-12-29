from __future__ import annotations

import json
import sqlite3
import time
import uuid
import re
from pathlib import Path
from typing import Any

from .execution_ledger import ExecutionLedger


class GoalManager:
    STATES = {"PENDING", "PLANNING", "READY", "ACTIVE", "PAUSED", "EXECUTING", "WAITING", "BLOCKED", "VERIFYING", "COMPLETED", "FAILED", "CANCELLED"}
    DEPENDENCIES = {
        "MODEL_REQUIRED": ["inference.reasoning"],
        "WORKFLOW_REQUIRED": ["application.workflow", "verification.goal"],
        "NO_ACTION": ["planning.structured_action"],
    }

    def __init__(self, database: Path) -> None:
        database.parent.mkdir(parents=True, exist_ok=True)
        self.database = database
        self._db = sqlite3.connect(database, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute(
            """CREATE TABLE IF NOT EXISTS goals(
            id TEXT PRIMARY KEY, original_request TEXT NOT NULL, normalized_objective TEXT NOT NULL,
            status TEXT NOT NULL, priority INTEGER NOT NULL DEFAULT 5,
            required_capabilities TEXT NOT NULL, execution_plan TEXT NOT NULL,
            completed_steps TEXT NOT NULL, failed_steps TEXT NOT NULL,
            current_blocker TEXT NOT NULL, retry_count INTEGER NOT NULL DEFAULT 0,
            result TEXT NOT NULL, verification_status TEXT NOT NULL,
            created_at REAL NOT NULL, updated_at REAL NOT NULL)"""
        )
        self._db.executescript("""
            CREATE TABLE IF NOT EXISTS goal_sessions(session_id TEXT PRIMARY KEY, goal_id TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS goal_owners(goal_id TEXT PRIMARY KEY, session_id TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS goal_tasks(task_id TEXT PRIMARY KEY, goal_id TEXT NOT NULL,
                status TEXT NOT NULL, verified INTEGER NOT NULL DEFAULT 0, updated_at REAL NOT NULL);
        """)
        self._db.commit()
        self.ledger = ExecutionLedger(database)

    def resolve(self, request: str, session_id: str, goal_id: str | None = None, new_goal: bool = False) -> dict[str, Any]:
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", session_id) or (goal_id and new_goal):
            raise ValueError("Invalid session or goal selection")
        session = self._db.execute("SELECT goal_id FROM goal_sessions WHERE session_id=?", (session_id,)).fetchone()
        selected_id = goal_id or (session[0] if session and not new_goal else None)
        selected = self.get_goal(selected_id) if selected_id else None
        if goal_id:
            belongs = self._db.execute("SELECT 1 FROM goal_owners WHERE session_id=? AND goal_id=?", (session_id, goal_id)).fetchone()
            if not selected or not belongs:
                raise ValueError("Goal not found in this session")
        if selected and selected["status"] == "PAUSED":
            raise ValueError("Resume this goal before adding work")
        if selected and selected["status"] == "WAITING":
            raise ValueError("Goal is waiting for a capability; retry it or explicitly start a new goal")
        if goal_id and selected["status"] in {"CANCELLED", "COMPLETED"}:
            raise ValueError("Goal is closed; start a new goal")
        if selected and selected["status"] == "ACTIVE":
            return selected
        goal = self.create_goal(request)
        goal = self.update_goal(goal["id"], status="ACTIVE")
        with self._db:
            self._db.execute("INSERT INTO goal_owners VALUES(?,?)", (goal["id"], session_id))
            self._db.execute("INSERT INTO goal_sessions VALUES(?,?) ON CONFLICT(session_id) DO UPDATE SET goal_id=excluded.goal_id", (session_id, goal["id"]))
        return goal

    def tasks(self, goal_id: str) -> list[dict[str, Any]]:
        return [dict(row) for row in self._db.execute("SELECT task_id,status,verified,updated_at FROM goal_tasks WHERE goal_id=? ORDER BY updated_at", (goal_id,))]

    def current(self, session_id: str) -> dict[str, Any] | None:
        row = self._db.execute("SELECT goal_id FROM goal_sessions WHERE session_id=?", (session_id,)).fetchone()
        return self.get_goal(row[0]) if row else None

    def record_task(self, goal_id: str, task_id: str, status: str, verified: bool = False) -> None:
        if not self.get_goal(goal_id):
            raise KeyError(goal_id)
        if status == "SUPERSEDED_NO_ACTION":
            raise ValueError("Only a checked capability retry may supersede an unexecuted attempt")
        with self._db:
            self._db.execute("""INSERT INTO goal_tasks VALUES(?,?,?,?,?)
                ON CONFLICT(task_id) DO UPDATE SET status=excluded.status,verified=excluded.verified,updated_at=excluded.updated_at
                WHERE goal_tasks.status NOT IN ('SUCCESS','CANCELLED','SUPERSEDED_NO_ACTION') AND goal_tasks.goal_id=excluded.goal_id""",
                (task_id, goal_id, "SUCCESS" if verified else "FAILED" if status in {"SUCCESS", "DONE"} else status, int(verified), time.time()))

    def can_complete(self, goal_id: str) -> bool:
        goal = self.get_goal(goal_id)
        if not goal or goal["status"] in {"CANCELLED", "COMPLETED", "WAITING"}:
            return False
        tasks = [row for row in self.tasks(goal_id) if row["status"] != "SUPERSEDED_NO_ACTION"]
        return bool(tasks) and all(row["status"] == "SUCCESS" and row["verified"] == 1 for row in tasks) and all(
            run["state"] == "COMPLETED" for run in self.ledger.details(goal_id)["runs"])

    def transition(self, goal_id: str, operation: str) -> dict[str, Any]:
        states = {"pause": "PAUSED", "resume": "ACTIVE", "cancel": "CANCELLED", "complete": "COMPLETED"}
        if operation not in states:
            raise ValueError("Unknown goal operation")
        goal = self.get_goal(goal_id)
        if not goal:
            raise KeyError(goal_id)
        target = states[operation]
        if operation == "resume" and goal["result"].get("waiting_for"):
            target = "WAITING"
        if goal["status"] == target:
            return goal
        if goal["status"] in {"CANCELLED", "COMPLETED"}:
            raise ValueError("Closed goals cannot be resumed")
        if operation == "complete":
            if not self.can_complete(goal_id):
                if any(run["state"] != "COMPLETED" for run in self.ledger.details(goal_id)["runs"]):
                    raise ValueError("All execution plans require verified completion")
                raise ValueError("All tasks require verified success before completion")
        return self.update_goal(goal_id, status=target)

    def wait_for_capability(self, goal_id: str, task_id: str, reason: str, request: str | None = None) -> dict[str, Any]:
        goal = self.get_goal(goal_id)
        if not goal:
            raise KeyError(goal_id)
        if reason not in self.DEPENDENCIES or goal["status"] != "ACTIVE":
            raise ValueError("Only a pre-action capability gap can enter dependency wait")
        pending = request if request is not None else goal["original_request"]
        if not isinstance(pending, str) or not pending.strip() or len(pending) > 20000:
            raise ValueError("A bounded pending instruction is required")
        task = next((row for row in self.tasks(goal_id) if row["task_id"] == task_id), None)
        if not task or task["status"] != reason or task["verified"] != 0:
            raise ValueError("Capability wait needs the matching unexecuted attempt")
        if any(run["id"] == task_id for run in self.ledger.details(goal_id)["runs"]):
            raise ValueError("A journaled execution cannot be classified as an unexecuted capability gap")
        waiting = {"reason": reason, "capabilities": self.DEPENDENCIES[reason],
                   "task_id": task_id, "resume_action": "retry", "safe_to_replan": True,
                   "automatic_installation": False}
        return self.update_goal(goal_id, status="WAITING", current_blocker=reason,
                                required_capabilities=sorted(set(goal["required_capabilities"] + self.DEPENDENCIES[reason])),
                                result={**goal["result"], "waiting_for": waiting, "pending_instruction": pending},
                                verification_status="UNVERIFIED")

    def prepare_capability_retry(self, goal_id: str) -> dict[str, Any]:
        goal = self.get_goal(goal_id)
        if not goal:
            raise KeyError(goal_id)
        waiting = goal["result"].get("waiting_for") or {}
        if (goal["status"] != "WAITING" or waiting.get("safe_to_replan") is not True
            or waiting.get("reason") not in self.DEPENDENCIES):
            raise ValueError("Goal is not safely waiting for a capability")
        if any(run["id"] == waiting.get("task_id") for run in self.ledger.details(goal_id)["runs"]):
            raise ValueError("Execution evidence requires checkpoint reconciliation, not replanning")
        instruction = goal["result"].get("pending_instruction")
        if not isinstance(instruction, str) or not instruction.strip():
            raise ValueError("Pending instruction is missing; do not guess a replacement")
        result = {key: value for key, value in goal["result"].items()
                  if key not in {"waiting_for", "pending_instruction"}}
        with self._db:
            changed = self._db.execute("""UPDATE goals SET status='ACTIVE',current_blocker='',result=?,
                retry_count=retry_count+1,updated_at=? WHERE id=? AND status='WAITING' AND result=?""",
                (json.dumps(result), time.time(), goal_id, json.dumps(goal["result"])))
            if changed.rowcount != 1:
                raise ValueError("Goal changed before retry")
            superseded = self._db.execute("""UPDATE goal_tasks SET status='SUPERSEDED_NO_ACTION',updated_at=?
                WHERE goal_id=? AND task_id=? AND status=? AND verified=0""",
                (time.time(), goal_id, waiting.get("task_id"), waiting["reason"]))
            if superseded.rowcount != 1:
                raise ValueError("Waiting attempt cannot be safely superseded")
        return {**self.get_goal(goal_id), "retry_request": instruction}

    def create_goal(self, request: str, priority: int = 5) -> dict[str, Any]:
        now = time.time()
        goal_id = uuid.uuid4().hex
        row = {
            "id": goal_id,
            "original_request": request,
            "normalized_objective": " ".join(request.split()),
            "status": "PENDING",
            "priority": priority,
            "required_capabilities": [],
            "execution_plan": [],
            "completed_steps": [],
            "failed_steps": [],
            "current_blocker": "",
            "retry_count": 0,
            "result": {},
            "verification_status": "UNKNOWN",
            "created_at": now,
            "updated_at": now,
        }
        self._db.execute(
            """INSERT INTO goals VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                row["id"], row["original_request"], row["normalized_objective"], row["status"], row["priority"],
                json.dumps(row["required_capabilities"]), json.dumps(row["execution_plan"]),
                json.dumps(row["completed_steps"]), json.dumps(row["failed_steps"]),
                row["current_blocker"], row["retry_count"], json.dumps(row["result"]),
                row["verification_status"], row["created_at"], row["updated_at"],
            ),
        )
        self._db.commit()
        return row

    def update_goal(self, goal_id: str, **changes: Any) -> dict[str, Any]:
        current = self.get_goal(goal_id)
        if not current:
            raise KeyError(goal_id)
        current.update(changes)
        if current["status"] not in self.STATES:
            raise ValueError(f"Invalid goal status: {current['status']}")
        current["updated_at"] = time.time()
        self._db.execute(
            """UPDATE goals SET normalized_objective=?, status=?, priority=?, required_capabilities=?,
            execution_plan=?, completed_steps=?, failed_steps=?, current_blocker=?, retry_count=?,
            result=?, verification_status=?, updated_at=? WHERE id=?""",
            (
                current["normalized_objective"], current["status"], current["priority"],
                json.dumps(current["required_capabilities"]), json.dumps(current["execution_plan"]),
                json.dumps(current["completed_steps"]), json.dumps(current["failed_steps"]),
                current["current_blocker"], current["retry_count"], json.dumps(current["result"]),
                current["verification_status"], current["updated_at"], goal_id,
            ),
        )
        self._db.commit()
        return current

    def get_goal(self, goal_id: str) -> dict[str, Any] | None:
        row = self._db.execute("SELECT * FROM goals WHERE id=?", (goal_id,)).fetchone()
        return self._decode(row) if row else None

    def list_goals(self, limit: int = 20) -> list[dict[str, Any]]:
        rows = self._db.execute("SELECT * FROM goals ORDER BY updated_at DESC LIMIT ?", (limit,)).fetchall()
        return [self._decode(row) for row in rows]

    def _decode(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        for key in ("required_capabilities", "execution_plan", "completed_steps", "failed_steps", "result"):
            data[key] = json.loads(data[key]) if data[key] else ([] if key != "result" else {})
        return data
