"""Tests for natural voice loop (VAD + interruption)."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def assert_true(value, message: str) -> None:
    if not value:
        raise AssertionError(message)


class StubVoiceRuntime:
    def __init__(self, rms: float, text: str = "open chrome") -> None:
        self.rms = rms
        self.text = text
        self.spoken: list[str] = []

    def sample_microphone(self, seconds: float = 1.0):  # noqa: ARG002
        return {"ok": True, "rms": self.rms}

    def recognize_once(self, seconds: float = 4.0, language: str = "en-IN"):  # noqa: ARG002
        return {"ok": True, "recognized_text": self.text, "confidence": 0.8}

    def speak(self, text: str):
        self.spoken.append(text)
        return {"ok": True, "backend": "stub"}


def test_voice_loop_turn_and_response() -> None:
    from backend.core import EventBus
    from backend.nlp import NLPPipeline
    from backend.voice.loop import NaturalVoiceLoop, VoiceLoopConfig

    bus = EventBus()
    nlp = NLPPipeline(bus)
    voice = StubVoiceRuntime(rms=180.0, text="chrome open pannu")
    loop = NaturalVoiceLoop(bus, voice, nlp, VoiceLoopConfig(vad_threshold=100.0))
    loop.activate()
    result = loop.step()
    stop = loop.shutdown()
    assert_true(result["ok"], "voice loop step should succeed when VAD and STT succeed")
    assert_true(result["speech_detected"], "speech must be detected above threshold")
    assert_true(result["nlp"]["intent"] == "app.open", "NLP intent should be app.open for command")
    assert_true(bool(voice.spoken), "loop should call TTS response")
    assert_true(stop["turns"] == 1, "one successful cycle should increment turns")


def test_voice_loop_interruption_path() -> None:
    from backend.core import EventBus
    from backend.nlp import NLPPipeline
    from backend.voice.loop import NaturalVoiceLoop, VoiceLoopConfig

    bus = EventBus()
    nlp = NLPPipeline(bus)
    voice = StubVoiceRuntime(rms=0.0)
    loop = NaturalVoiceLoop(bus, voice, nlp, VoiceLoopConfig(interruption_threshold=120.0))
    loop.activate()
    loop.speaking = True
    interrupted = loop.on_audio_level(160.0)
    stop = loop.shutdown()
    assert_true(interrupted["interrupted"], "audio above interruption threshold should interrupt speech")
    assert_true(stop["interruptions"] == 1, "interruption count should be tracked")


def main() -> None:
    tests = [test_voice_loop_turn_and_response, test_voice_loop_interruption_path]
    passed = 0
    for test in tests:
        test()
        passed += 1
        print(f"PASS {test.__name__}", flush=True)
    print(f"\nVoice loop tests: {passed}/{len(tests)} passed", flush=True)


if __name__ == "__main__":
    main()
