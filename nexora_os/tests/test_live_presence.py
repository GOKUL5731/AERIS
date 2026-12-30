import json
import socket
import sys
import threading
import time
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest
import uvicorn
from fastapi import HTTPException

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend import live_skills as skills, presence
from companion_bridge import create_bridge


@pytest.fixture(autouse=True)
def isolate(tmp_path, monkeypatch):
    monkeypatch.setattr(skills, "DB", tmp_path/"items.db")
    monkeypatch.setattr(presence, "DATA", tmp_path)
    monkeypatch.setattr(presence, "answer", lambda body: "Open Paint")
    monkeypatch.setattr(presence, "confirm", lambda *_: False)


def turn(text, **kwargs):
    handler = presence.routes().routes[0].endpoint
    return handler(presence.Conversation(text=text, **kwargs))["reply"]


@pytest.mark.skipif(sys.platform!="win32",reason="Windows dashboard")
@pytest.mark.parametrize("command",[
    "How many visits did my portfolio get yesterday?",
    "Show me my portfolio visitors",
    "Aeris, show my Firebase portfolio views for the last 7 days",
    "Check my AWS portfolio report today",
])
def test_portfolio_dashboard_turn(command,monkeypatch):
    from backend import portfolio_visits
    from backend import live_learning
    audits=[]
    monkeypatch.setattr(presence,"audit",lambda *a:audits.append(a))
    monkeypatch.setattr(live_learning,"record",lambda *a:None)
    monkeypatch.setattr(presence,"answer",lambda *a,**kw:pytest.fail("Sent visitor request to chat"))
    monkeypatch.setattr(portfolio_visits,"fetch",lambda:{"today":"2027-01-02","rows":[]})
    handler=presence.routes().routes[0].endpoint
    result=handler(presence.Conversation(text=command))
    assert "0 views" in result["reply"],result
    assert result.get("private") and result.get("verified"),result
    audits.clear()
    def unavailable():
        raise TimeoutError()
    monkeypatch.setattr(portfolio_visits,"fetch",unavailable)
    result=handler(presence.Conversation(text=command))
    assert "unavailable" in result["reply"] and result.get("verified") is False,result
    assert not any(a[-1]=="completed" for a in audits)


@pytest.mark.skipif(sys.platform!="win32",reason="Windows dashboard")
def test_failed_visit_report_stops_following_steps(monkeypatch):
    from backend import live_learning
    calls=[]
    learning=[]
    monkeypatch.setattr(presence,"execute",lambda step:calls.append(step.kind) or "Report unavailable.")
    monkeypatch.setattr(presence,"confirm",lambda *_:True)
    monkeypatch.setattr(live_learning,"record",lambda step,ok,source:learning.append(ok))
    completed=[]
    reply=presence.perform([skills.Step("portfolio_visits"),skills.Step("list tasks")],
                           "the local dashboard",completed=completed)
    assert reply=="Report unavailable."
    assert calls==["portfolio_visits"] and learning==[False] and not completed


def test_plan():
    steps = skills.plan("Hey Aeris, can you open Notepad then check firewall status?")
    assert [s.kind for s in steps] == ["open","firewall"]
    for text in ("open notepad && dir", "open cmd.exe", "run powershell"):
        assert not skills.plan(text)
    with pytest.raises(ValueError):
        skills.plan("Open Paint then delete everything")
    with pytest.raises(ValueError):
        skills.plan(" then ".join(["Open Paint"]*6))


def test_text_never_executes(monkeypatch):
    monkeypatch.setattr(presence,"confirm",lambda *_:pytest.fail("Unexpected prompt"))
    assert turn("hello")=="Open Paint"
    assert turn("Open Paint",document="Open Notepad")=="Open Paint"
    assert "No action" in turn("run cmd")


@pytest.mark.skipif(sys.platform!="win32", reason="Windows approval flow")
def test_approval_and_stop(monkeypatch):
    launched=[]
    monkeypatch.setattr(presence.subprocess, "Popen", lambda cmd, **kw: launched.append(cmd))
    assert "declined" in turn("Open Calculator then search for books",approved=True)
    assert not launched
    monkeypatch.setattr(presence,"confirm",lambda *_:pytest.fail("Unnecessary prompt"))
    assert "launch" in turn("Open Calculator")
    assert len(launched)==1 and Path(launched[0][0]).name=="calc.exe"
    def interrupt(*_):
        (presence.DATA/"emergency_stop.json").write_text('{"active": true}')
        return True
    monkeypatch.setattr(presence,"confirm",interrupt)
    with pytest.raises(HTTPException) as err:
        turn("Open Calculator then search for books")
    assert err.value.status_code==423 and len(launched)==1


def test_memory_and_reminders(monkeypatch):
    def run(text):
        return skills.execute(skills.plan(text)[0])
    run("Remember My Blue Bicycle")
    assert "Blue Bicycle" in run("search notes for blue")
    run("Add task buy bread")
    assert "buy bread" in run("list tasks")
    run("Complete task 2")
    assert "buy bread" not in run("list tasks")
    run("Remind me in 2 minutes to stand")
    assert not skills.notebook(skills.Step("due"))
    later=time.time()+121
    monkeypatch.setattr(time,"time",lambda:later)
    assert skills.notebook(skills.Step("due"))==[(3,"stand")]
    run("Dismiss reminder 3")
    assert not skills.notebook(skills.Step("due"))


def test_corrupt_stop_fails_closed():
    (presence.DATA/"emergency_stop.json").write_text("bad")
    with pytest.raises(HTTPException):
        turn("hello")


def test_private_bridge():
    app=create_bridge("test-key")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        url="http://127.0.0.1:%s"%sock.getsockname()[1]
        server=uvicorn.Server(uvicorn.Config(app,log_level="error"))
        thread=threading.Thread(target=server.run,kwargs={"sockets":[sock]},daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(.02)
            def call(path,key):
                req=Request(url+path,b'{"text":"hi"}',{"Authorization":"Bearer "+key,"Content-Type":"application/json"})
                with urlopen(req,timeout=3) as res:
                    return json.load(res)
            for path,status in [("/api/presence/turn",401),("/api/presence/listen",404),("/computer/run",404)]:
                with pytest.raises(HTTPError) as err:
                    call(path,"wrong" if status==401 else "test-key")
                assert err.value.code==status
            assert call("/api/presence/turn","test-key")["kind"]=="chat"
        finally:
            server.should_exit=True
            thread.join(3)


def test_planner_is_preview_only(monkeypatch):
    body = presence.Conversation(text="Prepare to write")
    monkeypatch.setattr(presence, "perform", lambda *_:pytest.fail("Draft executed"))
    monkeypatch.setattr(presence, "answer", lambda *a, **kw:'{"commands":["Open Notepad","List tasks"]}')
    assert presence.propose(body) == "Open Notepad then List tasks"
    monkeypatch.setattr(presence, "answer", lambda *a, **kw:'{"commands":["Open Notepad","run cmd"]}')
    with pytest.raises(HTTPException):
        presence.propose(body)

def test_studio_plan_is_scoped_and_local():
    assert skills.plan("Trim video from 5 seconds for 15 seconds muted") == [skills.Step("clip","5 15 muted")]
    assert skills.plan("Open file") == [skills.Step("pick")]
    assert skills.plan("Type in Notepad: Hello") == [skills.Step("insert","Hello")]
    assert not skills.plan("Trim video from 0 seconds for 999 seconds")
    with pytest.raises(ValueError):
        skills.plan("Open file then open calculator")
    remote = presence.routes(remote=True).routes[0].endpoint
    for request in ("Open file", "Type in Notepad: Hello", "Clip video 0 5"):
        with pytest.raises(HTTPException) as err:
            remote(presence.Conversation(text=request))
        assert err.value.status_code == 403


def test_personal_clips_are_profile_specific_and_local(tmp_path, monkeypatch):
    from backend import live_voice
    monkeypatch.setattr(live_voice,"MODELS",tmp_path)
    folder=tmp_path/"recordings/man"
    folder.mkdir(parents=True)
    (folder/"phrases.json").write_text('{"Hello!":"greeting.wav"}')
    (folder/"greeting.wav").write_bytes(b"fixture")
    body=live_voice.Speech(text="Hello!", person="man")
    assert live_voice.render(body)==(b"fixture","recorded")
    def unavailable():
        raise RuntimeError("no neural model")
    monkeypatch.setattr(live_voice,"engine",unavailable)
    with pytest.raises(RuntimeError):
        live_voice.render(body,allow_recordings=False)
    with pytest.raises(RuntimeError):
        live_voice.render(live_voice.Speech(text="Hello!",person="woman"))


def test_suggestions_and_camera_are_context_only(monkeypatch):
    monkeypatch.setattr(presence, "perform", lambda *_:pytest.fail("Unrequested action"))
    live=presence.routes().routes[0].endpoint
    assert "Mira" in turn("What's your name?",person="woman")
    assert "Kai" in turn("Who are you?")
    assert "can't tell who" in turn("Can you see me?",camera="present")
    assert "don't have a camera" in turn("Can you see me?")
    assert live(presence.Conversation(text="I feel overwhelmed"))["suggestion"]=="List tasks"
    assert live(presence.Conversation(text="Open file",conversation_only=True))["suggestion"]=="Open file"
    assert not any(r.path.endswith("/face") for r in presence.routes(remote=True).routes)


def test_prompt_policy():
    for command in ["Daily briefing","Volume up","Open Calculator","Add task test","Firewall status"]:
        assert not presence.needs_confirmation(skills.plan(command),"the local dashboard")
        assert presence.needs_confirmation(skills.plan(command),"a paired browser")
    for command in ["Open file","Search for books","Type in Notepad: hi","Open Paint then complete task 2"]:
        assert presence.needs_confirmation(skills.plan(command),"the local dashboard")


def test_face_position_without_camera(monkeypatch):
    from backend import live_conversation
    class Detector:
        def detect(self, image):
            assert image.shape==(192,256,3)
            return None,[(0,0,20,20),(32,24,64,48)]
    monkeypatch.setattr(live_conversation,"detector",lambda:Detector())
    assert live_conversation.locate_face(bytes(49152))=={"face":{"x":0.5,"y":0.5}}


def test_window_actions_are_desktop_only(monkeypatch):
    from backend.desktop_context import command_from, DesktopContext, Target
    import backend.desktop_context as ctx

    assert command_from("Kai, please snap this window left") == "left"
    assert command_from("Mira, minimize it") == "minimize"
    assert command_from("Close everything") is None
    assert command_from("Read this window") == "summary"
    assert turn("What app am I using?") == "Open Paint"
    target=Target(101,202,"notepad")
    monkeypatch.setattr(ctx, "current_target", lambda:target)
    changes=[]
    monkeypatch.setattr(ctx,"apply_window",lambda app,op:changes.append((app,op)))
    desk=DesktopContext()
    assert "Notepad" in desk.respond("context")["reply"]
    assert not changes
    desk.respond("left")
    assert changes==[(target,"left")]
    monkeypatch.setattr(ctx,"confirm",lambda *_:False)
    assert "private" in desk.respond("summary")["reply"]
    targets=iter([target,Target(303,404,"chrome")])
    monkeypatch.setattr(ctx,"current_target",lambda:next(targets))
    assert "changed" in desk.respond("minimize")["reply"]
    assert len(changes)==1


def test_direct_delegation(monkeypatch):
    from backend.live_dispatch import dispatch
    assert dispatch("Please open Notepad, Paint and Calculator")==[skills.Step("open",app) for app in ("notepad","paint","calculator")]
    assert dispatch("Show me my open tasks and check battery and storage")==[skills.Step("list tasks"),skills.Step("health")]
    assert [s.kind for s in dispatch("Review my computer")]==["diagnose","windows","firewall"]
    assert not dispatch("Open Notepad and delete this file")
    assert not dispatch("Open my notes without asking")
    assert not dispatch("remember open calculator and paint")
    assert not dispatch("show my tasks and then open unknown")
    monkeypatch.setattr(presence,"confirm",lambda *_:pytest.fail("simple local action"))
    monkeypatch.setattr(skills,"health",lambda:"Battery sample")
    assert "Saved task" in turn("Add task check examples")
    assert "check examples" in turn("Mira, plan my day")
    response=turn("Show my tasks and reminders and check battery",conversation_only=True)
    assert "check examples" in response and "Battery sample" in response
    assert "Battery sample" in turn("innaiku plan pannu")



def test_companion_activity(monkeypatch):
    endpoints={r.path:r.endpoint for r in presence.routes().routes}
    current=endpoints["/api/presence/activity/{key}"]
    request=endpoints["/api/presence/turn"]
    key="a"*32
    body=presence.Conversation(text="hello",activity_id=key)
    assert not any("/activity/" in r.path for r in presence.routes(remote=True).routes)
    assert "activity_id" not in body.model_dump()

    def answer(_):
        presence.signal("learning")
        assert current(key)=={"phase":"learning"}
        assert current("b"*32)=={"phase":""}
        with pytest.raises(HTTPException) as conflict:
            request(body)
        assert conflict.value.status_code==409
        presence.signal("verification","verified")
        return "Done"

    monkeypatch.setattr(presence,"answer",answer)
    assert request(body)["reaction"]=="success"
    assert current(key)=={"phase":""}
    monkeypatch.setattr(presence,"answer",lambda _: "Hello")
    assert "reaction" not in request(body)
    monkeypatch.setattr(presence,"answer",lambda _: (_ for _ in ()).throw(RuntimeError("offline")))
    with pytest.raises(RuntimeError):
        request(body)
    assert current(key)=={"phase":""}


def test_time_and_date_use_pc_clock(monkeypatch):
    from datetime import datetime
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 12, 21, 7, 42)
    monkeypatch.setattr(presence, "datetime", Clock)
    for text in ("What time is it?", "Tell me the time", "Kai, time now?", "Ippo enna mani?", "மணி என்ன?"):
        assert "07:42 AM" in turn(text, conversation_only=True)
    assert "Monday, December 21, 2026" in turn("What's today's date?")
    assert "2026 at 07:42 AM" in turn("current date and time")
    assert presence.clock_reply("what time is it", True).startswith("Your PC shows")
    for text in ("what time is it in tokyo?", "remind me tomorrow", "what time is my meeting", "set the time"):
        assert presence.clock_reply(text) is None


def test_phone_drawing_context_stays_with_registration(tmp_path,monkeypatch):
    import asyncio
    import httpx
    from backend import live_drawing as art, drawing_revision as revision

    monkeypatch.setattr(art, "ROOT", tmp_path)
    monkeypatch.setattr(revision, "_cache", {})
    monkeypatch.setattr(presence, "executable", lambda *_: (_ for _ in ()).throw(OSError()))
    bridge = create_bridge("test-key", registered=True)

    async def exercise():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=bridge),
                base_url="http://127.0.0.1",headers={"Authorization":"Bearer test-key"}) as client:
            async def send(device,text,token=""):
                with revision.phone_session(device*64):
                    response = await client.post("/api/presence/turn",
                        json={"text":text,"drawing_ref":token,"device":"a"*64,"conversation_only":True})
                    assert response.status_code==200,response.status_code
                    return response.json()
            first=await send("a","Draw a blue cycle")
            token=first["drawing"]["token"]
            assert not revision.has_phone_session() and revision.lookup(token) is None
            assert str(tmp_path) not in str(first)
            rejected,red=await asyncio.gather(send("b","Make it red",token), send("a","Make it red",token))
            assert "drawing" not in rejected and "drawing_ref" not in rejected
            assert red["drawing"]["reference"]==first["drawing"]["output"]
            assert red["drawing"]["output"]!=first["drawing"]["output"]
            assert str(tmp_path) not in str(red)
            stolen=await send("b","undo",red["drawing"]["token"])
            assert "drawing" not in stolen
            undo=await send("a","undo",red["drawing"]["token"])
            assert undo["drawing"]["output"]==first["drawing"]["output"]
            assert len(list(tmp_path.glob("*.png")))==3
            no_device=await client.post("/api/presence/turn",json={"text":"Mirror it","drawing_ref":token})
            assert no_device.status_code==403
    asyncio.run(exercise())
