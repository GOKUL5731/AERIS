from __future__ import annotations

import json
import urllib.error
from pathlib import Path
from typing import Any

from nexora_os.backend.core.ollama_provider import OllamaProvider


class FakeResponse:
    def __init__(self, payload: dict[str, Any] | None = None) -> None:
        self.payload = payload or {}

    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *_: object) -> None:
        return None

    def read(self) -> bytes:
        return json.dumps(self.payload).encode("utf-8")


class FakeOllamaHTTP:
    def __init__(self, tags: list[dict[str, Any]] | None = None, offline: bool = False) -> None:
        self.tags = tags if tags is not None else []
        self.offline = offline
        self.calls: list[str] = []
        self.payloads: list[dict[str, Any]] = []

    def __call__(self, request: Any, timeout: float = 0) -> FakeResponse:
        url = request if isinstance(request, str) else request.full_url
        self.calls.append(url)
        if not isinstance(request, str) and request.data:
            self.payloads.append(json.loads(request.data.decode("utf-8")))
        if self.offline:
            raise urllib.error.URLError("offline")
        if str(url).endswith("/api/tags"):
            return FakeResponse({"models": self.tags})
        if str(url).endswith("/api/chat"):
            return FakeResponse({"message": {"content": "hello"}})
        if str(url).endswith("/api/generate"):
            return FakeResponse({"response": "hello"})
        if str(url).endswith("/api/embed"):
            return FakeResponse({"embeddings": [[0.1, 0.2, 0.3]]})
        return FakeResponse({})


def write_manifest(store: Path, model: str, digests: list[str]) -> None:
    model_path = Path(*model.split(":", 1)) if ":" in model else Path(model)
    manifest = store / "manifests" / "registry.ollama.ai" / "library" / model_path
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_text(
        json.dumps({
            "schemaVersion": 2,
            "config": {"digest": digests[0]},
            "layers": [{"digest": digest} for digest in digests[1:]],
        }),
        encoding="utf-8",
    )


def write_blob(store: Path, digest: str) -> None:
    blob = store / "blobs" / digest.replace(":", "-")
    blob.parent.mkdir(parents=True, exist_ok=True)
    blob.write_bytes(b"ok")


def test_server_offline_reports_unavailable(tmp_path: Path) -> None:
    http = FakeOllamaHTTP(offline=True)
    provider = OllamaProvider(model_store=tmp_path, urlopen=http)

    status = provider.status(refresh=True)

    assert status["server"] == "UNAVAILABLE"
    assert status["ready"] is False
    assert status["metrics"]["tags_calls"] == 0


def test_online_with_no_models_reports_missing_registry(tmp_path: Path) -> None:
    provider = OllamaProvider(model_store=tmp_path, urlopen=FakeOllamaHTTP(tags=[]))

    status = provider.status(refresh=True)

    assert status["server"] == "ONLINE"
    assert status["registry"] == "MISSING"
    assert status["models"] == []


def test_valid_model_is_ready(tmp_path: Path) -> None:
    digest = "sha256:abc"
    write_manifest(tmp_path, "llama3.2:1b", [digest])
    write_blob(tmp_path, digest)
    provider = OllamaProvider(
        model_store=tmp_path,
        preferred_model="llama3.2:1b",
        urlopen=FakeOllamaHTTP(tags=[{"name": "llama3.2:1b"}]),
    )

    status = provider.status(refresh=True)

    assert status["registry"] == "ONLINE"
    assert status["selected_model"] == "llama3.2:1b"
    assert status["models"][0]["status"] == "READY"


def test_missing_blob_marks_model_corrupt(tmp_path: Path) -> None:
    write_manifest(tmp_path, "broken:latest", ["sha256:missing"])
    provider = OllamaProvider(model_store=tmp_path, urlopen=FakeOllamaHTTP(tags=[{"name": "broken:latest"}]))

    status = provider.status(refresh=True)

    assert status["registry"] == "DEGRADED"
    assert status["models"][0]["status"] == "CORRUPT"
    assert status["models"][0]["reason"] == "missing_blob"


def test_preferred_corrupt_falls_back_to_ready_model(tmp_path: Path) -> None:
    write_manifest(tmp_path, "broken:latest", ["sha256:missing"])
    write_manifest(tmp_path, "healthy:latest", ["sha256:ok"])
    write_blob(tmp_path, "sha256:ok")
    provider = OllamaProvider(
        model_store=tmp_path,
        preferred_model="broken:latest",
        urlopen=FakeOllamaHTTP(tags=[{"name": "broken:latest"}, {"name": "healthy:latest"}]),
    )

    status = provider.status(refresh=True)

    assert status["registry"] == "DEGRADED"
    assert status["selected_model"] == "healthy:latest"
    assert status["fallback_model"] == "healthy:latest"


def test_status_uses_cache_instead_of_repeated_tags_calls(tmp_path: Path) -> None:
    http = FakeOllamaHTTP(tags=[])
    provider = OllamaProvider(model_store=tmp_path, urlopen=http, refresh_interval=600)

    provider.status(refresh=True)
    provider.status()
    provider.status()

    assert [url for url in http.calls if str(url).endswith("/api/tags")].__len__() == 1


def test_unhealthy_server_uses_backoff(tmp_path: Path) -> None:
    http = FakeOllamaHTTP(offline=True)
    provider = OllamaProvider(model_store=tmp_path, urlopen=http, refresh_interval=0)

    first = provider.status(refresh=True)
    second = provider.status()

    assert first["metrics"]["backoff_seconds"] >= 2
    assert second["metrics"]["consecutive_failures"] == 1


def test_embedding_uses_dedicated_model_and_current_endpoint(tmp_path: Path, monkeypatch: Any) -> None:
    digest = "sha256:embed"
    write_manifest(tmp_path, "qwen3-embedding:0.6b", [digest])
    write_blob(tmp_path, digest)
    http = FakeOllamaHTTP(tags=[{"name": "qwen3-embedding:0.6b"}])
    monkeypatch.setenv("AERIS_OLLAMA_EMBED_MODEL", "qwen3-embedding:0.6b")
    provider = OllamaProvider(model_store=tmp_path, urlopen=http)

    vector = provider.embed("remember this")

    assert vector == [0.1, 0.2, 0.3]
    assert any(url.endswith("/api/embed") for url in http.calls)
    assert http.payloads[-1] == {"model": "qwen3-embedding:0.6b", "input": "remember this"}


def test_image_analysis_sends_real_image_to_ready_vision_model(tmp_path: Path, monkeypatch: Any) -> None:
    digest = "sha256:vision"
    write_manifest(tmp_path, "qwen3.5:4b", [digest])
    write_blob(tmp_path, digest)
    http = FakeOllamaHTTP(tags=[{"name": "qwen3.5:4b"}])
    monkeypatch.setenv("AERIS_OLLAMA_VISION_MODEL", "qwen3.5:4b")
    provider = OllamaProvider(model_store=tmp_path, urlopen=http)

    result = provider.analyze_image(b"screen pixels", "Describe the visible controls")

    assert result["ok"] is True
    message = http.payloads[-1]["messages"][-1]
    assert message["content"] == "Describe the visible controls"
    assert message["images"]
