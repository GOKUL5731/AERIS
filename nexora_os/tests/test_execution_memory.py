import json
from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient

from nexora_os.backend import server
from nexora_os.backend.core import EventBus
from nexora_os.backend.memory.cognitive import CognitiveMemory


def test_recall_uses_current_corrections_and_respects_sessions(tmp_path):
    path = tmp_path / "recall.db"
    memory = CognitiveMemory(path, EventBus())
    item = memory.store(memory_type="semantic", session_id="global", title="Enclosure", content="Enclosure is red",
                        metadata={"source": "owner"})
    memory.store(memory_type="semantic", session_id="someone_else", title="Enclosure", content="PRIVATE")
    memory.store(memory_type="episodic", session_id="global", title="Enclosure", content="Not a procedure")
    memory.correct(item, content="Enclosure is green", expected_content="Enclosure is red")
    memory.close()
    memory = CognitiveMemory(path, EventBus())
    recalled = memory.retrieve("What enclosure color?", session_id="owner")
    assert len(recalled) == 1
    assert recalled[0]["content"] == "Enclosure is green"
    assert recalled[0]["owner_corrected"] is True
    assert recalled[0]["source"] == "owner"
    assert memory.retrieve("the and what", session_id="owner") == []
    assert memory.retrieve("' OR 1=1 --", session_id="owner") == []
    memory.delete(item)
    assert memory.retrieve("enclosure", session_id="owner") == []
    memory.close()


def test_owner_correction_export_and_delete_are_persistent_and_conflict_safe(tmp_path, monkeypatch):
    path = tmp_path / "memory.db"
    memory = CognitiveMemory(path, EventBus())
    monkeypatch.setattr(server, "cognitive_memory", memory)
    item = memory.store(memory_type="semantic", session_id="global", title="Claim", content="Original",
                        metadata={"source": "https://example.org/source"})
    client = TestClient(server.app)
    url = f"/api/memory/entries/{item}"
    assert client.patch(url, json={"content": "Corrected", "expected_content": "Original"}).status_code == 200
    assert client.patch(url, json={"content": "Stale", "expected_content": "Original"}).status_code == 409
    assert client.patch(url, json={"content": "  ", "expected_content": "Corrected"}).status_code == 422
    memory.close()
    memory = CognitiveMemory(path, EventBus())
    monkeypatch.setattr(server, "cognitive_memory", memory)
    exported = client.get("/api/memory/export")
    assert exported.headers["cache-control"] == "no-store"
    payload = exported.json()
    assert payload["entries"][0]["content"] == "Corrected"
    assert payload["entries"][0]["metadata"]["source"] == "https://example.org/source"
    assert payload["entries"][0]["metadata"]["training_eligible"] is False
    assert payload["corrections"][0]["previous_content"] == "Original"
    assert len(payload["corrections"]) == 1
    assert client.delete(url).status_code == 200
    assert client.delete(url).status_code == 404
    assert client.get("/api/memory/export").json()["corrections"] == []
    memory.close()


def test_owner_cannot_rewrite_execution_evidence_or_other_session(tmp_path, monkeypatch):
    memory = CognitiveMemory(tmp_path / "memory.db", EventBus())
    monkeypatch.setattr(server, "cognitive_memory", memory)
    evidence = memory.record_outcome(evidence_ref="event", goal_id="goal", action="type_text", method="connector_result", verified=False)
    private = memory.store(memory_type="semantic", session_id="private", title="Private", content="Private")
    client = TestClient(server.app)
    content = memory.recent(session_id="global")[0]["content"]
    assert client.patch(f"/api/memory/entries/{evidence}", json={"content": "Success", "expected_content": content}).status_code == 409
    assert client.delete(f"/api/memory/entries/{private}").status_code == 404
    assert len(client.get("/api/memory/export").json()["entries"]) == 1
    assert memory.outcome_counts() == {"verified": 0, "unverified": 1}
    memory.close()


def test_memory_type_filter_is_applied_before_limit(tmp_path, monkeypatch):
    memory = CognitiveMemory(tmp_path / "memory.db", EventBus())
    monkeypatch.setattr(server, "cognitive_memory", memory)
    semantic = memory.store(memory_type="semantic", session_id="global", title="Source", content="Sourced knowledge")
    for index in range(3):
        memory.store(memory_type="working", session_id="global", title="Working", content=str(index))
    client = TestClient(server.app)
    result = client.get("/api/memory?memory_type=semantic&limit=1")
    assert result.status_code == 200
    assert [row["id"] for row in result.json()["entries"]] == [semantic]
    assert client.get("/api/memory?memory_type=made_up").status_code == 422
    memory.close()


def test_execution_outcomes_are_redacted_deduplicated_and_persistent(tmp_path):
    path = tmp_path / "memory.db"
    memory = CognitiveMemory(path, EventBus())
    kwargs = {"evidence_ref": "event_one", "goal_id": "goal_one", "action": "type_text",
              "method": "dom_value_readback", "verified": True}
    first = memory.record_outcome(**kwargs)
    with ThreadPoolExecutor(3) as pool:
        assert list(pool.map(lambda _: memory.record_outcome(**kwargs), range(3))) == [first] * 3
    memory.record_outcome(evidence_ref="event_two", goal_id="goal_one", action="PRIVATE DOCUMENT TEXT",
                          method="SECRET_API_TOKEN", verified=False)
    memory.close()
    memory = CognitiveMemory(path, EventBus())
    assert memory.outcome_counts() == {"verified": 1, "unverified": 1}
    entries = memory.recent(session_id="global", memory_type="episodic")
    assert "PRIVATE DOCUMENT TEXT" not in json.dumps(entries)
    assert "SECRET_API_TOKEN" not in json.dumps(entries)
    assert len(entries) == 2
    assert entries[-1]["metadata"]["evidence_ref"] == "event_one"
    assert entries[-1]["metadata"]["training_eligible"] is False
    assert entries[-1]["metadata"]["independently_audited"] is False
    memory.close()


def test_memory_read_failure_is_not_an_empty_success(tmp_path, monkeypatch):
    memory = CognitiveMemory(tmp_path / "memory.db", EventBus())
    monkeypatch.setattr(server, "cognitive_memory", memory)
    memory.close()
    result = TestClient(server.app).get("/api/memory")
    assert result.status_code == 503
    assert result.json()["detail"] == "Memory read failed"


def test_brain_learning_counts_come_from_recorded_evidence(tmp_path, monkeypatch):
    memory = CognitiveMemory(tmp_path / "memory.db", EventBus())
    monkeypatch.setattr(server, "cognitive_memory", memory)
    memory.record_outcome(evidence_ref="evidence", goal_id="goal", action="browser.fill",
                          method="dom_value_readback", verified=True, source="browser_execution")
    learning = TestClient(server.app).get("/api/brain/status").json()["learning"]
    assert learning["verified_experiences"] == 1
    assert learning["training_status"] == "SHADOW_ONLY"
    assert learning["neural_modules"] == []
    memory.close()


def test_evaluation_goal_is_explicit_and_cannot_be_completed_without_tasks(tmp_path, monkeypatch):
    manager = server.DurableGoalManager(tmp_path / "goals.db")
    monkeypatch.setattr(server, "execution_goals", manager)
    monkeypatch.setattr(server, "EMERGENCY_STOP_FILE", tmp_path / "stop.json")
    client = TestClient(server.app)
    result = client.post("/api/goals", json={"objective": "Evaluate draft", "purpose": "evaluation"})
    goal = result.json()["goal"]
    assert goal["purpose"] == "evaluation"
    assert manager.get_goal(goal["id"])["result"]["purpose"] == "evaluation"
    assert client.post(f"/api/goals/{goal['id']}/complete").status_code == 409
    manager._db.close()


def test_html_navigation_does_not_collide_with_legacy_json_routes(tmp_path, monkeypatch):
    index = tmp_path / "frontend" / "dist" / "index.html"
    index.parent.mkdir(parents=True)
    index.write_text("<!doctype html><title>AERIS test shell</title>")
    monkeypatch.setattr(server, "ROOT", tmp_path)
    memory = CognitiveMemory(tmp_path / "memory.db", EventBus())
    monkeypatch.setattr(server, "cognitive_memory", memory)
    client = TestClient(server.app)
    for path in ("/memory", "/agents", "/workflows", "/models", "/settings"):
        response = client.get(path, headers={"Accept": "text/html"})
        assert response.status_code == 200
        assert "AERIS test shell" in response.text
    assert client.get("/api/memory", headers={"Accept": "text/html"}).headers["content-type"].startswith("application/json")
    assert client.get("/memory", headers={"Accept": "application/json"}).headers["content-type"].startswith("application/json")
    assert client.get("/memory", headers={"Accept": "text/html", "Origin": "https://untrusted.example"}).status_code == 403
    assert client.get("/memory", headers={"Accept": "text/html", "Host": "untrusted.example"}).status_code == 400
    memory.close()


def test_runtime_brain_events_preserve_proof_but_not_private_payloads():
    marker = server.bus.publish("browser.action.verified", {
        "goal_id": "goal", "task_id": "task", "verified": True, "method": "dom_value_readback",
        "text": "PRIVATE DRAFT", "screenshot": "PRIVATE PIXELS", "api_key": "PRIVATE KEY",
    }, "isolated_browser")
    result = TestClient(server.app).get(f"/api/brain/events?source=runtime&after={marker.sequence - 1}").json()
    event = next(row for row in result["events"] if row["id"] == marker.event_id)
    assert event["goal_id"] == "goal"
    assert event["task_id"] == "task"
    assert event["metadata"]["verified"] is True
    assert event["metadata"]["method"] == "dom_value_readback"
    assert "PRIVATE" not in json.dumps(result)


def test_success_message_requires_boolean_postcondition_evidence():
    assert server._computer_response_text({"ok": True, "status": "SUCCESS"}).startswith("✗")
    assert server._computer_response_text({"ok": True, "verification": {"verified": "true"}}).startswith("✗")
    assert server._computer_response_text({"ok": True, "verification": {"verified": True}}).startswith("✓")
