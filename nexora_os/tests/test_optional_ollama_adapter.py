import pytest
from nexora_os.backend.providers.base import ProviderRequest
from nexora_os.backend.providers.local_ollama import LocalOllamaProvider
from nexora_os.backend.providers.provider_manager import ProviderManager


class Client:
    def __init__(self, text='AERIS_OK'):
        self.text = text
        self.calls = []
    def ready(self): return True
    def models(self): return ['installed-fixture']
    def chat(self, messages):
        self.calls.append(messages)
        return {'ok': True, 'message': self.text, 'model': 'installed-fixture'}


@pytest.mark.asyncio
async def test_optional_local_adapter_health_requires_exact_inference():
    client = Client()
    adapter = LocalOllamaProvider(client)
    assert (await adapter.health())['inference_verified'] is True
    client.text = 'unexpected'
    assert (await adapter.health())['status'] == 'PROBE_FAILED'


@pytest.mark.asyncio
async def test_local_adapter_rejects_unprobed_vision_and_tools_without_dispatch():
    client = Client()
    adapter = LocalOllamaProvider(client)
    for request in [ProviderRequest(role='VISION'), ProviderRequest(tools=[{'name': 'tool'}]), ProviderRequest(response_schema={'type': 'object'})]:
        assert (await adapter.generate(request)).status == 'NOT_SUPPORTED'
    assert client.calls == []


@pytest.mark.asyncio
async def test_remote_ollama_cannot_receive_local_only_context(monkeypatch):
    monkeypatch.setenv('AERIS_OLLAMA_HOST', 'https://example.org')
    client = Client()
    adapter = LocalOllamaProvider(client)
    assert (await adapter.health())['status'] == 'UNAVAILABLE'
    assert client.calls == []


@pytest.mark.asyncio
async def test_shared_router_can_select_optional_ollama_for_local_screen_text(tmp_path, monkeypatch):
    monkeypatch.setenv('AERIS_CLOUD_PROVIDER_ORDER', 'LOCAL_OLLAMA')
    manager = ProviderManager(tmp_path)
    client = Client()
    manager.adapters = {'LOCAL_OLLAMA': LocalOllamaProvider(client)}
    result = await manager.generate(ProviderRequest(privacy='LOCAL_ONLY', free_only=True,
        allowed_providers=['LOCAL_OLLAMA'], messages=[{'role': 'user', 'content': 'Observed control fixture'}]))
    assert result.status == 'OK'
    assert result.provider == 'LOCAL_OLLAMA'
    assert len(client.calls) == 2


@pytest.mark.asyncio
async def test_local_image_content_is_translated_without_remote_fetch():
    client = Client()
    result = await LocalOllamaProvider(client).generate(ProviderRequest(role='VISION', messages=[
        {'role': 'user', 'content': [{'type': 'text', 'text': 'Read this'},
         {'type': 'image_url', 'image_url': {'url': 'data:image/png;base64,aW1hZ2U='}}]}]))
    assert result.status == 'OK'
    assert client.calls[0][0] == {'role': 'user', 'content': 'Read this', 'images': ['aW1hZ2U=']}
    result = await LocalOllamaProvider(client).generate(ProviderRequest(role='VISION', messages=[
        {'role': 'user', 'content': [{'type': 'image_url', 'image_url': {'url': 'https://example.org/private.png'}}]}]))
    assert result.status == 'INVALID_IMAGE'
    assert len(client.calls) == 1


@pytest.mark.asyncio
async def test_local_only_blocks_cloud_health_discovery_and_inference(tmp_path, monkeypatch):
    from nexora_os.backend.providers.base import ProviderAdapter
    monkeypatch.setenv('AERIS_LOCAL_ONLY', '1')
    class Cloud(ProviderAdapter):
        provider_id = 'GROQ'
        async def health(self): pytest.fail('Cloud health contacted')
        async def discover_models(self): pytest.fail('Cloud models contacted')
        async def generate(self, request): pytest.fail('Cloud inference contacted')
    manager = ProviderManager(tmp_path)
    manager.adapters = {'GROQ': Cloud()}
    assert (await manager.health('GROQ'))['status'] == 'DISABLED'
    assert await manager.models('GROQ') == []
    assert (await manager.quota('GROQ'))['status'] == 'DISABLED'
    assert (await manager.generate(ProviderRequest(), preferred_provider='GROQ')).status != 'OK'
