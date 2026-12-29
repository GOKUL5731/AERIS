"""Natural voice conversation loop with VAD and interruption handling."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

from ..core import DebugLogger, EventBus
from ..nlp import NLPPipeline
from .runtime import VoiceRuntime


@dataclass
class VoiceLoopConfig:
    wake_word: str = "g"
    vad_threshold: float = 120.0
    interruption_threshold: float = 150.0
    stt_seconds: float = 4.0
    stt_language: str = "en-IN"


class NaturalVoiceLoop:
    """Coordinates listen -> understand -> respond -> speak -> listen cycle."""

    def __init__(self, bus: EventBus, voice: VoiceRuntime, nlp: NLPPipeline, config: VoiceLoopConfig | None = None) -> None:
        self.bus = bus
        self.voice = voice
        self.nlp = nlp
        self.config = config or VoiceLoopConfig()
        self.log = DebugLogger("voice_loop")
        self.listening = False
        self.speaking = False
        self.interruptions = 0
        self.turns = 0
        self.log.started(vad_threshold=self.config.vad_threshold, wake_word=self.config.wake_word)
        self.bus.publish("voice.loop.started", {"wake_word": self.config.wake_word}, source="voice_loop")

    def activate(self) -> dict[str, Any]:
        self.listening = True
        self.speaking = False
        payload = {"ok": True, "state": "listening", "wake_word": self.config.wake_word}
        self.bus.publish("voice.loop.listening", payload, source="voice_loop")
        self.log.response(state="listening")
        return payload

    def step(self, *, respond_with_tts: bool = True) -> dict[str, Any]:
        """Run one listen/understand/respond/speak cycle."""
        if not self.listening:
            return {"ok": False, "error": "Voice loop is not active"}

        sample = self.voice.sample_microphone(seconds=1.0)
        rms = float(sample.get("rms", 0.0)) if sample.get("ok") else 0.0
        is_speech = sample.get("ok") and rms >= self.config.vad_threshold
        self.bus.publish("voice.vad.evaluated", {"rms": rms, "speech_detected": bool(is_speech)}, source="voice_loop")
        if not is_speech:
            return {"ok": True, "state": "listening", "speech_detected": False, "rms": rms}

        stt = self.voice.recognize_once(seconds=self.config.stt_seconds, language=self.config.stt_language)
        recognized_text = str(stt.get("recognized_text", "")).strip()
        if not stt.get("ok") or not recognized_text:
            return {
                "ok": False,
                "state": "listening",
                "speech_detected": True,
                "stt_ok": False,
                "error": stt.get("error", "No transcript produced"),
            }

        parsed = self.nlp.parse(recognized_text).to_dict()
        self.turns += 1
        self.bus.publish("voice.loop.understood", {"text": recognized_text, "intent": parsed["intent"]}, source="voice_loop")

        if respond_with_tts:
            self.speaking = True
            response_text = self._build_response_text(recognized_text, parsed)
            tts_result = self.voice.speak(response_text)
            self.speaking = False
        else:
            tts_result = {"ok": True, "skipped": True}
        self.bus.publish(
            "voice.loop.turn.completed",
            {"turn": self.turns, "recognized_text": recognized_text, "intent": parsed["intent"], "tts_ok": tts_result.get("ok", False)},
            source="voice_loop",
        )
        return {
            "ok": True,
            "state": "listening",
            "speech_detected": True,
            "recognized_text": recognized_text,
            "nlp": parsed,
            "tts": tts_result,
        }

    def on_audio_level(self, rms: float) -> dict[str, Any]:
        """Handle interruption while speaking."""
        if not self.speaking:
            return {"ok": True, "interrupted": False, "reason": "not_speaking"}
        if rms < self.config.interruption_threshold:
            return {"ok": True, "interrupted": False, "reason": "below_threshold"}
        self.speaking = False
        self.listening = True
        self.interruptions += 1
        payload = {"interrupted": True, "rms": rms, "interruptions": self.interruptions}
        self.bus.publish("voice.loop.interrupted", payload, source="voice_loop")
        self.log.running(task="interruption", rms=rms)
        return {"ok": True, **payload}

    def shutdown(self) -> dict[str, Any]:
        self.listening = False
        self.speaking = False
        payload = {"ok": True, "state": "stopped", "turns": self.turns, "interruptions": self.interruptions}
        self.bus.publish("voice.loop.stopped", payload, source="voice_loop")
        return payload

    @staticmethod
    def _build_response_text(recognized_text: str, parsed: dict[str, Any]) -> str:
        intent = parsed.get("intent", "conversation.answer")
        if intent == "voice.test":
            return "Voice system is active and listening."
        if intent == "app.open":
            app = parsed.get("entities", {}).get("app", "requested application")
            return f"Okay, opening {app}."
        if intent.startswith("vision"):
            return "I can run vision analysis on the current frame."
        return f"I heard you: {recognized_text}"


__all__ = ["NaturalVoiceLoop", "VoiceLoopConfig"]
