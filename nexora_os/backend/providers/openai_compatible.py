from __future__ import annotations

import asyncio
import json
import time
import urllib.error
import urllib.request
from decimal import Decimal, InvalidOperation
from typing import Any

from .base import ProviderAdapter, ProviderModel, ProviderRequest, ProviderResponse
from .redaction import redact


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("Provider API redirect refused; verify the endpoint and authentication")


class OpenAICompatibleProvider(ProviderAdapter):
    protocol = "openai-compatible"
    api_key_name = "api_key"

    def __init__(self, vault: Any | None = None, config: dict[str, Any] | None = None) -> None:
        super().__init__(vault=vault, config=config)
        self.base_url = str(self.config.get("base_url") or "").rstrip("/")
        self.models_endpoint = str(self.config.get("models_endpoint") or "/models")
        self.chat_endpoint = str(self.config.get("chat_endpoint") or "/chat/completions")
        self.default_model = str(self.config.get("default_model") or "")
        self.extra_headers = dict(self.config.get("headers") or {})

    async def health(self) -> dict[str, Any]:
        if self.required_credentials and not self._secret(self.api_key_name):
            return {"provider": self.provider_id, "status": "UNCONFIGURED", "configured": False, "missing": [self.api_key_name], "last_checked": time.time()}
        try:
            models = await self.discover_models()
            return {"provider": self.provider_id, "status": "DISCOVERED" if models else "NO_MODELS", "configured": True, "models": len(models), "inference_verified": False, "last_checked": time.time()}
        except urllib.error.HTTPError as exc:
            status = "AUTH_FAILED" if exc.code in {401, 403} else "RATE_LIMITED" if exc.code == 429 else "DEGRADED"
            return {"provider": self.provider_id, "status": status, "configured": True, "error": redact(str(exc)), "last_checked": time.time()}
        except Exception as exc:
            return {"provider": self.provider_id, "status": "FAILED", "configured": True, "error": redact(str(exc)), "last_checked": time.time()}

    async def discover_models(self) -> list[ProviderModel]:
        if not self.base_url or (self.required_credentials and not self._secret(self.api_key_name)):
            return []
        payload = await asyncio.to_thread(self._request_json, "GET", self.models_endpoint)
        rows = payload if isinstance(payload, list) else payload.get("data", [])
        models: list[ProviderModel] = []
        for row in rows if isinstance(rows, list) else []:
            if not isinstance(row, dict):
                continue
            model_id = str(row.get("id") or row.get("name") or "")
            if not model_id:
                continue
            metadata = row if isinstance(row, dict) else {}
            free_status = self._free_status(model_id, metadata)
            models.append(ProviderModel(model_id, model_id, self._capabilities(model_id, metadata), free_status, metadata=metadata))
        return models

    async def generate(self, request: ProviderRequest) -> ProviderResponse:
        if request.attachments:
            return ProviderResponse(self.provider_id, "", status="ATTACHMENTS_REQUIRE_MESSAGE_CONTENT", finish_reason="blocked")
        models = await self.discover_models()
        requires_vision = request.role == "VISION" or any(
            part.get("type") == "image_url"
            for message in request.messages if isinstance(message.get("content"), list)
            for part in message["content"] if isinstance(part, dict)
        )
        required = ({"VISION"} if requires_vision else set()) | ({"TOOL_CALLING"} if request.tools else set())
        if request.response_schema:
            required.add("STRUCTURED_OUTPUT")
        models = [model for model in models if required.issubset(model.capabilities)]
        selected = next((model for model in models if model.id == self.default_model), None) if self.default_model else None
        if selected is None and request.free_only:
            selected = next((model for model in models if model.free_tier_status in {"LOCAL_ZERO_COST", "ZERO_COST_ELIGIBLE", "FREE_VERIFIED"}), None)
        if selected is None and not request.free_only:
            selected = models[0] if models else None
        if selected is None:
            return ProviderResponse(self.provider_id, self.default_model, status="NO_ELIGIBLE_MODEL", finish_reason="blocked")
        if request.free_only and selected.free_tier_status not in {"LOCAL_ZERO_COST", "ZERO_COST_ELIGIBLE", "FREE_VERIFIED"}:
            return ProviderResponse(self.provider_id, selected.id, status="COST_UNVERIFIED", finish_reason="blocked")
        started = time.perf_counter()
        body = {"model": selected.id, "messages": request.messages, "stream": False}
        if request.tools:
            body["tools"] = request.tools
        if request.response_schema:
            body["response_format"] = {"type": "json_schema", "json_schema": {
                "name": "aeris_response", "strict": True, "schema": request.response_schema}}
        data = await asyncio.to_thread(self._request_json, "POST", self.chat_endpoint, body)
        choice = (data.get("choices") or [{}])[0]
        message = choice.get("message") or {}
        usage = data.get("usage") or {}
        output = message.get("content") or ""
        if not isinstance(output, str):
            return ProviderResponse(self.provider_id, selected.id, status="INVALID_RESPONSE", finish_reason="blocked")
        if not output.strip() and not message.get("tool_calls"):
            return ProviderResponse(self.provider_id, selected.id, status="EMPTY_RESPONSE", finish_reason="blocked")
        return ProviderResponse(
            provider=self.provider_id,
            model=str(data.get("model") or selected.id),
            output=output,
            tool_calls=message.get("tool_calls") or [],
            usage={"input_tokens": usage.get("prompt_tokens"), "output_tokens": usage.get("completion_tokens")},
            latency_ms=int((time.perf_counter() - started) * 1000),
            finish_reason=str(choice.get("finish_reason") or "stop"),
        )

    def _request_json(self, method: str, endpoint: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        url = endpoint if endpoint.startswith("http") else f"{self.base_url}{endpoint}"
        payload = None if body is None else json.dumps(body).encode("utf-8")
        headers = {
            "User-Agent": "AERIS/1.0",
            "Accept": "application/json",
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self._secret(self.api_key_name) or ''}",
            **self.extra_headers,
        }
        request = urllib.request.Request(url, data=payload, headers=headers, method=method)
        handlers = [_NoRedirect()]
        if self.kind == "local":
            handlers.append(urllib.request.ProxyHandler({}))
        opener = urllib.request.build_opener(*handlers)
        with opener.open(request, timeout=float(self.config.get("timeout", 12))) as response:
            if response.geturl() != url:
                raise ValueError("Provider redirected the API request; check authentication and endpoint configuration")
            if "json" not in response.headers.get("Content-Type", "").lower():
                raise ValueError("Provider returned non-JSON content; check authentication and API base URL")
            data = json.loads(response.read().decode("utf-8"))
            if not isinstance(data, (dict, list)):
                raise ValueError("Provider returned an invalid JSON envelope")
            return data

    def _capabilities(self, model_id: str, metadata: dict[str, Any]) -> list[str]:
        lower = model_id.lower()
        caps = {"GENERAL", "REASONING"}
        if any(token in lower for token in ("code", "coder")):
            caps.add("CODING")
        if any(token in lower for token in ("vision", "vl", "llava")) or metadata.get("architecture", {}).get("modality") == "multimodal":
            caps.add("VISION")
        if "tool" in json.dumps(metadata).lower():
            caps.add("TOOL_CALLING")
        return sorted(caps)

    def _free_status(self, model_id: str, metadata: dict[str, Any]) -> str:
        lower = model_id.lower()
        pricing = metadata.get("pricing") if isinstance(metadata, dict) else None
        if isinstance(pricing, dict):
            try:
                values = [Decimal(str(value)) for value in pricing.values()]
                if values and all(value.is_finite() and value == 0 for value in values):
                    return "ZERO_COST_ELIGIBLE"
            except (InvalidOperation, ValueError):
                return "VERIFY_ON_SETUP"
            return "PAID"
        if self.provider_id == "OPENROUTER" and lower.endswith(":free"):
            return "ZERO_COST_ELIGIBLE"
        return "VERIFY_ON_SETUP"
