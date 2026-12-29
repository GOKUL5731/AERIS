from __future__ import annotations

import json
import os
import subprocess
import time
import base64
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


READY = "READY"
ONLINE = "ONLINE"
DEGRADED = "DEGRADED"
CORRUPT = "CORRUPT"
MISSING = "MISSING"
UNAVAILABLE = "UNAVAILABLE"
LOADING = "LOADING"


def _now() -> float:
    return time.monotonic()


@dataclass
class ProviderMetrics:
    tags_calls: int = 0
    last_refresh_at: float = 0.0
    last_error: str = ""
    backoff_seconds: float = 0.0
    consecutive_failures: int = 0


@dataclass
class CachedState:
    provider: str = "ollama"
    host: str = ""
    server: str = UNAVAILABLE
    registry: str = UNAVAILABLE
    compute: str = "unknown"
    vram: str = "unknown"
    context: int = 0
    selected_model: str = ""
    fallback_model: str = ""
    models: list[dict[str, Any]] = field(default_factory=list)
    diagnostics: list[dict[str, Any]] = field(default_factory=list)
    repair_actions: list[dict[str, Any]] = field(default_factory=list)
    metrics: ProviderMetrics = field(default_factory=ProviderMetrics)


class OllamaProvider:
    """Single canonical Ollama service for health, discovery, diagnostics and inference.

    The provider intentionally separates "server answers HTTP" from "models are
    usable". It caches /api/tags so frequent app status checks cannot hammer the
    Ollama daemon when the local model store is damaged.
    """

    def __init__(
        self,
        host: str | None = None,
        preferred_model: str | None = None,
        refresh_interval: float | None = None,
        model_store: str | Path | None = None,
        urlopen: Any | None = None,
        run_cmd: Any | None = None,
    ) -> None:
        self.host = (host or os.environ.get("AERIS_OLLAMA_HOST") or "http://127.0.0.1:11434").rstrip("/")
        self.preferred_model = preferred_model or os.environ.get("AERIS_OLLAMA_MODEL", "qwen3.5:4b")
        self.vision_model = os.environ.get("AERIS_OLLAMA_VISION_MODEL", self.preferred_model)
        self.embedding_model = os.environ.get("AERIS_OLLAMA_EMBED_MODEL", "qwen3-embedding:0.6b")
        self.refresh_interval = float(refresh_interval or os.environ.get("AERIS_OLLAMA_REFRESH_SECONDS", "60"))
        self.tags_timeout = float(os.environ.get("AERIS_OLLAMA_TAGS_TIMEOUT", "15"))
        self.embedding_timeout = float(os.environ.get("AERIS_OLLAMA_EMBED_TIMEOUT", "120"))
        self.model_store = Path(
            model_store
            or os.environ.get("OLLAMA_MODELS")
            or (Path.home() / ".ollama" / "models")
        )
        self._urlopen = urlopen or urllib.request.build_opener(urllib.request.ProxyHandler({})).open
        self._run_cmd = run_cmd or subprocess.run
        self._state = CachedState(host=self.host, compute="unknown", vram="unknown", context=4096)
        self._last_attempt = 0.0
        self._force_next = True

    def invalidate(self) -> None:
        self._force_next = True

    def ready(self) -> bool:
        return any(model.get("status") == READY for model in self.status().get("models", []))

    def models(self, ready_only: bool = True) -> list[str]:
        models = self.status().get("models", [])
        if ready_only:
            return [str(model["name"]) for model in models if model.get("status") == READY]
        return [str(model["name"]) for model in models if model.get("name")]

    def status(self, refresh: bool = False) -> dict[str, Any]:
        if refresh or self._should_refresh():
            self.refresh(force=refresh)
        return self._serialize()

    def refresh(self, force: bool = False) -> dict[str, Any]:
        current = _now()
        if not force and not self._force_next and current - self._last_attempt < self._state.metrics.backoff_seconds:
            return self._serialize()
        self._last_attempt = current
        self._force_next = False
        self._state.metrics.last_refresh_at = time.time()

        self._state.compute = self._state.vram = "unknown"
        server_online, server_error = self._server_online()
        if not server_online:
            self._state.server = UNAVAILABLE
            self._state.registry = UNAVAILABLE
            self._state.models = []
            self._state.selected_model = ""
            self._state.fallback_model = ""
            self._state.diagnostics = [{"level": "error", "code": "server_offline", "message": server_error}]
            self._record_failure(server_error)
            return self._serialize()

        tag_models: list[dict[str, Any]]
        try:
            tag_models = self._fetch_tags()
            self._state.server = ONLINE
            self._state.metrics.consecutive_failures = 0
            self._state.metrics.backoff_seconds = 0.0
            self._state.metrics.last_error = ""
        except Exception as exc:
            self._state.server = ONLINE
            self._state.registry = DEGRADED
            self._state.diagnostics = [{"level": "error", "code": "tags_failed", "message": str(exc)}]
            self._record_failure(str(exc))
            return self._serialize()

        manifest_diagnostics = self._diagnose_manifests()
        manifest_by_name = {item["name"]: item for item in manifest_diagnostics if item.get("name")}
        models: list[dict[str, Any]] = []
        names_from_tags = {str(item.get("name", "")) for item in tag_models if item.get("name")}
        names_from_manifests = set(manifest_by_name)
        from ..model_budget import story_only
        all_names = sorted(n for n in names_from_tags | names_from_manifests if not story_only(n))

        for name in all_names:
            source = next((item for item in tag_models if item.get("name") == name), {})
            diagnostic = manifest_by_name.get(name)
            if diagnostic and diagnostic.get("status") != READY:
                status = diagnostic["status"]
                reason = diagnostic.get("reason", "manifest_error")
            elif name in names_from_tags:
                status = READY
                reason = ""
            else:
                status = MISSING
                reason = "manifest_not_returned_by_ollama"
            models.append({
                "name": name,
                "status": status,
                "reason": reason,
                "size": source.get("size"),
                "modified_at": source.get("modified_at"),
                "digest": source.get("digest"),
                "details": source.get("details", {}),
            })

        corrupt = [model for model in models if model["status"] in {CORRUPT, MISSING}]
        ready_models = [model for model in models if model["status"] == READY]
        selected = self._select_model(ready_models)
        self._state.models = models
        self._state.registry = DEGRADED if corrupt else (ONLINE if models else MISSING)
        self._state.selected_model = selected
        if selected:
            try:
                from ..gpu_runtime import placement
                with self._urlopen(f"{self.host}/api/ps", timeout=1) as response:
                    loaded = json.loads(response.read().decode("utf-8"))["models"]
                self._state.compute = "idle"
                for row in loaded:
                    if row.get("name") == selected:
                        self._state.compute, self._state.vram = placement(row)
                        break
            except Exception:
                self._state.compute = "unknown"
        self._state.fallback_model = selected if selected and selected != self.preferred_model else ""
        self._state.diagnostics = [
            *[item for item in manifest_diagnostics if item.get("status") != READY],
            *([] if models else [{"level": "warning", "code": "no_models", "message": "Ollama is online but no models are installed."}]),
        ]
        self._state.repair_actions = [
            {"type": "pull", "model": model["name"], "label": f"Re-pull {model['name']}"}
            for model in corrupt
            if model.get("name")
        ]
        return self._serialize()

    def generate(self, prompt: str, system: str = "", json_format: bool = False, model: str | None = None) -> dict[str, Any]:
        status = self.status()
        selected_model = model or status.get("selected_model") or ""
        if not selected_model:
            return {"ok": False, "message": "Ollama is unavailable or no healthy local model is installed.", "model": ""}
        full_prompt = f"{system}\n\nUser: {prompt}\n\nAERIS:" if system else prompt
        payload: dict[str, Any] = {"model": selected_model, "prompt": full_prompt, "stream": False}
        if json_format:
            payload["format"] = "json"
        return self._post_json("/api/generate", payload, selected_model, response_key="response")

    def chat(self, messages: list[dict[str, Any]], system: str | None = None, json_format: bool = False, model: str | None = None) -> dict[str, Any]:
        status = self.status()
        selected_model = model or status.get("selected_model") or ""
        if not selected_model:
            return {"ok": False, "message": "Ollama is unavailable or no healthy local model is installed.", "model": ""}
        payload_messages = ([{"role": "system", "content": system}] if system else []) + messages
        payload: dict[str, Any] = {"model": selected_model, "messages": payload_messages, "stream": False}
        payload['options'] = {'num_ctx': int(os.environ.get('AERIS_OLLAMA_CONTEXT', '4096'))}
        if selected_model.startswith('qwen3'):
            payload['think'] = False
        if json_format:
            payload["format"] = "json"
        result = self._post_json("/api/chat", payload, selected_model, response_key="message")
        if result.get("ok") and json_format:
            try:
                result["json"] = json.loads(str(result.get("message") or ""))
            except json.JSONDecodeError:
                return {"ok": False, "message": "Model did not return valid JSON.", "raw": result.get("message"), "model": model}
        return result

    def analyze_image(
        self,
        image: str | Path | bytes,
        prompt: str,
        *,
        system: str | None = None,
        model: str | None = None,
    ) -> dict[str, Any]:
        """Analyze an actual image with a locally installed multimodal model."""
        selected_model = model or self.vision_model
        ready_models = set(self.models(ready_only=True))
        if selected_model not in ready_models:
            return {
                "ok": False,
                "message": f"Vision model {selected_model!r} is not installed and READY.",
                "model": selected_model,
            }
        if isinstance(image, bytes):
            raw = image
        else:
            path = Path(image)
            if not path.is_file():
                return {"ok": False, "message": f"Image not found: {path}", "model": selected_model}
            raw = path.read_bytes()
        encoded = base64.b64encode(raw).decode("ascii")
        return self.chat(
            [{"role": "user", "content": prompt, "images": [encoded]}],
            system=system,
            model=selected_model,
        )

    def embed(self, text: str) -> list[float] | None:
        ready_models = self.models(ready_only=True)
        model = self.embedding_model if self.embedding_model in ready_models else next(
            (name for name in ready_models if any(token in name.lower() for token in ("embed", "nomic", "bge", "mxbai"))),
            "",
        )
        if not model:
            return None
        request = urllib.request.Request(
            f"{self.host}/api/embed",
            data=json.dumps({"model": model, "input": text}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with self._urlopen(request, timeout=self.embedding_timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
        embeddings = payload.get("embeddings")
        vector = embeddings[0] if isinstance(embeddings, list) and embeddings else payload.get("embedding")
        if isinstance(vector, list) and vector:
            return [float(item) for item in vector]
        return None

    def pull(self, model: str) -> dict[str, Any]:
        model = str(model or "").strip()
        if not model:
            return {"ok": False, "message": "model is required"}
        try:
            result = self._run_cmd(["ollama", "pull", model], capture_output=True, text=True, timeout=1800)
            self.invalidate()
            state = self.refresh(force=True)
            return {
                "ok": result.returncode == 0,
                "model": model,
                "stdout": result.stdout[-4000:] if result.stdout else "",
                "stderr": result.stderr[-4000:] if result.stderr else "",
                "diagnostics": state.get("diagnostics", []),
            }
        except Exception as exc:
            return {"ok": False, "model": model, "message": str(exc)}

    def _should_refresh(self) -> bool:
        if self._force_next:
            return True
        elapsed = time.time() - self._state.metrics.last_refresh_at
        return elapsed >= self.refresh_interval

    def _server_online(self) -> tuple[bool, str]:
        try:
            with self._urlopen(f"{self.host}/", timeout=0.75):
                return True, ""
        except Exception as exc:
            return False, str(exc)

    def _fetch_tags(self) -> list[dict[str, Any]]:
        self._state.metrics.tags_calls += 1
        with self._urlopen(f"{self.host}/api/tags", timeout=self.tags_timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
        models = payload.get("models", [])
        return models if isinstance(models, list) else []

    def _diagnose_manifests(self) -> list[dict[str, Any]]:
        manifests_root = self.model_store / "manifests"
        blobs_root = self.model_store / "blobs"
        if not manifests_root.exists():
            return []
        diagnostics: list[dict[str, Any]] = []
        for manifest in manifests_root.rglob("*"):
            if not manifest.is_file():
                continue
            name = self._manifest_name(manifest, manifests_root)
            try:
                data = json.loads(manifest.read_text(encoding="utf-8"))
            except Exception as exc:
                diagnostics.append({"name": name, "status": CORRUPT, "reason": "malformed_manifest", "path": str(manifest), "message": str(exc)})
                continue
            digests = self._manifest_digests(data)
            missing = [digest for digest in digests if not (blobs_root / digest.replace(":", "-")).exists()]
            if missing:
                diagnostics.append({
                    "name": name,
                    "status": CORRUPT,
                    "reason": "missing_blob",
                    "path": str(manifest),
                    "missing_blobs": missing,
                })
            else:
                diagnostics.append({"name": name, "status": READY, "reason": "", "path": str(manifest)})
        return diagnostics

    def _manifest_name(self, path: Path, root: Path) -> str:
        rel = path.relative_to(root)
        parts = rel.parts
        if len(parts) >= 3:
            registry, namespace, *model_parts = parts
            if registry.casefold() in {"hf.co", "huggingface.co"} and len(model_parts) >= 2:
                return "/".join(parts[:-1]) + ":" + parts[-1]
            if len(model_parts) >= 2:
                model = "/".join(model_parts[:-1]) + ":" + model_parts[-1]
            else:
                model = "/".join(model_parts)
            if model:
                return model.replace("\\", "/")
        return path.name

    def _manifest_digests(self, data: dict[str, Any]) -> list[str]:
        digests: list[str] = []
        for key in ("config",):
            value = data.get(key)
            if isinstance(value, dict) and isinstance(value.get("digest"), str):
                digests.append(value["digest"])
        for layer in data.get("layers", []) if isinstance(data.get("layers"), list) else []:
            if isinstance(layer, dict) and isinstance(layer.get("digest"), str):
                digests.append(layer["digest"])
        return digests

    def _select_model(self, ready_models: list[dict[str, Any]]) -> str:
        names = [str(model["name"]) for model in ready_models if model.get("name")]
        if self.preferred_model and self.preferred_model in names:
            return self.preferred_model
        non_embedding = [name for name in names if not any(token in name.lower() for token in ("embed", "nomic", "bge", "mxbai"))]
        priorities = ("qwen3.5", "qwen3", "gemma3", "llama3.1", "llama3.2", "mistral", "coder")
        for priority in priorities:
            match = next((name for name in non_embedding if priority in name.lower()), "")
            if match:
                return match
        return non_embedding[0] if non_embedding else (names[0] if names else "")

    def _record_failure(self, error: str) -> None:
        metrics = self._state.metrics
        metrics.consecutive_failures += 1
        metrics.last_error = error
        metrics.backoff_seconds = min(300.0, max(2.0, 2.0 ** min(metrics.consecutive_failures, 8)))

    def _post_json(self, path: str, payload: dict[str, Any], model: str, response_key: str) -> dict[str, Any]:
        request = urllib.request.Request(
            f"{self.host}{path}",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with self._urlopen(request, timeout=float(os.environ.get("AERIS_OLLAMA_TIMEOUT", "120"))) as response:
                result_payload = json.loads(response.read().decode("utf-8"))
            if response_key == "message":
                message = result_payload.get("message", {}).get("content", "").strip()
            else:
                message = str(result_payload.get(response_key, "")).strip()
            return {"ok": True, "message": message, "model": model}
        except urllib.error.HTTPError as exc:
            self.invalidate()
            return {"ok": False, "message": exc.read().decode("utf-8", errors="ignore") or str(exc), "model": model}
        except Exception as exc:
            self.invalidate()
            return {"ok": False, "message": str(exc), "model": model}

    def _serialize(self) -> dict[str, Any]:
        return {
            "provider": self._state.provider,
            "host": self.host,
            "server": self._state.server,
            "registry": self._state.registry,
            "ready": any(model.get("status") == READY for model in self._state.models),
            "compute": self._state.compute,
            "vram": self._state.vram,
            "context": self._state.context,
            "model": self._state.selected_model,
            "selected_model": self._state.selected_model,
            "fallback_model": self._state.fallback_model,
            "models": list(self._state.models),
            "diagnostics": list(self._state.diagnostics),
            "repair_actions": list(self._state.repair_actions),
            "metrics": {
                "tags_calls": self._state.metrics.tags_calls,
                "last_refresh_at": self._state.metrics.last_refresh_at,
                "last_error": self._state.metrics.last_error,
                "backoff_seconds": self._state.metrics.backoff_seconds,
                "consecutive_failures": self._state.metrics.consecutive_failures,
                "refresh_interval": self.refresh_interval,
            },
        }
