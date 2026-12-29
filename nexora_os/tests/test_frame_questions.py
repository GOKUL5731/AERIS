import asyncio
import json
from io import BytesIO
from types import SimpleNamespace
import pytest
from fastapi import HTTPException
from PIL import Image
from backend import presence, frame_questions as frames, live_workbench,live_skills


def test_private_frame(monkeypatch):
    assert not any(r.path.endswith("/scene") for r in presence.routes(remote=True).routes)
    endpoint=next(r.endpoint for r in presence.routes().routes if r.path.endswith("/scene"))
    calls=[]
    def ask(image,task,stop):
        calls.append((image.size,task))
        return "A green bowl."
    monkeypatch.setattr(frames,"ask",ask)
    class Request:
        headers={"content-length":str(640*480*3)}
        raw=bytes(640*480*3)
        async def body(self):return self.raw
        async def is_disconnected(self):return False
    req=Request()
    with pytest.raises(HTTPException):
        asyncio.run(endpoint(req,"scene","other"))
    result=asyncio.run(endpoint(req,"scene","live"))
    assert result.headers["Cache-Control"]=="no-store"
    assert json.loads(result.body)==dict(reply="A green bowl.")
    req.raw=b"x"
    with pytest.raises(HTTPException):
        asyncio.run(endpoint(req,"holding","live"))
    req.headers["content-length"]="1"
    with pytest.raises(HTTPException):
        asyncio.run(endpoint(req,"holding","live"))
    assert calls==[((640,480),"scene")]


def test_no_unknown_model_upload(monkeypatch):
    monkeypatch.setattr(presence,"local_models",lambda *a:[])
    monkeypatch.setattr(frames.gpu_runtime,"local_opener",lambda:None)
    assert frames.ask(Image.new("RGB",(10,10)),"text",lambda:None) is None


def test_compact_vision_isolation(monkeypatch):
    models = [{"name": name, "size": 2_000_000_000}
              for name in (frames.MODEL, frames.COMPACT_MODEL)]
    opener = SimpleNamespace(open=lambda *a, **kw: BytesIO(json.dumps({"models":models}).encode()))
    assert presence.local_models(opener, "reasoning") == models[:1]
    assert presence.local_models(opener, "fast") == models[:1]
    available = presence.local_models(opener, "vision")
    monkeypatch.setattr(frames.model_budget, "room", lambda *args: True)
    assert frames.vision_order(available) == [frames.MODEL, frames.COMPACT_MODEL]
    monkeypatch.setattr(frames.model_budget, "room", lambda *args: False)
    assert frames.vision_order(available) == [frames.COMPACT_MODEL, frames.MODEL]
    assert frames.vision_order(models[1:]) == [frames.COMPACT_MODEL]


@pytest.mark.parametrize("status", [500, 403, 429])
def test_local_vision_retry(monkeypatch, status):
    from urllib.error import HTTPError
    requests = []
    def send(req, timeout):
        requests.append(json.loads(req.data)["model"])
        if len(requests) == 1:
            raise HTTPError(req.full_url, status, "unavailable", {}, None)
        return BytesIO(b'{"message":{"content":"blue"}}')
    models = [frames.MODEL, frames.COMPACT_MODEL]
    monkeypatch.setattr(frames.model_budget, "room", lambda *args: True)
    monkeypatch.setattr(frames.gpu_runtime, "local_opener", lambda: SimpleNamespace(open=send))
    monkeypatch.setattr(frames.gpu_runtime, "running", lambda op: [])
    monkeypatch.setattr(presence, "local_models", lambda *args: [{"name": n} for n in models])
    reply = frames.ask(Image.new("RGB",(16,16)), "scene", lambda: None)
    assert requests == (models if status == 500 else models[:1])
    assert reply == ("blue" if status == 500 else None)


def test_local_frame_result(monkeypatch):
    requests=[]
    class Opener:
        def open(self,req,timeout):
            requests.append(req)
            return BytesIO(b'{"message":{"content":"Test label"}}')
    monkeypatch.setattr(frames.gpu_runtime,"local_opener",Opener)
    monkeypatch.setattr(presence,"local_models",lambda *a:[dict(name=frames.MODEL)])
    monkeypatch.setattr(frames.gpu_runtime,"running",lambda *a:[dict(name=frames.MODEL,size=500,size_vram=500)])
    assert frames.ask(Image.new("RGB",(640,480)),"text",lambda:None)=="Test label"
    assert frames.last_placement=="GPU"
    assert len(requests)==1 and requests[0].full_url=="http://127.0.0.1:11434/api/chat"
    assert "tools" not in json.loads(requests[0].data)


@pytest.mark.parametrize("text",["What's happening on my screen?", "What is on my screen right now?","What is going on my screen?"])
def test_screen(text):
    step,=live_skills.plan(text)
    assert step.kind=="screen_describe" and not presence.needs_confirmation([step],"the local dashboard")
    assert presence.needs_confirmation([step],"a paired browser")
    assert presence.needs_confirmation([step],"a registered device")


def test_local_direct_screen_and_app_policy(monkeypatch,tmp_path):
    monkeypatch.setattr(presence,"DATA",tmp_path)
    monkeypatch.setattr(live_skills,"DB",tmp_path/"test.db")
    monkeypatch.setattr(presence,"confirm",lambda *_:pytest.fail("duplicate approval"))
    calls=[]
    monkeypatch.setattr(live_workbench,"run",lambda kind,stop:calls.append(kind) or "Local screen estimate. Test")
    endpoint=presence.routes().routes[0].endpoint
    for prompt in ("Describe my screen","Read the text on my screen"):
        response=endpoint(presence.Conversation(text=prompt))
        assert response["private"] and response["silent"] and response["input_kind"]=="screen"
    assert calls==["screen_describe","screen_read"]
    local="the local dashboard"
    launch=presence.Step("installed","Audacity")
    assert not presence.needs_confirmation([launch],local)
    assert presence.needs_confirmation([launch,presence.Step("close_window","close editor")],local)
    assert presence.needs_confirmation([presence.Step("installed","App Setup")],local)
    assert presence.needs_confirmation([launch],"a paired browser")


def test_preview_is_direct_local_only(monkeypatch):
    from backend import server
    from fastapi import Request
    monkeypatch.setattr(presence,"confirm",lambda *_:pytest.fail("duplicate approval"))
    monkeypatch.setattr(presence,"audit",lambda *_:None)
    captures=[]
    monkeypatch.setattr(live_workbench,"approved_frame",lambda stop:captures.append(1) or Image.new("RGB",(80,90)))
    def preview(host,headers):
        return server.desktop_preview(Request(dict(type="http",client=(host,1234),headers=headers)))
    live=[(b"x-aeris",b"live")]
    for host,headers in [("127.0.0.1",[]),("192.0.2.1",live),("::1",live+[(b"sec-fetch-site",b"cross-site")])]:
        with pytest.raises(HTTPException) as exc:
            preview(host,headers)
        assert exc.value.status_code==403
    assert not captures
    result=preview("127.0.0.1",live)
    assert result.headers["cache-control"]=="no-store" and len(captures)==1


def test_screen_fallback(monkeypatch):
    from PIL import ImageGrab
    from backend import live_video
    monkeypatch.setattr(ImageGrab,"grab",lambda:Image.new("RGB",(300,200)))
    monkeypatch.setattr(frames,"ask",lambda *a:None)
    monkeypatch.setattr(live_video,"vision",lambda: SimpleNamespace(_florence_run=lambda image,task:{task:"Fallback result"}))
    assert "Fallback result" in live_workbench.screen("screen_read",lambda:None)


def test_numeric_disagreement():
    result=frames.reconcile("PAPER 821","PAPER 8251")
    assert "disagree" in result and "8251" in result and "821" in result
    assert frames.reconcile("PAPER 8251","Paper 8251")=="PAPER 8251"
    assert "123456" not in frames.reconcile("PAPER 821","OTP 123456")

def test_visual_question_body(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    app=FastAPI()
    app.include_router(presence.routes())
    calls=[]
    def ask(image,task,stop,**options):
        calls.append((image.size,task,options))
        return "Blue"
    monkeypatch.setattr(frames,"ask",ask)
    with TestClient(app) as client:
        raw=bytes(640*480*3)
        def send(tail):
            return client.post("/api/presence/scene?task=question",content=raw+tail,headers={"x-aeris":"live"})
        for tail in (b"",b"\xff",b"question\nnext",b"x"*321,b" "*40,b"a"*1281):
            assert send(tail).status_code==400
        question="என்ன நிறம்?"
        result=send(question.encode())
        assert result.json()=={"reply":"Blue"} and result.headers["cache-control"]=="no-store"
        assert calls==[((640,480),"question",dict(visual_question=question))]
