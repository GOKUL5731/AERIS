from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any


NOT_SUPPORTED = "NOT_SUPPORTED"


@dataclass(slots=True)
class ProviderRequest:
    role: str = "GENERAL"
    messages: list[dict[str, Any]] = field(default_factory=list)
    tools: list[dict[str, Any]] = field(default_factory=list)
    response_schema: dict[str, Any] | None = None
    attachments: list[dict[str, Any]] = field(default_factory=list)
    privacy: str = "NORMAL"
    free_only: bool = True
    stream: bool = False
    approved_cloud_vision_providers: list[str] = field(default_factory=list)
    allowed_providers: list[str] = field(default_factory=list)


@dataclass(slots=True)
class ProviderResponse:
    provider: str
    model: str
    output: str = ""
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    usage: dict[str, int | None] = field(default_factory=lambda: {"input_tokens": None, "output_tokens": None})
    latency_ms: int = 0
    finish_reason: str = "stop"
    status: str = "OK"


@dataclass(slots=True)
class ProviderModel:
    id: str
    name: str
    capabilities: list[str] = field(default_factory=list)
    free_tier_status: str = "UNKNOWN"
    context_window: int | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


class ProviderAdapter:
    provider_id = "BASE"
    name = "Base Provider"
    kind = "cloud"
    required_credentials: tuple[str, ...] = ()

    def __init__(self, vault: Any | None = None, config: dict[str, Any] | None = None) -> None:
        self.vault = vault
        self.config = config or {}
        self.last_error: str = ""

    async def health(self) -> dict[str, Any]:
        missing = [key for key in self.required_credentials if not self._has_secret(key)]
        return {
            "provider": self.provider_id,
            "status": "UNCONFIGURED" if missing else "READY",
            "configured": not missing,
            "missing": missing,
            "last_checked": time.time(),
        }

    async def discover_models(self) -> list[ProviderModel]:
        return []

    async def probe_capabilities(self) -> list[str]:
        models = await self.discover_models()
        capabilities = {capability for model in models for capability in model.capabilities}
        return sorted(capabilities)

    async def generate(self, request: ProviderRequest) -> ProviderResponse:
        return self._unsupported("")

    async def stream(self, request: ProviderRequest):
        yield {"event": "provider.stream.failed", "status": NOT_SUPPORTED, "provider": self.provider_id}

    async def embed(self, request: ProviderRequest) -> ProviderResponse:
        return self._unsupported("")

    async def transcribe(self, request: ProviderRequest) -> ProviderResponse:
        return self._unsupported("")

    async def synthesize(self, request: ProviderRequest) -> ProviderResponse:
        return self._unsupported("")

    async def generate_image(self, request: ProviderRequest) -> ProviderResponse:
        return self._unsupported("")

    async def rerank(self, request: ProviderRequest) -> ProviderResponse:
        return self._unsupported("")

    async def get_usage(self) -> dict[str, Any]:
        return {"status": "UNKNOWN"}

    async def get_rate_limits(self) -> dict[str, Any]:
        return {"status": "UNKNOWN"}

    def _unsupported(self, model: str) -> ProviderResponse:
        return ProviderResponse(provider=self.provider_id, model=model, status=NOT_SUPPORTED, finish_reason=NOT_SUPPORTED)

    def _secret(self, key_name: str) -> str | None:
        return self.vault.get_secret(self.provider_id, key_name) if self.vault else None

    def _has_secret(self, key_name: str) -> bool:
        return bool(self._secret(key_name))
