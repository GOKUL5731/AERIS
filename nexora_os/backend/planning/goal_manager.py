"""Goal and planning manager for simple vs complex execution paths."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..core import DebugLogger, EventBus


@dataclass
class PlanStep:
    step_id: str
    name: str
    status: str = "pending"
    tool: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {"step_id": self.step_id, "name": self.name, "status": self.status, "tool": self.tool}


@dataclass
class ExecutionPlan:
    goal: str
    complexity: str
    steps: list[PlanStep]

    def to_dict(self) -> dict[str, Any]:
        return {
            "goal": self.goal,
            "complexity": self.complexity,
            "steps": [step.to_dict() for step in self.steps],
        }


class GoalManager:
    """Builds plans while keeping simple requests on a direct path."""

    COMPLEX_INTENTS = {
        "workflow.run",
        "research.topic",
        "project.analyze",
        "agent.create",
        "learning.acquire",
    }

    def __init__(self, bus: EventBus) -> None:
        self.bus = bus
        self.log = DebugLogger("goal_manager")
        self.log.started()
        self.bus.publish("goal_manager.started", {}, source="goal_manager")

    def create_plan(self, text: str, nlp: dict[str, Any]) -> ExecutionPlan:
        intent = str(nlp.get("intent", "conversation.answer"))
        complexity = self._complexity(text, intent)
        if complexity == "simple":
            steps = [PlanStep("direct-response", "Generate direct response", tool="reasoning_engine")]
        else:
            steps = [
                PlanStep("goal-parse", "Parse goal and constraints", tool="planner"),
                PlanStep("tool-select", "Select agents and tools", tool="model_router"),
                PlanStep("execute", "Execute sub-tasks", tool="agents"),
                PlanStep("verify", "Verify results", tool="verification"),
            ]
        plan = ExecutionPlan(goal=text, complexity=complexity, steps=steps)
        payload = plan.to_dict()
        self.bus.publish("goal_manager.plan.ready", payload, source="goal_manager")
        self.log.response(complexity=complexity, steps=len(steps), intent=intent)
        return plan

    def _complexity(self, text: str, intent: str) -> str:
        lowered = text.lower()
        if intent in self.COMPLEX_INTENTS:
            return "complex"
        if any(word in lowered for word in ("create agent", "build workflow", "analyze repository", "learn ")):
            return "complex"
        if len(lowered.split()) >= 14:
            return "complex"
        return "simple"


__all__ = ["ExecutionPlan", "GoalManager", "PlanStep"]
