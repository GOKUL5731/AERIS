import os
import pytest
from backend import browser_choice, live_pointer, presence, live_skills
from fastapi import HTTPException


@pytest.fixture
def turn(monkeypatch,tmp_path):
    monkeypatch.setattr(presence,"show_chrome_picker",lambda:False)
    monkeypatch.setattr(live_skills,"DB",tmp_path/"test.db")
    monkeypatch.setattr(presence,"DATA",tmp_path)
    monkeypatch.setattr(browser_choice,"profiles",lambda:[("Default","First user"),("Profile 8","Work"),("Profile 4","Other")])
    monkeypatch.setattr(presence,"confirm",lambda *a:pytest.fail("unexpected prompt"))
    monkeypatch.setattr(presence,"launch",lambda *a:pytest.fail("unexpected launch"))
    def call(text,remote=False,events=None,registered=False,**kwargs):
        router=presence.routes(remote=remote,registered=registered,publish=lambda *a:events.append(a) if events is not None else None)
        return next(r.endpoint for r in router.routes if r.path.endswith("/turn"))(presence.Conversation(text=text,**kwargs))
    return call


@pytest.fixture
def chrome_launch(monkeypatch):
    from backend import desktop_context
    import win32gui
    launched=[]
    target=desktop_context.Target(51,os.getpid(),"chrome")
    monkeypatch.setattr(presence,"launch",lambda *args:launched.append(args) or target.hwnd)
    monkeypatch.setattr(desktop_context,"target_for",lambda h,*_:target if h==target.hwnd else None)
    monkeypatch.setattr(win32gui,"GetWindowText",lambda _:"Chrome")
    return launched


def test_chrome_dialog(turn,monkeypatch,chrome_launch):
    events=[]
    first=turn("open chrome",events=events)
    assert first["choice"].startswith("chrome-") and "2. Work" in first["reply"]
    assert all(set(e[1])=={"phase","status","task_id"} for e in events)
    assert presence._trace.get() is None
    launched=chrome_launch
    turn("open 2 profile",choice=first["choice"],conversation_only=True)
    turn("Open Chrome last profile")
    turn("third",choice=turn("open chrome")["choice"])
    assert launched==[("chrome","Profile 8"),("chrome","Profile 8"),("chrome","Profile 4")]
    assert "last used" in turn("Open Chrome")["reply"]
    turn("Forget Chrome profile")
    assert not browser_choice.preference()


def test_decline_or_invalid(turn,monkeypatch):
    assert "Cancelled" in turn("cancel",choice="chrome")["reply"]
    assert turn("profile 12",choice=turn("open chrome")["choice"])["choice"].startswith("chrome-")
    assert "Work" not in turn("open chrome",remote=True)["reply"]
    monkeypatch.setattr(presence,"confirm",lambda *a:False)
    assert "declined" in turn("open chrome profile 2",remote=True)["reply"]
    monkeypatch.setattr(presence,"launch",lambda *a:False)
    assert "couldn't verify" in turn("Open Chrome profile 2")["reply"]
    assert not browser_choice.preference()


@pytest.mark.parametrize("text,verb",[("move mouse to 10,20 in Paint","move"),("scroll down 5 in Chrome","scroll"),
 ("mouse click Brushes in Paint","label"),("drag from 20 30 to 50 50 in paint","drag"),("double click 50 50 in Calculator","double click"),
 ("right-click at 13, 42 in paint","right click")])
def test_gesture(turn,monkeypatch,text,verb):
    assert live_pointer.parse(text)[1]==verb
    monkeypatch.setattr(live_pointer,"operate",lambda request,*args:"Sent a mouse "+request[1])
    assert turn(text)["reply"]=="Sent a mouse "+verb
    with pytest.raises(HTTPException) as e:
        turn(text,remote=True)
    assert e.value.status_code==403
    assert presence._trace.get() is None and not presence.desktop.locked()


def test_malformed():
    for s in ("click 1,2","don't click 5 10 in Paint","click -1,0 in Paint","scroll down 500 in Paint"):
        assert not live_pointer.parse(s)



def test_follow_up_is_one_use_and_bound_to_gesture(turn,monkeypatch):
    import sys
    from types import SimpleNamespace
    monkeypatch.setitem(sys.modules,"win32gui",SimpleNamespace())
    question=turn("scroll down")
    assert question["choice"].startswith("mouse-")
    monkeypatch.setattr(live_pointer,"operate",lambda req,*a:"Sent a mouse "+repr(req))
    reply=turn("chrome",choice=question["choice"])["reply"]
    assert "('chrome', 'scroll', -3)" in reply
    assert "expired" in turn("chrome",choice=question["choice"])["reply"]
    second=turn("move mouse to 55 55")
    assert "Cancelled" in turn("cancel",choice=second["choice"])["reply"]

def test_target_detection():
    assert live_pointer.parse("Mouse click Show Results in Paint and verify Results Ready appears")==(
        "paint","label",("show results","results ready"))
    assert live_pointer.parse("Hover over Brushes in Paint")==("paint","hover",("brushes",""))
    def locate(outcome,expected=""):
        calls=[]
        def worker(data,stop):
            calls.append(data.get("visual",False))
            return (True,[.5,.25]) if data.get("visual") else outcome
        answer=live_pointer.locate_control({"hwnd":1},"test",expected,lambda:None,worker,lambda h,p:p,(400,200))
        return calls,answer
    assert locate((True,[10,20]))==([False],(True,(10,20)))
    assert locate((False,"no_accessible_target"))==([False,True],(True,(200,50)))
    assert not locate((True,[10,20]),"done")[1][0]
    for error in ("timeout","ambiguous","disabled"):
        assert locate((False,error))==([False],(False,error))


@pytest.mark.skipif(os.getenv("AERIS_INTERACTIVE_FIXTURE")!="1",reason="Use check-live.py --mode interactive for real pointer input")
@pytest.mark.skipif(__import__("sys").platform!="win32", reason="real Windows mouse and OCR")
@pytest.mark.parametrize("mode",["success","resume","duplicate","present","covered","decline","unchanged","hover","ordinary","clarify","natural","drag","missing_drop","double","right","correct_drop","lower","stale","grid","workflow","workflow_changed","workflow_cancel","workflow_apps"])
def test_pointer_image_fallback(mode,tmp_path,monkeypatch):
    import subprocess,sys,win32gui as gui,win32api,win32con,ctypes
    from pathlib import Path
    from backend import live_apps,desktop_context,live_learning
    helper=None
    fixture="grid" if mode.startswith("workflow") else mode
    child=subprocess.Popen([sys.executable,"-I",str(Path(__file__).with_name("visual_fixture.py")),fixture],
                           stdout=subprocess.PIPE,creationflags=subprocess.CREATE_NO_WINDOW)
    hwnd=None
    start=gui.GetCursorPos()
    try:
        hwnd=int(child.stdout.readline())
        target=desktop_context.target_for(hwnd)
        assert target and gui.GetClassName(hwnd)=="AerisVisualFixture"
        monkeypatch.setattr(live_apps,"windows",lambda:[target])
        monkeypatch.setattr(presence,"DATA",tmp_path)
        prompts=[]
        monkeypatch.setattr(live_skills,"DB",tmp_path/"control.db")
        assert not live_learning.setting()
        live_learning.setting("enable")
        monkeypatch.setattr(presence,"confirm",lambda source,label:prompts.append(label) or mode!="decline")
        import time
        deadline=time.monotonic()+2
        while gui.GetForegroundWindow()!=hwnd and time.monotonic()<deadline:
            try:
                gui.SetForegroundWindow(hwnd)
            except gui.error:
                time.sleep(.12)
        assert gui.GetForegroundWindow()==hwnd, "Windows did not grant test-window focus. No gesture sent."
        command="Hover over Show Results in python" if mode=="hover" else "Mouse click Show Results in python and verify Results Ready appears"
        gestures={"drag":"Drag Show Results onto Test Window","missing_drop":"Drag Show Results to Missing",
                  "correct_drop":"Drag Show Results to Test Windw",
                  "right":"Right-click Show Results","double":"Double click on Show Results"}
        if mode in gestures:
            command=gestures[mode]+" in python and verify Results Ready appears"
        if mode=="ordinary":
            command="Click Show Results in python"
        turn=presence.routes().routes[0].endpoint
        if mode.startswith("workflow"):
            from backend import app_work,app_continuation
            monkeypatch.setattr(app_work,"application_windows",lambda:[target])
            steps=[]
            normal=app_work.run_step
            def record(data,*args):
                steps.append(data["label"])
                return normal(data,*args)
            monkeypatch.setattr(app_work,"run_step",record)
            command="Use Python to verify Waiting is visible then click Show Results and verify Results Ready appears then verify Results Ready is visible"
            if mode=="workflow_apps":
                helper=subprocess.Popen([sys.executable,"-I",str(Path(__file__).with_name("control_fixture.py")),"--transparent"],
                                        stdout=subprocess.PIPE,creationflags=subprocess.CREATE_NO_WINDOW)
                other=desktop_context.target_for(int(helper.stdout.readline()))
                assert other.pid!=target.pid
                monkeypatch.setattr(app_work,"application_windows",lambda:[target,other])
                monkeypatch.setattr(live_apps,"match_target",lambda w,name:{"editor":other,"studio":target}.get(name)==w)
                command="Use Editor to fill Project name with Demo then use Studio to click Show Results and verify Results Ready appears then use Editor to check Preview"
            reply=turn(presence.Conversation(text=command))
            assert reply.get("choices")==["Top left","Top right","Bottom left","Bottom right"],reply
            assert ("App 2 of 3" if mode=="workflow_apps" else "Step 2") in reply["reply"] and "stamp" not in str(reply)
            assert reply["workflow"]["verified"]==1 and reply["workflow"]["state"]=="waiting"
            assert reply["choice"] not in app_continuation._persisted
            assert gui.GetWindowText(hwnd)=="Visual test 0"
            if mode=="workflow_changed":
                gui.SendMessage(hwnd,win32con.WM_APP+1,0,0)
            result=turn(presence.Conversation(text="cancel" if mode=="workflow_cancel" else "keela right",choice=reply["choice"]))
            if mode=="workflow_apps":
                assert result["verified"] and result["workflow"]["verified"]==3,result
                assert steps==["Project name","Show Results","Preview"]
                assert gui.SendMessage(gui.GetDlgItem(other.hwnd,101),win32con.BM_GETCHECK,0,0)==1
                assert gui.GetWindowText(hwnd)=="Visual test 1"
                return
            assert steps.count("Waiting")==1 and steps.count("Show Results")==1,steps
            assert "expired" in turn(presence.Conversation(text="4",choice=reply["choice"]))["reply"]
            if mode=="workflow":
                assert result.get("verified") and steps[-1]=="Results Ready",result
                assert gui.GetWindowText(hwnd)=="Visual test 1"
                assert "bottom right" in prompts[-1] and "Waiting" not in prompts[-1]
            else:
                assert not result.get("verified") and steps[-1]=="Show Results",result
                assert gui.GetWindowText(hwnd)=="Visual test 0"
            return
        if mode in ("lower","stale","grid"):
            reply=turn(presence.Conversation(text=command.replace("Mouse click","Click") if mode=="lower" else command))
            assert reply.get("choices")==(["Top left","Top right","Bottom left","Bottom right"] if mode=="grid" else ["Top","Bottom"]),reply
            assert gui.GetWindowText(hwnd)=="Visual test 0" and "stamp" not in str(reply)
            if mode=="stale":
                gui.SendMessage(hwnd,win32con.WM_APP+1,0,0)
            prompts.clear()
            result=turn(presence.Conversation(text="keela right" if mode=="grid" else "keela",choice=reply["choice"]))
            assert ("bottom right position" if mode=="grid" else "bottom position") in prompts[0],prompts
            assert "expired" in turn(presence.Conversation(text="second",choice=reply["choice"]))["reply"]
            if mode=="stale":
                assert "changed" in result["reply"] and gui.GetWindowText(hwnd)=="Visual test 0",result
                return
            mode="success"
        elif mode=="resume":
            # Change only the input timestamp. OCR, target validation, SendInput,
            # the owner-drawn response and its verification run on Windows.
            with monkeypatch.context() as paused:
                ticks=iter([10,11])
                paused.setattr(win32api,"GetLastInputInfo",lambda:next(ticks))
                reply=turn(presence.Conversation(text=command))
            assert reply["choices"]==["Continue"] and "input" in reply["reply"],reply
            assert gui.GetWindowText(hwnd)=="Visual test 0"
            assert len(prompts)==1
            prompts.clear()
            result=turn(presence.Conversation(text="continue",choice=reply["choice"]))
            assert "expired" in turn(presence.Conversation(text="continue",choice=reply["choice"]))["reply"]
            mode="success"
        elif mode=="correct_drop":
            reply=turn(presence.Conversation(text=command))
            assert "drop target" in reply["reply"] and reply["choices"]==["Test Window"],reply
            assert gui.GetWindowText(hwnd)=="Visual test 0"
            prompts.clear()
            result=turn(presence.Conversation(text="first",choice=reply["choice"]))
            assert "test window" in prompts[0].lower()
        elif mode in ("clarify","natural"):
            command=command.replace("Show Results","Show Reslts")
            if mode=="natural":
                command=command.replace("Mouse click","Click")
            reply=turn(presence.Conversation(text=command))
            assert "1. show results" in reply["reply"].lower(),reply
            assert gui.GetWindowText(hwnd)=="Visual test 0"
            prompts.clear()
            result=turn(presence.Conversation(text="first",choice=reply["choice"]))
            mode="success"
        else:
            result=turn(presence.Conversation(text=command))
        from contextlib import closing
        with closing(live_learning.store()) as learning:
            records=learning.list()
        if records:
            assert records[0]["verification"]=={"method":"window_text_transition","verified":True}
            assert "show results" not in str(records).lower() and "results ready" not in str(records).lower()
        if mode=="ordinary":
            assert len(prompts)==1 and "visual text match" in prompts[0]
            assert gui.GetWindowText(hwnd)=="Visual test 1",result
            assert not records and "Sent one visual click" in result["reply"]
            return
        if mode=="hover":
            assert not prompts
        else:
            assert len(prompts)==1 and "text recognition" in prompts[0]
        if mode in gestures:
            assert not records
            assert bool(result.get("verified"))==(mode!="missing_drop"),result
            assert gui.GetWindowText(hwnd)=="Visual test "+str(int(mode!="missing_drop")),result
            if mode=="missing_drop":
                assert "drop target" in result["reply"]
            return
        assert gui.GetWindowText(hwnd)=="Visual test "+str(int(mode in ("success","unchanged"))),result
        assert bool(result.get("verified"))==(mode=="success"),result
        assert len(records)==int(mode=="success")
        if mode=="hover":
            x,y=gui.ScreenToClient(hwnd,gui.GetCursorPos())
            assert 180<x<400 and 30<y<100,result
        if mode=="unchanged":
            assert "didn't repeat" in result["reply"]
    finally:
        if hwnd and gui.IsWindow(hwnd):
            if gui.WindowFromPoint(gui.GetCursorPos())==hwnd:
                win32api.SetCursorPos(start)
            gui.PostMessage(hwnd,win32con.WM_CLOSE,0,0)
        child.wait(timeout=5)
        if helper:
            helper.terminate()
            helper.wait(timeout=5)

def test_tanglish_follow_up(turn,monkeypatch):
    launched=[]
    monkeypatch.setattr(presence,"launch",lambda app,folder:launched.append((app,folder)) or True)
    assert turn("குரோம் திற")["choice"].startswith("chrome-")
    assert turn("Chrome open pannunga")["choice"].startswith("chrome-")
    for response in ["rendu","second one","இரண்டு","rendu profile open pannu"]:
        turn(response,choice=turn("open chrome")["choice"])
    turn("Chrome la rendu profile open pannu")
    assert launched==[("chrome","Profile 8")]*5
    assert live_pointer.parse("paint la brushes mouse click pannu")==("paint","label",("brushes",""))
    assert live_pointer.parse("chrome la keela scroll pannu")==("chrome","scroll",-3)
    assert live_pointer.without_app("click on brushes")==("unspecified","label",("brushes",""))
    assert not live_pointer.without_app("click brushes then save")

def test_open_missing_and_keep_action(turn,monkeypatch):
    from backend import app_work
    from types import SimpleNamespace
    calls=[]
    targets=[]
    monkeypatch.setattr(app_work,"find_windows",lambda name:list(targets))
    def launch(name,profile=None):
        calls.append((name,profile))
        targets.append(SimpleNamespace(hwnd=91))
        return True
    monkeypatch.setattr(presence,"launch",launch)
    question=turn("scroll down in chrome")
    assert "Which Chrome profile" in question["reply"] and not calls
    assert "Cancelled" in turn("cancel",choice=question["choice"])["reply"]
    assert not calls
    question=turn("scroll down in chrome")
    original=live_pointer.operate
    def continue_gesture(request,stop,confirm,profile=None):
        assert request==("chrome","scroll",-3)
        assert live_pointer.open_target(request,stop,profile)==targets
        return "Sent a mouse scroll"
    monkeypatch.setattr(live_pointer,"operate",continue_gesture)
    assert "Sent" in turn("open 2 profile",choice=question["choice"])["reply"]
    assert calls==[("chrome","Profile 8")] and browser_choice.preference()=="Profile 8"
    assert "expired" in turn("two",choice=question["choice"])["reply"]
    monkeypatch.setattr(live_pointer,"operate",original)
    targets.clear()
    question=turn("hover over help in chrome")
    monkeypatch.setattr(browser_choice,"profiles",lambda:[("Default","Changed")])
    assert "changed" in turn("two",choice=question["choice"])["reply"]
    assert len(calls)==1


def test_dont_launch_for_unsafe_or_unverified_targets(turn,monkeypatch):
    from backend import app_work
    monkeypatch.setattr(app_work,"find_windows",lambda name:[])
    assert "manual" in turn("scroll down in powershell")["reply"]
    assert "manual" in turn("mouse click password in chrome")["reply"]
    assert "No gesture" in turn("click 10 10 in paint")["reply"]
    monkeypatch.setattr(presence,"launch",lambda *a:False)
    assert "No gesture" in turn("hover over Brushes in Paint")["reply"]

def test_restore_before_mouse_and_stop_on_change(turn,monkeypatch):
    from backend import app_work, desktop_context
    import win32gui,win32con
    target=desktop_context.Target(42,10,"mspaint")
    monkeypatch.setattr(app_work,"find_windows",lambda name:[target])
    monkeypatch.setattr(win32gui,"IsIconic",lambda h:True)
    monkeypatch.setattr(desktop_context,"target_for",lambda h,include_minimized=False:target if include_minimized else None)
    seen=[]
    monkeypatch.setattr(win32gui,"ShowWindow",lambda h,flag:seen.append((h,flag)))
    assert "coordinates" in turn("click 100 100 in paint")["reply"]
    assert not seen
    assert "unavailable" in turn("scroll down in paint")["reply"]
    assert seen==[(42,win32con.SW_RESTORE)]

def test_rank_only_unique_safe_suggestions():
    from backend.app_work import SENSITIVE
    rank=live_pointer.rank_controls
    assert rank("bruhses","",["Brushes","Brushes menu","Brushes password"],["Brushes"],SENSITIVE)[0]=="Brushes"
    assert rank("bruhses","",["Brushes","BRUSHES"],["Brushes"],SENSITIVE)==[]
    assert rank("bruhses","done",["Brushes","Done"],[],SENSITIVE)==[]
    assert rank("bruhses","",["Brushes"],["Brushes 123456","Brushes @work"],SENSITIVE)==["Brushes"]


def test_clarify_control_rebind_and_expire(turn,monkeypatch):
    from backend import desktop_context
    import win32gui,os,psutil
    target=desktop_context.Target(123,os.getpid(),"paint")
    monkeypatch.setattr(desktop_context,"target_for",lambda h:target)
    monkeypatch.setattr(win32gui,"GetWindowText",lambda h:"First window")
    calls=[]
    def request():
        return live_pointer.suggest_controls(("paint","label",("bruhses","palette")),target,
            dict(hwnd=123,pid=target.pid,born=psutil.Process().create_time()),["brushes"],
            lambda:None,lambda data,stop:(True,["Brushes"]))
    question=request()
    assert "1. Brushes" in question["reply"] and "mouse-" in question["choice"]
    monkeypatch.setattr(live_pointer,"operate",lambda req,stop,confirm,selected:calls.append((req,selected)) or "Sent a mouse click")
    question=turn("9",choice=question["choice"])
    assert not calls
    assert "Sent" in turn("first one",choice=question["choice"])["reply"]
    assert calls==[(("paint","label",("Brushes","palette")),target)]
    assert "expired" in turn("1",choice=question["choice"])["reply"]
    question=request()
    monkeypatch.setattr(win32gui,"GetWindowText",lambda h:"Different window")
    assert "changed" in turn("one",choice=question["choice"])["reply"]
    assert len(calls)==1

@pytest.mark.parametrize("command",["Click Show Reslts in python", "Mouse click Show Reslts in python"])
def test_turn_clarification_before_any_gesture(turn,monkeypatch,command):
    import os,win32gui
    from backend import desktop_context,app_controls,app_work
    target=desktop_context.Target(101,os.getpid(),"python")
    monkeypatch.setattr(desktop_context,"target_for",lambda *args:target)
    monkeypatch.setattr(app_work,"find_windows",lambda *args:[target])
    monkeypatch.setattr(win32gui,"GetWindowText",lambda h:"Example app")
    monkeypatch.setattr(win32gui,"IsIconic",lambda h:False)
    monkeypatch.setattr(win32gui,"IsWindowEnabled",lambda h:True)
    monkeypatch.setattr(win32gui,"GetClientRect",lambda h:(0,0,600,350))
    monkeypatch.setattr(win32gui,"ClientToScreen",lambda h,p:p)
    monkeypatch.setattr(win32gui,"GetForegroundWindow",lambda:101)
    requests=[]
    def worker(data,stop):
        requests.append(data["verb"])
        if data.get("visual"):
            assert data["alternatives"]
            return False,{"nearby":["Show Results"]}
        if data["verb"]=="alternatives":
            return True,["Show Results","Show Results Password"]
        assert data["verb"] in ("click","locate")
        return False,"no_accessible_target" if data["verb"]=="locate" else "no_accessible_button"
    monkeypatch.setattr(app_controls,"request_worker",worker)
    monkeypatch.setattr(presence,"confirm",lambda *args:True)
    question=turn(command)
    assert question["choices"]==["Show Results"],question
    assert requests[-1]=="alternatives"
    monkeypatch.setattr(presence,"confirm",lambda *args:False)
    assert "declined" in turn("1",choice=question["choice"])["reply"]
    assert len(requests)==3


def test_window_retry_and_spoken_number(turn,monkeypatch):
    import os,win32gui
    from backend.desktop_context import Target
    targets=[Target(i,os.getpid(),"paint") for i in (81,82)]
    monkeypatch.setattr(win32gui,"GetWindowText",lambda h:"Document "+str(h))
    selected=[]
    monkeypatch.setattr(live_pointer,"operate",lambda req,stop,confirm,target:selected.append(target) or "Moved")
    question=live_pointer.ask(("paint","hover",("brushes","")),targets)
    retry=turn("window nine",choice=question["choice"])
    assert retry["choices"]==question["choices"] and not selected
    assert "Moved" in turn("open the second window",choice=retry["choice"])["reply"]
    assert selected==targets[1:]
    assert live_pointer.choice_number("rendu",[])==2
    assert live_pointer.choice_number("choose number ten",[])==10
    assert live_pointer.choice_number("Draft",["Draft","Draft"])==0


def test_named_gestures(turn):
    parse=live_pointer.parse
    assert parse("Planner la Draft irunthu Ready ku drag pannu")==("planner","label_drag",("draft","ready",""))
    assert parse("Files la Archive right click pannunga")==("files","label_right",("archive",""))
    assert turn("drag and drop Draft onto Ready")["choice"].startswith("mouse-")
    assert parse("drag Draft to Ready in Planner")==("planner","label_drag",("draft","ready",""))
    assert parse("Drag and drop Report onto Folder in Files and verify Moved appears")==("files","label_drag",("report","folder","moved"))
    assert parse("double-click on Archive in Files")==("files","label_double",("archive",""))
    assert parse("right click Archive in Files")==("files","label_right",("archive",""))
    assert parse("right click at 10 50 in Files")==("files","right click",[(10,50)])
    assert parse("drag from 10 50 to 50 60 in Files")==("files","drag",[(10,50),(50,60)])
    assert "sensitive" in turn("drag Draft to Password in Files")["reply"]
    assert turn("double click Archive")["choice"].startswith("mouse-")


def test_keyboard_commands(turn,monkeypatch):
    from backend.live_pointer import parse
    assert parse("Press Ctrl+A in Notepad")==("notepad","keys",("select all",))
    assert parse("Press Control plus F in Chrome")==("chrome","keys",("find",))
    assert parse("Notepad la ctrl a press pannu")==("notepad","keys",("select all",))
    assert parse("Press Tab then Shift Tab in Editor")==("editor","keys",("next field","previous field"))
    assert parse("Select all and copy in Editor")==("editor","keys",("select all","copy"))
    assert not parse("Press Ctrl+Alt+Delete in Notepad")
    assert not parse("Press Tab then paste then Enter in Editor")
    with pytest.raises(HTTPException) as denied:
        turn("Press Tab in Notepad",remote=True)
    assert denied.value.status_code==403
    assert "manual" in turn("Paste in PowerShell")["reply"]
    prompt=turn("Press Ctrl+A")
    assert "keyboard" in prompt["reply"]
    requests=[]
    monkeypatch.setattr(live_pointer,"operate",lambda req,*_:requests.append(req) or "Sent test")
    assert "Sent" in turn("Notepad",choice=prompt["choice"])["reply"]
    assert requests==[("notepad","keys",("select all",))]
    assert "expired" in turn("Notepad",choice=prompt["choice"])["reply"]


@pytest.mark.skipif(os.getenv("AERIS_INTERACTIVE_FIXTURE")!="1",reason="Use check-live.py --mode interactive for real keyboard input")
@pytest.mark.skipif(__import__("sys").platform!="win32", reason="Windows native focus and input")
def test_keyboard_fields(turn,monkeypatch):
    import subprocess,sys,win32gui as gui,win32con as con,win32clipboard,time
    from pathlib import Path
    from backend import live_apps,desktop_context
    child=subprocess.Popen([sys.executable,"-I",str(Path(__file__).with_name("visual_fixture.py")),"keyboard"],
                           stdout=subprocess.PIPE,creationflags=subprocess.CREATE_NO_WINDOW)
    hwnd=None
    try:
        hwnd=int(child.stdout.readline())
        target=desktop_context.target_for(hwnd)
        assert target and gui.GetClassName(hwnd)=="AerisVisualFixture"
        monkeypatch.setattr(live_apps,"windows",lambda:[target])
        deadline=time.monotonic()+2
        while gui.GetForegroundWindow()!=hwnd and time.monotonic()<deadline:
            try:
                gui.SetForegroundWindow(hwnd)
            except gui.error:
                time.sleep(.1)
        assert gui.GetForegroundWindow()==hwnd
        prompts=[]
        monkeypatch.setattr(presence,"confirm",lambda *args:prompts.append(args) or True)
        inserted=turn("Type in python: Aeris  Test")
        assert inserted["private"] and "Verified the inserted text" in inserted["reply"],inserted
        assert "Aeris  Test" in prompts[0][1] and "Aeris  Test" not in str(inserted)
        field=gui.GetDlgItem(hwnd,101)
        assert gui.SendMessage(field,con.WM_GETTEXTLENGTH,0,0)==16
        original_selection=gui.SendMessage(field,con.EM_GETSEL,0,0)
        with monkeypatch.context() as paused:
            paused.setattr(gui,"GetForegroundWindow",lambda:0)
            paused.setattr(gui,"SetForegroundWindow",lambda h:None)
            question=turn("Select all in python")
            assert question["choices"]==["Continue"],question
            assert "choice" not in turn("Type in python: Do not save")
            assert "choice" not in turn("Paste in python")
            assert "choice" not in turn("Press Tab then Ctrl+A in python")
        assert gui.SendMessage(field,con.EM_GETSEL,0,0)==original_selection
        assert "Selected all text" in turn("1",choice=question["choice"])["reply"]
        assert gui.SendMessage(field,con.EM_GETSEL,0,0)==16<<16
        gui.SendMessage(field,con.EM_SETSEL,original_selection&65535,original_selection>>16)
        response=turn("Press Tab then Ctrl+A in python")
        assert "Selected all text" in response["reply"],response
        assert gui.SendMessage(gui.GetDlgItem(hwnd,102),con.EM_GETSEL,0,0)==6<<16
        assert "Clear the selection" in turn('Type "Another" in python')["reply"]
        assert "previous field" in turn("Press shift tab in python")["reply"]
        assert "Selected all" in turn("Select all in python")["reply"]
        seen=[]
        monkeypatch.setattr(presence,"confirm",lambda *args:seen.append(args) or False)
        assert "declined" in turn("Copy in python")["reply"]
        assert gui.GetWindowText(hwnd)=="Visual test 0"
        monkeypatch.setattr(presence,"confirm",lambda *args:True)
        assert "verify" in turn("Press Ctrl+C in python")["reply"]
        assert gui.GetWindowText(hwnd)=="Clipboard message "+str(con.WM_COPY)
        monkeypatch.setattr(win32clipboard,"IsClipboardFormatAvailable",lambda *_:True)
        assert "verify" in turn("Paste in python")["reply"]
        assert gui.GetWindowText(hwnd)=="Clipboard message "+str(con.WM_PASTE)
        assert "next field" in turn("Press Tab then Tab in python")["reply"]
        assert "password" in turn("Copy in python")["reply"]
        assert "password" in turn("Type in python: Hello")["reply"]
        assert gui.GetWindowText(hwnd)=="Clipboard message "+str(con.WM_PASTE)
    finally:
        if hwnd and gui.IsWindow(hwnd):
            gui.PostMessage(hwnd,con.WM_CLOSE,0,0)
        child.wait(timeout=5)


@pytest.mark.parametrize("delivery,expected", [
    ([2], [[2,4]]), ([0], [[2,4]]), ([1,1], [[2,4],[4]]), ([1,0], [[2,4],[4]])
])
def test_mouse_batch_never_retries_press(delivery,expected):
    from backend.computer.native_pointer import click_once
    packets=[]
    class Transport:
        def SendInput(self,count,batch,size):
            packets.append([batch[i].mi.dwFlags for i in range(count)])
            return delivery[len(packets)-1]
    if delivery==[2]:
        click_once(2,4,Transport())
    else:
        with pytest.raises(InterruptedError):
            click_once(2,4,Transport())
    assert packets==expected


@pytest.mark.parametrize("outcome",["changed","success","unchanged"])
def test_control_during_ocr_does_not_repeat(turn,monkeypatch,outcome):
    import os
    import win32api as api,win32gui as gui,win32process as proc
    from backend import desktop_context,app_work,app_controls
    from backend.computer import native_pointer
    target=desktop_context.Target(91,os.getpid(),"paint")
    monkeypatch.setattr(app_work,"find_windows",lambda app:[target])
    monkeypatch.setattr(desktop_context,"target_for",lambda *a:target)
    monkeypatch.setattr(gui,"GetWindowText",lambda h:"Drawing")
    monkeypatch.setattr(gui,"GetForegroundWindow",lambda:91)
    monkeypatch.setattr(gui,"IsIconic",lambda hwnd:False)
    monkeypatch.setattr(gui,"IsWindowEnabled",lambda hwnd:True)
    monkeypatch.setattr(gui,"GetClientRect",lambda hwnd:(0,0,500,500))
    monkeypatch.setattr(gui,"ClientToScreen",lambda h,p:p)
    monkeypatch.setattr(gui,"WindowFromPoint",lambda p:91)
    monkeypatch.setattr(proc,"GetWindowThreadProcessId",lambda h:(1,os.getpid()))
    monkeypatch.setattr(api,"GetAsyncKeyState",lambda key:0)
    moves=[]
    clicks=[]
    monkeypatch.setattr(api,"SetCursorPos",moves.append)
    monkeypatch.setattr(gui,"GetCursorPos",lambda:moves[-1])
    monkeypatch.setattr(api,"mouse_event",lambda *args:pytest.fail("unexpected legacy click"))
    monkeypatch.setattr(native_pointer,"click_once",lambda down,up:clicks.append((down,up)))
    stamp=[12]
    monkeypatch.setattr(api,"GetLastInputInfo",lambda:stamp[0])
    def locate(*args):
        if outcome=="changed":
            stamp[0]+=1
        return True,(72,100)
    monkeypatch.setattr(live_pointer,"locate_control",locate)
    monkeypatch.setattr(app_controls,"request_worker",lambda *a:(outcome=="success",""))
    monkeypatch.setattr(presence,"confirm",lambda *a:True)
    result=turn("Mouse click Show Results in paint and verify Results Ready appears")
    assert bool(result.get("verified"))==(outcome=="success"),result
    assert clicks==([] if outcome=="changed" else [(2,4)]),result
    assert moves==([] if outcome=="changed" else [(72,100)])
    if outcome!="changed":
        assert "choice" not in result
        return
    assert result["choices"]==["Continue"]
    key=result["choice"]
    monkeypatch.setattr(live_pointer,"locate_control",lambda *a:(True,(120,150)))
    monkeypatch.setattr(app_controls,"request_worker",lambda *a:(True,""))
    assert turn("continue",choice=key,conversation_only=True)["verified"]
    assert moves==[(120,150)] and clicks==[(2,4)]
    assert "expired" in turn("continue",choice=key)["reply"]
    assert clicks==[(2,4)]


def test_profile_question_cannot_be_reordered_replayed_or_cross_devices(turn,monkeypatch):
    first=turn("open chrome")
    assert "_profiles" not in first
    assert "expired" in turn("2",choice=first["choice"],remote=True)["reply"]
    second=turn("open chrome")
    assert second["choice"]!=first["choice"]
    before=browser_choice.profiles()
    monkeypatch.setattr(browser_choice,"profiles",lambda:[before[1],before[0],before[2]])
    refreshed=turn("open 2 profile",choice=second["choice"])
    assert "changed" in refreshed["reply"] and "changed" in refreshed["spoken_summary"]
    assert refreshed["choices"]==["Work","First user","Other"]
    assert refreshed["choice"]!=second["choice"] and "_profiles" not in refreshed
    assert "expired" in turn("2",choice=second["choice"])["reply"]
    assert "expired" in turn("2",choice="chrome")["reply"]
    assert not browser_choice.preference()
    launches=[]
    monkeypatch.setattr(presence,"launch",lambda app,folder:launches.append((app,folder)) or True)
    turn("rendu",choice=refreshed["choice"])
    assert launches==[("chrome","Default")]


def test_profile_rechecked_after_remote_approval(turn,monkeypatch):
    first=turn("open chrome",remote=True)
    assert first["choices"]==["1","2","3"]
    def confirm(*args):
        monkeypatch.setattr(browser_choice,"profiles",lambda:[("Default","Home")])
        return True
    monkeypatch.setattr(presence,"confirm",confirm)
    new=turn("2",choice=first["choice"],remote=True)
    assert "changed" in new["reply"] and new["choices"]==["1"]
    assert "Home" not in str(new) and "Default" not in str(new)


def test_profile_question_expiry_and_concurrent_prompts(turn,monkeypatch):
    first=turn("open chrome")
    second=turn("open chrome")
    assert "Cancelled" in turn("cancel",choice=first["choice"])["reply"]
    assert "expired" in turn("two",choice=first["choice"])["reply"]
    key=second["choice"]
    _,remote,profiles=browser_choice._questions[key]
    monkeypatch.setitem(browser_choice._questions,key,(0,remote,profiles))
    assert "expired" in turn("Work",choice=key)["reply"]


@pytest.mark.parametrize("answer",["cancel","new title","not sure","expired","continue"])
def test_focus_recovery_bound_to_original_window(turn,monkeypatch,answer):
    import os,win32gui as gui
    from backend import desktop_context,app_work
    target=desktop_context.Target(91,os.getpid(),"paint")
    monkeypatch.setattr(app_work,"find_windows",lambda app:[target])
    monkeypatch.setattr(desktop_context,"target_for",lambda *a:target)
    monkeypatch.setattr(gui,"GetWindowText",lambda h:"Drawing")
    monkeypatch.setattr(gui,"IsIconic",lambda hwnd:False)
    monkeypatch.setattr(gui,"IsWindowEnabled",lambda hwnd:True)
    monkeypatch.setattr(gui,"GetClientRect",lambda hwnd:(0,0,500,500))
    monkeypatch.setattr(gui,"GetForegroundWindow",lambda:92)
    monkeypatch.setattr(gui,"SetForegroundWindow",lambda h:None)
    result=turn("Hover over Brushes in Paint")
    assert result["choices"]==["Continue"] and "front" in result["reply"]
    key=result["choice"]
    calls=[]
    monkeypatch.setattr(live_pointer,"operate",lambda req,stop,confirm,selected:calls.append((req,selected)) or "Moved the pointer")
    if answer=="new title":
        monkeypatch.setattr(gui,"GetWindowText",lambda h:"Second drawing")
    if answer=="expired":
        monkeypatch.setattr(live_pointer,"time",type("Clock",(),{"monotonic":lambda:float("inf")}))
    turn(answer if answer in ("cancel","not sure") else "1",choice=key)
    expected=[(("paint","hover",("brushes","")),target)] if answer=="continue" else []
    assert calls==expected
    assert "expired" in turn("1",choice=key)["reply"]


def test_registered_phone_profile_without_second_prompt(turn,monkeypatch):
    launched=[]
    monkeypatch.setattr(presence,"launch",lambda app,folder:launched.append((app,folder)) or True)
    def phone(words,**kwargs):
        return turn(words,remote=True,registered=True,conversation_only=True,**kwargs)
    question=phone("Open Chrome")
    assert question["choices"]==["1","2","3"] and "Work" not in str(question)
    assert "opened" in phone("two",choice=question["choice"])["reply"]
    assert "expired" in phone("two",choice=question["choice"])["reply"]
    assert "opened" in phone("Open Chrome profile 3")["reply"]
    question=phone("Open Chrome")
    monkeypatch.setattr(browser_choice,"profiles",lambda:[("Default","Personal")])
    assert "changed" in phone("two",choice=question["choice"])["reply"]
    assert launched==[("chrome","Profile 8"),("chrome","Profile 4")]
    assert not browser_choice.preference()
    assert "Saved task" in phone("Add task order milk")["reply"]
    assert "Saved reminder" in phone("Remind me in 10 minutes to order milk")["reply"]
    assert phone("List notes").get("suggestion")
    for app in live_skills.APPS:
        assert not presence.needs_confirmation([presence.Step("open",app)],"a registered device")
    assert presence.needs_confirmation([presence.Step("open","chrome"),presence.Step("list notes")],"a registered device")
    assert presence.needs_confirmation([presence.Step("open","chrome")],"a paired browser")


def test_batch_profile_before_any_effect(turn,monkeypatch,chrome_launch):
    launched=chrome_launch
    batch="Add task First then Open Chrome then Add task Second"
    question=turn(batch)
    assert "3-step" in question["reply"] and "_plan" not in question
    assert "First" not in turn("List tasks")["reply"] and not launched
    retry=turn("12",choice=question["choice"])
    assert "3-step" in retry["reply"] and not launched
    done=turn("open 2 profile",choice=retry["choice"])
    assert launched==[("chrome","Profile 8")]
    assert done["reply"].splitlines()==["Saved task #1","Verified Chrome profile 2 after launch.","Saved task #2"]
    assert "expired" in turn("2",choice=retry["choice"])["reply"]
    assert browser_choice.preference()=="Profile 8" and len(launched)==1
    tasks=turn("List tasks")["reply"]
    assert tasks.count("First")==tasks.count("Second")==1


@pytest.mark.parametrize("batch",[True,False])
def test_stale_profile_never_remembered(turn,monkeypatch,batch):
    from backend import desktop_context
    monkeypatch.setattr(presence,"launch",lambda *_:51)
    monkeypatch.setattr(desktop_context,"target_for",lambda *_:None)
    question=turn("Open Chrome then add task After" if batch else "Open Chrome")
    result=turn("second",choice=question["choice"])
    assert not result.get("verified") and "Verified" not in result["reply"]
    assert not browser_choice.preference() and "After" not in turn("List tasks")["reply"]


def test_batch_profile_reorder_and_failure(turn,monkeypatch):
    batch="Open Chrome then Add task Finished"
    first=turn(batch)
    before=browser_choice.profiles()
    monkeypatch.setattr(browser_choice,"profiles",lambda:list(reversed(before)))
    updated=turn("1",choice=first["choice"])
    assert "changed" in updated["reply"] and "2-step" in updated["reply"]
    calls=[]
    monkeypatch.setattr(presence,"launch",lambda *args:calls.append(args) or False)
    result=turn("1",choice=updated["choice"])
    assert calls==[("chrome","Profile 4")] and "could not verify" in result["reply"]
    assert not browser_choice.preference() and "Finished" not in turn("List tasks")["reply"]
    assert "Cancelled" in turn("cancel",choice=turn(batch)["choice"])["reply"]
    assert len(calls)==1


def test_batch_recheck_condition(turn,monkeypatch):
    monkeypatch.setattr(presence,"app_windows",lambda _:({42},0))
    first=turn("If Paint is open then Open Chrome then Add task Started otherwise List tasks")
    monkeypatch.setattr(presence,"app_windows",lambda _:(set(),0))
    result=turn("2",choice=first["choice"])
    assert "condition changed" in result["reply"] and not result["verified"]
    assert "Started" not in turn("List tasks")["reply"]


def test_batch_bound_to_registered_phone(turn,monkeypatch):
    from backend.drawing_revision import phone_session
    def phone(text,**kw):
        return turn(text,remote=True,registered=True,**kw)
    command="Open Chrome then Add task Water plants"
    launched=[]
    monkeypatch.setattr(presence,"launch",lambda *args:launched.append(args) or True)
    with phone_session("a"*64):
        question=phone(command)
        assert "Work" not in question["reply"] and not launched
    with phone_session("b"*64):
        assert "another device" in phone("2",choice=question["choice"])["reply"]
        assert not launched
    with phone_session("a"*64):
        result=phone("2",choice=phone(command)["choice"])
        assert "Saved task" in result["reply"]
        assert launched==[("chrome","Profile 8")] and not browser_choice.preference()


@pytest.mark.parametrize("change",["ready","input","switch","replaced","denied","stop"])
def test_focus_transition(monkeypatch,change):
    from backend import desktop_context as context
    import win32gui as gui,win32api as api
    from types import SimpleNamespace
    state=SimpleNamespace(now=0,foreground=10,stamp=12,valid=True)
    calls=[]
    def advance(seconds):
        state.now+=seconds
        if state.now>.3:
            if change=="input":
                state.stamp+=1
            if change=="replaced":
                state.valid=False
            if change!="denied":
                state.foreground=30 if change=="switch" else 20
    def stop():
        if change=="stop" and state.now>.1:
            raise InterruptedError()
    monkeypatch.setattr(context,"time",SimpleNamespace(monotonic=lambda:state.now,sleep=advance))
    monkeypatch.setattr(gui,"GetForegroundWindow",lambda:state.foreground)
    monkeypatch.setattr(gui,"SetForegroundWindow",calls.append)
    monkeypatch.setattr(api,"GetLastInputInfo",lambda:state.stamp)
    if change=="stop":
        with pytest.raises(InterruptedError):
            context.focus_for_input(20,lambda:state.valid,stop)
    else:
        assert context.focus_for_input(20,lambda:state.valid,stop)==(change=="ready")
    assert calls==[20] and state.now<.85


def test_scroll_resume_checks_original_target(turn,monkeypatch):
    import os,win32gui as gui,win32api as api
    from backend import desktop_context as context,app_work
    target=context.Target(91,os.getpid(),"paint")
    monkeypatch.setattr(app_work,"find_windows",lambda app:[target])
    monkeypatch.setattr(context,"target_for",lambda *args:target)
    monkeypatch.setattr(context,"focus_for_input",lambda *args:False)
    monkeypatch.setattr(gui,"GetWindowText",lambda _: "Drawing")
    monkeypatch.setattr(gui,"IsIconic",lambda _:False)
    monkeypatch.setattr(gui,"IsWindowEnabled",lambda _:True)
    monkeypatch.setattr(gui,"GetClientRect",lambda _:(0,0,500,500))
    monkeypatch.setattr(api,"SetCursorPos",lambda *_:pytest.fail("unexpected movement"))
    monkeypatch.setattr(api,"mouse_event",lambda *_:pytest.fail("unexpected scroll"))
    result=turn("Scroll down in Paint")
    assert result["choices"]==["Continue"]
    monkeypatch.setattr(gui,"GetWindowText",lambda _: "Different drawing")
    assert "window changed" in turn("Continue",choice=result["choice"])["reply"]
    assert "expired" in turn("Continue",choice=result["choice"])["reply"]


@pytest.mark.parametrize("mode",["blank","occupied","keyboard","ambiguous","readonly","protected","multiline","compose","compose_export","save_copy","changed_copy"]+
                         (["email_live","checklist_live"] if __import__("os").getenv("AERIS_DRAFT_TEST")=="1" else []))
def test_notepad_draft_native_editor(turn,monkeypatch,mode,tmp_path):
    import ctypes,subprocess,sys,win32gui as gui,win32con as con
    from pathlib import Path
    from dataclasses import replace
    from backend import desktop_context
    monkeypatch.setattr(desktop_context,"focus_for_input",lambda *_:pytest.fail("Unexpected focus request"))
    monkeypatch.delenv("AERIS_INTERACTIVE_FIXTURE",raising=False)
    fixture="blank" if mode in ("multiline","compose","compose_export") or mode.endswith(("_live","_copy")) else mode
    child=subprocess.Popen([sys.executable,"-I",str(Path(__file__).with_name("visual_fixture.py")),fixture],
                           stdout=subprocess.PIPE,creationflags=subprocess.CREATE_NO_WINDOW)
    hwnd=None
    try:
        hwnd=int(child.stdout.readline())
        actual=desktop_context.target_for(hwnd)
        assert actual and gui.GetClassName(hwnd)=="AerisVisualFixture"
        target=replace(actual,exe="notepad")
        monkeypatch.setattr(desktop_context,"target_for",lambda h,*args:target if h==hwnd else None)
        monkeypatch.setattr(presence,"app_windows",lambda name:({7},7))
        monkeypatch.setattr(presence,"launch",lambda name:hwnd if name=="notepad" else pytest.fail(name))
        text="வணக்கம்  Aeris 🌻 then open Paint!"
        if mode=="multiline":
            text="Team  update\n\nவணக்கம் 🌻\nthen open Chrome then list tasks"
        if mode.endswith("_copy"):
            from backend import desktop_research,notepad_file
            monkeypatch.setattr(desktop_research,"target_dir",lambda:tmp_path)
            monkeypatch.setattr(notepad_file,"show",lambda *args:None)
            result=turn('Open Notepad and type "'+text+'"')
            assert result["verified"]
            if mode=="changed_copy":
                changed=ctypes.create_unicode_buffer("Changed")
                gui.SendMessage(gui.GetDlgItem(hwnd,101),con.WM_SETTEXT,0,ctypes.addressof(changed))
                assert notepad_file.editor_matches(hwnd,"Changed")
            saved=turn("Save it as Greeting on my desktop",window_ref=result["window_ref"])
            assert saved["private"] and text not in str(saved)
            path=tmp_path/"Greeting.txt"
            if mode=="changed_copy":
                assert not path.exists() and "changed" in saved["reply"]
            else:
                assert path.read_text("utf-8")==text and "Saved and verified" in saved["reply"]
            assert not turn("Save it as Copy on my desktop",window_ref=result["window_ref"])["verified"]
            assert not (tmp_path/"Copy.txt").exists()
            return
        if mode.endswith("_live"):
            result=turn("Draft a polite email to the team asking to reschedule the meeting to Friday in Notepad"
                        if mode=="email_live" else "Open Notepad and write a checklist for preparing a science exhibition")
        elif mode in ("compose","compose_export"):
            import json
            from backend import desktop_research
            monkeypatch.setattr(desktop_research,"target_dir",lambda:tmp_path)
            text="Hi team,\n\nPlease review the schedule.\n\nThanks!"
            monkeypatch.setattr(presence,"answer",lambda *a,**k:json.dumps({"draft":text}))
            command="Draft a polite email to the team asking for a schedule review in Notepad"
            result=turn(command+(" and save it as Word on my desktop" if mode=="compose_export" else ""))
        else:
            result=turn('Open Notepad and type "'+text+'"')
        assert result["private"] and text not in str(result)
        field=gui.GetDlgItem(hwnd,101)
        check=ctypes.create_unicode_buffer(3000)
        gui.SendMessage(field,con.WM_GETTEXT,len(check),ctypes.addressof(check))
        if mode.endswith("_live"):
            assert result["verified"] and result["window_ref"] and check.value not in str(result)
            if mode=="email_live":
                assert "Friday" in check.value and "conflict" not in check.value.lower() and "\r\n" in check.value
            else:
                assert len(check.value.splitlines())>=2 and all(line.startswith("[ ] ") for line in check.value.splitlines())
        elif mode=="compose_export":
            from docx import Document
            assert result["verified"],result
            path,=tmp_path.glob("*.docx")
            assert check.value.replace("\r\n","\n")==text=="\n".join(p.text for p in Document(path).paragraphs)
        elif mode in ("blank","multiline","compose"):
            assert check.value.replace("\r\n","\n")==text
            assert result["verified"] and result["window_ref"] and "unsaved" in result["reply"],result
        else:
            assert not result["verified"] and check.value==("First" if mode in ("occupied","keyboard") else ""),result
    finally:
        if hwnd and gui.IsWindow(hwnd) and gui.GetClassName(hwnd)=="AerisVisualFixture":
            gui.PostMessage(hwnd,con.WM_CLOSE,0,0)
        try:
            child.wait(timeout=2)
        except subprocess.TimeoutExpired:
            child.terminate()
            child.wait(timeout=5)
        child.stdout.close()


def test_draft_rejects_sensitive_remote_and_reused(turn,monkeypatch):
    monkeypatch.setattr(presence,"app_windows",lambda name:({7},7))
    for text in ["password is example","abc\nxyz","x"*501]:
        assert not turn("Open Notepad then type "+text)["verified"]
    with pytest.raises(HTTPException) as exc:
        turn("Open Notepad then write Hi",remote=True,registered=True)
    assert exc.value.status_code==403
    for handle in (7,True,False):
        monkeypatch.setattr(presence,"launch",lambda name:handle)
        result=turn("Open Notepad and type hello")
        assert not result["verified"] and "No text was sent" in result["reply"]


def test_short_type_request_uses_checked_editor(turn,monkeypatch):
    requests=[]
    def operate(request,*_):
        requests.append(request)
        return "Verified the inserted text."
    monkeypatch.setattr(live_pointer,"operate",operate)
    result=turn("Type Hello  World!")
    assert requests==[("notepad","keys",("insert","Hello  World!"))]
    assert result["private"] and result["verified"] and "Hello" not in str(result)


def test_profile_interruption_preserves_snapshot(turn,monkeypatch):
    monkeypatch.setattr(presence,"answer",lambda *_:pytest.fail("Metadata must stay out of the model"))
    first=turn("Open Chrome")
    key=first["choice"]
    saved=browser_choice._questions[key]
    for text in ("Aeris, how many Chrome profiles are there?","Ethana profiles irukku?","What is a profile?"):
        reply=turn(text,choice=key,conversation_only=True,wake_detected=True)
        assert reply["aside"] and "3" in reply["reply"] and "First user" not in str(reply)
        assert browser_choice._questions[key] is saved
    launched=[]
    monkeypatch.setattr(presence,"launch",lambda app,folder:launched.append((app,folder)) or True)
    turn("second",choice=key)
    assert launched==[("chrome","Profile 8")]
    assert key not in browser_choice._questions

def test_registered_profile_question_scope(turn,monkeypatch):
    from backend.drawing_revision import phone_session
    def phone(text,**kw):
        return turn(text,remote=True,registered=True,**kw)
    with phone_session("a"*64):
        prompt=phone("Open Chrome")
        assert prompt["supports_aside"]
        token=prompt["choice"]
        pending=browser_choice._questions[token]
        for q in ["How many profiles?", "Profile na enna?", "2", "open paint"]:
            result=phone(q,choice=token,choice_question=True)
            assert result["aside"] and "Work" not in result["reply"]
            assert browser_choice._questions[token] is pending
    with phone_session("b"*64):
        assert "no longer available" in phone("How many profiles?",choice=token,choice_question=True)["reply"]
        assert "another device" in phone("2",choice=token)["reply"]
    with phone_session("a"*64):
        assert "3 Chrome profiles" in phone("How many profiles?",choice=token,choice_question=True)["reply"]
        monkeypatch.setitem(browser_choice._questions,token,(0,*pending[1:]))
        assert "no longer available" in phone("How many profiles?",choice=token,choice_question=True)["reply"]
        assert "expired" in phone("2",choice=token)["reply"]
