"""Local speech-to-intent checks. No microphone, user recordings or application launches."""
import asyncio
import base64
import sqlite3
import tempfile
import io
from pathlib import Path
import re
import sys
from types import SimpleNamespace
from unittest.mock import patch
import wave

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend import live_language, live_listen, live_skills, live_voice, mobile_voice


def samples(line, language):
    request = SimpleNamespace(text=line, person="man", mood="warm", language=language)
    wav, _ = live_voice.render(request, False)
    with wave.open(io.BytesIO(wav)) as stream:
        data = np.frombuffer(stream.readframes(stream.getnframes()), "<i2").astype("float32") / 32768
        audio = np.interp(np.arange(0, len(data), stream.getframerate()/16000),
                          np.arange(len(data)), data).astype("float32")
    return np.pad(audio, (4000, 6400))


class Stream:
    def __init__(self, audio):
        self.data = np.pad(audio, (0, 160000))
        self.pos = 0

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def read(self, size):
        self.pos += size
        return self.data[self.pos-size:self.pos, None], False

def check_task():
    import sounddevice
    from backend import presence

    class Request:
        async def is_disconnected(self):
            return False

    with tempfile.TemporaryDirectory() as tmp, patch.object(live_skills,"DB",Path(tmp)/"case.db"), \
            patch.object(presence,"DATA",Path(tmp)), patch.object(presence,"confirm",side_effect=AssertionError):
        routes = presence.routes().routes
        listen = next(r.endpoint for r in routes if r.path.endswith("/listen"))
        turn = next(r.endpoint for r in routes if r.path.endswith("/turn"))
        for sentence, kind in [("Mira, create a task to buy bread.", "task"), ("Kai, show my tasks.", "list tasks")]:
            with patch.object(sounddevice, "InputStream", return_value=Stream(samples(sentence,"english"))):
                words = asyncio.run(listen(Request(), "live", "english"))["text"]
            print("Captured",words,flush=True)
            match = re.fullmatch(r"(?:Mira|Meera|Kai)[,.!?\s]+(.+)", words, re.I)
            assert match, words
            command = match[1]
            steps = live_skills.plan(command)
            assert len(steps)==1 and steps[0].kind==kind,steps
            result = turn(presence.Conversation(text=command, conversation_only=True))
            if kind=="task":
                assert "Saved task" in result["reply"],result
            else:
                assert "buy bread" in result["reply"].lower(),result
        with sqlite3.connect(live_skills.DB) as db:
            assert db.execute("SELECT lower(rtrim(body,'.')) FROM items WHERE kind='task'").fetchall()==[("buy bread",)]
        db.close()
        if "--noise" in sys.argv:
            line = samples("Mira, create a task to buy bread.", "english")
            for level, noise, hum in [(.1,.002,.08),(.025,0,0),(1,.015,.04)]:
                x = np.pad(line * level, (int(9.55*16000), 3*16000))
                x += np.random.default_rng(123).normal(size=len(x))*noise
                x += hum*np.sin(2*np.pi*50*np.arange(len(x))/16000)
                with patch.object(sounddevice, "InputStream", return_value=Stream(x)):
                    words = asyncio.run(listen(Request(), "live", "english"))["text"]
                assert re.fullmatch(r"M(?:i|ee)ra[, ]+create a task to buy bread[.!]?",words,re.I), words
                print("PASS late speech",level,"noise",noise,"hum",hum,words,flush=True)
    print("PASS English listen, wake, save and recall with isolated Windows storage")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    check_task()
    if "--task" in sys.argv:
        return
    cases = [
        ("Hello, how are you?", "auto", None),
        ("Kai, open Calculator.", "auto", "Open calculator"),
        ("Mira, review my last repair.", "english", "Review my last repair"),
        ("Kai, test my previous project.", "auto", "Test my previous project"),
        ("மீரா, குரோம் ஓபன் பண்ணு", "tanglish", "Open chrome"),
        ("மீரா, லாஸ்ட் ப்ராஜெக்ட் டெஸ்ட் பண்ணு", "tanglish", "Test my previous project"),
        ("மீரா, கடைசி திருத்தத்தைக் காட்டு", "tanglish", "Review last repair"),
        ("காய், கால்குலேட்டர் திறக்கவும்", "tanglish", "Open calculator"),
    ]
    failures = []
    rng = np.random.default_rng(42)
    for line, language, expected in cases:
        if language=="tanglish":
            with patch.object(np.random, "default_rng", return_value=rng):
                audio = samples(line, language)
            raw = (audio * 32768).clip(-32768,32767).astype("<i2").tobytes()
            words = mobile_voice.recognize(dict(pcm=base64.b64encode(raw).decode(), language=language))
        else:
            audio = samples(line, language)
            words = live_listen.transcribe(audio, language)
        wake = re.fullmatch(r"(Mira|Meera|Kai|மீரா|காய்)[,.!?\s]+(.+)", words, re.I)
        intent = live_language.normalize_command(wake[2]) if wake else ""
        matched = not wake if not expected else bool(intent and live_skills.plan(expected)
                                                     and live_skills.plan(intent)==live_skills.plan(expected))
        print("PASS" if matched else "MISS", line, "->", words, "->", intent, flush=True)
        if not matched:
            failures.append(line)
    if failures:
        raise AssertionError(f"{len(failures)} speech cases missed")


if __name__=="__main__":
    main()
