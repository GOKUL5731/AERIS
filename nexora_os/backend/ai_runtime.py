from __future__ import annotations

import json
import os
import platform
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

try:
    from backend.core.ollama_provider import OllamaProvider
except ImportError:  # Package import used by tests and external integrations.
    from .core.ollama_provider import OllamaProvider


DETERMINISTIC_ROLES = {"COMPUTER_USE", "ROUTER", "SAFETY"}

CAPABILITY_NAMES = [
    "conversation",
    "intent_classification",
    "reasoning",
    "deep_reasoning",
    "planning",
    "decision_making",
    "tool_calling",
    "structured_output",
    "coding",
    "code_review",
    "debugging",
    "computer_use",
    "GUI_grounding",
    "vision",
    "OCR",
    "document_understanding",
    "web_research",
    "embeddings",
    "reranking",
    "semantic_search",
    "speech_to_text",
    "text_to_speech",
    "voice_activity_detection",
    "wake_word",
    "translation",
    "Tamil",
    "English",
    "Tanglish",
    "image_generation",
    "image_editing",
    "classification",
    "summarization",
    "knowledge_extraction",
    "agent_supervision",
    "workflow_generation",
    "verification",
    "safety_analysis",
]

MODEL_ROLES = [
    "ROUTER",
    "FAST",
    "GENERAL",
    "REASONING",
    "DEEP_REASONING",
    "PLANNER",
    "DECISION",
    "VERIFIER",
    "CODING_FAST",
    "CODING_ADVANCED",
    "COMPUTER_USE",
    "VISION",
    "OCR",
    "EMBEDDING",
    "RERANKER",
    "STT",
    "TTS",
    "TRANSLATION",
    "IMAGE_GENERATION",
    "IMAGE_EDITING",
    "CLASSIFICATION",
    "SAFETY",
]

RECOMMENDED_LOCAL_STACK = {
    "main": {
        "model": "qwen3.5:4b",
        "roles": ["GENERAL", "REASONING", "PLANNER", "CODING_ADVANCED", "COMPUTER_USE", "VISION", "OCR", "TRANSLATION"],
        "reason": "Multimodal tool-capable model sized for a 4 GB laptop GPU and 16 GB system RAM.",
        "license": "Apache-2.0",
        "official_source": "https://ollama.com/library/qwen3.5",
    },
    "embedding": {
        "model": "qwen3-embedding:0.6b",
        "roles": ["EMBEDDING"],
        "reason": "Dedicated multilingual text and code embeddings for memory retrieval.",
        "license": "Apache-2.0",
        "official_source": "https://ollama.com/library/qwen3-embedding",
    },
}

ROLE_ENV = {
    "VISION": "AERIS_OLLAMA_VISION_MODEL",
    "OCR": "AERIS_OLLAMA_VISION_MODEL",
    "EMBEDDING": "AERIS_OLLAMA_EMBED_MODEL",
}


@dataclass(slots=True)
class ProviderRecord:
    provider: str
    kind: str
    status: str
    configured: bool
    free_tier_status: str = "UNKNOWN"
    capabilities: list[str] = field(default_factory=list)
    privacy_notes: str = ""
    account_requirement: str = ""
    billing_requirement: str = "unknown"
    official_source: str = ""
    verified_date: str = ""
    health: dict[str, Any] = field(default_factory=dict)


class CognitiveModelSystem:
    """Local-first, non-secret model/capability registry for AERIS.

    This service performs discovery only. It never downloads a model, installs a
    package, or calls a cloud provider unless an explicit request path is added.
    Registry files intentionally contain no credentials.
    """

    def __init__(self, root: Path) -> None:
        self.root = root
        self.state_dir = root.parent / ".g"
        self.state_dir.mkdir(exist_ok=True)
        self.ollama = OllamaProvider()
        self._last_snapshot: dict[str, Any] = {}

    def snapshot(self, refresh: bool = False) -> dict[str, Any]:
        ollama_status = self.ollama.status(refresh=refresh)
        providers = self._providers(ollama_status)
        model_registry = self._model_registry(ollama_status, providers)
        capability_registry = self._capability_registry(model_registry, providers)
        role_assignments = self._role_assignments(model_registry)
        provider_health = {
            row["provider"]: {
                "status": row["status"],
                "configured": row["configured"],
                "health": row["health"],
            }
            for row in providers
        }
        privacy_policy = self._privacy_policy()
        quota_state = self._quota_state(providers)
        benchmarks = self._benchmarks(role_assignments)
        snapshot = {
            "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "hardware": self._hardware(),
            "model_registry": model_registry,
            "provider_registry": providers,
            "capability_registry": capability_registry,
            "model_role_assignments": role_assignments,
            "provider_health": provider_health,
            "quota_state": quota_state,
            "privacy_policy": privacy_policy,
            "model_benchmarks": benchmarks,
            "acquisition_history": self._read_json("acquisition_history.json", []),
            "recommended_local_stack": RECOMMENDED_LOCAL_STACK,
            "setup_requirements": self._setup_requirements(model_registry),
        }
        self._last_snapshot = snapshot
        self._persist(snapshot)
        return snapshot

    @staticmethod
    def _effective_policy(snapshot,requirements):
        from .providers.cost_policy import CostPolicy
        settings=snapshot.get("privacy_policy",{})
        mode=str(settings.get("privacy_mode","LOCAL_PREFERRED")).upper()
        if str(requirements.get("privacy_mode","")).upper()=="LOCAL_ONLY":
            mode="LOCAL_ONLY"
        policy=CostPolicy(allow_paid_usage=settings.get("allow_paid_usage") is True,
                          zero_cost_only=settings.get("zero_cost_only") is not False or bool(requirements.get("zero_cost_only")))
        return mode,policy

    def route(self, task_type: str = "general", requirements: dict[str, Any] | None = None) -> dict[str, Any]:
        snapshot = self.snapshot(refresh=False)
        requirements = requirements or {}
        privacy_mode,policy = self._effective_policy(snapshot,requirements)
        role = self._role_for_task(task_type, requirements)
        assignment = snapshot["model_role_assignments"].get(role) or {}
        provider = assignment.get("provider") or "none"
        if (privacy_mode == "LOCAL_ONLY" and provider not in {"LOCAL_OLLAMA", "DETERMINISTIC"}
                and assignment.get("status") in {"READY","DEGRADED"}):
            if role not in DETERMINISTIC_ROLES:
                return {"ok":False,"blocked":True,"reason":"local_only_policy_blocked_cloud","role":role,
                        "privacy_mode":privacy_mode,"zero_cost_only":policy.zero_cost_only}
            provider = "DETERMINISTIC"
            assignment = {"role": role, "provider": provider, "model": "", "status": "DEGRADED",
                          "cost_mode":"local_zero_cost","reason": "local_only_policy_blocked_cloud"}
        route_ok = bool(assignment) and str(assignment.get("status") or "") in {"READY", "DEGRADED"}
        cost=policy.check(assignment.get("cost_mode"))
        if route_ok and not cost.allowed:
            return {"ok":False,"blocked":True,"reason":cost.reason,"role":role}
        return {
            "ok": route_ok,
            "task_type": task_type,
            "role": role,
            "selected": assignment,
            "privacy_mode": privacy_mode,
            "zero_cost_only": policy.zero_cost_only,
            "reason": assignment.get("reason", "No compatible model found."),
        }

    def routes_for_ui(self, snapshot: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        if snapshot is None:
            snapshot = self.snapshot(refresh=False)
        routes = []
        mode,policy=self._effective_policy(snapshot,{})
        for role, assignment in snapshot["model_role_assignments"].items():
            model = assignment.get("model") or assignment.get("provider") or "unavailable"
            provider = assignment.get("provider", "")
            status = assignment.get("status", "MISSING")
            reason=assignment.get("reason","")
            if status in {"READY","DEGRADED"}:
                decision=policy.check(assignment.get("cost_mode"))
                if mode=="LOCAL_ONLY" and provider not in {"LOCAL_OLLAMA","DETERMINISTIC"}:
                    status,reason="BLOCKED","local_only_policy_blocked_cloud"
                elif not decision.allowed:
                    status,reason="BLOCKED",decision.reason
            routes.append({
                "task": role.lower(),
                "model": model,
                "provider": provider,
                "tier": "local" if provider in {"LOCAL_OLLAMA", "DETERMINISTIC"} else "cloud",
                "policy": "local-first" if provider in {"LOCAL_OLLAMA", "DETERMINISTIC"} else "approval-required",
                "status": status,
                "reason": reason,
            })
        return routes

    def _providers(self, ollama_status: dict[str, Any]) -> list[dict[str, Any]]:
        today = time.strftime("%Y-%m-%d")
        local_capabilities: set[str] = set()
        for model in ollama_status.get("models", []):
            if model.get("status") == "READY":
                local_capabilities.update(self._infer_model_capabilities(str(model.get("name", ""))))
        rows = [
            ProviderRecord(
                provider="LOCAL_OLLAMA",
                kind="local",
                status="READY" if ollama_status.get("ready") else str(ollama_status.get("server") or "UNAVAILABLE"),
                configured=True,
                free_tier_status="LOCAL_ZERO_COST",
                capabilities=sorted(local_capabilities),
                privacy_notes="Local model server. Prompts stay on this machine.",
                account_requirement="none",
                billing_requirement="none",
                official_source="https://ollama.com",
                verified_date=today,
                health=ollama_status,
            ),
            ProviderRecord(
                provider="GEMINI",
                kind="cloud",
                status="CONFIGURED_UNTESTED" if bool(os.environ.get("GEMINI_API_KEY")) else "NOT_CONFIGURED",
                configured=bool(os.environ.get("GEMINI_API_KEY")),
                free_tier_status="VERIFY_ON_SETUP",
                capabilities=["reasoning", "vision", "structured_output", "embeddings"],
                privacy_notes="Cloud provider. Data leaves device if used.",
                account_requirement="api_key",
                billing_requirement="verify_with_provider",
                official_source="https://ai.google.dev",
                verified_date=today,
            ),
            ProviderRecord(
                provider="GROQ",
                kind="cloud",
                status="CONFIGURED_UNTESTED" if bool(os.environ.get("GROQ_API_KEY")) else "NOT_CONFIGURED",
                configured=bool(os.environ.get("GROQ_API_KEY")),
                free_tier_status="VERIFY_ON_SETUP",
                capabilities=["reasoning", "tool_calling", "structured_output", "speech_to_text"],
                privacy_notes="Cloud provider. Data leaves device if used.",
                account_requirement="api_key",
                billing_requirement="verify_with_provider",
                official_source="https://console.groq.com",
                verified_date=today,
            ),
            ProviderRecord(
                provider="CLOUDFLARE_WORKERS_AI",
                kind="cloud",
                status="CONFIGURED_UNTESTED" if bool(os.environ.get("CLOUDFLARE_API_TOKEN")) else "NOT_CONFIGURED",
                configured=bool(os.environ.get("CLOUDFLARE_API_TOKEN")),
                free_tier_status="VERIFY_ON_SETUP",
                capabilities=["embeddings", "reranking", "classification", "translation", "image_generation"],
                privacy_notes="Cloud provider. Data leaves device if used.",
                account_requirement="api_token",
                billing_requirement="verify_with_provider",
                official_source="https://developers.cloudflare.com/workers-ai/",
                verified_date=today,
            ),
            ProviderRecord(
                provider="OPENROUTER",
                kind="cloud",
                status="CONFIGURED_UNTESTED" if bool(os.environ.get("OPENROUTER_API_KEY")) else "NOT_CONFIGURED",
                configured=bool(os.environ.get("OPENROUTER_API_KEY")),
                free_tier_status="DISCOVER_DYNAMICALLY",
                capabilities=["reasoning", "coding", "fallback_generation"],
                privacy_notes="Cloud routing provider. Free model availability can rotate.",
                account_requirement="api_key",
                billing_requirement="verify_with_provider",
                official_source="https://openrouter.ai",
                verified_date=today,
            ),
        ]
        return [asdict(row) for row in rows]

    def _model_registry(self, ollama_status: dict[str, Any], providers: list[dict[str, Any]]) -> dict[str, Any]:
        local_models = []
        for row in ollama_status.get("models", []):
            local_models.append({
                "name": row.get("name", ""),
                "model_id": row.get("name", ""),
                "source": "LOCAL_OLLAMA",
                "status": row.get("status", "MISSING"),
                "health": row.get("status", "MISSING"),
                "size": row.get("size"),
                "modified_at": row.get("modified_at"),
                "digest": row.get("digest"),
                "details": row.get("details", {}),
                "capabilities": self._infer_model_capabilities(str(row.get("name", ""))),
            })
        return {
            "provider": "LOCAL_OLLAMA",
            "server": ollama_status.get("server"),
            "ready": bool(ollama_status.get("ready")),
            "selected_model": ollama_status.get("selected_model") or "",
            "models": local_models,
            "providers": [p["provider"] for p in providers],
            "updated_at": time.time(),
        }

    def _capability_registry(self, model_registry: dict[str, Any], providers: list[dict[str, Any]]) -> list[dict[str, Any]]:
        available: set[str] = {"computer_use", "GUI_grounding", "voice_activity_detection", "wake_word", "memory", "workflow_generation"}
        installable = {"image_generation", "image_editing", "reranking", "speech_to_text", "text_to_speech", "translation", "OCR", "vision"}
        for model in model_registry.get("models", []):
            if model.get("status") == "READY":
                available.update(model.get("capabilities", []))
        for provider in providers:
            if provider.get("configured"):
                for capability in provider.get("capabilities", []):
                    available.add(capability)
        rows = []
        for name in CAPABILITY_NAMES:
            if name in available:
                status = "AVAILABLE"
            elif name in installable:
                status = "INSTALLABLE"
            else:
                status = "MISSING"
            rows.append({
                "capability": name,
                "status": status,
                "providers": [
                    provider["provider"]
                    for provider in providers
                    if name in provider.get("capabilities", []) and provider.get("configured")
                ],
                "privacy": "local" if name in {"computer_use", "GUI_grounding", "wake_word"} else "policy_checked",
            })
        return rows

    def _role_assignments(self, model_registry: dict[str, Any]) -> dict[str, dict[str, Any]]:
        ready = [m for m in model_registry.get("models", []) if m.get("status") == "READY"]
        assignments: dict[str, dict[str, Any]] = {}
        for role in MODEL_ROLES:
            model = self._select_local_model(role, ready)
            if model:
                assignments[role] = {
                    "role": role,
                    "provider": "LOCAL_OLLAMA",
                    "model": model["name"],
                    "status": "READY",
                    "cost_mode": "local_zero_cost",
                    "reason": "selected from live Ollama inventory",
                }
            elif role in DETERMINISTIC_ROLES:
                assignments[role] = {
                    "role": role,
                    "provider": "DETERMINISTIC",
                    "model": "",
                    "status": "READY",
                    "cost_mode": "local_zero_cost",
                    "reason": "handled by deterministic AERIS runtime logic",
                }
            else:
                assignments[role] = {
                    "role": role,
                    "provider": "",
                    "model": "",
                    "status": "MISSING",
                    "cost_mode": "unknown",
                    "reason": "no verified model/provider currently registered",
                }
        return assignments

    @staticmethod
    def _select_local_model(role: str, ready: list[dict[str, Any]]) -> dict[str, Any] | None:
        from .model_budget import COMPACT_VISION_MODEL
        if not ready:
            return None
        if role in {"IMAGE_GENERATION", "IMAGE_EDITING", "STT", "TTS", "RERANKER"}:
            return None
        required = {
            "EMBEDDING": "embeddings",
            "VISION": "vision",
            "OCR": "OCR",
            "CODING_FAST": "coding",
            "CODING_ADVANCED": "coding",
            "COMPUTER_USE": "tool_calling",
        }.get(role, "conversation")
        compatible = [
            model for model in ready if required in model.get("capabilities", [])
            and (role in {"VISION", "OCR"} or model.get("name") != COMPACT_VISION_MODEL)
        ]
        if not compatible:
            return None
        env_name = ROLE_ENV.get(role, "AERIS_OLLAMA_MODEL")
        preferred = os.environ.get(env_name) or (
            "qwen3-embedding:0.6b" if role == "EMBEDDING" else "qwen3.5:4b"
        )
        exact = next((model for model in compatible if model.get("name") == preferred), None)
        if exact:
            return exact
        hints = {
            "CODING_FAST": ["qwen3.5", "coder", "code"],
            "CODING_ADVANCED": ["qwen3.5", "coder", "code"],
            "EMBEDDING": ["qwen3-embedding", "embed", "bge", "nomic"],
            "VISION": ["qwen3.5", "qwen3-vl", "vision", "llava"],
            "OCR": ["qwen3.5", "qwen3-vl", "vision", "llava"],
            "FAST": ["qwen3.5:0.8b", "qwen3.5:2b", "1.5b", "1b", "0.5b"],
        }.get(role, ["qwen3.5", "qwen3", "gemma3", "llama3.1", "llama3.2", "mistral"])
        scored = sorted(
            compatible,
            key=lambda model: sum(1 for hint in hints if hint in str(model.get("name", "")).lower()),
            reverse=True,
        )
        return scored[0]

    @staticmethod
    def _infer_model_capabilities(name: str) -> list[str]:
        lower = name.lower()
        if any(token in lower for token in ("embed", "bge", "nomic", "mxbai")):
            return ["embeddings", "semantic_search"]
        caps = {"conversation", "reasoning", "summarization", "classification", "translation"}
        if "qwen3.5" in lower:
            caps.update({"coding", "debugging", "code_review", "tool_calling", "structured_output", "planning", "decision_making", "vision", "OCR", "document_understanding", "computer_use", "GUI_grounding"})
        elif "coder" in lower or "code" in lower:
            caps.update({"coding", "debugging", "code_review"})
        if "vision" in lower or "llava" in lower or "qwen3-vl" in lower:
            caps.update({"vision", "OCR", "document_understanding"})
        return sorted(caps)

    @staticmethod
    def _setup_requirements(model_registry: dict[str, Any]) -> list[dict[str, str]]:
        installed = {str(model.get("name")) for model in model_registry.get("models", []) if model.get("status") == "READY"}
        requirements = []
        for component, spec in RECOMMENDED_LOCAL_STACK.items():
            model = str(spec["model"])
            requirements.append({
                "component": component,
                "model": model,
                "status": "READY" if model in installed else "INSTALL_REQUIRED",
                "action": "none" if model in installed else f"ollama pull {model}",
            })
        return requirements

    @staticmethod
    def _role_for_task(task_type: str, requirements: dict[str, Any]) -> str:
        requested = str(requirements.get("role") or "").upper()
        if requested in MODEL_ROLES:
            return requested
        lower = task_type.lower()
        if "image_generation" in lower or "generate_image" in lower or "image generation" in lower:
            return "IMAGE_GENERATION"
        if "image_edit" in lower or "edit_image" in lower or "image editing" in lower:
            return "IMAGE_EDITING"
        if "code" in lower or "coding" in lower:
            return "CODING_ADVANCED"
        if "vision" in lower or "image" in lower or "ocr" in lower:
            return "VISION"
        if "embed" in lower or "memory" in lower:
            return "EMBEDDING"
        if "computer" in lower or "app" in lower:
            return "COMPUTER_USE"
        if "fast" in lower or "router" in lower:
            return "FAST"
        return "GENERAL"

    @staticmethod
    def _privacy_policy() -> dict[str, Any]:
        return {
            "privacy_mode": os.environ.get("AERIS_PRIVACY_MODE", "LOCAL_PREFERRED"),
            "zero_cost_only": os.environ.get("AERIS_ZERO_COST_ONLY", "true").lower() not in {"0", "false", "no"},
            "allow_paid_usage": os.environ.get("AERIS_ALLOW_PAID_USAGE", "false").lower() in {"1", "true", "yes"},
            "auto_acquire": os.environ.get("AERIS_AUTO_ACQUIRE", "ASK_ALWAYS"),
            "cloud_data_policy": "Cloud providers require configured credentials and policy allowance.",
            "secret_policy": "Secrets must not be logged, embedded, or sent to model prompts.",
        }

    @staticmethod
    def _quota_state(providers: list[dict[str, Any]]) -> dict[str, Any]:
        return {
            provider["provider"]: {
                "status": "UNKNOWN" if provider["configured"] else "NOT_CONFIGURED",
                "remaining_requests": None,
                "remaining_tokens": None,
                "reset_at": None,
                "source": "headers_or_provider_api_required",
            }
            for provider in providers
        }

    @staticmethod
    def _benchmarks(assignments: dict[str, dict[str, Any]]) -> dict[str, Any]:
        return {
            "status": "PENDING",
            "note": "No benchmark is marked verified until a real role-specific request succeeds.",
            "assignments_seen": len(assignments),
        }

    @staticmethod
    def _hardware() -> dict[str, Any]:
        return {
            "platform": platform.platform(),
            "machine": platform.machine(),
            "processor": platform.processor(),
            "python": platform.python_version(),
        }

    def _persist(self, snapshot: dict[str, Any]) -> None:
        mapping = {
            "model_registry.json": snapshot["model_registry"],
            "provider_registry.json": snapshot["provider_registry"],
            "capability_registry.json": snapshot["capability_registry"],
            "model_benchmarks.json": snapshot["model_benchmarks"],
            "provider_health.json": snapshot["provider_health"],
            "quota_state.json": snapshot["quota_state"],
            "acquisition_history.json": snapshot["acquisition_history"],
            "model_role_assignments.json": snapshot["model_role_assignments"],
            "privacy_policy.json": snapshot["privacy_policy"],
        }
        for filename, payload in mapping.items():
            (self.state_dir / filename).write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")

    def _read_json(self, filename: str, default: Any) -> Any:
        path = self.state_dir / filename
        if not path.exists():
            return default
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return default
