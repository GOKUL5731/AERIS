"""Synthetic chooser sessions. Never start Chrome or invoke a real control."""
from contextlib import nullcontext
from types import SimpleNamespace as NS
import pytest

from backend import browser_choice as chrome


@pytest.mark.parametrize("scenario",["partial","transition","reorder","hidden","wrong_window","late","disabled"])
def test_picker_waits_for_stable_complete_cards(monkeypatch,scenario):
    import uiautomation as ui
    import win32gui,win32process
    state=NS(now=0,reads=0,pid=8)
    monkeypatch.setattr(chrome,"time",NS(monotonic=lambda:state.now,
        sleep=lambda delay:setattr(state,"now",state.now+delay)))
    monkeypatch.setattr(win32gui,"IsWindowVisible",lambda _:True)
    monkeypatch.setattr(win32gui,"IsIconic",lambda _:False)
    monkeypatch.setattr(win32gui,"GetWindowText",lambda _:"Google Chrome")
    monkeypatch.setattr(win32process,"GetWindowThreadProcessId",lambda _:(1,state.pid))
    monkeypatch.setattr(ui,"UIAutomationInitializerInThread",nullcontext)
    monkeypatch.setattr(ui,"ControlFromHandle",lambda _:object())
    def walk(*args,**kwargs):
        state.reads+=1
        labels=["Work","Lab","Lab"]
        if scenario=="wrong_window":
            state.pid=9
        if scenario=="late":
            state.now+=10
        if state.reads==1:
            if scenario=="partial":
                labels=labels[:1]
            if scenario=="transition":
                raise OSError("Chrome rebuilt its page")
            if scenario=="reorder":
                labels.reverse()
        return [(NS(ControlTypeName="ButtonControl",AutomationId="profileCardButton",
            IsEnabled=scenario!="disabled",IsOffscreen=scenario=="hidden",
            Name=f"Open {name} profile",BoundingRectangle=NS(top=50,left=i*100)),1)
            for i,name in enumerate(labels)]
    monkeypatch.setattr(ui,"WalkControl",walk)
    cards=chrome.picker_cards((7,8),lambda:None,("Lab","Lab","Work"))
    if scenario in ("partial","transition","reorder"):
        assert cards==("Work","Lab","Lab") and state.reads>=3
    else:
        assert cards==()


@pytest.fixture
def choose(monkeypatch):
    monkeypatch.setattr(chrome,"_questions",{})
    monkeypatch.setattr(chrome,"preference",lambda:"Profile 3")
    def answer(text,cards=("School","Work","Home","Other")):
        snapshot=(("Default",cards[3]),("Profile 2",cards[0]),("Profile 3",cards[1]),("Profile 4",cards[2]))
        monkeypatch.setattr(chrome,"profiles",lambda:snapshot)
        key=chrome.dialog("open chrome","",False)["choice"]
        assert chrome.bind_picker(key,(7,8),None,cards)
        return chrome.dialog(text,key,False)
    return answer


@pytest.mark.parametrize("text,index",[
    ("the fourth one",4),("use the 4th one please",4),
    ("go with option number two",2),("open the last one",4),
    ("same as before",2),("use the last used profile",2),
    ("choose the same one",2),("pick the first one",1),
])
def test_visible_selection(choose,text,index):
    result=choose(text)
    assert result and result.get("index")==index
    assert result["_picker_window"]==(7,8) and "folder" not in result


def test_duplicate_repeat_preserves_chooser(choose):
    cards=("Work","Work","Home","Other")
    again=choose("same as before",cards)
    assert again["choices"]==["Work (position 1)","Work (position 2)","Home","Other"]
    answer=chrome.dialog("position two",again["choice"],False)
    assert answer["index"]==2 and answer["_cards"]==cards


@pytest.mark.parametrize("text",["cancel, please","never mind please","stop please"])
def test_cancel_is_not_a_profile_name(choose,text):
    reply=choose(text,("cancel","stop","never mind","Lab"))
    assert "Cancelled" in reply["reply"] and "index" not in reply


@pytest.mark.parametrize("change",["title","minimized","offscreen","renamed","moved","disabled",
                                   "inserted","detached","invoke_error","late_rename","stable"])
def test_last_moment_change(monkeypatch,change):
    import uiautomation as ui
    import win32gui,win32process
    state=NS(title="Google Chrome",minimized=False)
    clicks=[]
    button=NS(ControlTypeName="ButtonControl",AutomationId="profileCardButton",Name="Open Lab profile",
              IsEnabled=True,IsOffscreen=False,BoundingRectangle=NS(top=50,left=10),
              GetInvokePattern=lambda:NS(Invoke=lambda:clicks.append(1)))
    monkeypatch.setattr(win32gui,"IsWindowVisible",lambda _:True)
    monkeypatch.setattr(win32gui,"IsIconic",lambda _:state.minimized)
    monkeypatch.setattr(win32gui,"GetWindowText",lambda _:state.title)
    monkeypatch.setattr(win32process,"GetWindowThreadProcessId",lambda _:(1,8))
    monkeypatch.setattr(ui,"UIAutomationInitializerInThread",nullcontext)
    monkeypatch.setattr(ui,"ControlFromHandle",lambda _:object())
    controls=[(button,1)]
    monkeypatch.setattr(ui,"WalkControl",lambda *a,**kw:controls)
    if change=="invoke_error":
        def failed():
            clicks.append(1)
            raise RuntimeError("Chrome disconnected")
        button.GetInvokePattern=lambda:NS(Invoke=failed)
    checks=[]
    def stop():
        checks.append(1)
        if len(checks)==3 and change=="late_rename":
            button.Name="Open Other profile"
        if len(checks)==2:
            if change=="title": state.title="Other"
            if change=="minimized": state.minimized=True
            if change=="offscreen": button.IsOffscreen=True
            if change=="renamed": button.Name="Open Work profile"
            if change=="moved": button.BoundingRectangle.left=500
            if change=="disabled": button.IsEnabled=False
            if change=="inserted": controls.append((button,1))
            if change=="detached": controls.clear()
    cards=chrome.picker_cards((7,8),stop,select=(("Lab",),1))
    if change=="invoke_error":
        assert clicks==[1] and cards is None
        return
    assert clicks==([1] if change=="stable" else [])
    assert bool(cards)==bool(clicks)
