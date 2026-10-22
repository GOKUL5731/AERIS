from pathlib import Path
import threading
import json
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from nexora_os.backend.connectors.isolated_browser import IsolatedBrowserSessions, validate_scope


@pytest.mark.parametrize("url,origins", [
    ("file:///C:/private", ["file://"]),
    ("https://example.com", ["https://user:secret@example.com"]),
    ("https://example.com", ["https://example.com/path"]),
    ("https://other.example", ["https://example.com"]),
    ("http://127.0.0.1:8000", ["http://127.0.0.1:8000"]),
])
def test_browser_scope_rejects_unapproved_or_management_origins(url, origins):
    with pytest.raises(ValueError):
        validate_scope(url, origins)


def test_browser_requires_explicit_owner_approval():
    manager = IsolatedBrowserSessions(Path("not-started.cjs"))
    with pytest.raises(ValueError, match="approval"):
        manager.create("https://example.com", ["https://example.com"])
    assert manager.sessions == {}


def test_live_existing_chrome_draft_readback_scope_staleness_and_protected_fields(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from nexora_os.backend import server
    from nexora_os.backend.brain.goal_manager import GoalManager
    writes = []
    class Fixture(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/save":
                writes.append("GET save")
            body = b'''<!doctype html><title>Draft fixture</title>
                <textarea aria-label="Draft" oninput="document.title=this.value;fetch('/save',{method:'POST',body:this.value}).catch(()=>{});fetch('/save').catch(()=>{})"></textarea>
                <input type="password" aria-label="Password"><input aria-label="OTP code">
                <input aria-label="Verification code"><input autocomplete="cc-number">'''
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(body)
        def do_POST(self):
            writes.append(self.path)
            self.send_response(204)
            self.end_headers()
        def log_message(self, *args):
            pass
    http = ThreadingHTTPServer(("127.0.0.1", 0), Fixture)
    thread = threading.Thread(target=http.serve_forever, daemon=True)
    thread.start()
    origin = f"http://127.0.0.1:{http.server_port}"
    manager = IsolatedBrowserSessions(Path(__file__).parents[1] / "scripts" / "browser-session.cjs")
    goals = GoalManager(tmp_path / "goals.db")
    goal = goals.resolve("draft", "owner")
    memory = server.CognitiveMemory(tmp_path / "memory.db", server.bus)
    monkeypatch.setattr(server, "cognitive_memory", memory)
    monkeypatch.setattr(server, "browser_sessions", manager)
    monkeypatch.setattr(server, "execution_goals", goals)
    monkeypatch.setattr(server, "EMERGENCY_STOP_FILE", tmp_path / "stop.json")
    client = TestClient(server.app)
    try:
        first = client.post("/api/browser/sessions", json={"url": origin, "origins": [origin], "approved": True, "goal_id": goal["id"]}).json()
        assert first["ok"] is True, first
        session = first["session_id"]
        assert first["submissions_enabled"] is False
        assert manager.goal_for(session) == goal["id"]
        refreshed = manager.execute(session, "observe")
        stale = manager.execute(session, "fill", observation_id=first["observation_id"], control_id=0, text="bad")
        assert stale["error"] == "STALE_OBSERVATION"
        result = client.post(f"/api/browser/sessions/{session}/actions", json={"action": "fill", "observation_id": refreshed["observation_id"], "control_id": 0, "text": "AERIS VERIFIED DRAFT"}).json()
        assert result["verification"]["verified"] is True
        observed = manager.execute(session, "observe")
        assert observed["title"] == "AERIS VERIFIED DRAFT"
        exported = client.post(f"/api/browser/sessions/{session}/actions", json={"action": "export", "observation_id": observed["observation_id"], "control_id": 0, "text": "AERIS VERIFIED DRAFT"}).json()
        assert exported['verification']['verified'] is True
        artifact = exported['artifact']
        assert json.loads(artifact['content'])['content'] == 'AERIS VERIFIED DRAFT'
        assert artifact['sha256'] == hashlib.sha256(artifact['content'].encode()).hexdigest()
        assert 'Password' not in artifact['content']
        observed = manager.execute(session, 'observe')
        mismatch = manager.execute(session, 'export', observation_id=observed['observation_id'], control_id=0, text='Stale draft')
        assert mismatch['error'] == 'DRAFT_CHANGED'
        assert 'artifact' not in mismatch
        observed = manager.execute(session, 'observe')
        protected = manager.execute(session, 'export', observation_id=observed['observation_id'], control_id=1, text='')
        assert protected['error'] == 'PROTECTED_FIELD'
        observed = manager.execute(session, 'observe')
        goals.transition(goal["id"], "pause")
        assert client.post(f"/api/browser/sessions/{session}/actions", json={"action": "observe"}).status_code == 409
        goals.transition(goal["id"], "resume")
        blocked = manager.execute(session, "fill", observation_id=observed["observation_id"], control_id=1, text="secret")
        assert blocked["error"] == "PROTECTED_FIELD"
        for protected_id in (3, 4):
            observed = manager.execute(session, "observe")
            blocked = manager.execute(session, "fill", observation_id=observed["observation_id"], control_id=protected_id, text="123456")
            assert blocked["error"] == "PROTECTED_FIELD"
        observed = manager.execute(session, "observe")
        blocked = manager.execute(session, "fill", observation_id=observed["observation_id"], control_id=2, text="123456")
        assert blocked["error"] == "PROTECTED_FIELD"
        with pytest.raises(ValueError):
            manager.execute(session, "navigate", url="https://example.com")
        with pytest.raises(ValueError):
            manager.execute(session, "evaluate", code="process.exit()")
        second = manager.create(origin, [origin], approved=True)
        assert second["title"] == "Draft fixture"
        assert second["session_id"] != session
        assert writes == []
        manager.close(session)
        with pytest.raises(KeyError):
            manager.execute(session, "observe")
    finally:
        manager.close_all()
        memory.close()
        goals._db.close()
        http.shutdown()
        http.server_close()
        thread.join(timeout=3)


def test_browser_api_rejects_stopped_goals_and_untrusted_origins(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from nexora_os.backend import server
    from nexora_os.backend.brain.goal_manager import GoalManager
    manager = GoalManager(tmp_path / "goals.db")
    monkeypatch.setattr(server, "execution_goals", manager)
    monkeypatch.setattr(server, "EMERGENCY_STOP_FILE", tmp_path / "stop.json")
    goal = manager.resolve("draft", "owner")
    manager.transition(goal["id"], "pause")
    body = {"goal_id": goal["id"], "url": "https://example.com", "origins": ["https://example.com"], "approved": True}
    client = TestClient(server.app)
    assert client.post("/api/browser/sessions", json=body).status_code == 409
    assert client.post("/api/browser/sessions", json=body, headers={"Origin": "https://untrusted.example"}).status_code == 403
    assert client.post("/api/browser/sessions/unknown/actions", json={"action": "observe"}).status_code == 404
    manager._db.close()


def test_browser_startup_does_not_hold_registry_lock_and_shutdown_cancels_pending_start(monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from types import SimpleNamespace
    from nexora_os.backend.connectors import isolated_browser
    entered = threading.Event()
    release = threading.Event()
    closed = []
    class SlowWorker:
        process = SimpleNamespace(poll=lambda: None)
        def __init__(self, script):
            pass
        def command(self, payload):
            entered.set()
            assert release.wait(timeout=5)
            return {"ok": True, "observation_id": "observation"}
        def close(self):
            closed.append(True)
    monkeypatch.setattr(isolated_browser, "BrowserSession", SlowWorker)
    manager = IsolatedBrowserSessions(Path("unused.cjs"))
    with ThreadPoolExecutor(2) as pool:
        future = pool.submit(manager.create, "https://example.com", ["https://example.com"], True)
        assert entered.wait(timeout=2)
        try:
            status = pool.submit(manager.status).result(timeout=1)
            assert status["starting_sessions"] == 1
            manager.close_all()
        finally:
            release.set()
        with pytest.raises(isolated_browser.BrowserSessionError, match="CANCELLED"):
            future.result(timeout=3)
    assert closed
    assert manager.status()["session_count"] == 0
    assert manager.status()["starting_sessions"] == 0


def test_queued_browser_command_rechecks_safety_before_writing():
    import io
    import queue
    from types import SimpleNamespace
    from nexora_os.backend.connectors.isolated_browser import BrowserSession
    worker = BrowserSession.__new__(BrowserSession)
    worker.lock = threading.Lock()
    worker.process = SimpleNamespace(poll=lambda: None, stdin=io.StringIO())
    worker.responses = queue.Queue()
    def stopped():
        raise RuntimeError("Emergency stop")
    with pytest.raises(RuntimeError, match="Emergency stop"):
        worker.command({"action": "fill"}, preflight=stopped)
    assert worker.process.stdin.getvalue() == ""
