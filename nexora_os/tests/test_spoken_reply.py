from pathlib import Path
import sys
import io
import wave

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend import spoken_reply as speech, live_voice, presence, tamil_voice


def test_display_keeps_whole_path_and_speech_omits_symbols():
    msg = r"Verified file contents. C:\Users\Alex\test-folder\abc.txt"
    result = {"kind": "system", "reply": msg}
    plan = speech.delivery(presence.Conversation(text="Create file abc.txt"), result)
    assert result["reply"] == msg
    assert "project" in plan[0]["text"].lower()
    cleaned = speech.clean(r"3/5 checks - data-set + A/B \ # * https://example.org/a/b saved.")
    assert "3 out of 5" in cleaned and "example" not in cleaned
    assert not set(cleaned).intersection("/\\-*#+")
    assert (
        speech.clean("before " + chr(96) * 3 + "print('secret')" + chr(96) * 3 + " after")
        == "before Code is on screen. after"
    )
    assert not speech.delivery(presence.Conversation(text="read screen"), dict(result, silent=True))


def test_context_changes_mood_and_respects_failure():
    def plan(prompt, reply):
        return speech.delivery(presence.Conversation(text=prompt), {"kind": "chat", "reply": reply})

    assert plan("I feel overwhelmed", "I am here!")[0]["mood"] == "calm"
    assert plan("I got the job", "You did it.")[0]["mood"] == "bright"
    assert plan("Great news", "Sorry, something failed.")[0]["mood"] == "calm"
    assert [part["mood"] for part in plan("Hi", "Hello! How are you?")] == ["bright", "warm"]


def test_tanglish_turns_and_follow_up():
    turn = presence.routes().routes[0].endpoint
    first = turn(presence.Conversation(text="Enakku nalaiku exam, onnum padikala", language="tanglish"))
    assert "subject" in first["reply"]
    second = turn(
        presence.Conversation(
            text="Maths", language="tanglish", history=[{"role": "assistant", "content": first["reply"]}]
        )
    )
    assert "maths" in second["reply"].lower() and "topic" in second["reply"]
    greet = turn(presence.Conversation(text="Vanakkam", person="woman"))
    assert all(part["language"] == "tanglish" for part in greet["delivery"])
    assert "Mira" in greet["reply"]


@pytest.mark.skipif(
    not (tamil_voice.ROOT / "onnx/vocoder.onnx").exists(), reason="Tamil voice files not installed"
)
def test_local_tamil_waveforms():
    assert tamil_voice.tamil_script("Naan Mira.") == "நான் மீரா."
    waves = []
    for person, mood in [("man", "calm"), ("woman", "bright")]:
        data, kind = live_voice.render(
            live_voice.Speech(text="Vanakkam! Eppadi irukka?", person=person, mood=mood)
        )
        with wave.open(io.BytesIO(data)) as reader:
            assert kind == "tamil-neural" and reader.getframerate() == 24000
            assert 12000 < reader.getnframes() < 240000
            waves.append(reader.readframes(reader.getnframes()))
    assert waves[0] != waves[1] and all(any(waveform) for waveform in waves)

def test_clause_prefetch_preserves_reply():
    sentence = ("The first part of your report is ready, "
                "and I can help you review the remaining numbers before lunch.")
    def parts(text):
        return speech.delivery(presence.Conversation(text="Hello"), {"reply":text,"kind":"chat"})
    clips = parts(sentence)
    assert len(clips)==2 and clips[0]["text"].endswith(",")
    assert " ".join(c["text"] for c in clips)==sentence
    assert clips[0]["mood"]==clips[1]["mood"]
    full=sentence + " One. Two. Three. Four. Five. Six."
    assert " ".join(c["text"] for c in parts(full))==full


def test_cpu_voice_rolls_back_on_failure(tmp_path,monkeypatch):
    import kokoro_onnx,onnxruntime
    monkeypatch.setattr(live_voice,"MODELS",tmp_path)
    monkeypatch.delenv("ONNX_PROVIDER",raising=False)
    original=tmp_path/"kokoro-v1.0.int8.onnx"
    original.touch()
    fast=tmp_path/"kokoro-v1.0.cpu.onnx"
    fast.touch()
    calls=[]
    def invalid(path,*a,**kw):
        calls.append(path)
        raise RuntimeError("invalid optional graph")
    monkeypatch.setattr(onnxruntime,"InferenceSession",invalid)
    monkeypatch.setattr(kokoro_onnx,"Kokoro",lambda path,voices:path)
    assert live_voice.engine.__wrapped__()==str(original)
    assert calls==[str(fast)]
    monkeypatch.setenv("ONNX_PROVIDER","CPUExecutionProvider")
    assert live_voice.engine.__wrapped__()==str(original)
    assert len(calls)==1


def test_desktop_voice_memory_guard(monkeypatch):
    import psutil
    from types import SimpleNamespace
    calls=[]
    monkeypatch.setattr(live_voice,"prepare_for_listening",calls.append)
    for gb in (1,3):
        monkeypatch.setattr(psutil,"virtual_memory",lambda:SimpleNamespace(available=gb*1024**3))
        live_voice.prepare_desktop_voice()
    assert calls==["auto"]


def test_prepare_voice_once_per_language(monkeypatch):
    import threading
    from backend import model_budget
    monkeypatch.setattr(model_budget,"room",lambda *args:True)
    ready = [threading.Event(),threading.Event()]
    calls = []
    monkeypatch.setattr(live_voice, "_preloaded", set())
    monkeypatch.setattr(live_voice, "engine", lambda: (calls.append("en"),ready[0].set()))
    monkeypatch.setattr(tamil_voice, "sessions", lambda: (calls.append("ta"),ready[1].set()))
    for language in ("auto","english","tanglish","tanglish"):
        live_voice.prepare_for_listening(language)
    assert all(event.wait(3) for event in ready)
    with live_voice.LOCK:
        assert sorted(calls)==["en","ta"]


def test_preload_after_low_memory_and_failed_start(monkeypatch):
    from backend import model_budget
    from types import SimpleNamespace
    calls=[]
    def load():
        calls.append("en")
        if len(calls)==1:
            raise OSError("model temporarily unavailable")
    monkeypatch.setattr(live_voice,"_preloaded",set())
    monkeypatch.setattr(live_voice,"engine",load)
    monkeypatch.setattr(live_voice,"threading",SimpleNamespace(Thread=lambda target,**kw:SimpleNamespace(start=target)))
    monkeypatch.setattr(model_budget,"room",lambda *args:False)
    live_voice.prepare_for_listening("auto")
    assert not calls and not live_voice._preloaded
    monkeypatch.setattr(model_budget,"room",lambda *args:True)
    live_voice.prepare_for_listening("auto")
    assert calls==["en"] and not live_voice._preloaded
    live_voice.prepare_for_listening("english")
    live_voice.prepare_for_listening("auto")
    assert calls==["en","en"] and live_voice._preloaded=={"english"}
