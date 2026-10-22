from __future__ import annotations

import os

from .openai_compatible import OpenAICompatibleProvider


class GroqProvider(OpenAICompatibleProvider):
    provider_id = "GROQ"
    name = "Groq"
    required_credentials = ("api_key",)

    def _free_status(self, model_id, metadata):
        if self.config.get('account_plan') == 'owner_confirmed_free' and model_id == self.default_model:
            return 'ZERO_COST_ELIGIBLE'
        return super()._free_status(model_id, metadata)

    def __init__(self, vault=None, config=None) -> None:
        super().__init__(vault, {
            "base_url": "https://api.groq.com/openai/v1",
            "default_model": os.environ.get("AERIS_GROQ_MODEL", "openai/gpt-oss-20b"),
            **(config or {}),
        })
