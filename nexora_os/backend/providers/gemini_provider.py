from __future__ import annotations

import asyncio
import json
import time
import urllib.request
from typing import Any

from .base import ProviderAdapter, ProviderModel
from .redaction import redact


class GeminiProvider(ProviderAdapter):
    provider_id = "GEMINI"
    name = "Google Gemini"
    required_credentials = ("api_key",)

    async def health(self) -> dict[str, Any]:
        if not self._secret("api_key"):
            return {"provider": self.provider_id, "status": "UNCONFIGURED", "configured": False, "missing": ["api_key"], "last_checked": time.time()}
        try:
            models = await self.discover_models()
            return {"provider": self.provider_id, "status": "CATALOG_ONLY", "configured": True,
                    "inference_verified": False, "models": len(models), "last_checked": time.time()}
        except Exception as exc:
            return {"provider": self.provider_id, "status": "FAILED", "configured": True, "error": redact(str(exc)), "last_checked": time.time()}

    async def discover_models(self) -> list[ProviderModel]:
        key = self._secret("api_key")
        if not key:
            return []
        data = await asyncio.to_thread(self._request_models, key)
        models = []
        for row in data.get("models", []):
            name = str(row.get("name", "")).replace("models/", "")
            methods = row.get("supportedGenerationMethods", [])
            caps = ["GENERAL", "REASONING"]
            if "embedContent" in methods:
                caps.append("EMBEDDING")
            if "generateContent" in methods:
                caps.extend(["STRUCTURED_OUTPUT", "VISION"])
            models.append(ProviderModel(name, name, sorted(set(caps)), "VERIFY_ON_SETUP", metadata=row))
        return models

    @staticmethod
    def _request_models(key: str) -> dict[str, Any]:
        url = f"https://generativelanguage.googleapis.com/v1beta/models?key={key}"
        request = urllib.request.Request(url, headers={"Accept": "application/json"})
        with urllib.request.urlopen(request, timeout=12) as response:
            return json.loads(response.read().decode("utf-8") or "{}")
