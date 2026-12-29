"""Task-aware model routing for the Cognitive Core."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..core import DebugLogger, EventBus


@dataclass
class ModelRouteDecision:
    task_type: str
    model: str
    provider: str
    privacy_mode: str
    estimated_latency_ms: int
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_type": self.task_type,
            "model": self.model,
            "provider": self.provider,
            "privacy_mode": self.privacy_mode,
            "estimated_latency_ms": self.estimated_latency_ms,
            "reason": self.reason,
        }


class ModelRouter:
    """Routes tasks to model profiles without hardcoding a single model path."""

    def __init__(self, bus: EventBus) -> None:
        self.bus = bus
        self.log = DebugLogger("model_router")
        self.log.started()
        self.bus.publish("model_router.started", {}, source="model_router")

    def route(
        self,
        task_type: str,
        *,
        requires_vision: bool = False,
        requires_low_latency: bool = False,
        privacy_sensitive: bool = False,
    ) -> ModelRouteDecision:
        if requires_vision:
            decision = ModelRouteDecision(
                task_type=task_type,
                model="vision-transformer-base",
                provider="local",
                privacy_mode="local-first",
                estimated_latency_ms=450,
                reason="Vision task requires multimodal encoder.",
            )
        elif task_type in {"coding", "analysis"}:
            decision = ModelRouteDecision(
                task_type=task_type,
                model="code-reasoning-pro",
                provider="hybrid",
                privacy_mode="policy-controlled",
                estimated_latency_ms=800,
                reason="Code-heavy task benefits from stronger reasoning model.",
            )
        elif requires_low_latency:
            decision = ModelRouteDecision(
                task_type=task_type,
                model="assistant-lite",
                provider="local",
                privacy_mode="local-first",
                estimated_latency_ms=220,
                reason="Fast response required for interactive use.",
            )
        elif privacy_sensitive:
            decision = ModelRouteDecision(
                task_type=task_type,
                model="assistant-private",
                provider="local",
                privacy_mode="strict-local",
                estimated_latency_ms=350,
                reason="Task marked privacy sensitive.",
            )
        else:
            decision = ModelRouteDecision(
                task_type=task_type,
                model="assistant-general",
                provider="hybrid",
                privacy_mode="balanced",
                estimated_latency_ms=600,
                reason="General reasoning path.",
            )
        payload = decision.to_dict()
        self.bus.publish("model_router.route.selected", payload, source="model_router")
        self.log.response(**payload)
        return decision


__all__ = ["ModelRouter", "ModelRouteDecision"]
