"""Voice diagnostics and runtime primitives.

Flow:
  mic -> STT -> event_bus -> LLM/router -> TTS -> speaker -> UI waveform
"""

from __future__ import annotations

import math
import audioop
import tempfile
import time
import wave
from pathlib import Path
from typing import Any

from ..core import DebugLogger, EventBus


class VoiceRuntime:
    """Independent voice module for active debugging."""

    def __init__(self, bus: EventBus, device_index: int | None = None) -> None:
        self.bus = bus
        self.device_index = device_index
        self.log = DebugLogger("voice")
        self.events_processed = 0
        self.log.started(device_index=device_index)
        self.bus.publish("voice.started", {"device_index": device_index}, source="voice")

    def list_microphones(self) -> dict[str, Any]:
        started = time.perf_counter()
        try:
            import speech_recognition as sr

            microphones = sr.Microphone.list_microphone_names()
            result = {
                "ok": bool(microphones),
                "microphones": [{"index": index, "name": name} for index, name in enumerate(microphones)],
                "latency_ms": self._elapsed_ms(started),
            }
            self.log.response(**result)
            self.bus.publish("voice.microphones", result, source="voice")
            return result
        except Exception as exc:
            return self._fail("voice.microphones.error", exc, started)

    def sample_microphone(self, seconds: float = 2.0) -> dict[str, Any]:
        """Record raw input briefly and report audio level without STT."""
        started = time.perf_counter()
        audio = None
        stream = None
        try:
            import pyaudio

            self.log.running(task="microphone_sample", seconds=seconds)
            audio = pyaudio.PyAudio()
            rate = 16000
            chunk = 1024
            stream = audio.open(
                format=pyaudio.paInt16,
                channels=1,
                rate=rate,
                input=True,
                input_device_index=self.device_index,
                frames_per_buffer=chunk,
            )
            frames = []
            for _ in range(max(1, int(rate / chunk * seconds))):
                frames.append(stream.read(chunk, exception_on_overflow=False))
            raw = b"".join(frames)
            level = float(audioop.rms(raw, 2)) if raw else 0.0
            result = {
                "ok": True,
                "device_index": self.device_index,
                "audio_bytes": len(raw),
                "rms": level,
                "audio_input_received": len(raw) > 0,
                "level_detected": level > 0,
                "sample_rate": rate,
                "latency_ms": self._elapsed_ms(started),
            }
            self.bus.publish("voice.audio.sampled", result, source="voice")
            self.log.response(**result)
            return result
        except Exception as exc:
            return self._fail("voice.audio.error", exc, started)
        finally:
            if stream is not None:
                stream.stop_stream()
                stream.close()
            if audio is not None:
                audio.terminate()

    def recognize_once(self, seconds: float = 5.0, language: str = "en-IN") -> dict[str, Any]:
        """Capture one utterance and report recognized_text/confidence/latency."""
        started = time.perf_counter()
        try:
            import speech_recognition as sr

            recognizer = sr.Recognizer()
            with sr.Microphone(device_index=self.device_index) as source:
                self.log.running(task="stt", language=language, seconds=seconds)
                recognizer.adjust_for_ambient_noise(source, duration=0.5)
                audio = recognizer.listen(source, timeout=seconds, phrase_time_limit=seconds)
            stt_started = time.perf_counter()
            recognized = recognizer.recognize_google(audio, language=language, show_all=True)
            alternatives = recognized.get("alternative", []) if isinstance(recognized, dict) else []
            best = alternatives[0] if alternatives else {}
            text = best.get("transcript", "") if isinstance(best, dict) else ""
            confidence = float(best.get("confidence", 0.0)) if isinstance(best, dict) else 0.0
            result = {
                "ok": bool(text),
                "recognized_text": text,
                "confidence": confidence,
                "capture_latency_ms": round((stt_started - started) * 1000, 3),
                "stt_latency_ms": self._elapsed_ms(stt_started),
                "latency_ms": self._elapsed_ms(started),
                "alternatives": alternatives[:3],
            }
            self.events_processed += 1
            self.bus.publish("voice.stt.result", result, source="voice")
            self.log.response(**result)
            return result
        except Exception as exc:
            result = {
                "ok": False,
                "recognized_text": "",
                "confidence": 0.0,
                "error": str(exc) or exc.__class__.__name__,
                "error_type": exc.__class__.__name__,
                "latency_ms": self._elapsed_ms(started),
            }
            self.bus.publish("voice.stt.error", result, source="voice")
            self.log.error(result["error"], error_type=result["error_type"])
            return result

    def speak(self, text: str) -> dict[str, Any]:
        """Test TTS and playback independently from full Jarvis."""
        started = time.perf_counter()
        self.log.running(task="tts", text=text[:120])
        self.bus.publish("voice.tts.started", {"text": text}, source="voice")
        backends = [self._speak_pyttsx3, self._speak_powershell]
        errors: list[str] = []
        for backend in backends:
            try:
                result = backend(text)
                if result.get("ok"):
                    result["latency_ms"] = self._elapsed_ms(started)
                    self.events_processed += 1
                    self.bus.publish("voice.tts.finished", result, source="voice")
                    self.log.response(**result)
                    return result
                errors.append(result.get("error", "unknown TTS failure"))
            except Exception as exc:
                errors.append(str(exc))
        result = {"ok": False, "errors": errors, "latency_ms": self._elapsed_ms(started)}
        self.bus.publish("voice.tts.error", result, source="voice")
        self.log.error("; ".join(errors), task="tts")
        return result

    def health(self) -> dict[str, Any]:
        return {
            "module": "voice",
            "alive": True,
            "latency": 0,
            "memory": 0,
            "events_processed": self.events_processed,
        }

    def _speak_pyttsx3(self, text: str) -> dict[str, Any]:
        try:
            import pyttsx3

            engine = pyttsx3.init()
            engine.setProperty("rate", 165)
            engine.say(text)
            engine.runAndWait()
            return {"ok": True, "backend": "pyttsx3"}
        except Exception as exc:
            return {"ok": False, "backend": "pyttsx3", "error": str(exc)}

    def _speak_powershell(self, text: str) -> dict[str, Any]:
        try:
            import subprocess

            script = (
                "Add-Type -AssemblyName System.Speech; "
                "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                "$s.Rate = 0; "
                f"$s.Speak({text!r});"
            )
            completed = subprocess.run(
                ["powershell", "-NoProfile", "-Command", script],
                capture_output=True,
                text=True,
                timeout=30,
            )
            return {
                "ok": completed.returncode == 0,
                "backend": "powershell_system_speech",
                "error": completed.stderr.strip(),
            }
        except Exception as exc:
            return {"ok": False, "backend": "powershell_system_speech", "error": str(exc)}

    def _fail(self, topic: str, exc: Exception, started: float) -> dict[str, Any]:
        result = {
            "ok": False,
            "error": str(exc) or exc.__class__.__name__,
            "error_type": exc.__class__.__name__,
            "latency_ms": self._elapsed_ms(started),
        }
        self.bus.publish(topic, result, source="voice")
        self.log.error(exc)
        return result

    @staticmethod
    def _elapsed_ms(started: float) -> float:
        return round((time.perf_counter() - started) * 1000, 3)

    @staticmethod
    def _wav_rms(wav_bytes: bytes) -> float:
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as handle:
            handle.write(wav_bytes)
            tmp = Path(handle.name)
        try:
            with wave.open(str(tmp), "rb") as wav:
                frames = wav.readframes(wav.getnframes())
                width = wav.getsampwidth()
                if width != 2 or not frames:
                    return 0.0
                samples = [int.from_bytes(frames[i : i + 2], "little", signed=True) for i in range(0, len(frames), 2)]
                return round(math.sqrt(sum(sample * sample for sample in samples) / max(1, len(samples))), 3)
        finally:
            tmp.unlink(missing_ok=True)


__all__ = ["VoiceRuntime"]
