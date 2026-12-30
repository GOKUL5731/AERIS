"""Plan window operations with choices, including native, non-activating fixtures."""
import os
from types import SimpleNamespace
import pytest
import win32gui

from backend import app_continuation as flow, desktop_context, live_apps, presence


@pytest.fixture
def desktop(tmp_path, monkeypatch):
    monkeypatch.setattr(presence,"show_chrome_picker",lambda:False)
    monkeypatch.setattr(presence, "DATA", tmp_path)
    windows = [desktop_context.Target(i, os.getpid(), "chrome" if i<3 else "notepad")
               for i in range(1,5)]
    state = SimpleNamespace(titles={1:"Alpha",2:"Beta",3:"One",4:"Two"}, sent=[], prompts=[])
    monkeypatch.setattr(live_apps, "windows", lambda: windows)
    monkeypatch.setattr(desktop_context, "target_for", lambda h, *args: windows[h-1])
    monkeypatch.setattr(win32gui, "GetWindowText", state.titles.get)
    monkeypatch.setattr(presence, "confirm", lambda source, label: state.prompts.append(label) or False)
    monkeypatch.setattr(live_apps, "operate", lambda step, stop, selected: (
        True, state.sent.append((step.value, selected.target.hwnd)) or "Done"))
    yield state
    flow.clear()


def ask(text, token="", ref=""):
    turn = presence.routes().routes[0].endpoint
    return turn(presence.Conversation(text=text, choice=token, window_ref=ref))


def test_chain_and_replay(desktop):
    result = ask("switch to Chrome then maximize Chrome")
    assert result["private"] and len(result["choices"]) == 2
    assert not desktop.sent
    token = result["choice"]
    assert token not in flow._persisted
    result = ask("the second one", token)
    assert result["verified"]
    assert desktop.sent == [("focus chrome",2),("maximize chrome",2)]
    assert not desktop.prompts
    assert not ask("first", token)["verified"]
    assert len(desktop.sent) == 2


def test_multi_app_choice_before_input(desktop):
    first = ask("minimize Chrome then maximize Notepad")
    second = ask("use second window", first["choice"])
    assert "notepad" in second["reply"].lower() and not desktop.sent
    again = ask("7", second["choice"])
    assert again["choice"] != second["choice"] and not desktop.sent
    assert ask("onnu", again["choice"])["verified"]
    assert desktop.sent == [("minimize chrome",2),("maximize notepad",3)]


def test_changed_or_cancelled(desktop):
    result = ask("minimize Chrome")
    desktop.titles[2] = "Changed"
    assert not ask("2", result["choice"])["verified"]
    assert not ask("cancel", ask("minimize Chrome")["choice"])["verified"]
    assert not desktop.sent


def test_owner_approval_after_choice(desktop, monkeypatch):
    result = ask("close Chrome")
    assert not desktop.prompts
    assert not ask("2", result["choice"])["verified"]
    assert "Beta" in desktop.prompts[0] and not desktop.sent

    def approve(*args):
        desktop.titles[1] = "Changed"
        return True

    monkeypatch.setattr(presence, "confirm", approve)
    assert not ask("first", ask("close Chrome")["choice"])["verified"]
    assert not desktop.sent


def test_expiry_and_nonlocal(desktop):
    from backend.live_skills import plan
    from dataclasses import replace
    from fastapi import HTTPException
    prompt = ask("minimize Chrome")
    key = prompt["choice"]
    flow._pending[key] = replace(flow._pending[key],deadline=0)
    assert not ask("2", key)["verified"]
    assert not desktop.sent
    ok, response = live_apps.window_plan(plan("minimize chrome"), "a registered device",
                                        lambda: None, lambda *_: True)
    assert not ok and "Alpha" not in response
    with pytest.raises(HTTPException) as err:
        presence.routes(remote=True).routes[0].endpoint(
            presence.Conversation(text="2", choice=key))
    assert err.value.status_code == 403 and not desktop.sent


def test_title_match_and_duplicate(desktop):
    result = ask("restore chrome")
    assert ask("Beta", result["choice"])["verified"]
    assert desktop.sent == [("restore chrome",2)]
    desktop.titles[1] = "Beta"
    result = ask("restore chrome")
    assert ask("Beta", result["choice"])["choice"]
    assert len(desktop.sent) == 1


@pytest.mark.parametrize("words", [
    "switch to chrome then maximize it",
    "focus Chrome and maximize that window",
    "switch to Chrome and then maximize the same window",
])
def test_window_references(desktop, words):
    result = ask(words)
    assert ask("rendu", result["choice"])["verified"]
    assert desktop.sent == [("focus chrome", 2), ("maximize chrome", 2)]


def test_avoid_guessing_references_after_close():
    from backend.live_apps import window_references
    assert window_references("close Chrome and maximize it") is None
    assert window_references("focus it then minimize it") is None
    assert window_references("type focus Chrome then minimize it") is None
    with pytest.raises(ValueError):
        window_references("focus Chrome" + " then minimize it"*5)


def test_consecutive_window_turns(desktop, monkeypatch):
    result = ask("2", ask("minimize Chrome")["choice"])
    original = result["window_ref"]
    assert "Beta" not in str(result)
    monkeypatch.setattr(live_apps, "windows", lambda: [])
    follow = ask("Mira, now restore it!", ref=original)
    assert follow["verified"] and follow["window_ref"] != original
    assert not ask("maximize it", ref=original)["verified"]
    again = ask("ippo adha maximize pannu", ref=follow["window_ref"])
    assert again["verified"]
    declined = ask("close that window", ref=again["window_ref"])
    assert not declined["verified"] and "Beta" in desktop.prompts[0]
    assert desktop.sent == [("minimize chrome", 2), ("restore chrome", 2), ("maximize chrome", 2)]


def test_followup_changed_target_and_clearing(desktop):
    key = ask("1", ask("minimize chrome")["choice"])["window_ref"]
    desktop.titles[1] = "New"
    assert not ask("now restore it", ref=key)["verified"]
    key = ask("2", ask("minimize chrome")["choice"])["window_ref"]
    flow.clear()
    assert not ask("now restore it", ref=key)["verified"]
    assert len(desktop.sent) == 2


def test_window_reference_local_only_and_expires_on_topic_change(desktop):
    from fastapi import HTTPException
    key = ask("1", ask("minimize chrome")["choice"])["window_ref"]
    with pytest.raises(HTTPException) as error:
        presence.routes(remote=True).routes[0].endpoint(
            presence.Conversation(text="restore it", window_ref=key))
    assert error.value.status_code == 403
    assert key in flow._recent_windows
    result = ask("minimize Notepad", ref=key)
    assert result["choice"] and key not in flow._recent_windows
    assert not ask("restore it", ref=key)["verified"]
    assert desktop.sent == [("minimize chrome", 1)]


def test_new_launch_followup(desktop, monkeypatch):
    monkeypatch.setattr(presence, "launch", lambda name: 4)
    launch = ask("open notepad")
    assert launch["verified"] and "Two" not in str(launch)
    answer = ask("now minimize it", ref=launch["window_ref"])
    assert answer["verified"] and desktop.sent == [("minimize notepad", 4)]
    assert live_apps.verified_handle({3}, {3,4}, 3) == 4
    assert live_apps.verified_handle({3}, {3}, 3) == 3
    assert live_apps.verified_handle({3}, {3,4,5}, 5) is None
    monkeypatch.setattr(presence, "launch", lambda name: True)
    assert "window_ref" not in ask("open notepad")


def test_failed_picker_does_not_evict_existing_questions(desktop,monkeypatch):
    from backend import browser_choice as chrome
    monkeypatch.setattr(chrome,"_questions",{})
    monkeypatch.setattr(chrome,"profiles",lambda:[("Default","Work"),("Profile 2","Home")])
    monkeypatch.setattr(chrome,"preference",lambda:"")
    earlier=chrome.dialog("open chrome","",False)["choice"]
    monkeypatch.setattr(presence,"show_chrome_picker",lambda:(101,350))
    monkeypatch.setattr(chrome,"picker_cards",lambda *_:("Home",))
    result=ask("open chrome")
    assert not result["verified"] and not result.get("choice")
    assert list(chrome._questions)==[earlier]


@pytest.mark.parametrize("seen",[True,False])
def test_choose_after_launch(desktop,monkeypatch,tmp_path,seen):
    from backend import browser_choice,live_skills
    monkeypatch.setattr(live_skills,"DB",tmp_path/"chooser.db")
    monkeypatch.setattr(browser_choice,"profiles",lambda:[("Default","Alex"),("Profile 3","Alex")])
    calls=[]
    monkeypatch.setattr(presence,"launch",lambda *args:pytest.fail("Selected a profile"))
    monkeypatch.setattr(browser_choice,"picker_cards",lambda *_:("Alex","Alex"))
    monkeypatch.setattr(presence,"show_chrome_picker",lambda:calls.append(1) or (seen and (101,350)))
    start=ask("open chrome")
    assert len(set(start["choices"]))==2
    reply=ask("first open i will choose after see for future use also open chrome after ask which profile",start["choice"])
    assert calls==[1,1] and reply["verified"] is seen and reply["choice"].startswith("chrome-"),reply
    assert browser_choice.picker_preference() is seen
    ask("open chrome")
    assert len(calls)==3
    ask("forget chrome profile")
    assert not browser_choice.picker_preference()


@pytest.mark.parametrize("current",[False,(101,999),(101,350)])
def test_native_choice_lifetime(desktop,monkeypatch,tmp_path,current):
    from backend import browser_choice,live_skills
    monkeypatch.setattr(live_skills,"DB",tmp_path/"chooser.db")
    monkeypatch.setattr(browser_choice,"profiles",lambda:[("Default","Alex"),("Profile 3","Alex")])
    monkeypatch.setattr(presence,"show_chrome_picker",lambda:(101,350))
    monkeypatch.setattr(browser_choice,"picker_cards",lambda *_:("Alex","Alex"))
    monkeypatch.setattr(presence,"executable",lambda name:"chrome.exe")
    monkeypatch.setattr(browser_choice,"picker_visible",lambda handles,binary:current)
    launches=[]
    monkeypatch.setattr(presence,"launch",lambda *_:pytest.fail("Do not start a second process"))
    def choose(choice):
        assert choice["index"]==2 and choice["_cards"]==("Alex","Alex")
        choice["folder"]="Profile 3"
        launches.append(choice["folder"])
        return 2
    monkeypatch.setattr(presence,"choose_chrome_card",choose)
    start=ask("open chrome first")
    assert "leave Chrome" in ask("I already picked one",start["choice"])["reply"]
    assert not launches
    next_choice=ask("show the Chrome profile chooser")
    ambiguous=ask("Alex",next_choice["choice"])
    result=ask("2",ambiguous["choice"])
    if current==(101,350):
        assert result["verified"] and launches==["Profile 3"]
    else:
        assert not result["verified"] and "closed or changed" in result["reply"] and not launches


@pytest.mark.parametrize("command",["open chrome","Could you open Google Chrome?","Launch Chrome please","Mira, start Chrome"])
def test_chrome_observes_cards_in_visible_order(desktop,monkeypatch,tmp_path,command):
    from backend import browser_choice,live_skills
    monkeypatch.setattr(live_skills,"DB",tmp_path/"chooser.db")
    monkeypatch.setattr(browser_choice,"profiles",lambda:[("Default","Work"),("Profile 2","Home")])
    events=[]
    monkeypatch.setattr(presence,"show_chrome_picker",lambda:events.append("launch") or (101,350))
    monkeypatch.setattr(browser_choice,"picker_cards",lambda *_:events.append("read") or ("Home","Work"))
    monkeypatch.setattr(presence,"launch",lambda *_:pytest.fail("Unexpected profile launch"))
    monkeypatch.setattr(presence,"answer",lambda *_:pytest.fail("No chat fallback"))
    result=ask(command)
    assert events==["launch","read"] and result["choices"]==["Home","Work"]
    assert result["verified"] and "Which Chrome profile" in result["reply"]
    choice=browser_choice.dialog("second",result["choice"],False,
        origin=browser_choice._questions[result["choice"]][4])
    assert choice["_cards"][choice["index"]-1]=="Work"


@pytest.mark.parametrize("case",["lingering","replaced","other cards","selected","already closed"])
def test_dismiss_only_original_chooser(monkeypatch,case):
    import uiautomation as ui
    from contextlib import nullcontext
    from backend import browser_choice as chrome
    closed=[]
    window=(101,350)
    cards=("Work","Personal")
    monkeypatch.setattr(chrome,"time",SimpleNamespace(sleep=lambda _:None))
    monkeypatch.setattr(chrome,"same_window",lambda _:not closed and case!="already closed")
    monkeypatch.setattr(chrome,"picker_visible",lambda *_:(101,987) if case=="replaced" else window)
    monkeypatch.setattr(chrome,"picker_cards",lambda *_:cards[::-1] if case=="other cards" else cards)
    monkeypatch.setattr(ui,"UIAutomationInitializerInThread",nullcontext)
    monkeypatch.setattr(ui,"ControlFromHandle",lambda h:SimpleNamespace(ProcessId=350,
        GetWindowPattern=lambda:SimpleNamespace(Close=lambda:closed.append(h))))
    ok=chrome.dismiss_picker(window,cards,"chrome.exe",101 if case=="selected" else 202,lambda:None)
    assert ok==(case in {"lingering","already closed"})
    assert closed==([101] if case=="lingering" else [])


def test_picker_phrasing():
    from backend.browser_choice import picker_first
    for text in ("Show the Chrome profile chooser","Launch Chrome first, then ask me","Let me pick in Chrome"):
        assert picker_first(text,True)
    for text in ("first","open first profile","don't open Chrome first","open chrome first then send mail"):
        assert not picker_first(text,True)


@pytest.mark.parametrize("phrase,expected",[
    ("Can you use the same one?",2),("Choose the last one",3),
    ("Open position number one",1),("the second one please",2),
    ("select the fourth one",None),
])
def test_visible_picker_turn(desktop,monkeypatch,phrase,expected):
    from backend import browser_choice as chrome
    monkeypatch.setattr(chrome,"profiles",lambda:[("Default","Home"),("Profile 2","Lab"),("Profile 3","Work")])
    monkeypatch.setattr(chrome,"preference",lambda *_:"Profile 3")
    monkeypatch.setattr(presence,"show_chrome_picker",lambda:(101,350))
    monkeypatch.setattr(chrome,"picker_visible",lambda *_:(101,350))
    calls=[]
    def cards(*args,select=None):
        if select:
            calls.append(select[1])
            return ()
        return ("Lab","Work","Home")
    monkeypatch.setattr(chrome,"picker_cards",cards)
    monkeypatch.setattr(presence,"app_windows",lambda *_:(set(),None))
    monkeypatch.setattr(presence,"executable",lambda *_:"chrome.exe")
    monkeypatch.setattr(presence,"launch",lambda *_:pytest.fail("unexpected launch"))
    monkeypatch.setattr(presence,"answer",lambda *_:pytest.fail("unexpected chat"))
    key=ask("Open Chrome")["choice"]
    result=ask(phrase,key)
    assert calls==([expected] if expected else [])
    if expected:
        assert not result["verified"] and "didn't select" in result["reply"]
    else:
        assert result["choices"]==["Lab","Work","Home"]


def test_chrome_profile_followup(desktop, monkeypatch):
    from backend import browser_choice
    monkeypatch.setattr(browser_choice, "profiles", lambda:[("Default","Home"),("Profile 2","Work")])
    monkeypatch.setattr(browser_choice, "preference", lambda folder=None: "")
    launched=[]
    monkeypatch.setattr(presence, "launch", lambda name, folder: launched.append((name,folder)) or 2)
    token=ask("Open Chrome")["choice"]
    assert token.startswith("chrome-") and not launched
    launch = ask("2",token)
    assert launched==[("chrome","Profile 2")]
    assert "expired" in ask("2",token)["reply"] and len(launched)==1
    assert launch["verified"] and "window_ref" in launch
    assert ask("maximize it", ref=launch["window_ref"])["verified"]
    assert desktop.sent == [("maximize chrome",2)]


def test_launch_and_control_same_window(desktop,monkeypatch):
    monkeypatch.setattr(presence,"launch",lambda name:4)
    reply=ask("Open Notepad, then maximize it and restore the same window")
    assert reply["verified"] and desktop.sent==[("maximize notepad",4),("restore notepad",4)]
    assert ask("minimize it",ref=reply["window_ref"])["verified"]
    assert desktop.sent[-1]==("minimize notepad",4)


def test_profile_then_control(desktop,monkeypatch):
    from backend import browser_choice
    monkeypatch.setattr(browser_choice,"profiles",lambda:[("Default","Home"),("Profile 8","Work")])
    monkeypatch.setattr(browser_choice,"preference",lambda *args:"")
    opened=[]
    monkeypatch.setattr(presence,"launch",lambda *args:opened.append(args) or 2)
    first=ask("Open Chrome then maximize it")
    assert first["choice"].startswith("chrome-") and not opened and not desktop.sent
    result=ask("2",first["choice"])
    assert result["verified"] and opened==[("chrome","Profile 8")]
    assert desktop.sent==[("maximize chrome",2)] and "Beta" not in result["reply"]


def test_ambiguous_launch_never_retargets(desktop,monkeypatch):
    monkeypatch.setattr(presence,"launch",lambda name:True)
    result=ask("Open Notepad then minimize it")
    assert "couldn't identify" in result["reply"] and not result.get("verified") and not desktop.sent


def test_launch_identity_changed_does_not_report_success(desktop,monkeypatch):
    monkeypatch.setattr(presence,"launch",lambda name:1) # This handle belongs to Chrome.
    result=ask("Open Notepad")
    assert result["verified"] is False and "Verified" not in result["reply"]
    assert "window_ref" not in result and not desktop.prompts


@pytest.mark.parametrize("state",["opened","focused","ambiguous","stale"])
def test_catalog_launch_requires_one_verified_window(tmp_path,monkeypatch,state):
    from contextlib import nullcontext
    from backend import app_work,live_skills
    monkeypatch.setattr(presence,"DATA",tmp_path)
    monkeypatch.setattr(live_skills,"DB",tmp_path/"test.db")
    monkeypatch.setattr(presence,"confirm",lambda *_:pytest.fail("duplicate approval"))
    monkeypatch.setattr(presence,"answer",lambda *_:pytest.fail("chat fallback"))
    launched=[]
    item=SimpleNamespace(Path="Music.Editor",ExtendedProperty=lambda _:r"C:\Tools\Audacity.exe",
                         InvokeVerb=lambda:launched.append(True))
    monkeypatch.setattr(live_apps,"catalog",lambda:nullcontext([("Audacity",item)]))
    target=desktop_context.Target(51,os.getpid(),"audacity")
    def windows():
        if not launched and state!="focused":
            return []
        return [target,SimpleNamespace(hwnd=52)] if state=="ambiguous" else [target]
    monkeypatch.setattr(app_work,"application_windows",windows)
    monkeypatch.setattr(live_apps,"has_identity",lambda *_:True)
    monkeypatch.setattr(win32gui,"GetForegroundWindow",lambda:51)
    monkeypatch.setattr(win32gui,"GetWindowText",lambda _:"Untitled")
    monkeypatch.setattr(desktop_context,"target_for",lambda *_:None if state=="stale" else target)
    result=ask("Could you open Audacity?")
    assert launched==([] if state=="focused" else [True])
    assert result["verified"]==(state in ("opened","focused")),result
    assert bool(result.get("window_ref"))==result["verified"]
    flow.clear()


def test_multiple_launch_bindings(desktop,monkeypatch):
    from backend import browser_choice
    monkeypatch.setattr(browser_choice,"profiles",lambda:[("Default","Home")])
    monkeypatch.setattr(browser_choice,"preference",lambda *args:"")
    monkeypatch.setattr(presence,"launch",lambda name,*args:4 if name=="notepad" else 2)
    result=ask("Open Notepad then open Chrome then maximize it then minimize Notepad")
    assert result["verified"] and desktop.sent==[("maximize chrome",2),("minimize notepad",4)]


def test_real_launch_target_isolation(tmp_path,monkeypatch):
    """Two independent Windows processes, same app and title. Replace only catalog lookup."""
    import subprocess,sys,win32process,psutil,win32con
    from pathlib import Path
    from backend import live_skills
    monkeypatch.setattr(presence,"DATA",tmp_path)
    monkeypatch.setattr(live_skills,"DB",tmp_path/"local.db")
    monkeypatch.setattr(presence,"confirm",lambda *_:True)
    monkeypatch.delenv("AERIS_INTERACTIVE_FIXTURE",raising=False)
    children=[]
    handles=[]
    def start():
        child=subprocess.Popen([sys.executable,"-I",str(Path(__file__).with_name("visual_fixture.py")),"ordinary"],
                               stdout=subprocess.PIPE,creationflags=subprocess.CREATE_NO_WINDOW)
        children.append(child)
        h=int(child.stdout.readline())
        # The Windows virtual environment launcher may spawn the interpreter.
        pid=win32process.GetWindowThreadProcessId(h)[1]
        assert pid==child.pid or psutil.Process(pid).ppid()==child.pid
        assert win32gui.GetClassName(h)=="AerisVisualFixture"
        handles.append(h)
        return h
    def installed(step,stop):
        assert step.value=="python"
        return True,live_apps.launched_result("Test app opened","python",start())
    monkeypatch.setattr(live_apps,"installed",installed)
    monkeypatch.setattr(live_apps,"windows",lambda:pytest.fail("unexpected app name lookup"))
    try:
        other=start()
        result=ask("Open Python then minimize it then Add task Checked")
        assert "Verified minimize" in result["reply"] and "Saved task" in result["reply"],result
        assert len(handles)==2 and win32gui.IsIconic(handles[1]) and not win32gui.IsIconic(other)
        assert "Checked" in ask("List tasks")["reply"]
    finally:
        for h in handles:
            if win32gui.IsWindow(h) and win32gui.GetClassName(h)=="AerisVisualFixture":
                win32gui.PostMessage(h,win32con.WM_CLOSE,0,0)
        for child in children:
            try:
                child.wait(timeout=2)
            except subprocess.TimeoutExpired:
                child.terminate()
                child.wait(timeout=5)
            child.stdout.close()
