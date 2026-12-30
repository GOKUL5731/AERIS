from types import SimpleNamespace
import pytest
from backend import mic_input as mic


def test_headset_advertised_before_portaudio_refresh(monkeypatch):
    name="Headset (Wireless Buds Hands-Free AG Audio)"
    route=(name,(name,),"default")
    clock=[0]
    calls=[]
    devices=[]
    sd=SimpleNamespace(query_hostapis=lambda:[{"name":"MME"}],
        query_devices=lambda:devices,PortAudioError=OSError,
        check_input_settings=lambda **kw:calls.append(kw["device"]),
        _terminate=lambda:calls.append("closed"),_initialize=lambda:calls.append("updated"))
    monkeypatch.setattr(mic.time,"monotonic",lambda:clock[0])
    monkeypatch.setattr(mic,"_previous",route)
    monkeypatch.setattr(mic,"_failed",{})
    monkeypatch.setattr(mic,"_missing",{},raising=False)
    assert mic.choose(sd,route,16000) is None
    assert not mic.retry_due(route)
    clock[0]=15
    assert mic.retry_due(route)
    assert mic.choose(sd,route,16000) is None
    assert calls==["closed","updated"]
    clock[0]=30
    assert not mic.retry_due(route)
    clock[0]=45
    devices.append({"name":name[:31],"hostapi":0,"max_input_channels":1})
    assert mic.retry_due(route)
    assert mic.choose(sd,route,16000)==0
    assert calls==["closed","updated","closed","updated",0]
    assert not mic.retry_due(route) and not mic._missing


@pytest.mark.parametrize("output,inputs,expected", [
    ("Headphones (Powerbeats Fit)", ["Microphone Array (Intel)", "Headset (Powerbeats Fit)"], "Headset (Powerbeats Fit)"),
    ("Headphones (Buds)", ["Headset (Buds Hands-Free AG Audio)"], "Headset (Buds Hands-Free AG Audio)"),
    ("Headphones (Buds)", ["Headset (Buds Pro)"], None),
    ("Headphones (Buds)", ["Headset (Buds)", "Microphone (Buds)"], None),
    ("Speakers (Buds)", ["Headset (Buds)"], None),
    ("Headphones (Virtual Cable)", ["Microphone (Virtual Cable)"], None),
])
def test_matching(output, inputs, expected):
    assert mic.headset(output, inputs) == expected


def test_reconnect_and_busy_fallback(monkeypatch):
    from contextlib import nullcontext
    calls = []
    now = [0]
    monkeypatch.setattr(mic,"time",SimpleNamespace(monotonic=lambda:now[0]))
    name = "Headset (Buds)"
    def start(device, **opts):
        calls.append(device)
        if device is not None and now[0] < 15:
            raise OSError()
        return nullcontext("fallback" if device is None else "headset")
    sd = SimpleNamespace(InputStream=start, PortAudioError=OSError,
        query_hostapis=lambda: [{"name":"MME"}],
        query_devices=lambda: [{"name":name,"hostapi":0,"max_input_channels":1}],
        check_input_settings=lambda **opts: None,
        _terminate=lambda:calls.append("close"), _initialize=lambda:calls.append("refresh"))
    monkeypatch.setattr(mic,"_previous",(None,(),"default"))
    monkeypatch.setattr(mic,"_failed",{})
    monkeypatch.setattr(mic,"_reported",None)
    for _ in range(2):
        with mic.microphone(sd,(name,(name,),"default"),16000,1536) as stream:
            assert stream == "fallback"
    assert calls == ["close","refresh",0,None,None]
    route=(name,(name,),"default")
    now[0]=14.99
    assert not mic.retry_due(route)
    now[0]=15
    assert mic.retry_due(route)
    with mic.microphone(sd,route,16000,1536) as stream:
        assert stream=="headset"
    assert not mic.retry_due(route)
    assert calls[-1]==0


@pytest.mark.parametrize("headset",[True,False])
def test_failed_stream_is_closed_before_fallback(monkeypatch,headset):
    events=[]
    class Device:
        def __init__(self,device,**kw):
            self.device=device
            events.append(("open",device))
        def __enter__(self):
            if self.device is not None or not headset:
                raise OSError("start failed")
            return self
        def close(self):
            events.append(("close",self.device))
        def __exit__(self,*exc):
            self.close()
    monkeypatch.setattr(mic,"choose",lambda *_:5 if headset else None)
    monkeypatch.setattr(mic,"_failed",{})
    monkeypatch.setattr(mic,"_reported",None)
    sd=SimpleNamespace(InputStream=Device,PortAudioError=OSError)
    if headset:
        with mic.microphone(sd,("test",(),"default"),16000,1536) as stream:
            assert stream.device is None
        assert events==[("open",5),("close",5),("open",None),("close",None)]
    else:
        with pytest.raises(OSError,match="start failed"),mic.microphone(sd,None,16000,1536):
            pytest.fail("Invalid default stream")
        assert events==[("open",None),("close",None)]


@pytest.mark.parametrize("retry_route",[None,(None,(),"new")])
def test_refresh_recovers_after_driver_disappears(monkeypatch,retry_route):
    calls=[]
    def init():
        calls.append("init")
        if calls.count("init")==1:
            raise OSError("temporarily missing")
    sd=SimpleNamespace(_terminate=lambda:calls.append("terminate"),_initialize=init)
    monkeypatch.setattr(mic,"_previous",(None,(),"old"))
    monkeypatch.setattr(mic,"_refresh_pending",False)
    monkeypatch.setattr(mic,"_failed",{"old":1})
    with pytest.raises(OSError):
        mic.choose(sd,(None,(),"new"),16000)
    assert mic.choose(sd,retry_route,16000) is None
    assert calls==["terminate","init","init"] and not mic._refresh_pending and not mic._failed
