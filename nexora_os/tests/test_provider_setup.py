import asyncio
import runpy
from pathlib import Path

from nexora_os.backend.providers.base import ProviderResponse


def test_provider_probe_requires_observed_expected_reply_and_zero_cost():
    probe = runpy.run_path(str(Path(__file__).parents[1] / "scripts" / "configure-provider.py"))["probe"]
    class Provider:
        provider_id = "TEST"
        output = "AERIS_OK"
        async def generate(self, request):
            assert request.free_only is True
            assert not request.attachments
            return ProviderResponse("TEST", "model:free", output=self.output)
    provider = Provider()
    assert asyncio.run(probe(provider))["inference_verified"] is True
    provider.output = "unrelated text"
    report = asyncio.run(probe(provider))
    assert report["inference_verified"] is False
    assert report["status"] == "PROBE_MISMATCH"
    assert report["vision_verified"] is False


def test_provider_probe_does_not_turn_cost_block_into_readiness():
    probe = runpy.run_path(str(Path(__file__).parents[1] / "scripts" / "configure-provider.py"))["probe"]
    class Provider:
        provider_id = "TEST"
        async def generate(self, request):
            return ProviderResponse("TEST", "", status="COST_UNVERIFIED")
    report = asyncio.run(probe(Provider()))
    assert report["status"] == "COST_UNVERIFIED"
    assert report["inference_verified"] is False
