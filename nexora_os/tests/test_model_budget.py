import pytest
from backend import gpu_runtime as gpu, model_budget as budget, live_voice, speech_cuda, voice_acceleration


@pytest.mark.parametrize("ram,commit,short",[(4096,600,True),(400,9200,True),(4000,8000,False)])
def test_model_retention(monkeypatch,ram,commit,short):
    monkeypatch.setattr(budget,"remaining",lambda:budget.Budget(ram,commit))
    body={"model":"local"}
    assert budget.retention(body) is body
    assert body.get("keep_alive")==("30s" if short else None)


def test_worker_handoff(monkeypatch):
    calls=[]
    for name,worker in (("asr",voice_acceleration.worker),("tts",speech_cuda.worker)):
        monkeypatch.setattr(worker,"close",lambda name=name:calls.append(name))
    gpu.release_speech()
    assert calls==["asr","tts"]


@pytest.mark.parametrize("owns,commit",[(False,12000),(True,1200)])
def test_no_duplicate_or_low_memory_preload(monkeypatch,owns,commit):
    monkeypatch.setattr(budget,"remaining",lambda:budget.Budget(8192,commit))
    monkeypatch.setattr(voice_acceleration,"available",lambda:True)
    calls=[]
    monkeypatch.setattr(voice_acceleration.worker,"prepare",lambda:calls.append("asr"))
    monkeypatch.setattr(speech_cuda.worker,"warm_async",lambda:calls.append("tts"))
    monkeypatch.setattr(gpu,"local_opener",lambda:calls.append("chat"))
    gpu.warm(lambda:owns)
    assert not calls


def test_commit_pressure_with_free_physical_memory(monkeypatch):
    monkeypatch.setattr(budget,"remaining",lambda:budget.Budget(5000,700))
    monkeypatch.setattr(voice_acceleration,"available",lambda:True)
    monkeypatch.setattr(speech_cuda,"enabled",lambda:True)
    monkeypatch.setattr(live_voice,"_preloaded",set())
    live_voice.prepare_for_listening("auto")
    assert live_voice._preloaded==set()
    assert not voice_acceleration.VoiceWorker()._ensure()
    assert not speech_cuda.SpeechWorker()._ensure()

def test_cpu_cache_keeps_active_model_and_releases_idle(monkeypatch):
    from backend import live_listen as listen
    from types import SimpleNamespace
    import weakref
    class Model:
        pass
    clock=SimpleNamespace(monotonic=lambda:now)
    monkeypatch.setattr(listen,"time",clock)
    monkeypatch.setattr(listen,"_load_cpu",lambda path:Model())
    monkeypatch.setattr(budget,"remaining",lambda:budget.Budget(4000,commit))
    cache=listen.CpuModels()
    monkeypatch.setattr(cache,"_schedule",lambda:None)
    now,commit=0,8000
    active=cache.get("small")
    ref=weakref.ref(active)
    now=90
    cache.expire()
    assert cache.get("small") is active
    commit=1900
    cache.get("base")
    assert set(cache.entries)=={"base"} and ref() is active
    del active
    assert ref() is None
    now=109
    cache.expire()
    assert cache.entries
    now=110
    cache.expire()
    assert not cache.entries
