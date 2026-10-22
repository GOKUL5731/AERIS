from __future__ import annotations

import asyncio
import json
import os
import time
from dataclasses import asdict, replace
from pathlib import Path
from typing import Any

from .base import ProviderModel, ProviderRequest, ProviderResponse
from .cloudflare_provider import CloudflareProvider
from .cost_policy import CostPolicy
from .credential_vault import CredentialVault, CredentialVaultError
from .custom_provider import CustomProvider
from .gemini_provider import GeminiProvider
from .groq_provider import GroqProvider
from .huggingface_provider import HuggingFaceProvider
from .openrouter_provider import OpenRouterProvider
from .local_compatible import LocalCompatibleProvider
from .local_hf_vision import LocalHuggingFaceVisionProvider
from .local_ollama import LocalOllamaProvider
from .vision_probe import image_challenge
from .redaction import redact


class ProviderManager:
    def runtime_settings(self):
        try:
            value = json.loads((self.state_dir / 'runtime-settings.json').read_text(encoding='utf-8'))
            return value if isinstance(value, dict) else {}
        except (OSError, ValueError):
            return {}

    def _disabled(self, adapter):
        local_only = os.environ.get('AERIS_LOCAL_ONLY', '0').lower() in {'1', 'true', 'yes', 'on'}
        approved = self.runtime_settings().get('allowed_cloud_providers', [])
        return local_only and adapter.kind != 'local' and adapter.provider_id not in approved

    def __init__(self, state_dir: Path) -> None:
        self.state_dir = state_dir
        self.state_dir.mkdir(exist_ok=True)
        self.vault = CredentialVault()
        self.cost_policy = CostPolicy(
            allow_paid_usage=os.environ.get("AERIS_ALLOW_PAID_USAGE", "false").lower() in {"1", "true", "yes"},
            zero_cost_only=os.environ.get("AERIS_ZERO_COST_ONLY", "true").lower() not in {"0", "false", "no"},
        )
        self.adapters = {
            "LOCAL_COMPATIBLE": LocalCompatibleProvider(),
            "LOCAL_HF_VISION": LocalHuggingFaceVisionProvider(),
            "LOCAL_OLLAMA": LocalOllamaProvider(),
            "GEMINI": GeminiProvider(self.vault),
            "GROQ": GroqProvider(self.vault),
            "CLOUDFLARE": CloudflareProvider(self.vault),
            "OPENROUTER": OpenRouterProvider(self.vault),
            "HUGGINGFACE": HuggingFaceProvider(self.vault),
            "CUSTOM": CustomProvider(self.vault, {"base_url": os.environ.get("AERIS_CUSTOM_BASE_URL", "")}),
        }
        self._model_cache: dict[str, dict[str, Any]] = {}
        self._health_cache: dict[str, dict[str, Any]] = {}
        self.ttl_seconds = 900
        self._retry_after: dict[str, float] = {}
        self._vision_receipts: dict[str, dict[str, Any]] = {}

    async def _basic_image_probe(self, provider_id, adapter, free_only):
        key = (id(adapter), getattr(adapter, 'base_url', ''), getattr(adapter, 'default_model', ''), free_only)
        receipt = self._vision_receipts.get(provider_id)
        if receipt and receipt['key'] == key and receipt['expires'] > time.monotonic():
            return receipt['model']
        code, image = image_challenge()
        probe = ProviderRequest(role='VISION', free_only=free_only, allowed_providers=[provider_id],
            approved_cloud_vision_providers=[provider_id], messages=[{'role': 'user', 'content': [
                {'type': 'text', 'text': 'Read the six digits shown in this image. Return exactly those digits and nothing else.'},
                {'type': 'image_url', 'image_url': {'url': image}}]}])
        result = await adapter.generate(probe)
        model = result.model if result.status == 'OK' and result.model and result.output.strip() == code else None
        self._vision_receipts[provider_id] = {'key': key, 'adapter': adapter, 'model': model,
            'expires': time.monotonic() + (300 if model else 60), 'checked_at': time.time()}
        return model

    def image_probe_status(self, provider_id):
        receipt = self._vision_receipts.get(provider_id)
        fresh = receipt and receipt['adapter'] is self.adapters.get(provider_id) and receipt['expires'] > time.monotonic()
        return {'status': 'BASIC_READBACK_PASSED' if fresh and receipt['model'] else 'FAILED' if fresh else 'UNVERIFIED',
                'scope': 'six_digit_image_readback', 'general_grounding_verified': False,
                'model': receipt['model'] if fresh else None, 'checked_at': receipt['checked_at'] if fresh else None}

    def provider_ids(self) -> list[str]:
        return list(self.adapters)

    async def list_providers(self, refresh: bool = False) -> list[dict[str, Any]]:
        rows = []
        for provider_id, adapter in self.adapters.items():
            health = await self.health(provider_id, refresh=refresh)
            models = await self.models(provider_id, refresh=False)
            credential_status = self._credential_summary(provider_id)
            rows.append({
                "provider": provider_id,
                "name": adapter.name,
                "kind": adapter.kind,
                "configured": bool(health.get("configured")),
                "credential_configured": any(item["configured"] for item in credential_status.values()),
                "credential": credential_status,
                "status": health.get("status", "UNKNOWN"),
                "inference_verified": health.get("inference_verified") is True,
                'basic_image_probe': self.image_probe_status(provider_id),
                "capabilities": sorted({cap for model in models for cap in model.get("capabilities", [])}),
                "models_discovered": len(models),
                "free_tier_status": self._provider_free_status(provider_id, models),
                "quota": await self.quota(provider_id),
                "last_checked": health.get("last_checked", ""),
            })
        return rows

    async def get_provider(self, provider_id: str, refresh: bool = False) -> dict[str, Any]:
        provider_id = provider_id.upper()
        rows = await self.list_providers(refresh=refresh)
        return next((row for row in rows if row["provider"] == provider_id), {"provider": provider_id, "status": "UNKNOWN"})

    async def connect(self, provider_id: str, body: dict[str, Any]) -> dict[str, Any]:
        provider_id = provider_id.upper()
        if provider_id not in self.adapters:
            return {"ok": False, "status": "UNKNOWN_PROVIDER"}
        secrets = body.get("secrets") if isinstance(body.get("secrets"), dict) else body
        stored: list[str] = []
        try:
            for key, value in secrets.items():
                if value and any(part in key.lower() for part in ("key", "token", "account_id")):
                    self.vault.set_secret(provider_id, self._normalize_key(provider_id, key), str(value))
                    stored.append(self._normalize_key(provider_id, key))
        except CredentialVaultError as exc:
            return {"ok": False, "status": "CREDENTIAL_STORAGE_UNAVAILABLE", "error": redact(str(exc))}
        self._vision_receipts.pop(provider_id, None)
        return {"ok": True, "status": "STORED", "stored": stored, "provider": provider_id, "test": await self.health(provider_id, refresh=True)}

    async def disconnect(self, provider_id: str) -> dict[str, Any]:
        provider_id = provider_id.upper()
        adapter = self.adapters.get(provider_id)
        if not adapter:
            return {"ok": False, "status": "UNKNOWN_PROVIDER"}
        for key in adapter.required_credentials:
            self.vault.delete_secret(provider_id, key)
        self._health_cache.pop(provider_id, None)
        self._model_cache.pop(provider_id, None)
        self._vision_receipts.pop(provider_id, None)
        return {"ok": True, "provider": provider_id, "status": "UNCONFIGURED"}

    async def health(self, provider_id: str, refresh: bool = False) -> dict[str, Any]:
        provider_id = provider_id.upper()
        adapter = self.adapters.get(provider_id)
        if adapter and self._disabled(adapter):
            return {"provider": provider_id, "status": "DISABLED", "configured": False, "inference_verified": False}
        cached = self._health_cache.get(provider_id)
        cache_ttl = self.ttl_seconds if cached and cached.get("status") in {"READY", "DISCOVERED", "CATALOG_ONLY"} else 15
        if cached and not refresh and time.time() - cached.get("_cached_at", 0) < cache_ttl:
            return {k: v for k, v in cached.items() if k != "_cached_at"}
        adapter = self.adapters.get(provider_id)
        if not adapter:
            return {"provider": provider_id, "status": "UNKNOWN_PROVIDER", "configured": False}
        if self._disabled(adapter):
            return {"provider": provider_id, "status": "DISABLED", "configured": False, "inference_verified": False}
        if provider_id == 'GROQ':
            adapter.config['account_plan'] = self.runtime_settings().get('groq_account_plan', '')
        health = redact(await adapter.health())
        self._health_cache[provider_id] = {**health, "_cached_at": time.time()}
        return health

    async def models(self, provider_id: str, refresh: bool = False) -> list[dict[str, Any]]:
        provider_id = provider_id.upper()
        if provider_id in self.adapters and self._disabled(self.adapters[provider_id]):
            return []
        cached = self._model_cache.get(provider_id)
        if cached and not refresh and time.time() - cached.get("_cached_at", 0) < self.ttl_seconds:
            return cached["models"]
        adapter = self.adapters.get(provider_id)
        if not adapter:
            return []
        try:
            models = [asdict(model) if isinstance(model, ProviderModel) else model for model in await adapter.discover_models()]
        except Exception:
            models = []
        self._model_cache[provider_id] = {"models": models, "_cached_at": time.time()}
        return models

    async def capabilities(self, provider_id: str, refresh: bool = False) -> dict[str, Any]:
        models = await self.models(provider_id, refresh=refresh)
        caps = sorted({cap for model in models for cap in model.get("capabilities", [])})
        return {"provider": provider_id.upper(), "capabilities": caps, "models": len(models)}

    async def quota(self, provider_id: str) -> dict[str, Any]:
        provider_id = provider_id.upper()
        adapter = self.adapters.get(provider_id)
        if not adapter:
            return {"status": "UNKNOWN"}
        if self._disabled(adapter):
            return {"status": "DISABLED"}
        rate_limits, usage = await asyncio.gather(adapter.get_rate_limits(), adapter.get_usage())
        return {"rate_limits": rate_limits, "usage": usage}

    async def refresh(self, provider_id: str) -> dict[str, Any]:
        self._vision_receipts.pop(provider_id.upper(), None)
        return {
            "provider": provider_id.upper(),
            "health": await self.health(provider_id, refresh=True),
            "models": await self.models(provider_id, refresh=True),
            "capabilities": await self.capabilities(provider_id, refresh=False),
        }

    async def generate(
        self,
        request: ProviderRequest,
        preferred_provider: str = "",
    ) -> ProviderResponse:
        configured_order = [
            item.strip().upper()
            for item in os.environ.get("AERIS_CLOUD_PROVIDER_ORDER", "LOCAL_HF_VISION,LOCAL_COMPATIBLE,LOCAL_OLLAMA,OPENROUTER,GROQ,CUSTOM").split(",")
            if item.strip()
        ]
        order = [preferred_provider.upper(), *configured_order] if preferred_provider else configured_order
        approved = self.runtime_settings().get('allowed_cloud_providers', [])
        order = [*approved, *order]
        attempted: list[str] = []
        request = replace(request, free_only=request.free_only or self.cost_policy.zero_cost_only
                          or not self.cost_policy.allow_paid_usage)
        has_images = request.role == "VISION" or bool(request.attachments) or any(
            part.get("type") == "image_url"
            for message in request.messages if isinstance(message.get("content"), list)
            for part in message["content"] if isinstance(part, dict))
        for provider_id in dict.fromkeys(order):
            adapter = self.adapters.get(provider_id)
            if not adapter:
                continue
            if self._disabled(adapter):
                continue
            if request.allowed_providers and provider_id not in request.allowed_providers:
                continue
            if request.privacy.upper() != "NORMAL" and adapter.kind != "local":
                continue
            if has_images and adapter.kind != "local" and provider_id not in request.approved_cloud_vision_providers:
                continue
            if self._retry_after.get(provider_id, 0) > time.monotonic():
                continue
            health = await self.health(provider_id)
            if not health.get("configured") or health.get("status") not in {"READY", "DISCOVERED"}:
                continue
            attempted.append(provider_id)
            try:
                image_model = await self._basic_image_probe(provider_id, adapter, request.free_only) if has_images else None
                if has_images and not image_model:
                    continue
                result = await adapter.generate(request)
            except Exception as exc:
                adapter.last_error = redact(str(exc))
                self._retry_after[provider_id] = time.monotonic() + 60
                self._health_cache.pop(provider_id, None)
                continue
            if result.status == "OK" and (result.output.strip() or result.tool_calls):
                if has_images and result.model != image_model:
                    self._vision_receipts.pop(provider_id, None)
                    continue
                return result
            self._retry_after[provider_id] = time.monotonic() + 60
        return ProviderResponse(
            provider="HYBRID_CLOUD",
            model="",
            status="NO_VERIFIED_IMAGE_PROVIDER" if has_images and attempted else "NO_ZERO_COST_PROVIDER_AVAILABLE" if request.free_only else "NO_PROVIDER_AVAILABLE",
            finish_reason="blocked",
            output="",
            usage={"input_tokens": None, "output_tokens": None},
        )

    def route_allowed(self, free_tier_status: str) -> dict[str, Any]:
        return asdict(self.cost_policy.check(free_tier_status))

    def _credential_summary(self, provider_id: str) -> dict[str, dict[str, Any]]:
        adapter = self.adapters.get(provider_id)
        keys = adapter.required_credentials if adapter else ()
        return {key: asdict(self.vault.status(provider_id, key)) for key in keys}

    @staticmethod
    def _normalize_key(provider_id: str, key: str) -> str:
        key = key.lower()
        if provider_id == "CLOUDFLARE" and "account" in key:
            return "account_id"
        if "token" in key:
            return "api_token" if provider_id == "CLOUDFLARE" else "api_key"
        return "api_key" if "key" in key else key

    def _provider_free_status(self, provider_id: str, models: list[dict[str, Any]]) -> str:
        if provider_id in {"LOCAL_OLLAMA", "LOCAL_HF_VISION", "LOCAL_COMPATIBLE"}:
            return "LOCAL_ZERO_COST"
        if not models:
            return "UNKNOWN"
        decisions = [self.route_allowed(str(model.get("free_tier_status", "UNKNOWN"))) for model in models]
        if any(decision["allowed"] for decision in decisions):
            return "ZERO_COST_ELIGIBLE_NOW"
        if any(decision["status"] == "PAID" for decision in decisions):
            return "PAID_OR_UNKNOWN"
        return "COST_UNKNOWN"
