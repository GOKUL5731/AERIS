import base64
from io import BytesIO
import subprocess
import time
import wave

import pytest
from backend import live_voice as voice, speech_cuda as cuda


def samples(count=2400,channels=1,silent=False):
    out=BytesIO()
    with wave.open(out,"wb") as stream:
        stream.setparams((channels,2,24000,0,"NONE","NONE"))
        stream.writeframes((b"\x00\x00" if silent else b"\x21\x01")*count*channels)
    return out.getvalue()


def test_validate():
    assert cuda.validate(base64.b64encode(samples()))==samples()
    for bad in [samples(10),samples(channels=2),samples(silent=True),samples()[:-10],b"bad wav"]:
        with pytest.raises((EOFError,ValueError,wave.Error)):
            cuda.validate(base64.b64encode(bad))


def test_pressure(monkeypatch):
    monkeypatch.setattr(cuda,"enabled",lambda:True)
    monkeypatch.setattr(cuda.accel,"free_mib",lambda:650)
    instance=cuda.SpeechWorker()
    instance.warm_async()
    assert instance.starting.acquire(timeout=3)
    assert not instance.child and instance.retry_after>time.monotonic()


def test_failure_recovery(monkeypatch):
    monkeypatch.setattr(cuda,"enabled",lambda:True)
    instance=cuda.SpeechWorker()
    instance.last_check=time.monotonic()
    instance.child=object()
    closed=[]
    monkeypatch.setattr(instance,"_close",lambda failed:closed.append(failed))
    monkeypatch.setattr(instance,"_exchange",lambda *a,**kw:"bad audio")
    assert instance.audio(voice.Speech(text="Hello.")) is None
    assert closed==[True] and instance.retry_after>time.monotonic()


def test_no_wait_when_starting(monkeypatch):
    monkeypatch.setattr(cuda,"enabled",lambda:True)
    instance=cuda.SpeechWorker()
    with instance.lock:
        instance.child=object()
        assert instance.audio(voice.Speech(text="Hello.")) is None


def test_delivery(monkeypatch):
    monkeypatch.setattr(cuda.worker,"audio",lambda body:samples())
    for remote in (True,False):
        response=voice.synthesize(voice.Speech(text="Hello.",language="english"),remote)
        assert response.headers["X-Voice"]=="neural-cuda"
        assert response.body==samples()
        assert response.headers["Cache-Control"]=="no-store"
    assert "GPU" in voice.last_device


def test_cpu_override(monkeypatch):
    monkeypatch.setenv("AERIS_TTS_DEVICE","cpu")
    assert not cuda.enabled()
    assert cuda.worker.audio(voice.Speech(text="Hello.")) is None
