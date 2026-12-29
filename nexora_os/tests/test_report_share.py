from datetime import datetime
import pytest
from fastapi import HTTPException
from backend import live_watch as watch, live_skills as skills, presence,report_share as sharing
from backend.drawing_revision import phone_session
from .test_live_watch import home


@pytest.fixture
def shared(home,monkeypatch):
    devices={k*64:{"name":"Phone "+k,"created":1000} for k in "ab"}
    monkeypatch.setattr(sharing,"registered",lambda:devices)
    monkeypatch.setattr(sharing,"_grant",None)
    monkeypatch.setattr(sharing,"_pending",None)
    monkeypatch.setattr(presence,"DATA",home.parent/"data")
    monkeypatch.setattr(skills,"health",lambda:"CPU 42%")
    watch.configure(skills.Step("watch","weekly"))
    watch.tick(lambda:None,datetime(2026,1,5))
    def turn(text,prev=None,device="",registered=True,**kw):
        handler=presence.routes(remote=bool(device),registered=registered).routes[0].endpoint
        prev=prev or {}
        body=presence.Conversation(text=text,report_ref=prev.get("report_ref",""),report_choice=prev.get("report_choice",""),**kw)
        if not device:
            return handler(body)
        with phone_session(device*64):
            return handler(body)
    report=turn("Show my latest weekly report")
    options=turn("Share this report with phone",report)
    assert len(options["report_devices"])==2
    return turn,report,options,devices


def test_bound_share(shared):
    turn,report,options,devices=shared
    assert not turn("Share report with device 1",report)["verified"]
    assert turn("Share report with device 1",options)["verified"]
    assert not turn("Share report with device 2",options)["verified"]
    for device,reg in [("b",True),("a",False)]:
        denied=turn("Show shared report",device=device,registered=reg)
        assert not denied["verified"] and "42%" not in denied["reply"]
    for command in ("Show shared report","Ask shared report CPU"):
        ok=turn(command,device="a")
        assert ok["silent"] and ok["private"] and "CPU 42%" in ok["reply"]
        assert report["report_ref"] not in str(ok)
    assert not turn("Show shared report",report,device="a")["verified"]
    with pytest.raises(HTTPException):
        turn("Show my previous weekly report",device="a")
    with pytest.raises(HTTPException):
        turn("Share report with device 1",options,device="a")
    turn("Stop sharing report")
    assert not turn("Show shared report",device="a")["verified"]


@pytest.mark.parametrize("event",["expiry","revoked","changed","replaced"])
def test_recheck(event,shared,monkeypatch):
    turn,report,options,devices=shared
    assert turn("Share report with device 1",options)["verified"]
    if event=="expiry":
        from dataclasses import replace
        sharing._grant=replace(sharing._grant,until=0)
    if event=="revoked":
        del devices["a"*64]
    if event=="changed":
        (watch.OUTPUT/report["report_ref"]).write_text("changed")
    if event=="replaced":
        turn("Share report with device 2",turn("Share this report with phone",report))
        assert turn("Show shared report",device="b")["verified"]
    assert not turn("Show shared report",device="a")["verified"]


def test_revoked_mid_question(shared,monkeypatch):
    turn,report,options,devices=shared
    turn("Share report with device 1",options)
    def revoke(*args):
        turn("Stop sharing report")
        return True,"private answer"
    monkeypatch.setattr(sharing.report_chat,"question",revoke)
    with pytest.raises(HTTPException) as exc:
        turn("Ask shared report about CPU",device="a")
    assert exc.value.status_code==403
