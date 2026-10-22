import json

from nexora_os.edge_runtime import EdgeJournal


def test_event_replay_survives_restart_and_excludes_sensitive_data(tmp_path):
    path = tmp_path / "journal.db"
    journal = EdgeJournal(path)
    journal.begin({"task_id": "task_one", "actions": []})
    journal.start_step("task_one", 0)
    journal.finish_step("task_one", 0, {"ok": True, "action": "keyboard.type", "text": "private",
        "image": "pixels", "verification": {"verified": True, "method": "readback"}})
    first = journal.events(limit=2)
    assert first["next_cursor"] == 2
    journal.close()
    journal = EdgeJournal(path)
    rest = journal.events(after=first["next_cursor"])
    assert len(rest["events"]) == 1
    assert rest["events"][0]["status"] == "verified"
    assert "private" not in json.dumps(rest)
    assert "pixels" not in json.dumps(rest)
    assert journal.events(after=3)["events"] == []
    journal.close()


def test_duplicate_delivery_does_not_duplicate_start_event(tmp_path):
    journal = EdgeJournal(tmp_path / "journal.db")
    task = {"task_id": "task_one", "actions": []}
    journal.begin(task)
    journal.begin(task)
    assert len(journal.events()["events"]) == 1
    journal.close()


def test_clarification_never_completes_task(tmp_path, monkeypatch):
    from nexora_os import edge_agent
    monkeypatch.setattr(edge_agent, "RUNTIME_DIRECTORY", tmp_path)
    monkeypatch.setattr(edge_agent, "observe_desktop", lambda *a: {})
    monkeypatch.setattr(edge_agent, "append_experience", lambda *a: None)
    monkeypatch.setattr(edge_agent, "open_self_repair_prompt", lambda *a: None)
    result = edge_agent.execute_task({"actions": [{"type": "command.needs_clarification"}]})
    assert result["ok"] is False
    assert result["verification"]["verified"] is False


def test_pause_and_resume_skip_completed_input(tmp_path, monkeypatch):
    from nexora_os import edge_agent
    monkeypatch.setattr(edge_agent, "RUNTIME_DIRECTORY", tmp_path)
    monkeypatch.setattr(edge_agent, "observe_desktop", lambda *a: {})
    monkeypatch.setattr(edge_agent, "append_experience", lambda *a: None)
    monkeypatch.setattr(edge_agent, "open_self_repair_prompt", lambda *a: None)
    states = iter(["ACTIVE", "PAUSED", "ACTIVE", "ACTIVE"])
    monkeypatch.setattr(edge_agent, "get_json", lambda *a: {"active": False, "goal_status": next(states)})
    calls = []
    monkeypatch.setattr(edge_agent, "type_text", lambda text, *a: calls.append(text) or {
        "ok": True, "verification": {"verified": True}})
    task = {"task_id": "task_pause", "goal_id": "goal_1", "_cloud_url": "https://example.test",
            "actions": [{"type": "keyboard.type", "text": "one"}, {"type": "keyboard.type", "text": "two"}]}
    paused = edge_agent.execute_task(task)
    assert paused["status"] == "BLOCKED"
    assert paused["verification"]["error_type"] == "GOAL_PAUSED"
    resumed = edge_agent.execute_task(task)
    assert resumed["ok"]
    assert calls == ["one", "two"]
    journal = EdgeJournal(tmp_path / "runtime.sqlite3")
    assert all(row["goal_id"] == "goal_1" for row in journal.events()["events"])
    journal.close()


def test_task_cannot_be_rebound_to_another_goal(tmp_path):
    import pytest
    journal = EdgeJournal(tmp_path / "runtime.sqlite3")
    journal.begin({"task_id": "one", "goal_id": "goal_1", "actions": []})
    with pytest.raises(ValueError, match="binding changed"):
        journal.begin({"task_id": "one", "goal_id": "goal_2", "actions": []})
    journal.close()
