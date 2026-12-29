import json
import pytest
from backend import window_share as view

ID = "a"*32
device = "test"
owner = (device,ID)
window = object()


@pytest.fixture
def session():
    clock = [0.]
    return view.Session(lambda:clock[0]),clock


def send(s, action, who=device, sid=ID, grab=lambda _: "frame"):
    return s.request(who,dict(id=sid,action=action),lambda:None,grab)


def ready(s):
    assert send(s,"start")["state"]=="waiting"
    assert s.approve(owner,window)


def test_consent_and_registration_scope(session):
    s,clock=session
    assert send(s,"frame")["state"]=="ended"
    assert send(s,"start",sid="invalid")["state"]=="ended"
    assert len(send(s,"start")["code"])==6
    assert send(s,"frame",grab=lambda _:pytest.fail("captured before approval"))["state"]=="waiting"
    assert not s.approve(("other",ID),window)
    assert s.approve(owner,window)
    assert send(s,"start","other")["state"]=="busy"
    assert send(s,"stop","other")["state"]=="ended"
    assert send(s,"frame",sid="b"*32)["state"]=="ended"
    assert send(s,"frame")["jpeg"]=="frame"
    assert send(s,"frame")["state"]=="paused"
    clock[0]+=1
    assert send(s,"frame",grab=lambda _:None)=={"state":"paused"}
    send(s,"stop")
    assert send(s,"frame")=={"state":"ended"}


def test_stop_during_capture(session):
    s,_=session
    ready(s)
    def stop(_):
        s.stop()
        return "must not leave the PC"
    assert send(s,"frame",grab=stop)=={"state":"ended"}


def test_timeout_and_local_visibility(session):
    s,clock=session
    ready(s)
    clock[0]=2.1
    assert send(s,"frame")=={"state":"ended"}
    ready(s)
    for _ in range(13):
        clock[0]+=1
        s.visible(owner)
    assert send(s,"frame")=={"state":"ended"}
    ready(s)
    for _ in range(299):
        clock[0]+=1
        s.visible(owner)
        assert send(s,"frame")["state"]=="live"
    clock[0]+=1
    assert send(s,"frame")=={"state":"ended"}


def test_emergency_and_revocation(monkeypatch,session):
    import aeris_devices
    from backend import presence
    s,_=session
    monkeypatch.setattr(view,"sharing",s)
    monkeypatch.setattr(aeris_devices,"fingerprint",lambda t:device)
    monkeypatch.setattr(aeris_devices,"accepts",lambda t:False)
    monkeypatch.setattr(presence,"check_stop",lambda:None)
    ready(s)
    assert view.handle("token",json.dumps(dict(id=ID,action="frame")))[0]==403
    assert not s.status()[0]
    ready(s)
    def halt():
        raise presence.HTTPException(423)
    monkeypatch.setattr(presence,"check_stop",halt)
    assert view.handle("token","{}")[0]==403
    assert not s.status()[0]
