from __future__ import annotations

import time
from dataclasses import asdict, dataclass, field
from typing import Any, Callable


MODEL_ROLES = ("FAST", "MAIN", "CODING", "VISION", "EMBEDDING", "VERIFIER")

TASK_TO_ROLE: dict[str, str] = {
    "fast": "FAST",
    "open_app": "FAST",
    "routing": "FAST",
    "reasoning": "MAIN",
    "chat": "MAIN",
    "computer": "MAIN",
    "computer_use": "MAIN",
    "coding": "CODING",
    "code": "CODING",
    "vision": "VISION",
    "screenshot": "VISION",
    "embedding": "EMBEDDING",
    "retrieval": "EMBEDDING",
    "verify": "VERIFIER",
    "verification": "VERIFIER",
}

ROLE_HINTS: dict[str, list[str]] = {
    "FAST": ["tiny", "0.5b", "1b", "1.5b", "phi", "gemma", "qwen"],
    "MAIN": ["qwen", "llama", "mistral", "gemma", "phi", "deepseek"],
    "CODING": ["coder", "code", "deepseek-coder", "qwen2.5-coder", "starcoder", "codellama"],
    "VISION": ["llava", "vision", "moondream", "bakllava", "minicpm"],
    "EMBEDDING": ["embed", "nomic", "mxbai", "minilm", "bge"],
    "VERIFIER": ["qwen", "llama", "mistral", "gemma", "phi"],
}


@dataclass(slots=True)
class ModelRoute:
    role: str
    model: str
    provider: str = "ollama"
    status: str = "READY"
    reason: str = ""
    fallback_used: bool = False
    confidence: float = 0.0
    benchmark: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class ModelRouter:
    """Local-first model router with explicit roles and empirical overrides.

    The router never routes to corrupt/missing models. Name/size heuristics are
    only a starting point; successful benchmark results override them.
    """

    def __init__(self, model_status_provider: Callable[[], dict[str, Any]]) -> None:
        self.model_status_provider = model_status_provider
        self.benchmarks: dict[str, dict[str, Any]] = {}
        self.role_overrides: dict[str, str] = {}
        self._last_registry: dict[str, Any] = {}

    def discover_models(self) -> dict[str, Any]:
        status = self.model_status_provider()
        registry = self.registry(status)
        self._last_registry = registry
        return registry

    def registry(self, status: dict[str, Any] | None = None) -> dict[str, Any]:
        status = status or self.model_status_provider()
        models = [self._normalize_model(row) for row in status.get("models", [])]
        ready = [row for row in models if row["status"] == "READY"]
        assignments = {role: self._select_for_role(role, ready).to_dict() for role in MODEL_ROLES}
        registry = {
            "provider": status.get("provider", "ollama"),
            "server": status.get("server"),
            "registry": status.get("registry"),
            "compute": status.get("compute"),
            "vram": status.get("vram"),
            "context": status.get("context"),
            "ready": bool(ready),
            "models": models,
            "roles": assignments,
            "benchmarks": self.benchmarks,
            "updated_at": time.time(),
        }
        self._last_registry = registry
        return registry

    def route(self, task_type: str, requirements: dict[str, Any] | None = None) -> dict[str, Any]:
        requirements = requirements or {}
        status = self.model_status_provider()
        ready = [self._normalize_model(row) for row in status.get("models", []) if self._normalize_model(row)["status"] == "READY"]
        if not ready:
            return {
                "ok": False,
                "error": "Ollama is not available or no READY local models are installed.",
                "selected_model": None,
                "role": TASK_TO_ROLE.get(task_type.lower(), "MAIN"),
                "all_models": [],
            }

        requested_role = str(requirements.get("role") or TASK_TO_ROLE.get(task_type.lower(), "MAIN")).upper()
        if requested_role not in MODEL_ROLES:
            requested_role = "MAIN"
        selected = self._select_for_role(requested_role, ready)
        return {
            "ok": bool(selected.model),
            "selected_model": selected.model,
            "provider": selected.provider,
            "type": task_type,
            "role": selected.role,
            "fallback_used": selected.fallback_used,
            "confidence": selected.confidence,
            "reason": selected.reason,
            "all_models": [model["name"] for model in ready],
            "roles": self.registry(status).get("roles", {}),
            "benchmark": selected.benchmark,
        }

    def record_benchmark(self, model: str, role: str, metrics: dict[str, Any]) -> dict[str, Any]:
        role = role.upper()
        if role not in MODEL_ROLES:
            role = "MAIN"
        key = f"{role}:{model}"
        row = {
            "model": model,
            "role": role,
            "ok": bool(metrics.get("ok")),
            "latency_ms": float(metrics.get("latency_ms") or 0.0),
            "tokens_per_sec": float(metrics.get("tokens_per_sec") or 0.0),
            "quality": float(metrics.get("quality", 1.0 if metrics.get("ok") else 0.0) or 0.0),
            "measured_at": time.time(),
            "raw": dict(metrics),
        }
        row["score"] = self._benchmark_score(row)
        self.benchmarks[key] = row
        return row

    def benchmark_summary(self) -> dict[str, Any]:
        return {"benchmarks": self.benchmarks, "roles": self._last_registry.get("roles", {})}

    def _select_for_role(self, role: str, ready: list[dict[str, Any]]) -> ModelRoute:
        if not ready:
            return ModelRoute(role=role, model="", status="UNAVAILABLE", reason="no_ready_models")
        override = self.role_overrides.get(role)
        if override and any(row["name"] == override for row in ready):
            return ModelRoute(role=role, model=override, reason="manual_override", confidence=1.0)

        measured = [
            row for key, row in self.benchmarks.items()
            if key.startswith(f"{role}:") and row.get("ok") and any(model["name"] == row.get("model") for model in ready)
        ]
        if measured:
            best = sorted(measured, key=lambda row: float(row.get("score") or 0), reverse=True)[0]
            return ModelRoute(
                role=role,
                model=str(best["model"]),
                reason="best_benchmark",
                confidence=min(0.99, 0.65 + float(best.get("score") or 0) / 10),
                benchmark=best,
            )

        hints = ROLE_HINTS.get(role, [])
        scored = sorted(
            ((self._heuristic_score(role, model, hints), model) for model in ready),
            key=lambda item: item[0],
            reverse=True,
        )
        score, model = scored[0]
        fallback_used = score <= 0
        return ModelRoute(
            role=role,
            model=model["name"],
            reason="heuristic_match" if not fallback_used else "first_ready_fallback",
            fallback_used=fallback_used,
            confidence=max(0.35, min(0.82, 0.45 + score / 10)),
        )

    @staticmethod
    def _normalize_model(row: Any) -> dict[str, Any]:
        if isinstance(row, dict):
            return {
                "name": str(row.get("name") or ""),
                "status": str(row.get("status") or "READY"),
                "reason": str(row.get("reason") or ""),
                "size": row.get("size"),
                "modified_at": row.get("modified_at"),
                "digest": row.get("digest"),
            }
        return {"name": str(row), "status": "READY", "reason": "", "size": None, "modified_at": None, "digest": None}

    @staticmethod
    def _heuristic_score(role: str, model: dict[str, Any], hints: list[str]) -> float:
        name = str(model.get("name") or "").lower()
        score = 0.0
        for index, hint in enumerate(hints):
            if hint in name:
                score += max(0.2, 2.0 - index * 0.12)
        size = float(model.get("size") or 0)
        if role == "FAST" and size and size < 2_500_000_000:
            score += 1.2
        if role == "CODING" and any(token in name for token in ("coder", "code")):
            score += 2.0
        if role == "EMBEDDING" and any(token in name for token in ("embed", "nomic", "mxbai")):
            score += 3.0
        if role == "VISION" and any(token in name for token in ("vision", "llava", "moondream")):
            score += 3.0
        return score

    @staticmethod
    def _benchmark_score(row: dict[str, Any]) -> float:
        quality = float(row.get("quality") or 0.0)
        tps = min(100.0, float(row.get("tokens_per_sec") or 0.0)) / 100.0
        latency = float(row.get("latency_ms") or 0.0)
        latency_penalty = min(2.0, latency / 15000.0)
        return quality * 4.0 + tps - latency_penalty
