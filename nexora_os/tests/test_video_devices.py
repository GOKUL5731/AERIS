import json
import sys
from pathlib import Path
from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from backend import live_video as studio, presence
from backend.live_skills import plan


def stop():
    pass


def clip(path,sound):
    args=[]
    for color in ("red","green","blue"):
        args+=["-f","lavfi","-i",f"color={color}:s=192x108:d=2:r=24"]
    if sound:
        args+=["-f","lavfi","-i","sine=frequency=750:duration=6"]
    args+=["-filter_complex","[0:v][1:v][2:v]concat=n=3:v=1:a=0[v]","-map","[v]"]
    if sound:
        args+=["-map","3:a","-c:a","aac"]
    studio.ffmpeg([*args,"-c:v","libx264",path],stop,20)
    return path.read_bytes()


def test_highlight_has_selected_scenes_and_audio(tmp_path):
    source=tmp_path/"source.mp4"
    original=clip(source,True)
    result=studio.process(source,"Create a 4 second highlight reel about fireworks",stop,
        caption=lambda frame:"fireworks" if frame[0,0,1]<50 else "forest",
        speech=lambda *_: ([(4.25,5.7,"last section")],"sample"))
    evidence=result["analysis"]
    assert source.read_bytes()==original
    assert len(evidence["scenes"])==3
    assert [(s["in"],s["out"]) for s in evidence["cuts"]]==[(0,2),(4,6)]
    assert studio.probe(Path(result["outputs"][0]))==(4,True)
    assert "00:00:02,250" in Path(result["outputs"][1]).read_text()
    assert json.loads(Path(result["outputs"][-1]).read_text())["verified_seconds"]==4


def test_analysis_never_writes_movie(tmp_path):
    source=tmp_path/"original.mp4"
    clip(source,False)
    result=studio.process(source,"Analyze the video",stop,caption=lambda frame:"colors")
    assert len(result["outputs"])==1 and result["outputs"][0].endswith(".json")
    assert "No audio" in result["reply"]
    def halt():
        raise InterruptedError()
    with pytest.raises(InterruptedError):
        studio.process(source,"Edit",halt)


def test_video_attachment_and_remote_boundary(tmp_path,monkeypatch):
    monkeypatch.setattr(presence,"DATA",tmp_path)
    monkeypatch.setattr(studio,"LIBRARY",tmp_path/"exports")
    original=studio.process
    monkeypatch.setattr(studio,"process",lambda *a,**kw:original(*a,caption=lambda f:"test",**kw))
    body=clip(tmp_path/"input.mp4",False)
    headers={"content-type":"video/mp4","x-aeris":"live"}
    app=FastAPI()
    app.include_router(presence.routes())
    remote=FastAPI()
    remote.include_router(presence.routes(remote=True))
    with TestClient(app) as client, TestClient(remote) as other:
        endpoint="/api/presence/video"
        assert other.post(endpoint,headers=headers,content=body).status_code==404
        for command in ["Edit my raw MP4","Turn off Wi-Fi","List paired Bluetooth devices","Draw a star with the mouse"]:
            assert other.post("/api/presence/turn",json={"text":command}).status_code==403
        monkeypatch.setattr(presence,"confirm",lambda *_:False)
        assert "declined" in client.post(endpoint,headers=headers,content=body).json()["reply"]
        assert not studio.LIBRARY.exists()
        monkeypatch.setattr(presence,"confirm",lambda *_:True)
        r=client.post(endpoint,headers=headers,content=body)
        assert "Verified" in r.json()["reply"]
        assert len(list(studio.LIBRARY.glob("*.mp4")))==1


def test_wireless_approval():
    for command in ("turn on bluetooth","turn wi-fi off","disable wifi"):
        steps=plan(command)
        assert steps[0].kind=="radio_change" and presence.needs_confirmation(steps,"the local dashboard")
    for command in ("Bluetooth status","check wi-fi and bluetooth status","list paired Bluetooth devices"):
        steps=plan(command)
        assert steps[0].kind=="radio_status" and not presence.needs_confirmation(steps,"the local dashboard")

