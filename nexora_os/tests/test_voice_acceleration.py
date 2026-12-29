import subprocess
import sys
import time
from types import SimpleNamespace

import numpy as np
import pytest

from backend import voice_acceleration as accel, live_listen

@pytest.mark.parametrize("confidence,expected",[(-1.1,""),(-0.1,"do not open mail")])
def test_preserve_negation(confidence,expected):
    segments=[SimpleNamespace(text=t,no_speech_prob=.1,avg_logprob=p)
              for t,p in [("do not",confidence),("open mail",-.1)]]
    model=SimpleNamespace(transcribe=lambda *a,**kw:(iter(segments),SimpleNamespace(language="en")))
    assert live_listen.decode([], "english",False,lambda:model)==expected

# Test the actual binary pipe, subprocess lifetime and failure recovery without
# requiring a GPU, microphone, or transcription model on the test machine.
CHILD = """
import sys,struct,json
while header:=sys.stdin.buffer.read(6):
    count,language,short=struct.unpack('<IB?',header)
    pcm=sys.stdin.buffer.read(count*4)
    assert count==32000 and pcm[:4]==struct.pack('<f',0.5)
    print(json.dumps(str(language)+'-'+str(short)),flush=True)
"""


@pytest.fixture
def worker(monkeypatch):
    from backend import model_budget
    monkeypatch.setattr(model_budget,"remaining",lambda:model_budget.Budget(8000,16000))
    instance=accel.VoiceWorker()
    monkeypatch.setattr(accel,"available",lambda:True)
    monkeypatch.setattr(subprocess,"CREATE_NO_WINDOW",0,raising=False)
    yield instance
    instance.close()


def replace_child(monkeypatch, script):
    spawn=subprocess.Popen
    def child(args,**kwargs):
        return spawn([sys.executable,"-I","-u","-c",script],**kwargs)
    monkeypatch.setattr(subprocess,"Popen",child)


def test_pipe_reuse_and_expiration(worker, monkeypatch):
    replace_child(monkeypatch,CHILD)
    monkeypatch.setattr(accel,"IDLE_SECONDS",.35)
    audio=np.full(32000,.5)
    assert worker.decode(audio,"english",False)=="1-False"
    child=worker.child
    assert worker.decode(audio,"tanglish",True)=="2-True"
    assert worker.child is child
    assert child.wait(timeout=4)==0
    assert worker.child is None


def test_invalid_response_cannot_become_command(worker,monkeypatch):
    replace_child(monkeypatch,"print('open chrome',flush=True)")
    assert worker.decode(np.zeros(32000),"auto",False) is None
    assert worker.child is None and worker.retry_after>time.monotonic()


def test_pressure_falls_back_without_spawning(worker,monkeypatch):
    monkeypatch.setattr(accel,"worker",worker)
    monkeypatch.setattr(accel,"available",lambda:False)
    monkeypatch.setattr(live_listen,"decode",lambda a,l,s,m:"cpu" if m is live_listen.recognizer else "wrong")
    assert live_listen.transcribe(np.zeros(16000))=="cpu"
    assert worker.child is None


def test_silence_is_not_decoded_twice(monkeypatch):
    monkeypatch.setattr(accel,"worker",SimpleNamespace(decode=lambda *_:""))
    monkeypatch.setattr(live_listen,"decode",lambda *_:pytest.fail("unexpected retry"))
    assert live_listen.transcribe(np.zeros(16000))==""


def test_gpu_memory_margin(monkeypatch,tmp_path):
    from pathlib import Path
    if sys.platform!="win32":
        pytest.skip("Windows GPU runtime")
    monkeypatch.setattr(sys,"prefix",str(tmp_path))
    lib=tmp_path/"Lib/site-packages/torch/lib"
    lib.mkdir(parents=True)
    for name in ("cudnn64_9.dll","cublas64_12.dll"):
        (lib/name).touch()
    monkeypatch.delenv("AERIS_ASR_DEVICE",raising=False)
    monkeypatch.setattr(accel,"free_mib",lambda:1314)
    assert accel.available()
    monkeypatch.setattr(accel,"free_mib",lambda:900)
    assert not accel.available()
    monkeypatch.setattr(accel,"free_mib",lambda:5000)
    monkeypatch.setenv("AERIS_ASR_DEVICE","cpu")
    assert not accel.available()


def test_device_reporting():
    from backend import gpu_runtime as gpu
    for size,vram,expected in [(100,100,"GPU"),(100,45,"GPU 45% + CPU"),(100,0,"CPU"),(0,0,"unknown")]:
        assert gpu.placement(dict(size=size,size_vram=vram))[0]==expected
    assert gpu.matches("Are you using my GPU?")
    assert not gpu.matches("Check GPU usage then launch Chrome")


def test_warm_local_only(monkeypatch):
    from backend import gpu_runtime as gpu, presence, speech_cuda
    monkeypatch.setattr(gpu.model_budget,"remaining",lambda:gpu.model_budget.Budget(8000,16000))
    monkeypatch.setattr(speech_cuda.worker,"warm_async",lambda:None)
    from io import BytesIO
    import json
    requests=[]
    class Client:
        def open(self,request,timeout):
            requests.append(request)
            return BytesIO(b"{}")
    monkeypatch.setattr(gpu,"local_opener",Client)
    monkeypatch.setattr(accel,"available",lambda:True)
    monkeypatch.setattr(accel.worker,"prepare",lambda:None)
    monkeypatch.setattr(gpu,"running",lambda opener:[])
    monkeypatch.setattr(presence,"local_models",lambda *a:[dict(name="test",size=3200000000)])
    monkeypatch.setattr(presence,"local_candidates",lambda *a,**k:["test"])
    monkeypatch.setattr(accel,"free_mib",lambda:1800)
    gpu.warm()
    assert not requests
    monkeypatch.setattr(accel,"free_mib",lambda:5200)
    gpu.warm()
    assert len(requests)==1 and requests[0].full_url=="http://127.0.0.1:11434/api/generate"
    assert json.loads(requests[0].data)==dict(model="test",keep_alive="5m",stream=False,options=dict(num_ctx=8192))
    monkeypatch.setattr(gpu,"running",lambda opener:[{"name":"busy"}])
    gpu.warm()
    assert len(requests)==1
