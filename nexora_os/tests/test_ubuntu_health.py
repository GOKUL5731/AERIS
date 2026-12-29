import json
import time

import pytest
from fastapi import HTTPException

from backend import ubuntu_health as host, presence
from scripts import ubuntu_health as guest


def test_report_validation():
    values=dict(route=True,dns=True,action="none",ssh=False,updates=True,apparmor=True,reboot=False,timestamp=int(time.time()))
    def parsed(**override):
        return host.packet(b"AERIS1 "+json.dumps(dict(values,**override)).encode())
    assert parsed()==values
    assert not parsed(timestamp=1)
    assert not parsed(action="other")
    assert not parsed(dns="true")
    assert not parsed(extra="content")
    assert not host.packet(b"untrusted input")


@pytest.mark.parametrize("issue,command",[("dns",("resolvectl","flush-caches")),("route",("networkctl","renew","aeris0"))])
def test_repair_and_cooldown(monkeypatch,issue,command):
    calls=[]
    monkeypatch.setattr(guest,"check",lambda *args:calls.append(args) or "")
    monkeypatch.setattr(guest.time,"sleep",lambda _:None)
    broken=(issue=="dns",False)
    probes=iter([broken,broken,(True,True),broken])
    monkeypatch.setattr(guest,"probe",lambda:next(probes))
    report,previous,cooldown=guest.measure("",0)
    assert previous==issue and command not in calls and report["action"]=="none"
    report,previous,cooldown=guest.measure(previous,cooldown)
    assert not previous and report["dns"] and report["action"]==issue
    assert guest.measure(issue,cooldown)[0]["action"]=="none"
    assert calls.count(command)==1


def test_local_only():
    with pytest.raises(HTTPException) as denied:
        presence.routes(remote=True,registered=True).routes[0].endpoint(presence.Conversation(text="check Ubuntu network"))
    assert denied.value.status_code==403
    assert not host.matches("check Ubuntu network then run arbitrary commands")


def test_host_opt_in_and_cooldown(monkeypatch):
    from backend import network_review as net
    worker=net.DnsRecovery()
    calls=[]
    events=[]
    results=iter([False,False,True,False,False])
    async def probe():
        return next(results)
    monkeypatch.setattr(net,"lookup",probe)
    monkeypatch.setattr(net.device_health,"connectivity",lambda:"internet")
    worker.tick(lambda:False,calls.append,events.append)
    worker.tick(lambda:True,calls.append,events.append)
    assert calls==[]
    for _ in range(3):
        worker.tick(lambda:True,calls.append,events.append)
    assert len(calls)==1 and calls[0].endswith("Clear-DnsClientCache")
    assert events==["attempt","verified"]
