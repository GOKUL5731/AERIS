import asyncio
import pytest
from fastapi.testclient import TestClient

from nexora_os.backend.brain.goal_manager import GoalManager


def waiting_goal(manager):
    goal = manager.resolve("Write a report", "owner")
    manager.record_task(goal["id"], "missing-model", "MODEL_REQUIRED")
    return manager.wait_for_capability(goal["id"], "missing-model", "MODEL_REQUIRED", "write about planets")


def test_dependency_wait_survives_restart_and_preserves_pending_followup(tmp_path):
    path = tmp_path / "goals.db"
    manager = GoalManager(path)
    goal = waiting_goal(manager)
    assert goal["status"] == "WAITING"
    assert goal["required_capabilities"] == ["inference.reasoning"]
    assert "planets" not in str(goal["result"]["waiting_for"])
    manager._db.close()
    reopened = GoalManager(path)
    assert reopened.current("owner")["id"] == goal["id"]
    with pytest.raises(ValueError, match="waiting"):
        reopened.resolve("continue", "owner")
    retried = reopened.prepare_capability_retry(goal["id"])
    assert not reopened.can_complete(goal["id"])
    assert retried["id"] == goal["id"]
    assert retried["retry_request"] == "write about planets"
    assert retried["original_request"] == "Write a report"
    assert retried["retry_count"] == 1
    assert "pending_instruction" not in retried["result"]
    with pytest.raises(ValueError): reopened.transition(goal["id"], "complete")
    reopened.record_task(goal["id"], "executed", "DONE", True)
    assert reopened.can_complete(goal["id"])
    assert reopened.transition(goal["id"], "complete")["status"] == "COMPLETED"
    reopened._db.close()


def test_retry_never_supersedes_an_executed_or_failed_task(tmp_path):
    manager = GoalManager(tmp_path / "goals.db")
    goal = manager.resolve("Edit", "owner")
    manager.record_task(goal["id"], "failed", "FAILED")
    with pytest.raises(ValueError): manager.wait_for_capability(goal["id"], "failed", "MODEL_REQUIRED")
    manager.record_task(goal["id"], "ran", "MODEL_REQUIRED")
    manager.ledger.create(goal["id"], [{"action": "type_text"}], run_id="ran")
    with pytest.raises(ValueError, match="journaled"):
        manager.wait_for_capability(goal["id"], "ran", "MODEL_REQUIRED")
    assert manager.get_goal(goal["id"])["status"] == "ACTIVE"
    manager._db.close()


def test_resolving_dependency_does_not_hide_other_failed_work(tmp_path):
    manager = GoalManager(tmp_path / "goals.db")
    goal = waiting_goal(manager)
    manager.record_task(goal["id"], "other-failure", "FAILED")
    manager.prepare_capability_retry(goal["id"])
    manager.record_task(goal["id"], "new-success", "DONE", True)
    with pytest.raises(ValueError): manager.transition(goal["id"], "complete")
    manager._db.close()


@pytest.mark.parametrize("operation", ["pause", "cancel"])
def test_paused_and_cancelled_waits_never_dispatch_retry(tmp_path, operation):
    manager = GoalManager(tmp_path / "goals.db")
    goal = waiting_goal(manager)
    manager.transition(goal["id"], operation)
    with pytest.raises(ValueError): manager.prepare_capability_retry(goal["id"])
    if operation == "pause":
        assert manager.transition(goal["id"], "resume")["status"] == "WAITING"
    manager._db.close()


def test_server_records_wait_and_retries_same_pending_instruction(tmp_path, monkeypatch):
    from nexora_os.backend import server
    from nexora_os.backend.computer.agent import DesktopWorkSession
    manager = GoalManager(tmp_path / "goals.db")
    goal = manager.resolve("Open editor", "owner")
    manager.update_goal(goal["id"], result={"purpose": "evaluation"})
    monkeypatch.setattr(server, "execution_goals", manager)
    monkeypatch.setattr(server, "computer_execution_lock", asyncio.Lock())
    monkeypatch.setattr(server, "EMERGENCY_STOP_FILE", tmp_path / "stop.json")
    calls = []
    class Agent:
        session = DesktopWorkSession()
        async def run_goal(self, text, max_steps=6):
            calls.append(text)
            return {"ok": False, "status": "MODEL_REQUIRED", "verification": {"verified": False}}
    agent = Agent()
    monkeypatch.setattr(server, "_ensure_computer_agent", lambda: agent)
    asyncio.run(server._run_computer_goal("write about planets", goal["id"]))
    assert manager.get_goal(goal["id"])["status"] == "WAITING"
    client = TestClient(server.app)
    detail = client.get(f"/api/goals/{goal['id']}").json()
    assert detail["goal"]["waiting_for"]["reason"] == "MODEL_REQUIRED"
    assert detail["goal"]["can_complete"] is False
    assert "planets" not in str(detail)
    response = client.post(f"/api/goals/{goal['id']}/retry")
    assert response.status_code == 200
    assert response.json()["result"]["goal_id"] == goal["id"]
    assert calls == ["write about planets", "write about planets"]
    assert manager.get_goal(goal["id"])["status"] == "WAITING"
    assert manager.get_goal(goal["id"])["retry_count"] == 1
    assert client.post(f"/api/goals/{goal['id']}/complete").status_code == 409
    manager._db.close()


def test_emergency_stop_blocks_retry_before_goal_mutation(tmp_path, monkeypatch):
    from nexora_os.backend import server
    manager = GoalManager(tmp_path / "goals.db")
    goal = waiting_goal(manager)
    monkeypatch.setattr(server, "execution_goals", manager)
    monkeypatch.setattr(server, "_emergency_active", lambda: True)
    response = TestClient(server.app).post(f"/api/goals/{goal['id']}/retry")
    assert response.status_code == 423
    assert manager.get_goal(goal["id"])["status"] == "WAITING"
    assert manager.tasks(goal["id"])[0]["status"] == "MODEL_REQUIRED"
    manager._db.close()


def test_task_result_cannot_claim_reserved_superseded_state(tmp_path):
    manager = GoalManager(tmp_path / "goals.db")
    goal = manager.resolve("Work", "owner")
    with pytest.raises(ValueError, match="checked capability retry"):
        manager.record_task(goal["id"], "fake", "SUPERSEDED_NO_ACTION")
    assert manager.tasks(goal["id"]) == []
    manager._db.close()


def test_conversational_retry_is_session_scoped_and_answer_mode_never_dispatches(tmp_path, monkeypatch):
    from nexora_os.backend import server
    manager = GoalManager(tmp_path / "goals.db")
    goal = waiting_goal(manager)
    monkeypatch.setattr(server, "execution_goals", manager)
    calls = []
    async def retry(goal_id):
        calls.append(goal_id)
        return {"result": {"ok": False, "waiting_for": {"reason": "MODEL_REQUIRED"}}}
    async def answer(*args):
        return "Answer only"
    monkeypatch.setattr(server, "_retry_capability_goal", retry)
    monkeypatch.setattr(server, "_answer_request", answer)
    response = asyncio.run(server._process_chat(server.ChatRequest(text="continue", session_id="owner")))
    assert response.goal_id == goal["id"]
    assert "Waiting" in response.response
    assert calls == [goal["id"]]
    asyncio.run(server._process_chat(server.ChatRequest(text="retry", session_id="owner", execution_mode="answer")))
    assert calls == [goal["id"]]
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as error:
        asyncio.run(server._process_chat(server.ChatRequest(text="retry", session_id="owner", goal_id="other")))
    assert error.value.status_code == 409
    assert calls == [goal["id"]]
    manager._db.close()
