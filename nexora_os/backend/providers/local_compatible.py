"""Explicit loopback inference endpoint, independent of the model runner."""
from __future__ import annotations

import os
import time
from urllib.parse import urlsplit

from .base import ProviderRequest
from .openai_compatible import OpenAICompatibleProvider


class LocalCompatibleProvider(OpenAICompatibleProvider):
    provider_id = "LOCAL_COMPATIBLE"
    name = "Local llama.cpp / OpenAI-compatible server"
    kind = "local"

    def __init__(self, vault=None, config=None):
        super().__init__(vault, {
            "base_url": os.environ.get("AERIS_LOCAL_BASE_URL", ""),
            "default_model": os.environ.get("AERIS_LOCAL_MODEL", ""),
            "timeout": 90,
            **(config or {}),
        })
        url = urlsplit(self.base_url)
        if self.base_url and (url.scheme != "http" or url.hostname not in {"127.0.0.1", "::1"}
                              or url.username or url.password or url.query or url.fragment):
            raise ValueError("AERIS_LOCAL_BASE_URL must be an HTTP loopback IP endpoint without credentials")

    def _free_status(self, model_id, metadata):
        return "LOCAL_ZERO_COST"

    def _capabilities(self, model_id, metadata):
        # A model name alone is not evidence of multimodal or tool support.
        return ["GENERAL", "REASONING"]

    async def health(self):
        if not self.base_url:
            return {"provider": self.provider_id, "status": "UNCONFIGURED", "configured": False,
                    "missing": ["AERIS_LOCAL_BASE_URL"], "last_checked": time.time()}
        health = await super().health()
        if health["status"] != "DISCOVERED":
            return health
        try:
            result = await self.generate(ProviderRequest(messages=[{"role": "user", "content": "Reply with OK."}]))
            return {**health, "status": "READY" if result.status == "OK" else result.status,
                    "inference_verified": result.status == "OK", "latency_ms": result.latency_ms}
        except Exception:
            return {**health, "status": "INFERENCE_FAILED", "inference_verified": False}
