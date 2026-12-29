"""Full conversation through Explorer routing with a disposable Shell substitute."""
from types import SimpleNamespace as NS
import os
import pytest
from backend import live_apps,presence,local_navigation

pytestmark=pytest.mark.skipif(os.name!="nt",reason="Explorer adapter")


@pytest.mark.parametrize("phrase,expected,follow",[
    ("open c drive","C:",False),
    ("open c drive in file","C:",False),
    ("Open my D drive in File Explorer","D:",False),
    ("Could you take me to local disk E: please?","E:",False),
    ("Launch Windows Explorer at drive F","F:",False),
    ("In File Explorer, show G:\\","G:",False),
    ("now open h drive in that window","H:",True),
    ("Show me the Downloads folder","downloads",False),
])
def test_local_location(monkeypatch,tmp_path,phrase,expected,follow):
    monkeypatch.setattr(presence,"DATA",tmp_path)
    def reject(*args,**kwargs):
        pytest.fail("Unexpected chat, app launch or permission dialog")
    monkeypatch.setattr(presence,"launch",reject)
    monkeypatch.setattr(presence,"confirm",reject)
    monkeypatch.setattr(presence,"answer",reject)
    calls=[]
    def folder(intent,key,stop):
        calls.append((intent.value,intent.follow))
        return False,"Could not verify the destination"
    monkeypatch.setattr(local_navigation,"folder",folder)
    turn=presence.routes().routes[0].endpoint
    result=turn(presence.Conversation(text=phrase))
    assert calls==[(expected,follow)] and result["verified"] is False
    assert not result.get("suggestion") and result["input_kind"]=="window"


def test_noun_only_explorer_and_unavailable_drive(monkeypatch,tmp_path):
    monkeypatch.setattr(presence,"DATA",tmp_path)
    calls=[]
    monkeypatch.setattr(presence,"perform",lambda steps,source:calls.extend(steps) or "No verified window")
    turn=presence.routes().routes[0].endpoint
    result=turn(presence.Conversation(text="file explorer"))
    assert [(s.kind,s.value) for s in calls]==[("open","file explorer")]
    assert not result["verified"]
    monkeypatch.setattr(local_navigation,"local_drive",lambda root:False)
    ok,message=local_navigation.navigate(None,"Z:",None,lambda:None)
    assert not ok and "local drive" in message


@pytest.mark.parametrize("phrase",["open Google Drive","Don't open C drive","Open D drive and delete files",
                                    "Open C:\\Windows\\System32","open drive XX","Show my OneDrive"])
def test_drive_boundaries(phrase):
    from backend import task_intent
    intent=task_intent.parse(phrase)
    assert not intent or intent.kind!="folder"

@pytest.mark.parametrize("case",["follow","duplicates","selection","changed","replaced","folder_mismatch"])
def test_shell(monkeypatch,tmp_path,case):
    import win32com.client
    names={"shell:Downloads":"downloads","shell:Personal":"docs"}
    for name in names.values():
        (tmp_path/name).mkdir()
    windows=[]
    events=[]
    state=NS(current=True,born=12)
    def folder(path):
        return NS(Self=NS(Path=str(path)))
    def explore(path):
        events.append(("open",path))
        document=NS(Folder=folder(path),SelectedItems=lambda:NS(Count=int(case=="selection")))
        def go(dest):
            events.append(("navigate",dest))
            if case!="folder_mismatch":
                document.Folder=folder(dest)
            if case=="replaced":
                state.born+=1
        windows.append(NS(HWND=53,FullName="explorer.exe",Document=document,Navigate=go))
    def bind(message,name,handle):
        assert handle==53
        return live_apps.WindowResult(message,name,NS(born=state.born,target=NS(hwnd=handle),current=lambda:state.current))
    shell=NS(Windows=lambda:windows,NameSpace=lambda key:folder(tmp_path/names[key]),Explore=explore)
    monkeypatch.setattr(win32com.client,"Dispatch",lambda name:shell)
    monkeypatch.setattr(live_apps,"launched_result",bind)
    ticks=iter(range(100))
    monkeypatch.setattr(local_navigation,"time",NS(monotonic=lambda:next(ticks),sleep=lambda delay:None))
    monkeypatch.setattr(presence,"DATA",tmp_path)
    def deny(*a,**kw):
        pytest.fail("unexpected non-Explorer route")
    monkeypatch.setattr(presence,"answer",deny)
    monkeypatch.setattr(presence,"launch",deny)
    handler=next(r.endpoint for r in presence.routes().routes if r.path.endswith("/turn"))
    first=handler(presence.Conversation(text="Open File Explorer to the Downloads folder"))
    assert first["verified"] and first["window_ref"]
    if case=="duplicates":
        windows.extend(windows)
    if case=="changed":
        state.current=False
    request=presence.Conversation(text="Now go to Documents in that window",window_ref=first["window_ref"])
    next_turn=handler(request)
    assert bool(next_turn["verified"])==(case=="follow"),next_turn
    assert events[0]==("open",str(tmp_path/"downloads"))
    if case in ("selection","duplicates","changed"):
        assert len(events)==1
    else:
        assert events[1:]==[("navigate",str(tmp_path/"docs"))]
    before=list(events)
    assert not handler(request)["verified"] and events==before
