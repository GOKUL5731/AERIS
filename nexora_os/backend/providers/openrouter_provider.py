from __future__ import annotations

import os

from .openai_compatible import OpenAICompatibleProvider


class OpenRouterProvider(OpenAICompatibleProvider):
    provider_id = "OPENROUTER"
    name = "OpenRouter"
    required_credentials = ("api_key",)

    def __init__(self, vault=None, config=None) -> None:
        headers = {"HTTP-Referer": "http://127.0.0.1", "X-Title": "AERIS"}
        super().__init__(vault, {
            "base_url": "https://openrouter.ai/api/v1",
            "headers": headers,
            "default_model": os.environ.get("AERIS_OPENROUTER_MODEL", ""),
            **(config or {}),
        })
