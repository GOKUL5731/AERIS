"""Executable workflow engine with inspectable step logs."""

from __future__ import annotations

import time
import uuid
import asyncio
import inspect
import json
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..agents import AgentRegistry
from ..core import DebugLogger, EventBus


@dataclass
class WorkflowStep:
    step_id: str
    step_type: str
    name: str
    config: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "step_id": self.step_id,
            "step_type": self.step_type,
            "name": self.name,
            "config": dict(self.config),
        }


@dataclass
class WorkflowDefinition:
    workflow_id: str
    name: str
    trigger: str
    steps: list[WorkflowStep]
    enabled: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "workflow_id": self.workflow_id,
            "name": self.name,
            "trigger": self.trigger,
            "enabled": self.enabled,
            "steps": [step.to_dict() for step in self.steps],
        }


class WorkflowEngine:
    """Registers, executes, and logs workflow runs."""

    def __init__(self, bus: EventBus | Path, agents: AgentRegistry | EventBus | None = None) -> None:
        # Compatibility: older server code constructs WorkflowEngine(bus, agents),
        # while the redesigned runtime constructs WorkflowEngine(database_path, bus).
        self.database: Path | None = None
        if isinstance(bus, (str, Path)):
            self.database = Path(bus)
            self.database.parent.mkdir(parents=True, exist_ok=True)
            self.bus = agents if isinstance(agents, EventBus) else EventBus()
            self.agents = AgentRegistry(self.bus)
        else:
            self.bus = bus
            self.agents = agents if isinstance(agents, AgentRegistry) else AgentRegistry(self.bus)
        self.log = DebugLogger("workflows")
        self._workflows: dict[str, WorkflowDefinition] = {}
        self._runs: list[dict[str, Any]] = []
        self.node_executor: Any | None = None
        self.check_stop = lambda: None
        self._graphs: dict[str, dict[str, Any]] = {}
        self._traces: dict[str, list[dict[str, Any]]] = {}
        if self.database:
            with sqlite3.connect(self.database) as db:
                db.execute("CREATE TABLE IF NOT EXISTS aeris_workflow_specs (name TEXT PRIMARY KEY, body TEXT NOT NULL)")
                db.execute("CREATE TABLE IF NOT EXISTS aeris_workflow_traces (run_id TEXT PRIMARY KEY, name TEXT NOT NULL, body TEXT NOT NULL)")
                self._graphs = {name: json.loads(body) for name, body in db.execute("SELECT name, body FROM aeris_workflow_specs")}
        self.log.started()
        self.bus.publish("workflows.started", {}, source="workflows")

    def start(self) -> dict[str, Any]:
        result = {"ok": True, "workflows": len(self._workflows)}
        self.bus.publish("workflows.runtime_started", result, source="workflows")
        return result

    async def run(self, text: str, context: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            plan = self._plan(text, (), [1024])
        except ValueError as exc:
            return {"ok": False, "name": text, "completed": [], "outputs": {}, "error": str(exc)}
        return await self._execute_plan(text, plan, context)

    def _plan(self, name, ancestors, remaining):
        """Freeze the complete call tree before any node can have side effects."""
        if name in ancestors:
            raise ValueError("Workflow cycle: " + " -> ".join((*ancestors, name)))
        if len(ancestors) >= 32:
            raise ValueError("Nested workflows exceed 32 levels")
        spec = self.get(name)
        if spec is None:
            raise ValueError(f"Unknown workflow: {name}")
        if not spec.get("enabled", True):
            raise ValueError(f"Workflow is disabled: {name}")
        nodes = self._ordered_nodes(spec)
        remaining[0] -= len(nodes)
        if remaining[0] < 0:
            raise ValueError("Expanded workflow exceeds 1024 steps")
        edges = spec["graph"].get("edges", [])
        parents = {node["id"]: [] for node in nodes}
        for edge in edges:
            parents[edge.get("target", edge.get("to"))].append(edge.get("source", edge.get("from")))
        for node in nodes:
            # Graphs without edges are sequential for existing saved recipes.
            node["_parents"] = parents[node["id"]] if edges else None
            data = node.get("data", {})
            if node["type"] == "workflow_trigger":
                child = str(data.get("name", "")).strip()
                if not child:
                    raise ValueError("workflow_trigger node requires a workflow name")
                node["_child"] = (child, self._plan(child, (*ancestors, name), remaining))
            elif node["type"] == "wait":
                try:
                    seconds = float(data.get("seconds", 0))
                except (TypeError, ValueError, OverflowError):
                    seconds = -1
                if not 0 <= seconds <= 300:
                    raise ValueError("Wait must be between 0 and 300 seconds")
        return nodes

    async def _execute_plan(self, text, plan, context):
        run_id = uuid.uuid4().hex
        completed, outputs, trace = [], {}, []
        error = None
        for node in plan:
            node_type = node["type"]
            data = dict(node.get("data") or {})
            parents = node["_parents"]
            inputs = {key: outputs[key] for key in (completed[-1:] if parents is None else parents)}
            last = inputs[next(reversed(inputs))] if inputs else {}
            data["_context"] = {**(context or {}), "outputs": outputs.copy(), "inputs": inputs, "last": last}
            try:
                self.check_stop()
                if node_type == "workflow_trigger":
                    child, steps = node["_child"]
                    output = await self._execute_plan(child, steps, context)
                elif node_type == "notify":
                    message = data.get("message") or last.get("message") or last.get("text") or last.get("content")
                    output = {"ok": True, "message": str(message or "Workflow notification")}
                    self.bus.publish("workflow.notification", output, source="workflow_engine")
                elif node_type == "trigger":
                    output = {"ok": True}
                elif node_type == "wait":
                    seconds = float(data.get("seconds", 0))
                    if not 0 <= seconds <= 300:
                        raise ValueError("Wait must be between 0 and 300 seconds")
                    while seconds > 0:
                        interval = min(0.25, seconds)
                        await asyncio.sleep(interval)
                        self.check_stop()
                        seconds -= interval
                    output = {"ok": True}
                elif self.node_executor:
                    output = self.node_executor(node_type, data)
                    if inspect.isawaitable(output):
                        output = await output
                else:
                    raise ValueError(f"No executor registered for node type: {node_type}")
                if not isinstance(output, dict) or output.get("ok") is not True:
                    raise ValueError(str(output.get("error", "Node failed")) if isinstance(output, dict) else "Executor returned an invalid result")
                self.check_stop()
                outputs[node["id"]] = output
                completed.append(node["id"])
                trace.append({"node_id": node["id"], "node_type": node_type, "status": "completed"})
            except Exception as exc:
                error = str(exc) or type(exc).__name__
                trace.append({"node_id": node["id"], "node_type": node_type, "status": "failed", "error": error})
                break
        self._traces[run_id] = trace
        if self.database:
            with sqlite3.connect(self.database) as db:
                db.execute("INSERT INTO aeris_workflow_traces VALUES (?, ?, ?)", (run_id, text, json.dumps(trace)))
        result = {"ok": error is None, "run_id": run_id, "name": text, "completed": completed, "outputs": outputs, "error": error}
        self._runs.append(result)
        return result

    NODE_TYPES = {"system_health", "list_tasks", "list_reminders", "trigger", "notify", "wait", "memory_save", "voice_input", "llm", "camera", "ocr", "agent_spawn", "browser", "workflow_trigger"}

    def _ordered_nodes(self, spec):
        graph = spec.get("graph", {})
        if not isinstance(graph, dict) or not isinstance(graph.get("nodes"), list) or not isinstance(graph.get("edges", []), list):
            raise ValueError("Expected a workflow with nodes and edges")
        nodes = graph["nodes"]
        if any(not isinstance(n, dict) or not isinstance(n.get("id"), str) or not isinstance(n.get("type"), str) for n in nodes):
            raise ValueError("Expected a text ID and type for each node")
        if not nodes or any(not isinstance(n, dict) or not n.get("id") or n.get("type") not in self.NODE_TYPES for n in nodes):
            raise ValueError("Workflow requires nodes with unique IDs and supported types")
        if any(not isinstance(n.get("data", {}), dict) for n in nodes):
            raise ValueError("Workflow node data must be an object")
        indexed = {n["id"]: n for n in nodes}
        if len(indexed) != len(nodes):
            raise ValueError("Duplicate node ID")
        dependencies = {key: set() for key in indexed}
        for edge in graph.get("edges", []):
            if not isinstance(edge, dict):
                raise ValueError("Invalid workflow edge")
            source, target = edge.get("source", edge.get("from")), edge.get("target", edge.get("to"))
            if not isinstance(source, str) or not isinstance(target, str) or source not in indexed or target not in indexed:
                raise ValueError("Edge refers to an unknown node")
            dependencies[target].add(source)
        ordered = []
        while dependencies:
            ready = [key for key, deps in dependencies.items() if not deps]
            if not ready:
                raise ValueError("Workflow contains a cycle")
            for key in ready:
                ordered.append(indexed[key])
                del dependencies[key]
            for deps in dependencies.values():
                deps.difference_update(ready)
        return ordered

    def save(self, spec):
        spec = json.loads(json.dumps(spec))
        name = str(spec.get("name", "")).strip()
        if not name:
            raise ValueError("Workflow name is required")
        self._ordered_nodes(spec)
        spec["name"] = name
        if self.database:
            with sqlite3.connect(self.database) as db:
                db.execute("INSERT OR REPLACE INTO aeris_workflow_specs VALUES (?, ?)", (name, json.dumps(spec)))
        self._graphs[name] = spec
        return self.get(name)

    def get(self, name):
        return json.loads(json.dumps(self._graphs[name])) if name in self._graphs else None

    async def save_graph(self, name, graph):
        spec = self.save({"name": name, "graph": graph})
        return {"ok": True, "id": name, "spec": spec}

    def health(self):
        return {"ok": True, "workflows": len(self._graphs), "persistent": self.database is not None,
                "executor_configured": self.node_executor is not None}

    def generate(self, description):
        if not str(description).strip():
            raise ValueError("Workflow description is required")
        return {"ok": True, "requires_review": True, "spec": {
            "name": f"workflow-{uuid.uuid4().hex[:10]}", "description": description,
            "enabled": False, "graph": {"nodes": [
                {"id": "respond", "type": "llm", "data": {"prompt": description}}
            ], "edges": []}}}

    def list(self):
        return [self.get(name) for name in self._graphs]

    def graphs(self):
        """Return independent copies of saved workflow graphs for desktop clients."""
        return self.list()

    def trace(self, name, run_id):
        if self.database:
            with sqlite3.connect(self.database) as db:
                if run_id:
                    row = db.execute("SELECT body FROM aeris_workflow_traces WHERE name=? AND run_id=?", (name, run_id)).fetchone()
                else:
                    row = db.execute("SELECT body FROM aeris_workflow_traces WHERE name=? ORDER BY rowid DESC LIMIT 1", (name,)).fetchone()
            return json.loads(row[0]) if row else []
        return self._traces.get(run_id, [])

    def register_workflow(self, definition: WorkflowDefinition) -> dict[str, Any]:
        self._workflows[definition.workflow_id] = definition
        payload = definition.to_dict()
        self.bus.publish("workflows.registered", payload, source="workflows")
        self.log.response(workflow_id=definition.workflow_id, steps=len(definition.steps))
        return payload

    def create_from_text(self, text: str) -> WorkflowDefinition:
        lowered = text.lower()
        workflow_id = f"wf-{uuid.uuid4().hex[:10]}"
        if "every morning" in lowered:
            steps = [
                WorkflowStep("open-project", "action", "Open project", {"path": "current"}),
                WorkflowStep("run-tests", "action", "Run tests", {"command": "python tests/test_stabilization.py"}),
                WorkflowStep("summarize", "action", "Summarize failures", {"mode": "test-summary"}),
                WorkflowStep("notify", "output", "Notify user", {"channel": "ui"}),
            ]
            return WorkflowDefinition(workflow_id, "Morning Project Health", "schedule.daily.morning", steps)
        steps = [
            WorkflowStep("parse-goal", "action", "Parse goal", {"text": text}),
            WorkflowStep("notify", "output", "Notify completion", {"channel": "ui"}),
        ]
        return WorkflowDefinition(workflow_id, "Generated Workflow", "manual", steps)

    def execute_workflow(self, workflow_id: str, context: dict[str, Any] | None = None) -> dict[str, Any]:
        workflow = self._workflows.get(workflow_id)
        if not workflow:
            return {"ok": False, "error": f"Unknown workflow_id: {workflow_id}"}
        if not workflow.enabled:
            return {"ok": False, "error": f"Workflow {workflow_id} is disabled"}
        started = time.perf_counter()
        context_data = dict(context or {})
        step_logs: list[dict[str, Any]] = []
        for step in workflow.steps:
            step_result = self._execute_step(step, context_data)
            step_logs.append(step_result)
            if not step_result.get("ok"):
                break
        ok = all(log.get("ok", False) for log in step_logs)
        run = {
            "ok": ok,
            "workflow_id": workflow_id,
            "name": workflow.name,
            "steps": step_logs,
            "latency_ms": round((time.perf_counter() - started) * 1000, 3),
        }
        self._runs.append(run)
        self.bus.publish("workflows.executed", run, source="workflows")
        return run

    def list_workflows(self) -> list[dict[str, Any]]:
        return [workflow.to_dict() for workflow in self._workflows.values()]

    def recent_runs(self, limit: int = 20) -> list[dict[str, Any]]:
        return self._runs[-limit:]

    def _execute_step(self, step: WorkflowStep, context: dict[str, Any]) -> dict[str, Any]:
        if step.step_type == "condition":
            key = str(step.config.get("key", ""))
            equals = step.config.get("equals")
            result = context.get(key) == equals
            return {"ok": result, "step_id": step.step_id, "type": "condition", "result": result}
        if step.step_type == "agent":
            agent_id = str(step.config.get("agent_id", ""))
            payload = dict(step.config.get("payload", {}))
            result = self.agents.run_agent(agent_id, payload)
            return {"ok": bool(result.get("ok")), "step_id": step.step_id, "type": "agent", "result": result}
        if step.step_type == "action":
            return self._run_action(step, context)
        if step.step_type == "output":
            message = str(step.config.get("message", f"{step.name} completed"))
            return {"ok": True, "step_id": step.step_id, "type": "output", "message": message}
        return {"ok": False, "step_id": step.step_id, "error": f"Unsupported step_type: {step.step_type}"}

    def _run_action(self, step: WorkflowStep, context: dict[str, Any]) -> dict[str, Any]:
        if step.step_id == "open-project":
            context["project"] = step.config.get("path", "current")
            return {"ok": True, "step_id": step.step_id, "type": "action", "project": context["project"]}
        if step.step_id == "run-tests":
            return {"ok": False, "step_id": step.step_id, "error": "No test runner registered; tests were not executed"}
        if step.step_id == "summarize":
            return {"ok": False, "step_id": step.step_id, "error": "No verified test results to summarize"}
        return {"ok": False, "step_id": step.step_id, "error": f"No action executor registered for {step.name}"}


__all__ = ["WorkflowDefinition", "WorkflowEngine", "WorkflowStep"]
