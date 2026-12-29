"""Check local recognition with synthetic audio. Never opens a microphone."""
import io
from pathlib import Path
import sys
from types import SimpleNamespace
import time
import wave

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend import live_listen
from backend.live_voice import render
from backend.live_listen import interruption_result, transcribe
from backend.speech_gate import BLOCK, SpeechGate


def check():
    for line, expected in [
        ("Mira, stop.", "stop_speech"),
        ("Kai, pause.", "pause_speech"),
        ("Mira, stop talking.", "stop_speech"),
        ("Kai, stop speaking.", "stop_speech"),
        ("Mira, stop listening.", "end_talk"),
        ("I can open Chrome for you.", ""),
        ("Mira, what is a profile?", "question"),
        ("Kai, open Chrome.", "command"),
        ("Aeris, open Calculator and add five plus ten.", "command"),
        ("Kai, don't pause.", ""),
        ("Mira, pause the movie.", ""),
    ]:
        body = SimpleNamespace(text=line, person="man", mood="warm", language="english")
        data, _ = render(body, False)
        with wave.open(io.BytesIO(data)) as wav:
            samples = np.frombuffer(wav.readframes(wav.getnframes()), "<i2").astype("float32") / 32768
            audio = np.interp(np.arange(0, len(samples), wav.getframerate()/16000),
                              np.arange(len(samples)), samples).astype("float32")
        started = time.monotonic()
        gate = SpeechGate(short=True)
        stream = np.pad(audio, (4000, 16000))
        for pos in range(0, len(stream)-BLOCK+1, BLOCK):
            if gate.feed(stream[pos:pos+BLOCK]):
                break
        captured = gate.result()
        assert len(captured), line
        before_decode=time.monotonic()
        words = transcribe(captured, "auto", True)
        decoded=time.monotonic()-before_decode
        action = interruption_result(words,commands=True)["action"]
        print(line, ascii(words), action, live_listen.last_device,
              f"{decoded:.2f}s recognition, {time.monotonic()-started:.2f}s with gate", flush=True)
        assert action == expected


if __name__ == "__main__":
    check()
