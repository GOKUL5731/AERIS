import pytest
from fastapi import HTTPException
from backend import presence, network_review as review, live_skills


@pytest.fixture
def chat(monkeypatch,tmp_path):
    monkeypatch.setattr(live_skills,"DB",tmp_path/"events.db")
    monkeypatch.setattr(presence,"DATA",tmp_path/"local")
    monkeypatch.setattr(presence,"answer",lambda *a,**kw:pytest.fail("unexpected chat"))
    monkeypatch.setattr(presence,"windows",lambda script:pytest.fail("unexpected shell"))
    return presence.routes().routes[0].endpoint


def test_local_review(chat,monkeypatch):
    calls=[]
    monkeypatch.setattr(presence,"windows",lambda script:calls.append(script) or '{}')
    result=chat(presence.Conversation(text="Is my Wi-Fi secure?"))
    assert result["private"] and not result["verified"]
    assert "Unavailable" in result["reply"] and calls==[review.CHECKS]
    assert "Cloud name" not in result["reply"]


def test_warnings():
    report,issues,missing=review.assess(dict(wlan=True,signal=1,auth="Open80211",
        route=True,dns=False,active=4,firewall={"4":False},realtime=False,
        otherProvider=True,outdated=True),"Online")
    assert "Public firewall (active)" in report and "Domain firewall" in missing
    assert "Another antivirus provider" in report and "not verified" in report
    assert len(issues)==6


def test_restricted_contexts(chat):
    assert chat(presence.Conversation(text="Check network security",conversation_only=True))["silent"]
    with pytest.raises(HTTPException) as exc:
        presence.routes(remote=True,registered=True).routes[0].endpoint(
            presence.Conversation(text="Check network security"))
    assert exc.value.status_code==403


@pytest.mark.parametrize("text,expected",[
    ("Access another system","Which device"),
    ("Remote help for Windows","No connection"),
    ("Remote help for a phone","Android"),
    ("Remote help for Mac or Linux","approved support app")])
def test_help_only(chat,text,expected):
    result=chat(presence.Conversation(text=text))
    assert result["private"] and expected in result["reply"]


def test_cancellation():
    def cancel():
        raise InterruptedError
    with pytest.raises(InterruptedError):
        review.handle("audit",cancel,lambda script:pytest.fail("ran after stop"))


@pytest.fixture
def phone(chat,monkeypatch):
    import aeris_devices
    from backend.drawing_revision import phone_session
    from companion_bridge import create_bridge
    from fastapi.testclient import TestClient
    registry={"a"*64: {}}
    monkeypatch.setattr(aeris_devices,"registered",lambda:registry)
    monkeypatch.setattr(presence,"confirm",lambda *args:True)
    with phone_session("a"*64), TestClient(create_bridge("test",registered=True),base_url="http://localhost") as client:
        def send(text):
            return client.post("/api/presence/turn",json={"text":text},headers={"Authorization":"Bearer test"})
        yield send,registry


def test_phone_revocation(phone,monkeypatch):
    send,registry=phone
    monkeypatch.setattr(presence,"confirm",lambda *args:registry.clear() or True)
    assert send("Enable Windows firewall").status_code==403


def test_phone_decline(phone,monkeypatch):
    send,_=phone
    monkeypatch.setattr(presence,"confirm",lambda *args:False)
    assert "declined" in send("check network security").json()["reply"]


def test_phone_late_approval(phone,monkeypatch):
    from unittest.mock import Mock
    send,_=phone
    clock=Mock(wraps=presence.time)
    clock.monotonic.return_value=1
    monkeypatch.setattr(presence,"time",clock)
    def late(*args):
        clock.monotonic.return_value=52
        return True
    monkeypatch.setattr(presence,"confirm",late)
    assert "expired" in send("Enable Windows firewall").json()["reply"]


def test_phone_summary(phone,monkeypatch):
    send,_=phone
    monkeypatch.setattr(presence,"windows",lambda script:'{"route":true,"ssid":"private-name","firewall":{"4":true}}')
    result=send("check my PC network").json()
    assert "Public firewall" in result["reply"] and "private-name" not in result["reply"]


def test_no_reset_when_healthy(phone,monkeypatch):
    import ipaddress
    send,_=phone
    async def healthy():
        return True
    monkeypatch.setattr(review,"lookup",healthy)
    monkeypatch.setattr(review.device_health,"addresses",lambda:[ipaddress.ip_address("192.0.2.2")])
    monkeypatch.setattr(review.device_health,"connectivity",lambda:"internet")
    assert "No settings changed" in send("fix my wifi").json()["reply"]


@pytest.mark.parametrize("after",[True,False])
def test_phone_dns(phone,monkeypatch,after):
    import ipaddress
    send,_=phone
    answers=iter([False,after])
    async def lookup():
        return next(answers)
    calls=[]
    monkeypatch.setattr(review,"lookup",lookup)
    monkeypatch.setattr(review.device_health,"addresses",lambda:[ipaddress.ip_address("192.0.2.2")])
    monkeypatch.setattr(review.device_health,"connectivity",lambda:"local")
    monkeypatch.setattr(presence,"windows",calls.append)
    data=send("Fix my PC network").json()
    assert data["verified"] is after and data["private"]
    assert len(calls)==1 and calls[0].endswith("Clear-DnsClientCache")


@pytest.mark.parametrize("enabled",[True,False])
def test_phone_firewall(phone,monkeypatch,enabled):
    send,_=phone
    calls=[]
    def shell(script):
        calls.append(script)
        return "True True True" if enabled or len(calls)==3 else "False True True"
    monkeypatch.setattr(presence,"windows",shell)
    assert send("Enable Windows firewall").json()["verified"]
    assert len(calls)==(1 if enabled else 3)
    if not enabled:
        assert calls[1].endswith("-Enabled True")
