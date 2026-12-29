import asyncio
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from androidtvremote2.remotemessage_pb2 import RemoteKeyCode
from backend import home_tv as tv, smart_home as home, home_bridge, presence


@pytest.mark.parametrize("words, expected", [
    ("Airtel Xstream status", ("tv","status")), ("Turn off my TV",("tv","off")),
    ("Is my Xstream on?", ("tv","status")), ("TV go left", ("tv","left")),
    ("Open Netflix on my Airtel Xtream",("tv","netflix")),
    ("TV YouTube open pannu",("tv","youtube")),("pause the TV",("tv","pause")),
    ("change TV channel to 105",("tv","channel 105")),
    ("set volume 12 on TV",("tv","volume 12")),
    ("press back on the TV",("tv","back")), ("TV press OK",("tv","ok")),
    ("increase TV volume",("tv","volume up")), ("TV volume down", ("tv","volume down")),
    ("set AC to 24 degrees", ("ac",24)), ("Sony home theater volume down",("sony","volume down")),
    ("turn the fan on",("fan","on")), ("turn on lights",("light","on")),
    ("don't turn on my TV",None),("TV channel 12345",None),("TV open arbitrary-app",None),
    ("tv off then open chrome",None),("TV type my password",None),("pause",None),
    ("turn off",None), ("TV or AC on",None), ("open calculator",None),
])
def test_parser(words,expected):
    assert home.parse(words)==expected


@pytest.fixture
def box(monkeypatch):
    async def sleep(_):
        pass
    monkeypatch.setattr(tv.asyncio,"sleep",sleep)
    b = SimpleNamespace(sent=[],volume_info={"level":10,"max":25,"muted":False},is_on=True,current_app="")
    b.send_launch_app_command = b.sent.append
    b.send_key_command = b.sent.append
    b.send_text = b.sent.append
    return b


def send(box,action):
    return asyncio.run(tv.execute(box,action,lambda:None))


@pytest.mark.parametrize("action",list(tv.KEYS))
def test_buttons(box,action):
    key = tv.KEYS[action]
    assert "KEYCODE_"+key in RemoteKeyCode.keys()
    assert home.parse("TV "+action)==("tv",action)
    message,verified = send(box,action)
    if action in {"on","unmute"}:
        assert verified and not box.sent
    else:
        assert not verified and box.sent==[key]


@pytest.mark.parametrize("action",list(tv.APPS))
def test_apps(box,action):
    assert home.parse("Open "+action+" on TV")==("tv",action)
    assert not send(box,action)[1]
    assert box.sent==[tv.APPS[action]]


def test_channel_and_volume(box):
    assert not send(box,"channel 012")[1]
    assert box.sent == ["0","1","2"]
    box.sent.clear()
    assert not send(box,"volume 25")[1] and not box.sent
    assert not send(box,"volume 13")[1]
    assert box.sent==["VOLUME_UP"]
    def update(key):
        box.volume_info["level"] += 1 if key=="VOLUME_UP" else -1
    box.send_key_command=update
    assert send(box,"volume 13")[1] and box.volume_info["level"]==13
    assert send(box,"volume 10")[1] and box.volume_info["level"]==10


def test_no_unaddressed_or_unpaired(monkeypatch):
    monkeypatch.setattr(tv,"control",lambda *a:pytest.fail("unexpected TV action"))
    assert not home.handle("TV off",False,False,False,lambda:None)["verified"]
    for text in ["TV off","open TV remote","pair Xstream","set up smart home"]:
        with pytest.raises(HTTPException):
            home.handle(text,True,False,True,lambda:None)


def test_stop_between_digits(box):
    def stop():
        if box.sent:
            raise HTTPException(423)
    with pytest.raises(HTTPException):
        asyncio.run(tv.execute(box,"channel 102",stop))
    assert box.sent==["1"]


@pytest.mark.parametrize("phone",[False,True])
def test_chat(phone,monkeypatch):
    async def fake(action,stop):
        assert action=="guide"
        return "Sent guide.",False
    monkeypatch.setattr(tv,"control",fake)
    endpoint=presence.routes(remote=phone,registered=phone).routes[0].endpoint
    assert endpoint(presence.Conversation(text="Mira, TV guide"))["reply"]=="Sent guide."


def test_temperature_readback(monkeypatch):
    monkeypatch.setattr(tv,"load",lambda *_:{"devices":{"ac":"climate.room"}})
    monkeypatch.setattr(home_bridge.time,"sleep",lambda *_:None)
    sent=[]
    def call(config,path,data=None):
        if data:
            sent.append((path,data))
        elif path=="config":
            return {"unit_system":{"temperature":"°C"}}
        else:
            return {"state":"cool","attributes":{"temperature":24 if sent else 26}}
    monkeypatch.setattr(home_bridge,"request",call)
    assert not home_bridge.control("ac",45,lambda:None)[1] and not sent
    assert home_bridge.control("ac",24,lambda:None)[1]
    assert sent==[("services/climate/set_temperature",{"entity_id":"climate.room","temperature":24})]

@pytest.mark.parametrize("text,previous,expected", [
    ("no open in airtel xtream", ["open jiohotstar"], "jiohotstar"),
    ("you open the jiohotstar app", ["no open in airtel xtream", "yes"], "jiohotstar"),
    ("open Jio Hotstar app in Airtel Xstream", [], "jiohotstar"),
    ("please open Prime Video on Xstream", [], "prime video"),
    ("launch it on my tv", ["open netflix"], "netflix"),
])
def test_app_target_correction(monkeypatch, text, previous, expected):
    sent=[]
    async def control(action, stop):
        sent.append(action)
        return "mock", True
    monkeypatch.setattr(tv,"control",control)
    turn=next(r.endpoint for r in presence.routes().routes if r.path.endswith("/turn"))
    history=[dict(role="user",content=p) for p in previous]
    result=turn(presence.Conversation(text=text,history=history))
    assert sent==[expected] and result["verified"]


def test_ambient_app_correction():
    history=[presence.Turn(role="user",content="open youtube")]
    command=home.resolve_app("no open in airtel xtream",history)
    assert not home.handle(command,False,False,False,lambda:None)["verified"]
    with pytest.raises(HTTPException) as denied:
        home.handle(command,True,False,True,lambda:None)
    assert denied.value.status_code==403
    assert home.resolve_app("yes",history)=="yes"
    assert home.resolve_app("don't open on tv",history)=="don't open on tv"
