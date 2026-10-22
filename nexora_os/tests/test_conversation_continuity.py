from fastapi import HTTPException
from fastapi.testclient import TestClient

from nexora_os.backend import server
import asyncio
import pytest


def test_answer_mode_never_dispatches_even_with_action_words(monkeypatch):
    async def answer(text, session_id): return "Instructions only"
    async def dispatch(*args, **kwargs): pytest.fail("Answer mode must not dispatch")
    monkeypatch.setattr(server, "_answer_request", answer)
    monkeypatch.setattr(server, "_run_computer_goal", dispatch)
    result = asyncio.run(server._process_chat(server.ChatRequest(text="open notepad", execution_mode="answer")))
    assert result.route == "assistant_answer"
    assert result.response == "Instructions only"


def test_explicit_desktop_mode_routes_unfamiliar_text_to_durable_goal(tmp_path, monkeypatch):
    goals = server.DurableGoalManager(tmp_path / 'goals.db')
    monkeypatch.setattr(server, "execution_goals", goals)
    observed = {}
    async def dispatch(text, goal_id):
        observed.update(text=text, goal_id=goal_id)
        return {"status": "failed", "result": {"ok": False, "status": "NO_ACTION", "verification": {"verified": False}}}
    monkeypatch.setattr(server, "_run_computer_goal", dispatch)
    result = asyncio.run(server._process_chat(server.ChatRequest(text="Bring up my simple text editor", execution_mode="desktop")))
    assert result.route == "computer_use_agent"
    assert result.goal_id == observed['goal_id']
    assert observed['text'] == 'Bring up my simple text editor'
    goals._db.close()


def test_invalid_request_mode_is_rejected_before_dispatch():
    assert TestClient(server.app).post('/api/chat', json={"text": "hello", "execution_mode": "shell"}).status_code == 422


@pytest.mark.parametrize("text", ["calculate 7 plus 5 in calculator", "draw a circle in Paint", "export a draft using my editor"])
def test_named_application_operations_route_to_desktop(text):
    assert server._looks_like_computer_goal(text)


def test_empty_general_result_is_not_reported_as_processed(monkeypatch):
    class Core:
        def process(self, session_id, text):
            return {"understand": {"intent": "general.task"},
                    "execute": {"status": "ok"}}
    monkeypatch.setattr(server, "core_runtime", Core())
    async def unavailable(text, session_id):
        return 'No permitted reasoning model is ready.'
    monkeypatch.setattr(server, '_answer_request', unavailable)
    monkeypatch.setattr(server, '_reasoning_snapshot', lambda: {'ready': False})
    result = asyncio.run(server._process_chat(server.ChatRequest(text="ordinary request")))
    assert result.execution_result["status"] == "BLOCKED"
    assert 'No permitted reasoning model' in result.response


def test_chat_history_is_stored_per_session_and_survives_reopen(tmp_path, monkeypatch):
    path = tmp_path / "conversation.db"
    memory = server.ConversationMemory(path, server.bus)
    monkeypatch.setattr(server, "conversation_memory", memory)
    async def process(req):
        return server.ChatResponse(session_id=req.session_id, response="Observed reply")
    monkeypatch.setattr(server, "_process_chat", process)
    client = TestClient(server.app)
    first = client.post("/api/chat", json={"text": "Project A", "session_id": "owner_a"})
    assert first.json()["memory_stored"] is True
    client.post("/api/chat", json={"text": "Project B", "session_id": "owner_b"})
    memory.close()
    reopened = server.ConversationMemory(path, server.bus)
    monkeypatch.setattr(server, "conversation_memory", reopened)
    rows = client.get("/api/memory/conversations?session_id=owner_a").json()["turns"]
    assert [row["content"] for row in rows] == ["Project A", "Observed reply"]
    assert all(row["session_id"] == "owner_a" for row in rows)
    reopened.close()


def test_rejected_command_is_not_stored_as_an_executed_turn(tmp_path, monkeypatch):
    memory = server.ConversationMemory(tmp_path / "conversation.db", server.bus)
    monkeypatch.setattr(server, "conversation_memory", memory)
    async def reject(req):
        raise HTTPException(status_code=409, detail="Goal paused")
    monkeypatch.setattr(server, "_process_chat", reject)
    response = TestClient(server.app).post("/api/chat", json={"text": "continue", "session_id": "owner"})
    assert response.status_code == 409
    assert memory.get_recent("owner") == []
    memory.close()


def test_failed_history_storage_does_not_claim_memory_was_saved(monkeypatch):
    async def process(req):
        return server.ChatResponse(session_id=req.session_id, response="Response available")
    class BrokenMemory:
        def add_turn(self, *args):
            raise RuntimeError("Storage unavailable")
    monkeypatch.setattr(server, "_process_chat", process)
    monkeypatch.setattr(server, "conversation_memory", BrokenMemory())
    result = TestClient(server.app).post("/api/chat", json={"text": "hello", "session_id": "owner"}).json()
    assert result["response"] == "Response available"
    assert result["memory_stored"] is False
