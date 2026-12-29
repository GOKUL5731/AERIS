import asyncio
import pytest
from fastapi.testclient import TestClient
from backend import live_graphs, live_skills, server
from backend.core.event_bus import EventBus
from backend.workflows.engine import WorkflowEngine


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "DATA_DIR", tmp_path)
    monkeypatch.setattr(server, "EMERGENCY_STOP_FILE", tmp_path / "stop")
    monkeypatch.setattr(live_skills, "DB", tmp_path / "tasks.db")
    return TestClient(server.app)


def spec(name, *nodes):
    return {
        "name": name,
        "graph": {
            "nodes": [
                {"id": str(i), "type": kind, "data": data}
                for i, (kind, data) in enumerate(nodes)
            ],
            "edges": [],
        },
    }


def test_api_branch_routing_and_persistence(client, monkeypatch):
    live_skills.notebook(live_skills.Step("task", "Book room"))
    live_skills.notebook(live_skills.Step("reminder", "Water plants", 90))
    plan = spec(
        "Today",
        ("list_tasks", {}),
        ("list_reminders", {}),
        ("llm", {"prompt": "Plan"}),
        ("llm", {"prompt": "Other"}),
    )
    plan["graph"]["edges"] = [
        {"source": "0", "target": "2"},
        {"source": "1", "target": "3"},
    ]
    seen = []

    def summarize(prompt, inputs, stop):
        seen.append(inputs)
        return {"ok": True, "text": prompt}

    monkeypatch.setattr(live_graphs, "summarize", summarize)
    assert client.post("/workflows/graph/save", json=plan).status_code == 200
    assert (
        client.post(
            "/workflows/graph/save", json=dict(plan, create_only=True)
        ).status_code
        == 409
    )
    assert client.get("/workflows/graph/Today").json() == plan
    assert client.get("/workflows/graphs").json()["graphs"][0]["node_count"] == 4
    result = client.post("/workflows/graph/run/Today").json()
    assert result["ok"] and len(seen) == 2
    assert (
        seen[0] == {"0": "#1 Book room"}
        and list(seen[1]) == ["1"]
        and "Water plants" in seen[1]["1"]
    )
    trace = client.get("/workflows/trace/Today").json()["trace"]
    assert len(trace) == 4 and "Book room" not in str(trace)
    assert (
        client.get(
            "/workflows/trace/Today", params={"run_id": result["run_id"]}
        ).json()["trace"]
        == trace
    )


def test_unavailable_and_invalid_graphs(client):
    assert client.post("/workflows/graph/run/test").status_code == 404
    for node in (
        {"id": "x", "type": "browser"},
        {"id": [], "type": "trigger"},
        {"id": "a", "type": "notify", "data": 5},
    ):
        assert (
            client.post(
                "/workflows/graph/save",
                json={"name": "bad", "graph": {"nodes": [node]}},
            ).status_code
            == 422
        )
    draft = client.post("/workflows/generate", json={"description": "Brief me"}).json()
    assert draft["generated"] and not draft["spec"]["enabled"]
    assert not client.get("/workflows/graphs").json()["graphs"]


def test_nested_cycle_and_missing_child_prevent_any_execution(tmp_path):
    engine = WorkflowEngine(tmp_path / "flow.db", EventBus())
    effects = []
    engine.node_executor = lambda *_: effects.append(1) or {"ok": True}
    engine.save(spec("A", ("memory_save", {}), ("workflow_trigger", {"name": "B"})))
    assert "Unknown" in asyncio.run(engine.run("A"))["error"]
    engine.save(spec("B", ("workflow_trigger", {"name": "A"})))
    assert "cycle" in asyncio.run(engine.run("A"))["error"]
    assert not effects
    engine.save(spec("B", ("notify", {"message": "Done"})))
    result = asyncio.run(engine.run("A"))
    assert (
        result["ok"] and result["outputs"]["1"]["completed"] == ["0"] and effects == [1]
    )


def test_stop_and_failed_model_preserve_readings(client, monkeypatch):
    plan = spec("Health", ("system_health", {}), ("llm", {}), ("notify", {}))
    assert client.post("/workflows/graph/save", json=plan).status_code == 200
    monkeypatch.setattr(
        live_graphs, "summarize", lambda *_: {"ok": False, "error": "Unavailable"}
    )
    result = client.post("/workflows/graph/run/Health").json()
    assert (
        not result["ok"]
        and result["completed"] == ["0"]
        and "CPU" in result["outputs"]["0"]["text"]
    )
    server.EMERGENCY_STOP_FILE.write_text('{"active":true}')
    assert client.post("/workflows/graph/run/Health").status_code == 423


def test_stop_during_wait_prevents_next_step(tmp_path):
    engine = WorkflowEngine(tmp_path / "wait.db", EventBus())
    engine.save(spec("Pause", ("wait", {"seconds": 5}), ("notify", {})))
    active = False

    def stop():
        if active:
            raise RuntimeError("Emergency stop")

    engine.check_stop = stop

    async def interrupt():
        nonlocal active
        run = asyncio.create_task(engine.run("Pause"))
        await asyncio.sleep(0.05)
        active = True
        return await asyncio.wait_for(run, timeout=1)

    result = asyncio.run(interrupt())
    assert (
        not result["ok"]
        and result["completed"] == []
        and result["error"] == "Emergency stop"
    )


def test_unverified_output_does_not_pass(tmp_path):
    engine = WorkflowEngine(tmp_path / "bad.db", EventBus())
    engine.save(spec("Invalid", ("llm", {}), ("notify", {})))
    engine.node_executor = lambda *_: {"ok": "false", "text": "No result"}
    result = asyncio.run(engine.run("Invalid"))
    assert not result["ok"] and not result["completed"]
