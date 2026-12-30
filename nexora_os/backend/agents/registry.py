"""Dynamic agent creation and execution registry."""

from __future__ import annotations

import time
import re
from pathlib import Path
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable

from ..core import DebugLogger, EventBus


@dataclass
class AgentSpec:
    name: str
    objective: str
    capabilities: list[str]
    tools: list[str]
    memory_access: list[str]
    triggers: list[str] = field(default_factory=list)
    permissions: list[str] = field(default_factory=lambda: ["read"])
    model: str = "assistant-general"
    input_contract: dict[str, Any] = field(default_factory=lambda: {"type": "object"})
    output_contract: dict[str, Any] = field(default_factory=lambda: {"type": "object"})
    testing_requirements: list[str] = field(default_factory=list)


class RuntimeAgent:
    def __init__(self, agent_id: str, spec: AgentSpec, worker: Callable | None = None) -> None:
        self._worker = worker
        self.agent_id = agent_id
        self.spec = spec
        self.created_at = time.time()
        self.health_state = "ready"
        self.executions = 0
        self.snapshots = {}

    def run(self, payload: dict[str, Any]) -> dict[str, Any]:
        self.executions += 1
        self.health_state = "running"
        try:
            result = self._execute(payload)
            if not isinstance(result, dict) or type(result.get("ok")) is not bool:
                result = {"ok": False, "error": "Agent did not return a confirmed outcome."}
            self.health_state = "ready" if result["ok"] else "failed"
            return {**result, "agent_id": self.agent_id}
        except Exception:
            self.health_state = "failed"
            raise

    def _execute(self, payload: dict[str, Any]) -> dict[str, Any]:
        if self._worker:
            # Only workers bound by the host can execute here.
            return self._worker(payload)
        if self.spec.model == "aeris-local-report":
            from ..live_reports import report
            return {"ok":True, "agent_id":self.agent_id, "action":"local.report",
                    "summary":report(self.spec.tools,payload)}
        objective = self.spec.objective.lower()
        if "monitor" in objective and "project" in objective and "project.monitor" in self.spec.capabilities:
            project = str(payload.get("project", "current project"))
            if "filesystem.read" not in self.spec.tools or "read" not in self.spec.permissions:
                return {"ok":False,"error":"Project read access was not granted."}
            if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9 _-]{0,100}", project):
                return {"ok":False,"error":"Select a project name, not a path."}
            base = (Path.home() / "Aeris Projects").resolve()
            root = base if project=="current project" else (base/project).resolve()
            if not root.is_relative_to(base):
                return {"ok":False,"error":"Project outside the allowed workspace."}
            previous=self.snapshots.get(project)
            try:
                files={}
                if root.is_dir():
                    for file in root.iterdir():
                        if file.is_symlink() or file.resolve().parent!=root:
                            continue
                        item=file.stat()
                        files[file.name]=(item.st_size,item.st_mtime_ns)
                        if len(files)>=500:
                            break
                added,removed,changed=0,0,0
                if previous is not None:
                    added=len(files.keys()-previous.keys())
                    removed=len(previous.keys()-files.keys())
                    changed=sum(files[k]!=previous[k] for k in files.keys() & previous.keys())
                self.snapshots[project]=files
                state="sampled" if root.is_dir() else "waiting_for_folder"
                summary=(f"Checked {len(files)} entries in {project}." if state=="sampled"
                         else f"No folder named {project} found in Aeris Projects.")
                return {"ok":True,"agent_id":self.agent_id,"action":"project.monitor",
                        "project":project,"state":state,"entries":len(files),
                        "delta":{"added":added,"removed":removed,"changed":changed},
                        "first_sample":previous is None,"summary":summary}
            except OSError as exc:
                return {"ok":False,"error":type(exc).__name__,"action":"project.monitor"}
        return {"ok":False,"agent_id":self.agent_id,"action":"general.execute",
                "error":"No tool implementation is registered for this objective."}

    def health(self) -> dict[str, Any]:
        return {
            "agent_id": self.agent_id,
            "name": self.spec.name,
            "objective": self.spec.objective,
            "health_state": self.health_state,
            "executions": self.executions,
            "tools": list(self.spec.tools),
            "permissions": list(self.spec.permissions),
        }


class AgentRegistry:
    """Registers and runs permission-scoped dynamic agents."""

    def __init__(self, bus: EventBus) -> None:
        self.bus = bus
        self.log = DebugLogger("agent_registry")
        self._agents: dict[str, RuntimeAgent] = {}
        self.log.started()
        self.bus.publish("agent_registry.started", {}, source="agent_registry")

    def create_agent(self, spec: AgentSpec, *, worker: Callable | None = None) -> dict[str, Any]:
        self._validate_spec(spec)
        agent_id = f"agent-{uuid.uuid4().hex[:10]}"
        runtime = RuntimeAgent(agent_id, spec, worker)
        self._agents[agent_id] = runtime
        payload = {
            "agent_id": agent_id,
            "name": spec.name,
            "objective": spec.objective,
            "capabilities": list(spec.capabilities),
            "permissions": list(spec.permissions),
            "model": spec.model,
        }
        self.bus.publish("agent_registry.agent.created", payload, source="agent_registry")
        self.log.response(agent_id=agent_id, name=spec.name)
        return payload

    def run_agent(self, agent_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        runtime = self._agents.get(agent_id)
        if not runtime:
            result = {"ok": False, "error": f"Unknown agent_id: {agent_id}"}
            self.bus.publish("agent_registry.agent.error", {"agent_id": agent_id, **result}, source="agent_registry")
            return result
        started = time.perf_counter()
        result = runtime.run(payload)
        result["latency_ms"] = round((time.perf_counter() - started) * 1000, 3)
        self.bus.publish("agent_registry.agent.executed", result, source="agent_registry")
        return result

    def list_agents(self) -> list[dict[str, Any]]:
        return [agent.health() for agent in self._agents.values()]

    @staticmethod
    def _validate_spec(spec: AgentSpec) -> None:
        if not spec.name.strip():
            raise ValueError("Agent name is required.")
        if not spec.objective.strip():
            raise ValueError("Agent objective is required.")
        if any(permission == "admin" for permission in spec.permissions):
            raise ValueError("Dynamic agent creation cannot auto-grant admin permission.")


__all__ = ["AgentRegistry", "AgentSpec"]
