import base64
import io

import pytest
from PIL import Image
from nexora_os.backend.providers import provider_manager as module
from nexora_os.backend.providers.base import ProviderAdapter, ProviderRequest, ProviderResponse
from nexora_os.backend.providers.vision_probe import image_challenge


def test_challenge_is_a_nonblank_generated_image():
    code, data = image_challenge()
    assert len(code) == 6 and code.isdecimal()
    image = Image.open(io.BytesIO(base64.b64decode(data.split(',')[1])))
    assert image.size == (420, 120)
    assert len(image.getcolors(100000)) > 1


class Adapter(ProviderAdapter):
    def __init__(self, probe='123456'):
        super().__init__()
        self.probe = probe
        self.requests = []
    async def health(self): return {'configured': True, 'status': 'READY'}
    async def generate(self, request):
        self.requests.append(request)
        first = len(self.requests) == 1
        return ProviderResponse('TEST', 'fixture-model', output=self.probe if first else 'Observed target proposal')


def request():
    return ProviderRequest(role='VISION', free_only=True, approved_cloud_vision_providers=['TEST'], messages=[
        {'role': 'user', 'content': [{'type': 'image_url', 'image_url': {'url': 'data:image/png;base64,PRIVATE_SCREEN'}}]}])


@pytest.mark.asyncio
async def test_private_pixels_are_not_sent_when_basic_image_probe_fails(tmp_path, monkeypatch):
    monkeypatch.setenv('AERIS_CLOUD_PROVIDER_ORDER', 'TEST')
    monkeypatch.setattr(module, 'image_challenge', lambda: ('123456', 'data:image/png;base64,PUBLIC_CHALLENGE'))
    manager = module.ProviderManager(tmp_path)
    adapter = Adapter(probe='wrong')
    manager.adapters = {'TEST': adapter}
    result = await manager.generate(request())
    assert result.status == 'NO_VERIFIED_IMAGE_PROVIDER'
    assert len(adapter.requests) == 1
    assert 'PRIVATE_SCREEN' not in str(adapter.requests)
    assert adapter.requests[0].free_only is True
    assert '123456' not in adapter.requests[0].messages[0]['content'][0]['text']
    await manager.generate(request())
    assert len(adapter.requests) == 1
    text = await manager.generate(ProviderRequest(messages=[{'role': 'user', 'content': 'Plain text remains usable'}]))
    assert text.status == 'OK'


@pytest.mark.asyncio
async def test_successful_basic_probe_is_cached_for_the_same_adapter(tmp_path, monkeypatch):
    monkeypatch.setenv('AERIS_CLOUD_PROVIDER_ORDER', 'TEST')
    monkeypatch.setattr(module, 'image_challenge', lambda: ('123456', 'data:image/png;base64,PUBLIC_CHALLENGE'))
    manager = module.ProviderManager(tmp_path)
    adapter = Adapter()
    manager.adapters = {'TEST': adapter}
    assert (await manager.generate(request())).status == 'OK'
    assert len(adapter.requests) == 2
    assert 'PRIVATE_SCREEN' in str(adapter.requests[1].messages)
    assert (await manager.generate(request())).status == 'OK'
    assert len(adapter.requests) == 3
    status = manager.image_probe_status('TEST')
    assert status['status'] == 'BASIC_READBACK_PASSED'
    assert status['general_grounding_verified'] is False
    manager._vision_receipts['TEST']['expires'] = 0
    assert manager.image_probe_status('TEST')['status'] == 'UNVERIFIED'


@pytest.mark.asyncio
async def test_approval_is_required_before_even_the_generated_image_probe(tmp_path, monkeypatch):
    monkeypatch.setenv('AERIS_CLOUD_PROVIDER_ORDER', 'TEST')
    manager = module.ProviderManager(tmp_path)
    adapter = Adapter()
    manager.adapters = {'TEST': adapter}
    pending = request()
    pending.approved_cloud_vision_providers = []
    await manager.generate(pending)
    assert adapter.requests == []
