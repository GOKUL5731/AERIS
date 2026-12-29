from collections import Counter
from types import SimpleNamespace
import os
import pytest
from backend import performance_check as pc, presence, live_workbench


@pytest.mark.parametrize("query,target",[
    ("why is my laptop slow?",""),("my PC has been sluggish lately",""),
    ("what's slowing down my laptop?",""),("why does my computer keep freezing?",""),
    ("my pc keeps lagging",""),("my laptop feels really slow",""),
    ("what's eating all my ram?",""),("en laptop romba slow ah irukku",""),
    ("is Chrome slowing down my PC?","chrome"),("How much CPU is VS Code using?","code"),
    ("Could Edge be slowing my computer down?","msedge"),("How much RAM does Acme.exe use?","acme"),
    ("check whether Blender is using too much memory","blender")])
def test_questions(query,target):
    assert pc.request(query)==target


@pytest.mark.parametrize("query",["my internet is slow","my mouse is too slow","my phone keeps freezing",
    "why are your responses slow","is chrome slowing my pc down then kill it","my pc isn't slow",
    "explain why my computer might run slowly","write a note saying my computer is slow",
    "don't check if chrome is slowing down my laptop","my friend's pc is slow"])
def test_unrelated(query):
    assert pc.request(query) is None


def test_counters():
    past={(10,1,"a.exe"):(100,1),(11,2,"a.exe"):(200,1),(12,1,"b.exe"):(100,2)}
    now={(10,1,"a.exe"):(1000100,10),(11,2,"a.exe"):(2000200,20),(12,3,"b.exe"):(5000000,30)}
    usage,ram=pc.counters(past,now,.5,2)
    assert usage=={"a.exe":30} and ram=={"a.exe":30,"b.exe":30}


def reading(cpu,mem=20):
    return pc.Reading(cpu,mem,Counter({"a.exe":30}),Counter({"a.exe":500*2**20}))


def explain(rows,app="a",disk=50):
    return pc.explain(rows,SimpleNamespace(percent=disk,free=20*2**30),"",[],[],app)


def test_pressure():
    report=explain([reading(96,90),reading(94,91),reading(70)],disk=97)
    assert "2 of 3" in report and "could be contributing" in report
    assert "Memory reached" in report and "drive is nearly full" in report
    assert "500 MiB" in report and "30.0%" in report
    isolated=explain([reading(89),reading(20),reading(21)])
    assert "just one" in isolated and "contributing" not in isolated


def test_incomplete():
    missing=pc.Reading(20,20,Counter(),Counter())
    report=explain([reading(30),missing,missing])
    assert "complete CPU sample" in report and "wasn't visible" in report
    assert "couldn't match" in explain([missing]*3)
    assert "bottleneck" in explain([reading(20)]*3)


def test_stop(monkeypatch):
    monkeypatch.setattr(pc,"snapshot",lambda:pytest.fail("unexpected sampling"))
    with pytest.raises(InterruptedError):
        pc.sample(lambda:(_ for _ in ()).throw(InterruptedError()))


def test_chat(monkeypatch,tmp_path):
    monkeypatch.setattr(presence,"DATA",tmp_path)
    monkeypatch.setattr(presence,"answer",lambda *a,**k:pytest.fail("unexpected model"))
    monkeypatch.setattr(presence,"confirm",lambda *a:pytest.fail("unexpected approval"))
    turn=presence.routes().routes[0].endpoint
    calls=[]
    def run(stop,app,*,slowdown,previous):
        calls.append((app,slowdown))
        return "Measured.\n\nDetails"
    monkeypatch.setattr(live_workbench,"diagnose",run)
    for text in ["G, why is my laptop slow?","Mira, is Chrome slowing down my PC?","Aeris, how much CPU is Python using?"]:
        response=turn(presence.Conversation(text=text,conversation_only=True))
        assert response["verified"] and response["private"] and response["spoken_summary"]=="Measured."
    assert calls==[("",True),("chrome",True),("python",False)]
    def fail(*a,**kw):
        raise OSError()
    monkeypatch.setattr(live_workbench,"diagnose",fail)
    assert not turn(presence.Conversation(text="my computer is slow"))["verified"]


@pytest.mark.skipif(os.name!="nt",reason="Windows counters")
def test_windows_sample():
    rows,disk,net=pc.sample(lambda:None)
    assert len(rows)==3 and disk.free>=0
    name=pc.psutil.Process().name().casefold()
    assert all(name in r.usage and r.ram[name]>0 and 0<=r.cpu<=100 for r in rows)


def test_follow_scope_and_expiry(monkeypatch):
    monkeypatch.setattr(pc,"_sessions",{})
    monkeypatch.setattr(pc.time,"monotonic",lambda:100)
    report=pc.Report("Measured",[reading(20)],"")
    first=report.remember()
    second=report.remember()
    for unrelated in ["open Chrome","close Chrome","stop","how about tomorrow","not Chrome","how much is it"]:
        assert pc.follow(first,unrelated) is None
    assert pc.follow(first,"one app")[0] is None
    assert pc.follow(first,"just chrome")[0]=="chrome"
    assert not pc.follow(first,"check again")
    monkeypatch.setattr(pc.time,"monotonic",lambda:221)
    assert not pc.follow(second,"across Windows")


def test_voice_followup_and_recheck(monkeypatch,tmp_path):
    monkeypatch.setattr(presence,"DATA",tmp_path)
    monkeypatch.setattr(presence,"answer",lambda *a,**k:pytest.fail("unexpected model call"))
    monkeypatch.setattr(presence,"confirm",lambda *a:pytest.fail("unexpected system action"))
    monkeypatch.setattr(pc,"window_status",lambda app:"Window checked "+app)
    counts=[]
    def sample(stop,rounds):
        counts.append(rounds)
        return [reading(len(counts)*10)]*rounds,SimpleNamespace(percent=30,free=20*2**30),""
    monkeypatch.setattr(pc,"sample",sample)
    turn=presence.routes().routes[0].endpoint
    def ask(text,ref=""):
        return turn(presence.Conversation(text=text,conversation_only=True,performance_ref=ref))
    result=ask("Mira, my computer is lagging")
    assert result["private"] and "one app" in result["spoken_summary"]
    choice=ask("Just one app",result["performance_ref"])
    focus=ask("a.exe",choice["performance_ref"])
    assert "Window checked a" in focus["spoken_summary"] and "one app" not in focus["reply"]
    assert "CPU 10% → 20%" in focus["reply"]
    again=ask("Is it better now?",focus["performance_ref"])
    assert "Window checked a" in again["reply"] and "CPU 20% → 30%" in again["reply"]
    assert "For a, CPU was about the same" in again["spoken_summary"]
    assert "a · CPU 30.0% → 30.0%" in again["reply"]
    extended=ask("Across Windows",again["performance_ref"])
    assert "CPU 30% → 40%" in extended["reply"] and counts==[3,3,3,8]
    assert "Across Windows, CPU rose by 10.0 percentage points" in extended["spoken_summary"]
    assert "one app" not in extended["spoken_summary"]


def test_unresponsive_window(monkeypatch):
    import win32gui,win32process,ctypes
    monkeypatch.setattr(pc,"snapshot",lambda:{(99,1,"editor.exe"):(0,12)})
    monkeypatch.setattr(win32gui,"EnumWindows",lambda callback,arg:callback(42,arg))
    monkeypatch.setattr(win32gui,"IsWindowVisible",lambda hwnd:True)
    monkeypatch.setattr(win32process,"GetWindowThreadProcessId",lambda hwnd:(1,99))
    monkeypatch.setattr(ctypes,"WinDLL",lambda *_:SimpleNamespace(IsHungAppWindow=lambda hwnd:True))
    assert "unresponsive in editor" in pc.window_status("editor")
    assert "couldn't find" in pc.window_status("other")


def test_mixed_app_change_and_warning():
    old=pc.Report("Measured",[reading(20)]*3,"a")
    new=pc.Reading(90,80,Counter({"a.exe":10}),Counter({"a.exe":628*2**20}))
    checked=pc.Report("Windows marked a window as unresponsive in a.\n\nDetails",[new]*3,"a",old.baseline)
    assert "CPU fell by 20.0 percentage points" in checked.speech
    assert "Working set rose by 134 megabytes" in checked.speech
    assert "unresponsive" in checked.speech
    assert "CPU 20% → 90%" in checked and "working set 500.0 MiB → 628.0 MiB" in checked
    assert "fixed" not in checked.speech


def test_missing_data_not_a_recovery():
    old=pc.Report("Measured",[reading(20)]*3,"a")
    gone=pc.Reading(20,20,Counter(),Counter())
    check=pc.Report("Unavailable\n\nDetails",[reading(30),gone,gone],"a",old.baseline)
    assert "couldn't compare CPU" in check.speech and "couldn't compare working set" in check.speech
    assert "fell" not in check.speech
    other=pc.Report("New app\n\nDetails",[reading(30)]*3,"b",old.baseline)
    assert other.speech=="New app" and "For b" not in other


@pytest.mark.parametrize("text",["Did that help?","Is it any better?","What changed?","Has anything improved?"])
def test_retry_questions(text):
    report=pc.Report("Checked",[reading(20)],"a")
    assert pc.follow(report.remember(),text)==("a",report.baseline)


@pytest.mark.skipif(os.environ.get("AERIS_MEMORY_PROBE")!="1",reason="Windows live memory probe")
def test_live_memory_change(monkeypatch,tmp_path):
    import mmap
    monkeypatch.setattr(presence,"DATA",tmp_path)
    turn=presence.routes().routes[0].endpoint
    if pc.psutil.virtual_memory().available<1024*2**20:
        pytest.skip("Limited available memory")
    def ask(text,ref=""):
        return turn(presence.Conversation(text=text,performance_ref=ref))
    first=ask("How much memory is Python using?")
    with mmap.mmap(-1,96*2**20) as region:
        for offset in range(0,len(region),4096):
            region[offset]=1
        raised=ask("What changed?",first["performance_ref"])
    lowered=ask("Did that help?",raised["performance_ref"])
    for response in (raised,lowered):
        print(response["spoken_summary"])
        assert response["verified"] and "python · CPU" in response["reply"]
    assert "Working set rose" in raised["spoken_summary"]
    assert "Working set fell" in lowered["spoken_summary"]
