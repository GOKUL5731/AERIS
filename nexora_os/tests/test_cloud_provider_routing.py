from pathlib import Path

import pytest

from nexora_os.backend.providers.base import ProviderAdapter, ProviderModel, ProviderRequest, ProviderResponse
from nexora_os.backend.providers.openai_compatible import OpenAICompatibleProvider
from nexora_os.backend.providers.provider_manager import ProviderManager


class FakeCompatible(OpenAICompatibleProvider):
    provider_id = "OPENROUTER"

    def __init__(self, models: list[ProviderModel]) -> None:
        super().__init__(config={"base_url": "https://example.invalid/v1"})
        self.test_models = models
        self.sent: dict = {}

    async def discover_models(self) -> list[ProviderModel]:
        return self.test_models

    def _request_json(self, method: str, endpoint: str, body: dict | None = None) -> dict:
        self.sent = body or {}
        return {"model": self.sent["model"], "choices": [{"message": {"content": "cloud answer"}}]}


@pytest.mark.asyncio
async def test_openai_compatible_free_route_selects_actual_free_model() -> None:
    adapter = FakeCompatible([
        ProviderModel("paid/model", "paid/model", free_tier_status="PAID"),
        ProviderModel("open/model:free", "open/model:free", free_tier_status="ZERO_COST_ELIGIBLE"),
    ])

    result = await adapter.generate(ProviderRequest(messages=[{"role": "user", "content": "hello"}], free_only=True))

    assert result.status == "OK"
    assert result.model == "open/model:free"
    assert adapter.sent["model"] == "open/model:free"


@pytest.mark.asyncio
async def test_openai_compatible_blocks_when_no_free_model_exists() -> None:
    adapter = FakeCompatible([ProviderModel("paid/model", "paid/model", free_tier_status="PAID")])

    result = await adapter.generate(ProviderRequest(messages=[], free_only=True))

    assert result.status == "NO_ELIGIBLE_MODEL"
    assert adapter.sent == {}


class FakeCloudAdapter(ProviderAdapter):
    provider_id = "OPENROUTER"

    async def health(self) -> dict:
        return {"provider": self.provider_id, "configured": True, "status": "READY"}

    async def generate(self, request: ProviderRequest) -> ProviderResponse:
        return ProviderResponse(self.provider_id, "open/model:free", output="working cloud answer")


@pytest.mark.asyncio
async def test_provider_manager_returns_working_cloud_fallback(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("AERIS_CLOUD_PROVIDER_ORDER", "OPENROUTER")
    manager = ProviderManager(tmp_path)
    manager.adapters = {"OPENROUTER": FakeCloudAdapter()}

    result = await manager.generate(ProviderRequest(messages=[], free_only=True))

    assert result.status == "OK"
    assert result.output == "working cloud answer"
