import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from nexora_os.backend.providers.base import ProviderRequest, ProviderResponse, ProviderAdapter
from nexora_os.backend.providers.local_compatible import LocalCompatibleProvider
from nexora_os.backend.providers.provider_manager import ProviderManager


@pytest.fixture
def endpoint():
    calls = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            self.respond({"data": [{"id": "test-model"}]})

        def do_POST(self):
            calls.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self.respond({"choices": [{"message": {"content": "OK"}}]})

        def respond(self, body):
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(body).encode())

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/v1", calls
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


@pytest.mark.asyncio
async def test_non_ollama_http_inference(endpoint):
    url, calls = endpoint
    adapter = LocalCompatibleProvider(config={"base_url": url})
    assert (await adapter.health())["inference_verified"] is True
    result = await adapter.generate(ProviderRequest(messages=[{"role": "user", "content": "hello"}]))
    assert result.output == "OK"
    assert len(calls) == 2
    assert calls[-1]["model"] == "test-model"


@pytest.mark.asyncio
async def test_local_unconfigured_and_unsupported_vision(endpoint):
    adapter = LocalCompatibleProvider(config={"base_url": ""})
    assert (await adapter.health())["status"] == "UNCONFIGURED"
    url, calls = endpoint
    adapter = LocalCompatibleProvider(config={"base_url": url})
    result = await adapter.generate(ProviderRequest(role="VISION"))
    assert result.status == "NO_ELIGIBLE_MODEL"
    assert calls == []


@pytest.mark.parametrize("url", ["https://example.com/v1", "http://localhost/v1", "http://127.0.0.1.evil/v1", "http://user:pass@127.0.0.1/v1"])
def test_local_cannot_route_private_data_to_cloud(url):
    with pytest.raises(ValueError):
        LocalCompatibleProvider(config={"base_url": url})


class Adapter(ProviderAdapter):
    def __init__(self, status="READY", fail=False):
        super().__init__()
        self.status, self.fail, self.calls = status, fail, 0

    async def health(self):
        return {"configured": True, "status": self.status}

    async def generate(self, request):
        self.calls += 1
        assert request.free_only
        if self.fail:
            raise RuntimeError("provider unavailable")
        return ProviderResponse("TEST", "test", tool_calls=[{"id": "one"}])


@pytest.mark.asyncio
async def test_manager_blocks_failed_private_and_paid_bypass(tmp_path, monkeypatch):
    monkeypatch.setenv("AERIS_CLOUD_PROVIDER_ORDER", "TEST")
    manager = ProviderManager(tmp_path)
    adapter = Adapter(status="AUTH_FAILED")
    manager.adapters = {"TEST": adapter}
    await manager.generate(ProviderRequest())
    assert adapter.calls == 0
    adapter.status = "READY"
    manager._health_cache.clear()
    await manager.generate(ProviderRequest(privacy="LOCAL_ONLY"))
    assert adapter.calls == 0
    response = await manager.generate(ProviderRequest(free_only=False))
    assert response.tool_calls
    assert adapter.calls == 1


@pytest.mark.asyncio
async def test_circuit_breaker_skips_failed_provider(tmp_path, monkeypatch):
    monkeypatch.setenv("AERIS_CLOUD_PROVIDER_ORDER", "TEST")
    manager = ProviderManager(tmp_path)
    adapter = Adapter(fail=True)
    manager.adapters = {"TEST": adapter}
    await manager.generate(ProviderRequest())
    await manager.generate(ProviderRequest())
    assert adapter.calls == 1


@pytest.mark.asyncio
async def test_cloud_vision_requires_provider_approval_before_any_network(tmp_path, monkeypatch):
    monkeypatch.setenv("AERIS_CLOUD_PROVIDER_ORDER", "TEST")
    manager = ProviderManager(tmp_path)
    adapter = Adapter()
    manager.adapters = {"TEST": adapter}
    request = ProviderRequest(role="VISION", messages=[{"role": "user", "content": [
        {"type": "image_url", "image_url": {"url": "data:image/png;base64,private"}}]}])
    await manager.generate(request)
    assert not manager._health_cache
    assert adapter.calls == 0
    request.approved_cloud_vision_providers = ["TEST"]
    await manager.generate(request)
    assert adapter.calls == 1


def test_redirect_is_refused_before_second_request():
    from nexora_os.backend.providers.openai_compatible import _NoRedirect
    with pytest.raises(ValueError, match="redirect refused"):
        _NoRedirect().redirect_request(None, None, 302, "", {}, "https://elsewhere.invalid")


def test_free_named_model_with_billable_price_is_blocked():
    from nexora_os.backend.providers.openrouter_provider import OpenRouterProvider
    adapter = OpenRouterProvider()
    assert adapter._free_status("model:free", {"pricing": {"prompt": "0.1", "completion": "0"}}) == "PAID"
    assert adapter._free_status("model:free-paid", {}) != "ZERO_COST_ELIGIBLE"
    assert adapter._free_status("model", {"pricing": {"prompt": "0.00000000", "completion": "0e-9"}}) == "ZERO_COST_ELIGIBLE"
