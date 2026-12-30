"""Check mobile media without using the PC microphone, webcam or personal files."""
import base64
import io
import json
import wave

import pytest
from fastapi import HTTPException

from backend import live_listen, mobile_voice, presence


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(presence, "DATA", tmp_path)


def test_only_valid_pcm_sent_to_transcriber(monkeypatch):
    def fake(samples, language):
        assert samples.shape == (16000,)
        assert samples[0] == .5 and language == "tanglish"
        return "Vanakkam"

    monkeypatch.setattr(live_listen, "transcribe", fake)
    encoded = base64.b64encode(bytes([0,64])*16000).decode()
    assert mobile_voice.handle("dictate", json.dumps({"pcm":encoded,"language":"tanglish"})) == (
        200, {"text":"Vanakkam"})
    for clip in ("not-a-clip", encoded[:-8], "a"*512004, 123):
        status, _ = mobile_voice.handle("dictate", json.dumps({"pcm":clip, "language":"invalid"}))
        assert status == 422
    for clip in ("bad!", "a"*512004, 123, "AA=="):
        assert mobile_voice.handle("dictate", json.dumps({"pcm":clip}))[0]==422
    silence = base64.b64encode(bytes(16000)).decode()
    assert mobile_voice.handle("dictate", json.dumps({"pcm":silence}))==(200,{"text":""})


def test_long_transcript_never_becomes_a_partial_command(monkeypatch):
    raw=json.dumps({"pcm":base64.b64encode(bytes([0,64])*16000).decode()})
    prefix="Aeris, "+"x"*1993
    monkeypatch.setattr(live_listen,"transcribe",lambda *_:prefix+" but don't send")
    status,body=mobile_voice.handle("dictate",raw)
    assert status==422 and "text" not in body and "too long" in body["detail"]
    monkeypatch.setattr(live_listen,"transcribe",lambda *_:prefix)
    assert mobile_voice.handle("dictate",raw)==(200,{"text":prefix})


def test_emergency_stop_blocks_voice(monkeypatch):
    def stop():
        raise HTTPException(423,"Paused")
    monkeypatch.setattr(presence,"check_stop",stop)
    for op in ("dictate","speak"):
        assert mobile_voice.handle(op,"{}")[0]==423


def test_bilingual_routine_recognition_checks_both_passes():
    read=mobile_voice.routine_transcript
    first="மீரா, வீக்கிலி ரிவீரூட்டின் ரண்ட் பண்ணு."
    assert read(first,lambda:"Mira, weekly review routine, run.")=="Mira, run routine weekly review"
    for other in ("Kai, run my weekly review routine","Mira, do not run my weekly review routine",
                  "Mira, run my weekly review routine and open files","Mira, open calculator"):
        assert read(first,lambda:other)==first
    for original in ("மீரா, ரூட்டின் ரன் பண்ணாத","வீக்கிலி ரூட்டின் ரன் பண்ணு",
                     "மீரா, ரூட்டின் எப்படி இருக்கு?",first+" வேண்டாம்"):
        assert read(original,lambda:pytest.fail("unexpected second pass"))==original


def test_remote_speech_is_compressed_and_never_uses_recordings(monkeypatch):
    import av
    from fastapi import Response

    def fake(line, remote):
        assert remote and line.mood=="warm" and line.text=="Hello"
        data = io.BytesIO()
        with wave.open(data,"wb") as dest:
            dest.setparams((1,2,24000,0,"NONE","NONE"))
            dest.writeframes(bytes(48000))
        return Response(data.getvalue())

    monkeypatch.setattr(mobile_voice, "synthesize", fake)
    status, result = mobile_voice.handle("speak",'{"text":"Hello"}')
    assert status == 200
    with av.open(io.BytesIO(base64.b64decode(result["mp3"]))) as src:
        assert sum(frame.samples for frame in src.decode(audio=0)) == 24000
    assert mobile_voice.handle("speak", json.dumps({"text":"x"*201}))[0]==422

