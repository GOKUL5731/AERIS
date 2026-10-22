"""Optional adapter for the existing runtime; never starts or installs Ollama."""
import asyncio
import base64
import os
import time
from urllib.parse import urlsplit

from .base import ProviderAdapter, ProviderModel, ProviderRequest, ProviderResponse


class LocalOllamaProvider(ProviderAdapter):
    provider_id = 'LOCAL_OLLAMA'
    name = 'Local Ollama (optional)'
    kind = 'local'

    def __init__(self, client=None):
        super().__init__()
        self.client = client
        self.host = os.environ.get('AERIS_OLLAMA_HOST', 'http://127.0.0.1:11434')

    def _client(self):
        url = urlsplit(self.host)
        if url.scheme != 'http' or url.hostname not in {'127.0.0.1', '::1'} or url.username or url.password or url.query or url.fragment:
            raise ValueError('Optional local Ollama requires a credential-free loopback IP endpoint')
        if self.client is None:
            from ..core.llm import OllamaClient
            self.client = OllamaClient(host=self.host, enable_cache=False)
        return self.client

    async def discover_models(self):
        names = await asyncio.to_thread(self._client().models)
        return [ProviderModel(name, name, ['GENERAL', 'REASONING'], 'LOCAL_ZERO_COST') for name in names]

    async def health(self):
        try:
            models = await self.discover_models()
            if not models:
                return {'provider': self.provider_id, 'configured': False, 'status': 'UNAVAILABLE', 'inference_verified': False}
            probe = await self.generate(ProviderRequest(messages=[{'role': 'user', 'content': 'Reply exactly AERIS_OK'}]))
            verified = probe.status == 'OK' and probe.output.strip() == 'AERIS_OK'
            return {'provider': self.provider_id, 'configured': True, 'status': 'READY' if verified else 'PROBE_FAILED',
                    'inference_verified': verified, 'latency_ms': probe.latency_ms, 'last_checked': time.time()}
        except Exception:
            return {'provider': self.provider_id, 'configured': False, 'status': 'UNAVAILABLE', 'inference_verified': False}

    async def generate(self, request):
        if request.tools or request.attachments or request.role.upper() not in {'GENERAL', 'REASONING', 'VISION'} or request.response_schema:
            return ProviderResponse(self.provider_id, '', status='NOT_SUPPORTED')
        messages = []
        has_images = False
        for message in request.messages:
            content = message.get('content')
            if isinstance(content, str):
                messages.append(dict(message))
                continue
            if not isinstance(content, list):
                return ProviderResponse(self.provider_id, '', status='NOT_SUPPORTED')
            text, images = [], []
            for part in content:
                if part.get('type') == 'text':
                    text.append(str(part.get('text', '')))
                elif part.get('type') == 'image_url':
                    url = part.get('image_url', {}).get('url', '')
                    if not isinstance(url, str) or len(url) > 16_000_000 or not url.startswith(('data:image/png;base64,', 'data:image/jpeg;base64,')):
                        return ProviderResponse(self.provider_id, '', status='INVALID_IMAGE')
                    try:
                        encoded = url.split(',', 1)[1]
                        base64.b64decode(encoded, validate=True)
                    except ValueError:
                        return ProviderResponse(self.provider_id, '', status='INVALID_IMAGE')
                    images.append(encoded)
                else:
                    return ProviderResponse(self.provider_id, '', status='NOT_SUPPORTED')
            has_images = has_images or bool(images)
            messages.append({'role': message.get('role', 'user'), 'content': '\n'.join(text), **({'images': images} if images else {})})
        if request.role.upper() == 'VISION' and not has_images:
            return ProviderResponse(self.provider_id, '', status='NOT_SUPPORTED')
        client = self._client()
        if not await asyncio.to_thread(client.ready):
            return ProviderResponse(self.provider_id, '', status='UNAVAILABLE')
        started = time.perf_counter()
        result = await asyncio.to_thread(client.chat, messages)
        text = result.get('message')
        if result.get('ok') is not True or not isinstance(text, str) or not text.strip():
            return ProviderResponse(self.provider_id, '', status='INFERENCE_FAILED')
        return ProviderResponse(self.provider_id, str(result.get('model') or ''), output=text,
                                latency_ms=int((time.perf_counter() - started) * 1000))
