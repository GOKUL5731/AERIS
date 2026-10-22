import asyncio
import pytest
from nexora_os.backend.core.event_bus import EventBus
from nexora_os.backend.workflows.engine import WorkflowEngine


def test_saved_graph_and_trace_survive_restart(tmp_path):
    path = tmp_path / "workflows.db"
    engine = WorkflowEngine(path, EventBus())
    engine.save({"name": "notify", "graph": {"nodes": [
        {"id": "second", "type": "notify", "data": {"message": "second"}},
        {"id": "first", "type": "notify", "data": {"message": "first"}},
    ], "edges": [{"source": "first", "target": "second"}]}})
    restarted = WorkflowEngine(path, EventBus())
    result = asyncio.run(restarted.run("notify"))
    assert result["completed"] == ["first", "second"]
    again = WorkflowEngine(path, EventBus())
    assert len(again.trace("notify", result["run_id"])) == 2
    assert again.trace("another", result["run_id"]) == []


def test_cyclic_graph_is_rejected(tmp_path):
    engine = WorkflowEngine(tmp_path / "wf.db", EventBus())
    with pytest.raises(ValueError, match="cycle"):
        engine.save({"name": "cycle", "graph": {"nodes": [{"id": "a", "type": "notify"}],
                                                 "edges": [{"source": "a", "target": "a"}]}})
    assert engine.get("cycle") is None
