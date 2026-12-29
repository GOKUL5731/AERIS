"""Offline neural speech with optional human recordings for exact phrases."""

import io
import json
import re
import threading
import wave
from functools import lru_cache
from pathlib import Path
from typing import Literal

from fastapi import HTTPException, Response
from pydantic import BaseModel, Field

MODELS = Path(__file__).resolve().parents[1] / "models/speech"
LOCK = threading.Lock()


class Speech(BaseModel):
    text: str = Field(min_length=1, max_length=420)
    person: Literal["man", "woman"] = "man"
    language: Literal["auto", "english", "tanglish"] = "auto"
    mood: Literal["warm", "calm", "bright", "focused"] = "warm"


@lru_cache(maxsize=1)
def engine():
    from kokoro_onnx import Kokoro

    import logging
    import os
    import onnxruntime as ort

    original = MODELS / "kokoro-v1.0.int8.onnx"
    fast = MODELS / "kokoro-v1.0.cpu.onnx"
    voices = str(MODELS / "voices-v1.0.bin")
    if fast.is_file() and fast.stat().st_mtime_ns >= original.stat().st_mtime_ns and not os.getenv("ONNX_PROVIDER"):
        try:
            options = ort.SessionOptions()
            options.intra_op_num_threads = min(6, os.cpu_count() or 1)
            session = ort.InferenceSession(str(fast), options, providers=["CPUExecutionProvider"])
            return Kokoro.from_session(session, voices)
        except Exception:
            # Older runtime or incomplete optional model. Keep the shipped voice available.
            logging.getLogger(__name__).warning("Optimized voice unavailable. Loading the original Kokoro model.")
    return Kokoro(str(original), voices)


_preload_guard = threading.Lock()
_preloaded = set()


def prepare_desktop_voice():
    """Preload the default voice after startup when there is memory to spare."""
    try:
        import psutil
        if psutil.virtual_memory().available >= 2 * 1024**3:
            prepare_for_listening("auto")
    except (ImportError, OSError, RuntimeError):
        # Voice can still initialize on demand.
        return


def prepare_for_listening(language):
    """Overlap the first model load with capture or transcription."""
    from backend import model_budget
    if not model_budget.room(2048,768):
        return
    selected = "tamil" if language == "tanglish" else "english"
    with _preload_guard:
        if selected in _preloaded:
            return
        _preloaded.add(selected)

    def prepare():
        # Share synthesis ownership so two concurrent first turns cannot
        # allocate two copies of the same engine.
        try:
            with LOCK:
                if selected == "tamil":
                    from backend.tamil_voice import sessions
                    sessions()
                else:
                    engine()
        except Exception:
            # A failed load must not suppress the next listening session's retry.
            with _preload_guard:
                _preloaded.discard(selected)
            import logging
            logging.getLogger(__name__).warning("Voice warmup failed for %s", selected)

    try:
        threading.Thread(target=prepare, daemon=True, name="aeris-voice-load").start()
    except RuntimeError:
        with _preload_guard:
            _preloaded.discard(selected)
        raise


def prosody(audio, rate, mood, question):
    """A gentle pitch contour with a soft onset and separate question cadence."""
    import numpy as np

    data = np.asarray(audio, dtype=np.float32).reshape(-1)
    if not np.isfinite(data).all() or len(data) < 128 or np.max(np.abs(data)) < 1e-5:
        raise ValueError("No speech")
    ends = np.flatnonzero(np.abs(data) > 0.009 * np.max(np.abs(data)))
    data = data[max(0, ends[0] - int(0.06 * rate)) : ends[-1] + int(0.11 * rate)]
    curve, volume, pause = {
        "warm": ([0.99, 1.018, 1.0, 0.984], 0.115, 0.15),
        "calm": ([0.99, 0.995, 0.985, 0.972], 0.095, 0.27),
        "bright": ([1.01, 1.047, 1.014, 1.027], 0.128, 0.12),
        "focused": ([1.0, 1.008, 1.0, 0.985], 0.11, 0.19),
    }[mood]
    if question:
        curve[-1] = 1.058
        pause += 0.065
    pos = np.arange(len(data))
    speed = np.interp(pos / (len(data) - 1), [0, 0.29, 0.78, 1], curve)
    positions = np.cumsum(speed) - speed[0]
    data = np.interp(positions[positions < len(data)], pos, data)
    data *= min(volume / max(np.sqrt(np.mean(data * data)), 1e-5), 0.94 / np.max(np.abs(data)))
    fade = min(int(rate * 0.008), len(data) // 2)
    data[:fade] *= np.linspace(0, 1, fade)
    data[-fade:] *= np.linspace(1, 0, fade)
    return np.pad(data, (0, int(rate * pause)))


def render(body, allow_recordings=True, *, accelerate=False):
    import numpy as np

    directory = MODELS / "recordings" / body.person
    mapping = directory / "phrases.json"
    if allow_recordings and mapping.is_file():
        clip = json.loads(mapping.read_text(encoding="utf-8-sig")).get(body.text.strip())
        if clip and re.fullmatch(r"[\w-]+\.wav", clip) and (directory / clip).is_file():
            return (directory / clip).read_bytes(), "recorded"
    from backend.spoken_reply import clean, is_tamil, TAMIL_SCRIPT

    text = clean(body.text)
    if not text:
        raise ValueError("No speakable text")
    speed, mix = {
        "warm": (0.99, 0.22),
        "bright": (1.055, 0.49),
        "focused": (1.01, 0.12),
        "calm": (0.915, 0.32),
    }[body.mood]
    tamil = (
        body.language == "tanglish" or TAMIL_SCRIPT.search(text) or body.language == "auto" and is_tamil(text)
    )
    if tamil:
        from backend.tamil_voice import synth

        audio, rate = synth(text, body.person, speed)
        kind = "tamil-neural"
    else:
        if accelerate and len(text)<=195:
            from backend.speech_cuda import worker
            accelerated=worker.audio(body)
            if accelerated is not None:
                return accelerated,"neural-cuda"
        model = engine()
        secondary = "af_bella" if body.mood == "bright" else "af_sarah"
        base = "af_heart"
        if body.person == "man":
            base = "am_michael"
            secondary = "am_puck" if body.mood == "bright" else "am_onyx"
        voice = (1 - mix) * model.get_voice_style(base) + mix * model.get_voice_style(secondary)
        audio, rate = model.create(text, voice=voice, speed=speed, lang="en-us")
        kind = "neural"
    audio = prosody(audio, rate, body.mood, text.endswith("?"))
    output = io.BytesIO()
    with wave.open(output, "wb") as wav:
        wav.setparams((1, 2, rate, 0, "NONE", "NONE"))
        wav.writeframes((np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes())
    return output.getvalue(), kind


last_device=""


def synthesize(body, remote):
    global last_device
    if not LOCK.acquire(timeout=8):
        raise HTTPException(429, "Voice busy.")
    try:
        data, kind = render(body, not remote, accelerate=True)
        last_device={"recorded":"Recording","neural-cuda":"NVIDIA GPU + CPU"}.get(kind,"CPU")
        return Response(data, media_type="audio/wav", headers={"Cache-Control": "no-store", "X-Voice": kind})
    except (ImportError, OSError, ValueError, RuntimeError, KeyError) as exc:
        raise HTTPException(503, "Local voice unavailable. Check the speech files.") from exc
    finally:
        LOCK.release()
