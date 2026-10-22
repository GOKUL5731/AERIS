import pytest

from nexora_os.backend.brain.goal_manager import GoalManager


def test_local_goal_continuity_restart_and_historical_selection(tmp_path):
    path = tmp_path / "goals.db"
    manager = GoalManager(path)
    first = manager.resolve("open editor", "owner")
    second = manager.resolve("make it bigger", "owner")
    assert first["id"] == second["id"]
    manager._db.close()
    manager = GoalManager(path)
    assert manager.resolve("continue", "owner")["id"] == first["id"]
    assert manager.resolve("new", "owner", new_goal=True)["id"] != first["id"]
    assert manager.resolve("old goal", "owner", first["id"])["id"] == first["id"]
    with pytest.raises(ValueError, match="session"):
        manager.resolve("other", "other", first["id"])
    manager._db.close()


def test_goal_lifecycle_requires_all_verified_postconditions(tmp_path):
    manager = GoalManager(tmp_path / "goals.db")
    goal = manager.resolve("edit", "owner")
    with pytest.raises(ValueError, match="verified"):
        manager.transition(goal["id"], "complete")
    manager.record_task(goal["id"], "task_one", "SUCCESS", False)
    with pytest.raises(ValueError, match="verified"):
        manager.transition(goal["id"], "complete")
    manager.transition(goal["id"], "pause")
    with pytest.raises(ValueError, match="Resume"):
        manager.resolve("continue", "owner")
    manager.transition(goal["id"], "resume")
    manager.record_task(goal["id"], "task_two", "SUCCESS", True)
    manager.record_task(goal["id"], "task_two", "FAILED", False)
    assert manager.tasks(goal["id"])[-1]["status"] == "SUCCESS"
    manager.transition(goal["id"], "cancel")
    with pytest.raises(ValueError, match="Closed"):
        manager.transition(goal["id"], "resume")
    manager._db.close()


def test_local_goal_api_roundtrip_uses_real_sqlite(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from nexora_os.backend import server
    manager = GoalManager(tmp_path / "goals.db")
    monkeypatch.setattr(server, "execution_goals", manager)
    monkeypatch.setattr(server, "EMERGENCY_STOP_FILE", tmp_path / "stop.json")
    goal = manager.resolve("editor", "owner")
    client = TestClient(server.app)
    assert client.get(f"/api/goals/{goal['id']}").json()["goal"]["status"] == "ACTIVE"
    assert client.post(f"/api/goals/{goal['id']}/pause").json()["goal"]["status"] == "PAUSED"
    assert client.post(f"/api/goals/{goal['id']}/complete").status_code == 409
    assert client.post(f"/api/goals/{goal['id']}/resume").status_code == 200
    assert client.post(f"/api/goals/{goal['id']}/cancel").json()["goal"]["status"] == "CANCELLED"
    manager._db.close()


def test_typing_followup_is_routed_from_persisted_goal_after_restart(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from nexora_os.backend import server
    manager = GoalManager(tmp_path / "goals.db")
    goal = manager.resolve("open editor", "owner")
    manager.update_goal(goal["id"], result={"active_app": "editor"})
    monkeypatch.setattr(server, "execution_goals", manager)
    monkeypatch.setattr(server, "computer_agent", None)
    monkeypatch.setattr(server, "core_runtime", None)
    monkeypatch.setattr(server, "EMERGENCY_STOP_FILE", tmp_path / "stop.json")
    conversation = server.ConversationMemory(tmp_path / "conversation.db", server.bus)
    monkeypatch.setattr(server, "conversation_memory", conversation)
    called = []
    async def run(text, goal_id):
        called.append((text, goal_id))
        return {"result": {"ok": True, "verification": {"verified": True}}}
    monkeypatch.setattr(server, "_run_computer_goal", run)
    reply = TestClient(server.app).post("/api/chat", json={"text": "type EXACT", "session_id": "owner"})
    assert reply.json()["goal_id"] == goal["id"]
    assert called == [("type EXACT", goal["id"])]
    assert [row["role"] for row in conversation.get_recent("owner")] == ["user", "assistant"]
    conversation.close()
    manager._db.close()
