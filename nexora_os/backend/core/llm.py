from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from .cache import Cache
from .ollama_provider import OllamaProvider


class OllamaClient:
    def __init__(
        self,
        host: str | None = None,
        model: str | None = None,
        enable_cache: bool = True,
        provider: OllamaProvider | None = None,
    ) -> None:
        self.provider = provider or OllamaProvider(host=host, preferred_model=model)
        self.host = self.provider.host
        self.model = model or self.provider.preferred_model
        self.system_prompt = """You are AERIS, an advanced AI assistant with the following capabilities:
- Voice input/output (speech recognition and text-to-speech)
- Vision (webcam, face detection, object detection, OCR)
- Automation (app launch, file operations, browser automation)
- Memory (store, retrieve, and reflect on information)
- Workflow execution
- Multi-language support (English, Tamil, Tanglish)

You are helpful, direct, and action-oriented. Use available tools for actions, verify their observed result, and never claim an action succeeded from a plan alone. Clearly report blocked or unavailable capabilities. Be concise and practical."""
        self._cache = Cache(default_ttl=300, max_size=200) if enable_cache else None

    def models(self) -> list[str]:
        return self.provider.models(ready_only=True)

    def ready(self) -> bool:
        return self.provider.ready()

    def status(self, refresh: bool = False) -> dict[str, Any]:
        return self.provider.status(refresh=refresh)

    def refresh_status(self) -> dict[str, Any]:
        return self.provider.refresh(force=True)

    def pull_model(self, model: str) -> dict[str, Any]:
        return self.provider.pull(model)

    def generate(self, prompt: str, system: str | None = None, json_format: bool = False, model: str | None = None) -> dict[str, Any]:
        cache_key = f"generate:{model}:{prompt}:{system}:{json_format}"
        if self._cache:
            cached_result = self._cache.get(cache_key)
            if cached_result is not None:
                return cached_result

        result = self.provider.generate(
            prompt,
            system=system if system is not None else self.system_prompt,
            json_format=json_format,
            model=model,
        )
        if self._cache and result.get("ok"):
            self._cache.set(cache_key, result)
        return result

    def chat(self, messages: list[dict[str, Any]], system: str | None = None, json_format: bool = False, model: str | None = None) -> dict[str, Any]:
        return self.provider.chat(messages, system=system, json_format=json_format, model=model)

    def analyze_image(self, image: str | Path | bytes, prompt: str, model: str | None = None) -> dict[str, Any]:
        return self.provider.analyze_image(image, prompt, system=self.system_prompt, model=model)

    def embed(self, text: str) -> list[float]:
        try:
            vector = self.provider.embed(text)
            if vector:
                return vector
        except Exception:
            pass

        # Deterministic fallback for retrieval only; this is not presented as a
        # model embedding.
        digest = hashlib.sha256(text.encode("utf-8", errors="ignore")).digest()
        return [((byte / 255.0) * 2.0) - 1.0 for byte in digest]
