"""Exercise local desktop turn control without sending mouse or keyboard input."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest
from fastapi import HTTPException
from backend import presence, paint_layout, live_skills


@pytest.mark.parametrize("command",[
    'Fill the Destination text box in Route Planner with "St. Ives"',
    'Mira, in Route Planner, put "St. Ives" into the Destination field',
    'Set the Destination field to "St. Ives" in Route Planner',
])
def test_explicit_destination_supersedes_offer(tmp_path,monkeypatch,command):
    from backend import guided_input
    monkeypatch.setattr(presence,"DATA",tmp_path)
    monkeypatch.setattr(live_skills,"DB",tmp_path/"test.db")
    seen=[]
    def choose(plan,*args):
        seen.append((plan.app,plan.label,plan.value))
        return guided_input.outcome(False,"No real input in this test.")
    monkeypatch.setattr(guided_input,"choose",choose)
    endpoint=presence.routes().routes[0].endpoint
    result=endpoint(presence.Conversation(text=command,field_ref="a"*32))
    assert seen==[("route planner","Destination","St. Ives")] and not result["verified"]


@pytest.mark.parametrize("channel",["button","voice"])
def test_stop_during_desktop_task(tmp_path,monkeypatch,channel):
    monkeypatch.setattr(presence,"DATA",tmp_path)
    monkeypatch.setattr(live_skills,"DB",tmp_path/"test.db")
    endpoints={r.path:r.endpoint for r in presence.routes().routes}
    current=endpoints["/api/presence/activity/{key}"]
    cancel=endpoints["/api/presence/activity/{key}/stop"]
    assert not any(r.path.endswith("/{key}/stop") for r in presence.routes(remote=True).routes)
    reached,resume=Event(),Event()
    calls=[]
    def draw(items,stop):
        presence.desktop_progress("Checking shape 1 of 2")
        calls.append(1)
        reached.set()
        assert resume.wait(8)
        stop()
        calls.append(2)
        return True,"Done"
    monkeypatch.setattr(paint_layout,"draw",draw)
    key="a"*32
    body=presence.Conversation(text="Open Paint on a new blank canvas and draw a blue circle and a red square to the right",activity_id=key)
    with ThreadPoolExecutor(max_workers=1) as pool:
        request=pool.submit(endpoints["/api/presence/turn"],body)
        try:
            assert reached.wait(5)
            assert current(key)["operation"]=="Checking shape 1 of 2"
            assert not asyncio.run(cancel("b"*32,"live"))["requested"]
            with pytest.raises(HTTPException) as denied:
                asyncio.run(cancel(key,"other"))
            assert denied.value.status_code==403
            if channel=="button":
                assert asyncio.run(cancel(key,"live"))["requested"]
            else:
                from backend import live_listen
                interrupt=endpoints["/api/presence/interrupt"]
                assert not any(r.path.endswith("/interrupt") for r in presence.routes(remote=True).routes)
                monkeypatch.setattr(live_listen,"MODEL",tmp_path)
                (tmp_path/"model.bin").touch()
                phrases=iter(["stop","Kai stop talking","Aeris cancel my order","Mira stop and open Paint",
                              "Mira stop listening","Hey, Aeris, please cancel this task!"])
                class Local:
                    async def is_disconnected(self):
                        return False
                async def capture(req,check,short):
                    assert short
                    check()
                    return [1]
                monkeypatch.setattr(live_listen,"capture",capture)
                monkeypatch.setattr(live_listen,"transcribe",lambda *_:next(phrases))
                for params in [dict(task=key,commands=True),dict(task="b"*32),dict(task="bad")]:
                    with pytest.raises(HTTPException):
                        asyncio.run(interrupt(Local(),"live",**params))
                assert not presence.request_desktop_stop(key,expected={})
                for action in ["","","","","end_talk","stop_task"]:
                    assert asyncio.run(interrupt(Local(),"live",task=key))=={"action":action}
                assert not presence.microphone.locked() and not presence.interrupt_decoder.locked()
            assert current(key)["stopping"] is True
        finally:
            resume.set()
        result=request.result(5)
    assert result["stopped"] and not result["verified"] and calls==[1]
    assert not presence.desktop.locked() and current(key)=={"phase":""}
    assert not asyncio.run(cancel(key,"live"))["requested"]
    with presence.desktop:
        presence.check_stop()


def test_replaced_task_during_decode(tmp_path,monkeypatch):
    from backend import live_listen
    key="c"*32
    monkeypatch.setattr(live_listen,"MODEL",tmp_path)
    (tmp_path/"model.bin").touch()
    monkeypatch.setattr(presence.desktop,"owner",key)
    monkeypatch.setattr(presence,"_avatar_live",{key:{"desktop":True}})
    class Local:
        async def is_disconnected(self):
            return False
    async def capture(*args,**kwargs):
        return [1]
    def decode(*args):
        presence._avatar_live[key]={"desktop":True}
        return "Aeris stop"
    monkeypatch.setattr(live_listen,"capture",capture)
    monkeypatch.setattr(live_listen,"transcribe",decode)
    interrupt=next(r.endpoint for r in presence.routes().routes if r.path.endswith("/interrupt"))
    with pytest.raises(HTTPException) as error:
        asyncio.run(interrupt(Local(),"live",task=key))
    assert error.value.status_code==409 and presence._avatar_live[key]=={"desktop":True}
    assert not presence.microphone.locked() and not presence.interrupt_decoder.locked()


def test_escape_requires_same_desktop_turn_and_two_presses():
    from aeris_windows import EscapeStop
    seen=[]
    escape=EscapeStop()
    escape.tick(None,lambda:pytest.fail("No keyboard check while idle"),seen.append)
    for owner,pressed in [("one",True),("one",False),("two",True),("two",True)]:
        escape.tick(owner,lambda:pressed,seen.append)
    assert seen==[]
    escape.tick("two",lambda:False,seen.append)
    escape.tick("two",lambda:True,seen.append)
    assert seen==["two"]


@pytest.mark.parametrize("prompt,expected",[
    ('Click in the Last name field then type "Shaw"',("Last name","Shaw")),
    ('Actually, enter "Kyoto" into the City field instead',("City","Kyoto")),
    ('Point to the First name box.',("First name","")),
    ('Click in the other field',None),
    ('Type the last answer',None),
])
def test_correction_routing(tmp_path,monkeypatch,prompt,expected):
    from types import SimpleNamespace
    from backend import control_context, guided_input
    monkeypatch.setattr(presence,"DATA",tmp_path)
    monkeypatch.setattr(live_skills,"DB",tmp_path/"test.db")
    monkeypatch.setattr(control_context,"_recent",{})
    target=object()
    window=SimpleNamespace(current=lambda:True,target=target)
    key="c"*32
    prior=guided_input.InputPlan("survey","point","Office",runtime=(4,10))
    control_context._recent[key]=control_context.Binding(prior,window,float("inf"))
    seen=[]
    def choose(plan,stop,confirm,selected):
        assert selected is target and plan.bound_window is window and plan.app=="survey"
        assert not plan.runtime and plan.redirect
        seen.append((plan.label,plan.value))
        return guided_input.outcome(False,"No real input in this test.")
    monkeypatch.setattr(guided_input,"choose",choose)
    endpoint=presence.routes().routes[0].endpoint
    result=endpoint(presence.Conversation(text=prompt,control_ref=key))
    assert not result["verified"]
    assert seen==([expected] if expected else [])
    assert key not in control_context._recent


@pytest.mark.parametrize("reply,expected",[
    ('"Open Calculator"',"Open Calculator"),
    ('“Pune and Mumbai”',"Pune and Mumbai"),
    ("The value is Jaipur","Jaipur"),
    ("the value is my name",None),
    ("the value is Pune then press enter",None),
    ("cancel",None),
])
def test_one_use_clarification(tmp_path,monkeypatch,reply,expected):
    from types import SimpleNamespace
    from backend import control_context as context, guided_input
    monkeypatch.setattr(presence,"DATA",tmp_path)
    monkeypatch.setattr(live_skills,"DB",tmp_path/"test.db")
    monkeypatch.setattr(context,"_recent",{})
    target=object()
    window=SimpleNamespace(current=lambda:True,target=target)
    key="c"*32
    prior=guided_input.InputPlan("survey","field","City",runtime=(4,10))
    deadline=context.time.monotonic()+35
    context._recent[key]=context.Binding(prior,window,deadline)
    seen=[]
    def choose(plan,stop,confirm,selected):
        assert selected is target and plan.bound_window is window
        assert plan.prior==key and plan.runtime==prior.runtime and plan.focused
        seen.append(plan.value)
        return guided_input.outcome(False,"No live input.")
    monkeypatch.setattr(guided_input,"choose",choose)
    endpoint=presence.routes().routes[0].endpoint
    def ask(text,token):
        return endpoint(presence.Conversation(text=text,control_ref=token))
    question=ask("Type my city",key)
    token=question["control_ref"]
    assert token!=key and key not in context._recent and question["private"]
    assert context._recent[token].expires==deadline
    ambient=endpoint(presence.Conversation(text="The value is Mumbai",control_ref=token,conversation_only=True))
    assert ambient["private"] and ambient["silent"] and "Mumbai" not in str(ambient)
    assert not ambient.get("suggestion") and ambient["control_ref"]==token and not seen
    assert not ask('"Old"',key)["verified"] and not seen
    answer=endpoint(presence.Conversation(text=reply,control_ref=token,conversation_only=True,wake_detected=True))
    assert not answer["verified"] and token not in context._recent
    assert not ask(reply,token)["verified"]
    assert seen==([expected] if expected else [])


@pytest.mark.parametrize("case",["expired","changed","no_question","button"])
def test_clarification_rechecks_target(monkeypatch,case):
    from types import SimpleNamespace
    from backend import control_context as context, guided_input
    monkeypatch.setattr(context,"_recent",{})
    key="a"*32
    window=SimpleNamespace(current=lambda:True)
    plan=guided_input.InputPlan("survey","point_control" if case=="button" else "point","City")
    context._recent[key]=context.Binding(plan,window,context.time.monotonic()+30)
    if case=="button":
        assert not context.clarification(key,"type that")
        return
    if case!="no_question":
        key=context.clarification(key,"type that")["control_ref"]
        if case=="expired":
            context._recent[key]=context.replace(context._recent[key],expires=0)
        else:
            window.current=lambda:False
    assert context.resolve(key,context.answer('"Lyon"'),"man")[0] is None
