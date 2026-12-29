"""Tests for dynamic agents and workflow engine."""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def assert_true(value, message: str) -> None:
    if not value:
        raise AssertionError(message)


def test_agent_registry_create_and_run() -> None:
    from backend.agents import AgentRegistry, AgentSpec
    from backend.core import EventBus

    registry = AgentRegistry(EventBus())
    created = registry.create_agent(
        AgentSpec(
            name="ProjectMonitorAgent",
            objective="Monitor python project health.",
            capabilities=["project.monitor"],
            tools=["filesystem.read"],
            memory_access=["project"],
            permissions=["read", "execute"],
        )
    )
    run = registry.run_agent(created["agent_id"], {"project": "demo"})
    assert_true(created["agent_id"].startswith("agent-"), "agent id should be generated")
    assert_true(run["ok"], "created agent should execute")
    assert_true(run["action"] == "project.monitor", "monitor objective should route to monitor action")


def test_workflow_engine_generated_morning_flow() -> None:
    from backend.agents import AgentRegistry
    from backend.core import EventBus
    from backend.workflows import WorkflowEngine

    bus = EventBus()
    registry = AgentRegistry(bus)
    engine = WorkflowEngine(bus, registry)
    definition = engine.create_from_text("Every morning check my project run tests and notify me")
    engine.register_workflow(definition)
    run = engine.execute_workflow(definition.workflow_id, {"project": "demo"})
    assert_true(not run["ok"], "morning workflow must not claim tests ran without a runner")
    assert_true(len(run["steps"]) >= 2, "workflow should include structured steps")


def test_cognitive_core_agent_and_workflow_paths() -> None:
    from backend.core.cognitive_core import CognitiveCoreRuntime

    with tempfile.TemporaryDirectory() as temp_dir:
        runtime = CognitiveCoreRuntime(Path(temp_dir))
        agent_result = runtime.process("s1", "create an agent that monitors my python project")
        workflow_result = runtime.process("s1", "every morning run workflow for project tests")
        shutdown = runtime.shutdown()
    assert_true(agent_result["execute"]["mode"] == "agent_create", "agent request should run agent creation path")
    assert_true(workflow_result["execute"]["mode"] == "workflow", "workflow request should run workflow path")
    assert_true(shutdown["ok"], "shutdown should succeed")


def main() -> None:
    tests = [test_agent_registry_create_and_run, test_workflow_engine_generated_morning_flow, test_cognitive_core_agent_and_workflow_paths]
    passed = 0
    for test in tests:
        test()
        passed += 1
        print(f"PASS {test.__name__}", flush=True)
    print(f"\nAgents/workflows tests: {passed}/{len(tests)} passed", flush=True)


if __name__ == "__main__":
    main()
