"""No microphone access. Stream real ONNX speech and deterministic interference."""
import asyncio

import numpy as np
import pytest
import sounddevice

from backend import live_listen
from backend.speech_gate import BLOCK, RATE, RumbleFilter, SpeechGate
from scripts.check_command_audio import samples


class Input:
    def __init__(self, audio):
        self.data = np.pad(audio.astype("float32"), (0, 25*RATE))
        self.pos = 0
        self.closed = False
        self.overflow = False

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.closed = True

    def read(self, size):
        self.pos += size
        return self.data[self.pos-size:self.pos, None], self.overflow

    async def is_disconnected(self):
        return False


def capture(monkeypatch, source, short=False, stop=lambda: None):
    monkeypatch.setattr(sounddevice, "InputStream", lambda **_:source)
    try:
        return asyncio.run(live_listen.capture(source, stop, short))
    finally:
        assert source.closed


@pytest.fixture(scope="module")
def voice():
    return samples("Mira, create a task to buy bread.", "english")


def noisy(signal, noise=.015, hum=.04):
    t = np.arange(len(signal))/RATE
    return (signal + np.random.default_rng(123).normal(size=len(signal))*noise +
            hum*np.sin(2*np.pi*50*t)).astype("float32")


def test_stream_matches_pinned_silero(voice):
    from faster_whisper.vad import get_vad_model

    audio = voice[:len(voice)//BLOCK*BLOCK].copy()
    expected = get_vad_model()(audio.copy()).ravel()
    gate = SpeechGate()
    actual = np.concatenate([gate.probabilities(chunk) for chunk in np.split(audio,len(audio)//BLOCK)])
    np.testing.assert_allclose(actual, expected, atol=1e-5)
    assert np.any(actual>.8)


def test_rumble_filter():
    def ratio(freq):
        x = np.sin(2*np.pi*freq*np.arange(RATE)/RATE).astype("float32")
        filt = RumbleFilter()
        out = np.concatenate([filt.process(a) for a in np.array_split(x,10)])
        return np.std(out[1000:])/np.std(x[1000:])
    assert ratio(50) < .35 and .98 < ratio(500) < 1.01


def test_noise_and_clicks_do_not_open_gate(monkeypatch):
    signal = noisy(np.zeros(12*RATE))
    signal[::RATE] = .8
    source = Input(signal)
    assert capture(monkeypatch, source)==""
    assert source.pos <= 11*RATE


def test_cancel_does_not_close_stream_during_native_read():
    import threading
    began,finish,done=threading.Event(),threading.Event(),threading.Event()
    class Stream:
        def read(self,size):
            began.set()
            finish.wait(2)
            done.set()
            return size
    async def check():
        task=asyncio.create_task(live_listen.read_block(Stream(),BLOCK))
        assert await asyncio.to_thread(began.wait,1)
        task.cancel()
        await asyncio.sleep(.02)
        try:
            assert not task.done() and not done.is_set()
        finally:
            finish.set()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert done.is_set()
    asyncio.run(check())


def test_loop_shutdown_waits_for_native_read():
    import threading
    entered=threading.Event()
    order=[]
    class Stream:
        def read(self,size):
            entered.set()
            threading.Event().wait(.15)
            order.append("read returned")
    async def owner():
        try:
            await live_listen.read_block(Stream(),BLOCK)
        finally:
            order.append("closed")
    async def exit_with_read_pending():
        task=asyncio.create_task(owner())
        assert await asyncio.to_thread(entered.wait,1)
        assert not task.done()
        # Returning makes asyncio.run cancel all pending tasks, not only owner.
    asyncio.run(exit_with_read_pending())
    assert order==["read returned","closed"]


def test_shutdown_releases_idle_stream(monkeypatch):
    import threading
    from backend import mic_input
    close=threading.Event()
    monkeypatch.setattr(live_listen,"closing",close)
    source=Input(np.zeros(RATE))
    read=source.read
    def final_read(size):
        close.set()
        return read(size)
    source.read=final_read
    monkeypatch.setattr(mic_input,"endpoints",lambda:None)
    monkeypatch.setattr(mic_input,"microphone",lambda *a:source)
    for _ in range(2):
        assert asyncio.run(live_listen.capture(source,lambda:None,standby=True))==""
    assert source.closed and source.pos==BLOCK


def test_capture_status_during_decode_and_cancel(monkeypatch,tmp_path):
    from types import SimpleNamespace
    from backend import presence
    from fastapi import HTTPException
    routes=presence.routes().routes
    listen=next(r.endpoint for r in routes if r.path.endswith("/listen"))
    status=next(r.endpoint for r in routes if r.path.endswith("/listen-ready"))
    monkeypatch.setattr(presence,"DATA",tmp_path)
    monkeypatch.setattr(live_listen,"MODEL",tmp_path)
    (tmp_path/"model.bin").touch()
    token="b"*32
    def request():
        return SimpleNamespace(state=SimpleNamespace(),headers={"x-aeris-capture":token})
    async def check():
        decoding=asyncio.Event()
        async def recognize(req,stop,language,standby,release):
            assert (await status(token,"live"))["phase"]=="starting"
            req.state.mic_ready()
            assert (await status(token,"live"))["ready"]
            release()
            decoding.set()
            await asyncio.Event().wait()
        monkeypatch.setattr(live_listen,"listen",recognize)
        task=asyncio.create_task(listen(request(),"live"))
        await asyncio.wait_for(decoding.wait(),2)
        assert await status(token,"live")=={"phase":"transcribing","ready":False}
        with pytest.raises(HTTPException) as error:
            await listen(request(),"live")
        assert error.value.status_code==409 and not presence.microphone.locked()
        assert (await status(token,"live"))["phase"]=="transcribing"
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert (await status(token,"live"))["phase"]=="waiting"
        assert not presence.microphone.locked()
    asyncio.run(check())


def test_idle_capture_hands_off_to_manual_listener(monkeypatch,tmp_path):
    from types import SimpleNamespace
    from backend import presence,mic_input,live_voice
    source=Input(np.zeros(RATE))
    source.state=SimpleNamespace()
    source.headers={}
    (tmp_path/"model.bin").touch()
    monkeypatch.setattr(live_listen,"MODEL",tmp_path)
    monkeypatch.setattr(live_voice,"prepare_for_listening",lambda *_:None)
    monkeypatch.setattr(mic_input,"endpoints",lambda:None)
    monkeypatch.setattr(mic_input,"microphone",lambda *a:source)
    listen=next(r.endpoint for r in presence.routes().routes if r.path.endswith("/listen"))
    async def check():
        task=asyncio.create_task(listen(source,"live",standby=True))
        try:
            while not source.pos:
                if task.done():
                    pytest.fail(str(task.result()))
                await asyncio.sleep(0)
            assert await presence.acquire_microphone(source,manual=True)
            try:
                assert source.closed and (await task)["text"]==""
                assert not presence._manual_waiters
            finally:
                presence.microphone.release()
        finally:
            if not task.done():
                task.cancel()
    asyncio.run(asyncio.wait_for(check(),5))


def test_standby_never_yields_started_speech(monkeypatch,voice):
    from types import SimpleNamespace
    from backend import mic_input
    source=Input(voice)
    source.state=SimpleNamespace()
    source.state.yield_idle=lambda:hasattr(source.state,"onset")
    monkeypatch.setattr(mic_input,"endpoints",lambda:None)
    monkeypatch.setattr(mic_input,"microphone",lambda *a:source)
    result=asyncio.run(live_listen.capture(source,lambda:None,standby=True))
    assert source.closed and source.state.yield_idle() and len(result)>RATE


def test_native_standby_across_idle_cutoff(monkeypatch,voice):
    source=Input(np.pad(voice,(10*RATE,0)))
    monkeypatch.setattr(sounddevice,"InputStream",lambda **_:source)
    result=asyncio.run(live_listen.capture(source,lambda:None,standby=True))
    assert source.closed and len(voice)<=len(result)<6*RATE


@pytest.mark.parametrize("speech", [False, True])
def test_headset_retry_only_during_idle(monkeypatch, voice, speech):
    from types import SimpleNamespace
    from backend import mic_input
    source = Input(np.pad(voice, (int(2.1*RATE),0)) if speech else np.zeros(5*RATE))
    clock = SimpleNamespace(monotonic=lambda:source.pos/RATE)
    route = ("Headset (Buds)", ("Headset (Buds)",), "Default")
    monkeypatch.setattr(mic_input,"time",clock)
    monkeypatch.setattr(live_listen,"time",clock)
    monkeypatch.setattr(mic_input,"_failed",{route[0]:3})
    monkeypatch.setattr(mic_input,"_previous",None)
    monkeypatch.setattr(mic_input,"endpoints",lambda:route)
    monkeypatch.setattr(sounddevice,"InputStream",lambda **_:source)
    result=asyncio.run(live_listen.capture(source,lambda:None,standby=True))
    assert source.closed
    if speech:
        assert len(result)>=len(voice)
    else:
        assert result=="" and 3*RATE<=source.pos<=3*RATE+BLOCK


@pytest.mark.parametrize("mode", [{"standby":True}, {}, {"short":True}], ids=["standby","manual","interrupt"])
def test_device_timeout_releases_stream(monkeypatch,mode):
    source=Input(np.zeros(RATE))
    source.read_available=0
    monkeypatch.setattr(sounddevice,"InputStream",lambda **_:source)
    with pytest.raises(TimeoutError):
        asyncio.run(live_listen.capture(source,lambda:None,**mode))
    assert source.closed and not source.pos


@pytest.mark.parametrize("text",["Open Note Pad.","Open, notepad!","launch the note pad please","Start a Notepad"])
def test_spoken_app_spacing(text):
    from backend import live_language, live_skills
    assert live_skills.plan(live_language.normalize_command(text))==[live_skills.Step("open","notepad")]
    assert live_language.normalize_command("don't open notepad")!="open notepad"


@pytest.mark.parametrize("level,noise,hum",[(1,0,0),(.025,0,0),(.005,.00005,0),(1,.015,.04),(.10,.002,.08)])
def test_late_start_with_noise(monkeypatch,voice,level,noise,hum):
    start = int(9.55*RATE)
    source = Input(noisy(np.pad(voice*level,(start,3*RATE)),noise,hum))
    result = capture(monkeypatch,source)
    assert len(result)>len(voice)
    assert source.pos-len(result) < start+.24*RATE
    assert start+len(voice)<source.pos<start+len(voice)+1.5*RATE


def test_pause_and_interruption(monkeypatch,voice):
    speech = voice[4000:-6400]
    data = np.concatenate([speech,np.zeros(int(RATE*.62)),speech])
    normal = Input(data)
    assert len(capture(monkeypatch,normal)) > len(data)
    fast = Input(data)
    assert 0<len(capture(monkeypatch,fast,True)) < len(data)
    assert fast.pos < len(speech)+.62*RATE


def test_never_submit_a_cut_off_command(monkeypatch,voice):
    source = Input(np.tile(voice[4000:-6400],8))
    assert capture(monkeypatch,source)==""
    assert 12*RATE <= source.pos < 14*RATE


def test_cancel_overflow_disconnect(monkeypatch,voice):
    source = Input(voice)
    source.overflow = True
    assert capture(monkeypatch,source)==""
    source = Input(voice)
    async def gone():
        return source.pos>BLOCK
    source.is_disconnected = gone
    assert capture(monkeypatch,source)==""
    source = Input(voice)
    def stop():
        if source.pos>BLOCK:
            raise RuntimeError("stopped")
    with pytest.raises(RuntimeError,match="stopped"):
        capture(monkeypatch,source,stop=stop)
