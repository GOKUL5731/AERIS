from __future__ import annotations

import time
from typing import Any

from .base import ProviderRequest


class ModelEvaluator:
    """Capability probes whose receipts are evidence, not model marketing."""

    def __init__(self, provider_manager: Any) -> None:
        self.providers = provider_manager
        self._runs: list[dict[str, Any]] = []

    async def probe_reasoning(self, provider_id: str) -> dict[str, Any]:
        provider_id = provider_id.upper()
        health = await self.providers.health(provider_id, refresh=True)
        if not health.get("configured"):
            return self._record(provider_id, "reasoning", "UNCONFIGURED", 0,
                                "No local credential or runtime is configured.", inference_verified=False)
        started = time.monotonic()
        response = await self.providers.generate(
            ProviderRequest(role="REASONING", free_only=True, allowed_providers=[provider_id],
                            messages=[{"role": "user", "content": "Reply with exactly AERIS_PROBE_OK."}]),
            preferred_provider=provider_id,
        )
        latency = round((time.monotonic() - started) * 1000)
        verified = response.status == "OK" and response.output.strip() == "AERIS_PROBE_OK"
        return self._record(provider_id, "reasoning", "VERIFIED" if verified else "BLOCKED", latency,
                            "Exact redacted reasoning probe passed." if verified else f"Probe returned {response.status}.",
                            model=response.model, inference_verified=verified)

    async def probe_vision(self) -> dict[str, Any]:
        provider_id = "LOCAL_HF_VISION"
        health = await self.providers.health(provider_id, refresh=True)
        if not health.get("configured"):
            return self._record(provider_id, "vision", "UNCONFIGURED", 0,
                                "No compatible local vision model is installed.", inference_verified=False)
        started = time.monotonic()
        model = await self.providers._basic_image_probe(provider_id, self.providers.adapters[provider_id], True)
        latency = round((time.monotonic() - started) * 1000)
        return self._record(provider_id, "vision", "VERIFIED" if model else "BLOCKED", latency,
                            "Six-digit readback passed; GUI grounding remains unverified." if model else "Vision readback probe failed.",
                            model=model or "", inference_verified=bool(model), scope="ocr_readback_only")

    def status(self) -> dict[str, Any]:
        return {"status": "READY", "runs": list(self._runs[-50:]), "policy": {
            "no_install_before_report": True, "gpu_serialization_required": True,
            "production_control": "shadow_only_until_training_and_safety_gates_pass"}}

    def _record(self, provider: str, role: str, state: str, latency_ms: int, detail: str, **extra: Any) -> dict[str, Any]:
        record = {"provider": provider, "role": role, "state": state, "latency_ms": latency_ms,
                  "detail": detail, "recorded_at": time.time(), **extra}
        self._runs.append(record)
        return record
