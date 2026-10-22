from __future__ import annotations

import json
import queue
import shutil
import subprocess
import threading
import time
import uuid
import psutil
from pathlib import Path
from urllib.parse import urlsplit


class BrowserSessionError(RuntimeError):
    pass


def validate_scope(url: str, origins: list[str]) -> list[str]:
    if not origins or len(origins) > 12:
        raise ValueError("Approve between one and twelve exact origins")
    normalized = []
    for raw in origins:
        parsed = urlsplit(raw)
        if (parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username
                or parsed.password or parsed.path not in {"", "/"} or parsed.query or parsed.fragment):
            raise ValueError("Origins must be HTTP(S) origins without paths or credentials")
        # Never give a browser worker access to the local AERIS management API.
        if parsed.hostname in {"localhost", "127.0.0.1", "::1"} and parsed.port in {8000, 7474, 8787, 5173, 5174, 5175}:
            raise ValueError("AERIS management origins cannot be automated")
        normalized.append(f"{parsed.scheme}://{parsed.netloc}".rstrip("/"))
    parsed = urlsplit(url)
    if parsed.username or parsed.password or f"{parsed.scheme}://{parsed.netloc}" not in normalized:
        raise ValueError("Navigation must stay inside the approved origins")
    return sorted(set(normalized))


class BrowserSession:
    def __init__(self, script: Path):
        node = shutil.which("node")
        if not node:
            raise BrowserSessionError("EXISTING_NODE_RUNTIME_REQUIRED")
        self.lock = threading.Lock()
        self.responses = queue.Queue()
        self.process = subprocess.Popen([node, str(script)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=subprocess.DEVNULL, text=True, encoding="utf-8",
                                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.reader = threading.Thread(target=self._read, daemon=True)
        self.reader.start()

    def _read(self):
        try:
            for line in self.process.stdout:
                self.responses.put(line)
        finally:
            self.responses.put(None)

    def _terminate_tree(self):
        if self.process.poll() is not None:
            return
        try:
            children = psutil.Process(self.process.pid).children(recursive=True)
        except psutil.Error:
            children = []
        for child in reversed(children):
            try:
                child.terminate()
            except psutil.Error:
                pass
        self.process.kill()
        self.process.wait(timeout=5)
        _, alive = psutil.wait_procs(children, timeout=2)
        for child in alive:
            try:
                child.kill()
            except psutil.Error:
                pass

    def command(self, payload, timeout=25, preflight=None):
        with self.lock:
            if preflight:
                preflight()
            return self._command_locked(payload, timeout)

    def _command_locked(self, payload, timeout):
        if self.process.poll() is not None:
            raise BrowserSessionError("BROWSER_WORKER_EXITED")
        self.process.stdin.write(json.dumps(payload) + "\n")
        self.process.stdin.flush()
        try:
            line = self.responses.get(timeout=timeout)
        except queue.Empty as exc:
            # Never repeat a timed-out action: its effect may already have happened.
            self._terminate_tree()
            raise BrowserSessionError("BROWSER_OUTCOME_UNCERTAIN") from exc
        if line is None:
            raise BrowserSessionError("BROWSER_RUNTIME_UNAVAILABLE")
        result = json.loads(line)
        if not isinstance(result, dict):
            raise BrowserSessionError("INVALID_BROWSER_RESPONSE")
        return result

    def close(self):
        if not self.lock.acquire(timeout=1):
            self._terminate_tree()
            return
        try:
            if self.process.poll() is None:
                self._command_locked({"action": "close"}, 5)
                self.process.stdin.close()
                self.process.wait(timeout=5)
        except Exception:
            if self.process.poll() is None:
                self._terminate_tree()
        finally:
            self.lock.release()


class IsolatedBrowserSessions:
    def __init__(self, script: Path):
        self.script = script
        self.sessions = {}
        self.lock = threading.RLock()
        self.starting = 0
        self.generation = 0

    def status(self):
        bundled = Path.home() / ".cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright/package.json"
        installed = self.script.parent.parent / "node_modules/playwright/package.json"
        discovered = bool(shutil.which("node")) and (bundled.is_file() or installed.is_file())
        with self.lock:
            count = len(self.sessions)
            starting = self.starting
            sessions = [{"session_id": key, "goal_id": row["goal_id"], "origins": row["origins"],
                         "state": "EXITED" if row["worker"].process.poll() is not None else "EXPIRED" if time.monotonic() - row["created"] > 900 else "OPEN"}
                        for key, row in self.sessions.items()]
        return {"status": "DISCOVERED" if discovered else "UNCONFIGURED", "runtime_discovered": discovered,
                "inference_required": False, "session_count": count, "starting_sessions": starting, "session_limit": 2,
                "mode": "ISOLATED_DRAFT", "submissions_enabled": False, "sessions": sessions,
                "supported_actions": ["observe", "navigate", "fill", "export"]}

    def create(self, url: str, origins: list[str], approved: bool = False, visible: bool = False, goal_id: str = ""):
        if approved is not True:
            raise ValueError("Owner approval of browser origins is required")
        origins = validate_scope(url, origins)
        with self.lock:
            expired = []
            for session_id, row in list(self.sessions.items()):
                if time.monotonic() - row["created"] > 900:
                    expired.append(row["worker"])
                    del self.sessions[session_id]
            if len(self.sessions) + self.starting >= 2:
                raise BrowserSessionError("BROWSER_SESSION_LIMIT")
            self.starting += 1
            generation = self.generation
        worker = None
        try:
            for old in expired:
                old.close()
            worker = BrowserSession(self.script)
            result = worker.command({"action": "start", "url": url, "origins": origins, "visible": visible})
            if result.get("ok") is not True:
                worker.close()
                return result
            session_id = uuid.uuid4().hex
            with self.lock:
                if generation != self.generation:
                    raise BrowserSessionError("BROWSER_SESSION_CANCELLED")
                self.sessions[session_id] = {"worker": worker, "created": time.monotonic(), "origins": origins, "goal_id": goal_id}
            return {**result, "session_id": session_id, "mode": "ISOLATED_DRAFT", "submissions_enabled": False}
        except Exception:
            if worker:
                worker.close()
            raise
        finally:
            with self.lock:
                self.starting -= 1

    def goal_for(self, session_id: str):
        with self.lock:
            if session_id not in self.sessions:
                raise KeyError(session_id)
            return self.sessions[session_id]["goal_id"]

    def execute(self, session_id: str, action: str, preflight=None, **params):
        if action not in {"observe", "navigate", "fill", "export"}:
            raise ValueError("Only observation, approved navigation, draft fill, and draft export are supported")
        with self.lock:
            row = self.sessions.get(session_id)
            if not row:
                raise KeyError(session_id)
            expired = time.monotonic() - row["created"] > 900
            if expired:
                del self.sessions[session_id]
            if not expired and action == "navigate":
                validate_scope(str(params.get("url") or ""), row["origins"])
            worker = row["worker"]
        if expired:
            worker.close()
            raise BrowserSessionError("BROWSER_SESSION_EXPIRED")
        allowed = {key: value for key, value in params.items() if key in {"url", "observation_id", "control_id", "text"}}
        return worker.command({"action": action, **allowed}, preflight=preflight)

    def close(self, session_id: str):
        with self.lock:
            row = self.sessions.pop(session_id, None)
        if row:
            row["worker"].close()
        return {"ok": True, "status": "CLOSED"}

    def close_all(self):
        with self.lock:
            self.generation += 1
            rows = list(self.sessions.values())
            self.sessions.clear()
        for row in rows:
            row["worker"].close()
