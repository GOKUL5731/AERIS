import json
from unittest.mock import patch

import pytest

from nexora_os import edge_agent
from nexora_os.edge_runtime import EdgeJournal, ResourceBusy, connector_lease, desktop_lease, sanitize


@pytest.fixture
def runtime(tmp_path, monkeypatch):
    monkeypatch.setattr(edge_agent, "RUNTIME_DIRECTORY", tmp_path)
    monkeypatch.setattr(edge_agent, "observe_desktop", lambda *args: {"ok": True})
    monkeypatch.setattr(edge_agent, "append_experience", lambda *args: None)
    monkeypatch.setattr(edge_agent, "open_self_repair_prompt", lambda *args: None)
    return tmp_path


def test_duplicate_delivery_does_not_type_twice(runtime):
    task = {"task_id": "duplicate", "actions": [{"type": "keyboard.type", "target": "Notepad", "text": "hello"}]}
    with patch.object(edge_agent, "type_text", return_value={"ok": True, "verification": {"verified": True}}) as action:
        assert edge_agent.execute_task(task)["ok"]
        replay = edge_agent.execute_task(task)
    assert replay["ok"] and replay["replayed_from_checkpoint"]
    assert action.call_count == 1


def test_dispatch_success_without_proof_fails(runtime):
    with patch.object(edge_agent, "open_application", return_value={"ok": True}):
        assert not edge_agent.execute_task({"actions": [{"type": "application.open", "target": "Notepad"}]})["ok"]


def test_interrupted_input_never_replays(runtime):
    task = {"task_id": "interrupted", "actions": [{"type": "keyboard.type", "target": "Notepad", "text": "hello"}]}
    journal = EdgeJournal(runtime / "runtime.sqlite3")
    journal.begin(task)
    journal.start_step(task["task_id"], 0)
    journal.close()
    with patch.object(edge_agent, "type_text") as action:
        result = edge_agent.execute_task(task)
    action.assert_not_called()
    assert result["results"][0]["verification"]["error_type"] == "UNCERTAIN_PREVIOUS_EFFECT"


def test_changed_payload_cannot_reuse_task_id(runtime):
    journal = EdgeJournal(runtime / "runtime.sqlite3")
    journal.begin({"task_id": "same", "actions": []})
    with pytest.raises(ValueError):
        journal.begin({"task_id": "same", "actions": [{"type": "mouse.click"}]})
    journal.close()


def test_lease_excludes_competitor_and_releases_after_exception(tmp_path):
    with pytest.raises(RuntimeError, match="fixture"):
        with desktop_lease(tmp_path):
            with pytest.raises(ResourceBusy):
                with desktop_lease(tmp_path):
                    pytest.fail("Concurrent access")
            raise RuntimeError("fixture")
    with desktop_lease(tmp_path):
        pass


def test_connector_lease_prevents_duplicate_pollers(tmp_path):
    with connector_lease(tmp_path):
        with pytest.raises(ResourceBusy, match="already running"):
            with connector_lease(tmp_path):
                pytest.fail("Concurrent connector started")


def test_learned_method_survives_restart_and_changes_preference(tmp_path):
    path = tmp_path / "experience.sqlite3"
    journal = EdgeJournal(path)
    journal.record_method("Editor", "File", "pointer", False)
    journal.record_method("Editor", "File", "invoke", True)
    journal.close()
    journal = EdgeJournal(path)
    assert journal.rank_methods("Editor", "File", ["pointer", "invoke"])[0] == "invoke"
    assert journal.rank_methods("Other", "File", ["pointer", "invoke"])[0] == "pointer"
    journal.close()


def test_sanitization_removes_input_and_credentials():
    value = sanitize({"text": "private body", "nested": {"api_key": "abc"}, "error": "password=hunter2"})
    assert "private body" not in json.dumps(value)
    assert "hunter2" not in json.dumps(value)
    assert "abc" not in json.dumps(value)


def test_result_delivery_survives_restart(tmp_path):
    path = tmp_path / "outbox.sqlite3"
    journal = EdgeJournal(path)
    journal.begin({"task_id": "task_delivery", "actions": []})
    journal.finish("task_delivery", {"task_id": "task_delivery", "status": "SUCCESS", "ok": True})
    journal.close()
    journal = EdgeJournal(path)
    assert journal.outbox()[0]["task_id"] == "task_delivery"
    journal.acknowledge("task_delivery")
    assert journal.outbox() == []
    journal.close()
