from __future__ import annotations

import asyncio
import json
import time
import urllib.request
from typing import Any

from .base import ProviderAdapter, ProviderModel
from .redaction import redact


class CloudflareProvider(ProviderAdapter):
    provider_id = "CLOUDFLARE"
    name = "Cloudflare Workers AI"
    required_credentials = ("account_id", "api_token")

    async def health(self) -> dict[str, Any]:
        missing = [key for key in self.required_credentials if not self._secret(key)]
        if missing:
            return {"provider": self.provider_id, "status": "UNCONFIGURED", "configured": False, "missing": missing, "last_checked": time.time()}
        try:
            models = await self.discover_models()
            return {"provider": self.provider_id, "status": "CATALOG_ONLY", "configured": True,
                    "inference_verified": False, "models": len(models), "last_checked": time.time()}
        except Exception as exc:
            return {"provider": self.provider_id, "status": "FAILED", "configured": True, "error": redact(str(exc)), "last_checked": time.time()}

    async def discover_models(self) -> list[ProviderModel]:
        account_id = self._secret("account_id")
        token = self._secret("api_token")
        if not account_id or not token:
            return []
        data = await asyncio.to_thread(self._request_models, account_id, token)
        result = data.get("result", [])
        models = []
        for row in result if isinstance(result, list) else []:
            model_id = str(row.get("name") or row.get("id") or "")
            task = str(row.get("task") or row.get("type") or "").lower()
            caps = []
            if "text" in task or "generation" in task:
                caps.extend(["GENERAL", "REASONING"])
            if "image" in task:
                caps.append("IMAGE_GENERATION")
            if "embed" in task:
                caps.append("EMBEDDING")
            if "speech" in task or "audio" in task:
                caps.extend(["STT", "TTS"])
            if "rerank" in task:
                caps.append("RERANKER")
            models.append(ProviderModel(model_id, model_id, sorted(set(caps)), "VERIFY_ON_SETUP", metadata=row))
        return models

    @staticmethod
    def _request_models(account_id: str, token: str) -> dict[str, Any]:
        url = f"https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/models/search"
        request = urllib.request.Request(url, headers={"Accept": "application/json", "Authorization": f"Bearer {token}"})
        with urllib.request.urlopen(request, timeout=12) as response:
            return json.loads(response.read().decode("utf-8") or "{}")
