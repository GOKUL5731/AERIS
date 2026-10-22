"""Local Hugging Face vision models with bounded GUI grounding."""
from __future__ import annotations

import ast
import asyncio
import base64
import gc
import io
import json
import math
import os
import re
import threading
import time
from pathlib import Path
from typing import Any

from PIL import Image

from .base import ProviderAdapter, ProviderModel, ProviderRequest, ProviderResponse


FLORENCE_ID = "microsoft/Florence-2-base-ft"
SHOWUI_ID = "showlab/ShowUI-2B"
RUNTIME_MODEL_ID = "aeris-local-hf-vision"


def _hf_cache_root() -> Path:
    configured = os.environ.get("HF_HOME")
    return Path(configured).expanduser() if configured else Path.home() / ".cache" / "huggingface"


def _cached(repo_id: str) -> bool:
    name = "models--" + repo_id.replace("/", "--")
    snapshots = _hf_cache_root() / "hub" / name / "snapshots"
    if not snapshots.is_dir():
        return False
    for snapshot in snapshots.iterdir():
        if not snapshot.is_dir() or not (snapshot / "config.json").is_file():
            continue
        weights = list(snapshot.glob("*.safetensors")) + list(snapshot.glob("*.bin"))
        if any(path.is_file() and path.stat().st_size > 100 * 1024 * 1024 for path in weights):
            return True
    return False


def _request_parts(request: ProviderRequest) -> tuple[str, Image.Image | None]:
    texts: list[str] = []
    image: Image.Image | None = None
    for message in request.messages:
        content = message.get("content", "")
        if isinstance(content, str):
            texts.append(content)
            continue
        if not isinstance(content, list):
            continue
        for part in content:
            if not isinstance(part, dict):
                continue
            if part.get("type") == "text":
                texts.append(str(part.get("text") or ""))
            if part.get("type") == "image_url":
                value = part.get("image_url")
                url = value.get("url", "") if isinstance(value, dict) else str(value or "")
                match = re.fullmatch(r"data:image/[^;,]+;base64,([A-Za-z0-9+/=\s]+)", url)
                if match:
                    image = Image.open(io.BytesIO(base64.b64decode(match.group(1)))).convert("RGB")
    return "\n".join(texts), image


def _extract_screen_payload(text: str) -> dict[str, Any] | None:
    decoder = json.JSONDecoder()
    found: list[dict[str, Any]] = []
    for match in re.finditer(r"\{", text):
        try:
            parsed, _ = decoder.raw_decode(text[match.start():])
        except ValueError:
            continue
        if isinstance(parsed, dict) and isinstance(parsed.get("controls"), list) and parsed.get("goal"):
            found.append(parsed)
    return found[-1] if found else None


def _point_to_control(point: list[float], controls: list[dict[str, Any]]) -> int | None:
    if len(point) != 2 or not all(isinstance(value, (int, float)) for value in point):
        return None
    x, y = float(point[0]), float(point[1])
    if not (0 <= x <= 1 and 0 <= y <= 1):
        return None
    candidates: list[tuple[int, float, float]] = []
    for index, control in enumerate(controls):
        box = control.get("screen_box")
        if (control.get("enabled") is False or not isinstance(box, list) or len(box) != 4
                or not all(isinstance(value, (int, float)) for value in box)):
            continue
        left, top, right, bottom = map(float, box)
        if right <= left or bottom <= top:
            continue
        cx, cy = (left + right) / 2, (top + bottom) / 2
        distance = math.hypot(x - cx, y - cy)
        area = (right - left) * (bottom - top)
        if left <= x <= right and top <= y <= bottom:
            candidates.append((index, 0.0, area))
        else:
            candidates.append((index, distance, area))
    if not candidates:
        return None
    index, distance, _ = min(candidates, key=lambda row: (row[1], row[2]))
    return index if distance <= 0.12 else None


class LocalHuggingFaceVisionProvider(ProviderAdapter):
    provider_id = "LOCAL_HF_VISION"
    name = "Local Hugging Face Vision"
    kind = "local"

    def __init__(self, vault=None, config=None):
        super().__init__(vault, config)
        self._florence: tuple[Any, Any, Any, Any] | None = None
        self._showui: tuple[Any, Any, Any, Any] | None = None
        self._model_lock = threading.RLock()
        self._last_inference: dict[str, Any] = {}

    async def health(self) -> dict[str, Any]:
        missing: list[str] = []
        try:
            import torch
            import transformers
        except ImportError as exc:
            missing.append(exc.name or "torch/transformers")
            torch = None
        cached = {FLORENCE_ID: _cached(FLORENCE_ID), SHOWUI_ID: _cached(SHOWUI_ID)}
        ready = not missing and any(cached.values())
        return {
            "provider": self.provider_id,
            "status": "READY" if ready else "MODEL_NOT_CACHED" if not missing else "UNCONFIGURED",
            "configured": ready,
            "inference_verified": bool(self._last_inference.get("status") == "OK"),
            "last_inference": dict(self._last_inference),
            "missing": missing,
            "models_cached": cached,
            "cuda_available": bool(torch and torch.cuda.is_available()),
            "device": torch.cuda.get_device_name(0) if torch and torch.cuda.is_available() else "CPU",
            "last_checked": time.time(),
        }

    async def discover_models(self) -> list[ProviderModel]:
        models = []
        if _cached(FLORENCE_ID):
            models.append(ProviderModel(FLORENCE_ID, "Florence-2 base fine-tuned",
                                        ["VISION", "OCR", "OBJECT_DETECTION"], "LOCAL_ZERO_COST"))
        if _cached(SHOWUI_ID):
            models.append(ProviderModel(SHOWUI_ID, "ShowUI 2B", ["VISION", "GUI_GROUNDING"], "LOCAL_ZERO_COST"))
        return models

    async def generate(self, request: ProviderRequest) -> ProviderResponse:
        started = time.monotonic()
        text, image = _request_parts(request)
        if image is None:
            return self._unsupported(RUNTIME_MODEL_ID)
        try:
            payload = _extract_screen_payload(text)
            if payload and _cached(SHOWUI_ID):
                output = await asyncio.to_thread(self._ground_screen, image, payload)
                model = SHOWUI_ID
            elif _cached(FLORENCE_ID):
                output = await asyncio.to_thread(self._analyze, image, text)
                model = FLORENCE_ID
            else:
                return ProviderResponse(self.provider_id, RUNTIME_MODEL_ID, status="MODEL_NOT_CACHED",
                                        finish_reason="blocked")
            latency_ms = round((time.monotonic() - started) * 1000)
            self._last_inference = {"status": "OK", "model": model, "latency_ms": latency_ms, "at": time.time()}
            return ProviderResponse(self.provider_id, model, output=output, latency_ms=latency_ms)
        except Exception as exc:
            self.last_error = f"{type(exc).__name__}: {exc}"
            latency_ms = round((time.monotonic() - started) * 1000)
            self._last_inference = {"status": "INFERENCE_FAILED", "model": RUNTIME_MODEL_ID,
                                    "latency_ms": latency_ms, "at": time.time()}
            return ProviderResponse(self.provider_id, RUNTIME_MODEL_ID, status="INFERENCE_FAILED",
                                    finish_reason="error", latency_ms=latency_ms)

    def _load_florence(self):
        with self._model_lock:
            if self._florence is not None:
                return self._florence
            import torch
            from transformers import AutoModelForCausalLM, AutoProcessor
            if self._showui is not None:
                self._showui = None
                gc.collect()
                if torch.cuda.is_available():
                    torch.cuda.empty_cache()
            device = "cuda:0" if torch.cuda.is_available() else "cpu"
            dtype = torch.float16 if torch.cuda.is_available() else torch.float32
            processor = AutoProcessor.from_pretrained(FLORENCE_ID, trust_remote_code=True, local_files_only=True)
            model = AutoModelForCausalLM.from_pretrained(
                FLORENCE_ID, torch_dtype=dtype, trust_remote_code=True, local_files_only=True,
                attn_implementation="eager",
            ).to(device).eval()
            self._florence = model, processor, torch, (device, dtype)
            return self._florence

    def _florence_run(self, image: Image.Image, task: str, text_input: str = "") -> Any:
        model, processor, torch, (device, dtype) = self._load_florence()
        prompt = task + text_input
        inputs = processor(text=prompt, images=image, return_tensors="pt")
        inputs = {key: value.to(device, dtype if key == "pixel_values" else None) for key, value in inputs.items()}
        with torch.inference_mode():
            generated = model.generate(**inputs, max_new_tokens=128, do_sample=False, num_beams=1)
        decoded = processor.batch_decode(generated, skip_special_tokens=False)[0]
        return processor.post_process_generation(decoded, task=task, image_size=image.size)

    def _analyze(self, image: Image.Image, text: str) -> str:
        lower = text.casefold()
        if "six digits" in lower or "exactly those digits" in lower:
            result = self._florence_run(image, "<OCR>")
            digits = re.sub(r"\D", "", str(result))
            return digits[:6]
        if '"parts"' in text and "selected_reference" in text:
            caption = self._florence_run(image, "<MORE_DETAILED_CAPTION>")
            # Region generation is far slower than captioning on a 6 GB GPU.
            # Returning no regions deliberately selects native_drawing's
            # deterministic pixel-region fallback for the same reference.
            return json.dumps({"selected_reference": "local image", "summary": str(caption),
                               "composition": "caption analyzed; pixel regions required for drawing", "parts": []})
        caption = self._florence_run(image, "<MORE_DETAILED_CAPTION>")
        if '"matches"' in text:
            # The system prompt contains verification vocabulary such as
            # "canvas" and "drawing". Score only the caller's final goal,
            # otherwise a generic caption can become a false positive.
            goal_text = str(text).splitlines()[-1].casefold()
            goal_words = set(re.findall(r"[a-z]+", goal_text))
            caption_text = str(caption).casefold()
            caption_words = set(re.findall(r"[a-z]+", caption_text))
            if {"flower", "sunflower"} & goal_words:
                subject_ok = bool({"flower", "sunflower", "petal", "petals"} & caption_words)
            else:
                ignored = {"inspect", "actual", "canvas", "return", "json", "true", "only", "requested", "colored", "drawing", "visibly", "present", "draw", "paint", "with", "and", "the", "a", "an", "in", "do", "not", "save", "export"}
                subject_ok = bool((goal_words - ignored) & caption_words)
            requested_colors = goal_words & {"red", "yellow", "green", "blue", "orange", "purple", "black", "white", "brown", "pink"}
            matches = subject_ok and (not requested_colors or bool(requested_colors & caption_words))
            return json.dumps({"matches": matches, "description": str(caption)})
        return str(caption)

    def _load_showui(self):
        with self._model_lock:
            if self._showui is not None:
                return self._showui
            import torch
            from transformers import AutoProcessor, Qwen2VLForConditionalGeneration
            if self._florence is not None:
                self._florence = None
                gc.collect()
                if torch.cuda.is_available():
                    torch.cuda.empty_cache()
            device = "cuda:0" if torch.cuda.is_available() else "cpu"
            dtype = torch.float16 if torch.cuda.is_available() else torch.float32
            processor = AutoProcessor.from_pretrained(SHOWUI_ID, min_pixels=256 * 28 * 28,
                                                       max_pixels=1344 * 28 * 28, local_files_only=True)
            model = Qwen2VLForConditionalGeneration.from_pretrained(
                SHOWUI_ID, torch_dtype=dtype, local_files_only=True,
                attn_implementation="eager",
            ).to(device).eval()
            self._showui = model, processor, torch, device
            return self._showui

    def _ground_screen(self, image: Image.Image, payload: dict[str, Any]) -> str:
        model, processor, torch, device = self._load_showui()
        system = ("Based on the screenshot, return the clickable location [x,y] for the described element. "
                  "Coordinates are relative to the screenshot and scaled from 0 to 1.")
        messages = [{"role": "user", "content": [
            {"type": "text", "text": system}, {"type": "image", "image": image},
            {"type": "text", "text": str(payload["goal"])},
        ]}]
        text = processor.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
        inputs = processor(text=[text], images=[image], padding=True, return_tensors="pt").to(device)
        with torch.inference_mode():
            generated = model.generate(**inputs, max_new_tokens=64, do_sample=False)
        trimmed = generated[:, inputs.input_ids.shape[1]:]
        raw = processor.batch_decode(trimmed, skip_special_tokens=True, clean_up_tokenization_spaces=False)[0]
        point = ast.literal_eval(raw.strip())
        index = _point_to_control(point, payload["controls"])
        if index is None:
            raise ValueError("ShowUI point did not bind to a freshly observed control")
        return json.dumps({"control_id": index, "method": "pointer", "expect_visible": "", "final_step": True})
