from __future__ import annotations

import asyncio
import json
import time
import urllib.parse
import urllib.request
from typing import Any

from .base import ProviderAdapter, ProviderModel
from .redaction import redact


class HuggingFaceProvider(ProviderAdapter):
    provider_id = "HUGGINGFACE"
    name = "Hugging Face Inference Providers"
    required_credentials = ("api_key",)

    async def health(self) -> dict[str, Any]:
        if not self._secret("api_key"):
            return {"provider": self.provider_id, "status": "UNCONFIGURED", "configured": False, "missing": ["api_key"], "last_checked": time.time()}
        try:
            models = await self.discover_models()
            return {"provider": self.provider_id, "status": "CATALOG_ONLY", "configured": True,
                    "inference_verified": False, "free_tier_status": "CREDITS_REQUIRED",
                    "models": len(models), "last_checked": time.time()}
        except Exception as exc:
            return {"provider": self.provider_id, "status": "FAILED", "configured": True, "error": redact(str(exc)), "last_checked": time.time()}

    async def discover_models(self) -> list[ProviderModel]:
        token = self._secret("api_key")
        if not token:
            return []
        data = await asyncio.to_thread(self._request_models, token)
        models = []
        for row in data if isinstance(data, list) else []:
            model_id = str(row.get("id") or "")
            tags = " ".join(row.get("tags", []))
            caps = []
            if "text-generation" in tags:
                caps.extend(["GENERAL", "REASONING"])
            if "image-to-text" in tags or "visual-question-answering" in tags:
                caps.append("VISION")
            if "sentence-similarity" in tags or "feature-extraction" in tags:
                caps.append("EMBEDDING")
            if "text-to-image" in tags:
                caps.append("IMAGE_GENERATION")
            if caps:
                models.append(ProviderModel(model_id, model_id, sorted(set(caps)), "CREDITS_REQUIRED", metadata=row))
        return models[:100]

    @staticmethod
    def _request_models(token: str) -> Any:
        query = urllib.parse.urlencode({"inference": "warm", "limit": "100"})
        request = urllib.request.Request(f"https://huggingface.co/api/models?{query}", headers={"Accept": "application/json", "Authorization": f"Bearer {token}"})
        with urllib.request.urlopen(request, timeout=12) as response:
            return json.loads(response.read().decode("utf-8") or "[]")
