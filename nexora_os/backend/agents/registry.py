"""Dynamic agent creation and execution registry."""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from typing import Any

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
    def __init__(self, agent_id: str, spec: AgentSpec) -> None:
        self.agent_id = agent_id
        self.spec = spec
        self.created_at = time.time()
        self.health_state = "ready"
        self.executions = 0

    def run(self, payload: dict[str, Any]) -> dict[str, Any]:
        self.executions += 1
        objective = self.spec.objective.lower()
        if "monitor" in objective and "project" in objective:
            project = str(payload.get("project", "current project"))
            return {
                "ok": True,
                "agent_id": self.agent_id,
                "action": "project.monitor",
                "project": project,
                "summary": f"Monitoring enabled for {project}.",
            }
        return {
            "ok": True,
            "agent_id": self.agent_id,
            "action": "general.execute",
            "summary": f"Agent {self.spec.name} executed objective.",
            "payload": payload,
        }

    def health(self) -> dict[str, Any]:
        return {
            "agent_id": self.agent_id,
            "name": self.spec.name,
            "objective": self.spec.objective,
            "health_state": self.health_state,
            "executions": self.executions,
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

    def create_agent(self, spec: AgentSpec) -> dict[str, Any]:
        self._validate_spec(spec)
        agent_id = f"agent-{uuid.uuid4().hex[:10]}"
        runtime = RuntimeAgent(agent_id, spec)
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
