from ipaddress import ip_address

import pytest
from backend import device_health, presence
from backend.live_skills import plan, Step


@pytest.mark.parametrize("phrase,value", [
    ("troubleshoot my network", "network"),
    ("fix wi-fi issues", "network"),
    ("Why is my internet not working?", "network"),
    ("show connected monitors", "displays"),
    ("check my displays", "displays"),
    ("wi-fi status", "wifi"),
    ("check bluetooth", "bluetooth"),
])
def test_phone_reads(phrase, value):
    steps = plan(phrase)
    assert steps == [Step("radio_status", value)]
    assert not presence.needs_confirmation(steps, "a registered device")
    assert presence.needs_confirmation(steps, "a paired browser")
    for sensitive in (Step("radio_change", "wifi off"), Step("radio_status", "paired")):
        assert presence.needs_confirmation(steps+[sensitive], "a registered device")


@pytest.mark.parametrize("state,address,dns,expected", [
    ("offline", None, None, "airplane mode"),
    ("local", "169.254.5.7", False, "DHCP"),
    ("local", "192.168.1.2", True, "sign-in page"),
    ("internet", "10.2.3.4", False, "DNS"),
    ("internet", "2001:db8::a", True, "name resolved"),
    ("unknown", None, None, "adapter"),
])
def test_diagnosis(state, address, dns, expected):
    answer = device_health.diagnosis(state, [ip_address(address)] if address else [], dns)
    assert expected in answer
    assert not address or address not in answer


def test_phone_turn(monkeypatch):
    monkeypatch.setattr(presence,"confirm",lambda *args:pytest.fail("unexpected approval"))
    monkeypatch.setattr(presence,"audit",lambda *args:None)
    monkeypatch.setattr(device_health,"connectivity",lambda:"offline")
    monkeypatch.setattr(device_health,"addresses",lambda:[])
    monkeypatch.setattr(device_health,"displays",lambda:"2 active desktop displays.")
    route = next(r.endpoint for r in presence.routes(remote=True, registered=True).routes if r.path.endswith("/turn"))
    for text,expected in (("fix my network","airplane mode"),("list connected monitors","2 active desktop displays")):
        answer = route(presence.Conversation(text=text,conversation_only=True))
        assert expected in answer["reply"]
