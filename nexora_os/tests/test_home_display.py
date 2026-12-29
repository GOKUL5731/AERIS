"""No real desktop changes, screen transmission or receiver sessions."""
from contextlib import contextmanager
from types import SimpleNamespace

from fastapi import HTTPException
import pytest

from backend import home_display as d, xstream_cast as cast


@pytest.mark.parametrize("text, expected",[
    ("share my screen", ("mirror","samsung")),
    ("Mirror my laptop screen to Samsung TV", ("mirror","samsung")),
    ("cast my desktop to Airtel Xstream",("mirror","airtel")),
    ("share the anime I am watching on my laptop to TV", ("mirror","samsung")),
    ("share the movie on Airtel",("mirror","airtel")),
    ("use Samsung as an external monitor",("extend","samsung")),
    ("extend display to Xstream",("extend","airtel")),
    ("stop sharing my screen",("stop","")),
    ("stop casting",("stop","")),
    ("external monitor only",("mode","external")),
    ("laptop only",("mode","internal")),
    ("move the window to the second monitor",("move","secondary")),
    ("pause shared movie",("media","pause")),
    ("play movie",None), ("do not share my screen",None),
    ("can you explain how to mirror the screen",None),
    ("mirror screen then delete a file",None), ("TV pause",None),
    ("cast screen to next door",None),("share a document",None)
])
def test_intent(text,expected):
    assert d.parse(text)==expected


panel=d.Display("Laptop",(1,0,0),0x80000000)
tv=d.Display("SAMSUNG",(2,0,0),5)
clone=d.Display("SAMSUNG",(1,0,0),5)


def test_windows_hdmi_alias(monkeypatch):
    assert d.samsung([panel,tv]) and d.samsung([panel,clone])
    assert not d.samsung([panel,d.Display("Bedroom",(0,0,1),15)])
    assert d.mode([panel,clone])=="mirror"
    assert d.mode([panel,tv])=="extend"
    assert d.mode([panel])=="internal"
    calls=[]
    monkeypatch.setattr(d,"active",lambda:[panel,tv])
    monkeypatch.setattr(d,"apply_mode",lambda name,stop:calls.append(name))
    d.disconnect(lambda:None)
    assert calls==["internal"]


def test_no_paired_phone_start():
    with pytest.raises(HTTPException) as err:
        d.handle(("mirror","samsung"),True,True,True,lambda:None)
    assert err.value.status_code==403
    assert not d.handle(("mirror","airtel"),False,False,False,lambda:None)["verified"]
    assert not d.handle(("extend","airtel"),False,False,True,lambda:None)["verified"]


def test_cast_lifecycle(monkeypatch):
    import aeris_windows
    monkeypatch.setattr(aeris_windows,"desktop_unlocked",lambda:True)
    actions=[]
    sinks=[{"name":"fake"}]
    def send(action,data):
        assert data=={"sinkName":"fake"}
        actions.append(action)
        sinks[0]["session"]="simulated"
    @contextmanager
    def receiver(stop):
        yield SimpleNamespace(wait_for_timeout=lambda _:d.time.sleep(.01)), SimpleNamespace(send=send),sinks,"fake"
    monkeypatch.setattr(cast,"receiver",receiver)
    assert cast.discover(lambda:None)[1] and not actions
    assert cast.start(lambda:None)[1]
    assert cast.end()[1]
    assert actions==["Cast.startDesktopMirroring","Cast.stopCasting"]
