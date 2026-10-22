from __future__ import annotations

from .openai_compatible import OpenAICompatibleProvider


class CustomProvider(OpenAICompatibleProvider):
    provider_id = "CUSTOM"
    name = "Custom OpenAI-compatible"
    required_credentials = ("api_key",)
