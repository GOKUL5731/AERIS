"""Verify both dashboard transports without launching the Windows host."""
from pathlib import Path
import importlib.util
import shutil
import sys
from types import SimpleNamespace as NS

from fastapi.testclient import TestClient


def test_http_and_websocket_use_same_agent_status(tmp_path, monkeypatch):
    root = tmp_path / "app"
    path = root / "backend" / "server.py"
    path.parent.mkdir(parents=True)
    shutil.copyfile(Path(__file__).resolve().parents[1] / "backend" / "server.py", path)
    monkeypatch.chdir(root)
    monkeypatch.setattr(sys, "path", list(sys.path))
    monkeypatch.setenv("AERIS_DATA_ROOT", str(root / "data"))
    spec = importlib.util.spec_from_file_location("backend._test_dashboard", path)
    server = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, server)
    dist = root / "frontend/dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("dashboard")
    spec.loader.exec_module(server)
    server._reasoning_snapshot = lambda: {"ready": False}
    stable = server.StableAgentRuntime(server.bus, None, None)
    stable.start()
    stable.agents["voice"].shutdown()
    server.core_runtime = NS(agents=stable)
    server.agent_registry.list_agents = lambda: [
        {"name": "Morning", "agent_id": "A", "objective": "Read reminders", "health_state": "failed"}]
    # No lifespan startup. No external services or real device connections.
    client = TestClient(server.app)
    for path in ["/", "/agents", "/vision", "/presence"]:
        page = client.get(path, headers={"Accept": "text/html"})
        assert page.text == "dashboard"
        assert page.headers["cache-control"] == "no-store"
    registered = client.get("/api/agents").json()["agents"]
    assert {row["name"]: row["status"] for row in registered} == {
        "voice": "stopped", "workflow": "running", "planner": "running", "Morning": "failed"}
    rows = client.get("/agents").json()
    assert rows["tool_agents"][0]["status"] == "failed"
    assert {r["name"] for r in rows["runtime_agents"]} == {"planner", "voice", "workflow"}
    assert client.get("/state").json()["agents"] == rows
    with client.websocket_connect("/ws/events") as socket:
        socket.send_text("ping")
        snapshot = socket.receive_json()
        assert snapshot["type"] == "snapshot"
        assert snapshot["state"]["agents"] == rows
        assert snapshot["metrics"]["active_agents"] == snapshot["status"]["active_agents"] == 2
        assert socket.receive_json()["type"] == "pong"
    stable.shutdown()
    assert server._get_metrics()["active_agents"] == 0
    assert not next(row for row in server._get_module_states() if row["module"] == "agents")["alive"]
