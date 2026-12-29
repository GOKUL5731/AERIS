import subprocess
import sys
from pathlib import Path
import pytest
from backend import app_controls, live_skills, presence, desktop_context, live_apps


def test_parser():
    for text in (
        "List controls in Notepad",
        "Click Save in Notepad",
        "Select tab Home in Word",
        "Expand View in Explorer",
        "Check Preview in Editor",
        "Uncheck Preview in Editor",
    ):
        (step,) = live_skills.plan(text)
        assert step.kind == "app_control" and step.kind in live_skills.LOCAL_ACTIONS
        assert presence.needs_confirmation([step], "the local dashboard")
    with pytest.raises(ValueError):
        live_skills.plan("Open Paint then click Save in Paint")
    assert app_controls.parse_control("Press Run in My Editor and verify Stop appears") == (
        "press",
        "Run",
        "My Editor",
        "Stop",
    )


def test_tanglish():
    from backend.live_language import normalize_command

    assert normalize_command("Notepad la controls kaatu") == "List controls in Notepad"
    assert normalize_command("Editor la Preview check pannunga") == "check Preview in Editor"


def test_remote():
    with pytest.raises(presence.HTTPException) as exc:
        presence.routes(remote=True).routes[0].endpoint(presence.Conversation(text="List controls in Chrome"))
    assert exc.value.status_code == 403


@pytest.mark.skipif(sys.platform != "win32", reason="Windows accessibility")
def test_real_controls(monkeypatch, tmp_path):
    import win32gui as gui
    import win32con as con

    child = subprocess.Popen(
        [sys.executable, "-I", str(Path(__file__).with_name("control_fixture.py"))],
        stdout=subprocess.PIPE,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    h = None
    try:
        h = int(child.stdout.readline())
        target = desktop_context.target_for(h)
        assert target and gui.GetClassName(h) == "AerisControlTest"
        monkeypatch.setattr(live_apps, "windows", lambda: [target])
        monkeypatch.setattr(presence, "DATA", tmp_path)
        monkeypatch.setattr(presence, "confirm", lambda *_: False)

        def ask(command):
            return presence.routes().routes[0].endpoint(presence.Conversation(text=command))

        def checked():
            return gui.SendMessage(gui.GetDlgItem(h, 101), con.BM_GETCHECK, 0, 0)

        assert "declined" in ask("Check Preview in python")["reply"]
        assert not checked()
        monkeypatch.setattr(presence, "confirm", lambda *_: True)
        labels = ask("List controls in python")
        assert labels["silent"] and "Preview" in labels["reply"], labels
        assert "Verified" in ask("Check Preview in python")["reply"]
        assert checked()
        assert "already" in ask("Check Preview in python")["reply"]
        assert "Verified" in ask("Uncheck Preview in python")["reply"]
        assert not checked()
        assert "Project name" in labels["reply"]
        for i,label in enumerate(["Small","Large"]):
            result=ask("Use python to select option "+label)
            assert "Verified" in result["reply"],result
            assert gui.SendMessage(gui.GetDlgItem(h,120+i),con.BM_GETCHECK,0,0)
        job=ask("Use python to fill Project name with Spring then check Preview")
        assert "Verified 2" in job["reply"],job
        assert checked()
        assert "existing content" in ask("Use python to fill Project name with Summer")["reply"]
        assert "Verified" in ask("Uncheck Preview in python")["reply"]
        assert "unique" in ask("Click Same in python")["reply"]
        assert not gui.IsWindowVisible(gui.GetDlgItem(h, 103)), labels
        assert "Verified" in ask("Click Apply preview in python and verify Done appears")["reply"]
        assert gui.IsWindowVisible(gui.GetDlgItem(h, 103))
        assert "already visible" in ask("Click Apply preview in python and verify Done appears")["reply"]
        assert "Details" in labels["reply"], labels
        assert "Verified" in ask("Select tab Details in python")["reply"]
        assert gui.SendMessage(gui.GetDlgItem(h, 110), 0x130B, 0, 0) == 1

        def local_plan(body, control_plan):
            import json

            rows = json.loads(body.document)
            assert [r["name"] for r in rows].count("Preview") == 1
            return json.dumps(
                {
                    "steps": [
                        next(r["choices"][0] for r in rows if r["name"] == name)
                        for name in ("Preview", "Overview")
                    ]
                }
            )

        monkeypatch.setattr(presence, "answer", local_plan)
        goal = "In python, make preview visible then go to the overview tab"
        prompts = []

        def deny_plan(source, description):
            prompts.append(description)
            return len(prompts) == 1

        monkeypatch.setattr(presence, "confirm", deny_plan)
        assert "declined" in ask(goal)["reply"]
        assert "Preview" in prompts[-1] and "Overview" in prompts[-1]
        assert not checked()

        def concurrent_change(source, description):
            if "Review the AI plan" in description:
                gui.SendMessage(gui.GetDlgItem(h, 101), con.BM_SETCHECK, 1, 0)
            return True

        monkeypatch.setattr(presence, "confirm", concurrent_change)
        assert "changed during review" in ask(goal)["reply"]
        assert gui.SendMessage(gui.GetDlgItem(h, 110), 0x130B, 0, 0) == 1
        gui.SendMessage(gui.GetDlgItem(h, 101), con.BM_SETCHECK, 0, 0)
        monkeypatch.setattr(presence, "confirm", lambda *_: True)
        outcome = ask(goal)
        assert "Verified all 2" in outcome["reply"], outcome
        assert "Preview" in outcome["reply"] and "Preview" not in outcome["spoken_summary"]
        assert checked() and gui.SendMessage(gui.GetDlgItem(h, 110), 0x130B, 0, 0) == 0
        assert "already" in ask(goal)["reply"]
        assert "Preview" not in (tmp_path / "security_audit.jsonl").read_text()
    finally:
        if h and gui.IsWindow(h) and gui.GetClassName(h) == "AerisControlTest":
            gui.PostMessage(h, con.WM_CLOSE, 0, 0)
        child.wait(timeout=5)


@pytest.mark.parametrize(
    "steps",
    [
        ["delete_1"],
        ["check_1", "uncheck_1"],
        ["select_tab_2", "select_tab_3"],
        ["check_1"] * 6,
        ["check_1", "select_tab_9"],
        [{"check": 1}],
        "check_1",
        [],
    ],
)
def test_goal_rejects_unusable_model_plans(steps, monkeypatch):
    import json
    from backend.control_goals import propose_states

    controls = [
        {"kind": "checkbox", "id": [1], "name": "Preview", "state": "uncheck"},
        {"kind": "tab", "id": [2], "name": "Overview", "state": "select tab"},
        {"kind": "tab", "id": [3], "name": "Details", "state": "inactive"},
    ]
    monkeypatch.setattr(presence, "answer", lambda *args, **kwargs: json.dumps({"steps": steps}))
    assert not propose_states("enable preview", controls)


def test_language_requests_stay_in_chat():
    assert not live_skills.plan("In Tamil, show me how to select a file")
    assert not live_skills.plan("In December, what happened?")


def test_goal_source_and_voice():
    from backend.live_language import normalize_command

    for text in ["In Editor turn on Preview then switch to Details", "Editor la Preview on pannunga"]:
        direct = normalize_command(text)
        (step,) = live_skills.plan(direct)
        assert step.kind == "app_goal"
        with pytest.raises(presence.HTTPException) as exc:
            presence.routes(remote=True).routes[0].endpoint(presence.Conversation(text=text))
        assert exc.value.status_code == 403


def test_multi_app_plan():
    for command in ("Open Calculator and list controls then open Notepad and list controls",
                    "Copy field Project name from Editor to field Title in Studio"):
        step, = live_skills.plan(command)
        assert step.kind == "app_work"
        with pytest.raises(presence.HTTPException) as exc:
            presence.routes(remote=True).routes[0].endpoint(presence.Conversation(text=command))
        assert exc.value.status_code == 403
    for command in ("Use Studio to click Save then use Editor to check Preview",
                    "Use Studio to check Preview then open Editor and run a macro",
                    " then ".join(["Open Editor and list controls"]*5)):
        with pytest.raises(ValueError):
            live_skills.plan(command)
    assert live_skills.plan("Ask Codex to build a menu then use CSS for styling")[0].kind=="builder"


@pytest.mark.skipif(sys.platform != "win32", reason="Windows accessibility")
def test_multi_app_transfer(monkeypatch,tmp_path):
    import win32gui as gui
    import win32con as con
    from backend import app_work

    processes = []
    targets = []
    try:
        for _ in range(2):
            child=subprocess.Popen([sys.executable,"-I",str(Path(__file__).with_name("control_fixture.py"))],
                                   stdout=subprocess.PIPE,creationflags=subprocess.CREATE_NO_WINDOW)
            processes.append(child)
            targets.append(desktop_context.target_for(int(child.stdout.readline())))
        src,dst=targets
        assert src.pid!=dst.pid
        monkeypatch.setattr(live_apps,"windows",lambda:targets)
        monkeypatch.setattr(live_apps,"match_target",lambda w,name:{"editor":src,"studio":dst}.get(name)==w)
        monkeypatch.setattr(presence,"DATA",tmp_path)
        monkeypatch.setattr(presence,"confirm",lambda *_:True)

        def ask(text):
            return presence.routes().routes[0].endpoint(presence.Conversation(text=text))["reply"]

        def checked(w):
            return gui.SendMessage(gui.GetDlgItem(w.hwnd,101),con.BM_GETCHECK,0,0)

        msg=ask("Use Editor to fill Project name with April then use Studio to check Preview")
        assert "2 · Studio" in msg and checked(dst),msg
        msg=ask("Use Editor to fill Project name with May then use Studio to uncheck Preview")
        assert "Stopped at 1" in msg and checked(dst)
        command="Copy field Project name from Editor to field Project name in Studio"
        assert "ordinary" in ask(command.replace("Project name","Password"))
        monkeypatch.setattr(presence,"confirm",lambda _,question:"Read" in question)
        assert "declined" in ask(command)
        def modify(_,question):
            if "Exact text" in question:
                gui.SendMessage(gui.GetDlgItem(src.hwnd,112),con.WM_SETTEXT,0,"June")
            return True
        monkeypatch.setattr(presence,"confirm",modify)
        assert "source changed" in ask(command)
        monkeypatch.setattr(presence,"confirm",lambda *_:True)
        msg=ask(command)
        assert "Verified" in msg and "June" not in msg,msg
        buf=bytearray(100)
        gui.SendMessage(gui.GetDlgItem(dst.hwnd,112),con.WM_GETTEXT,50,buf)
        assert bytes(buf).decode("utf-16-le").split("\0")[0]=="June"
        assert "existing content" in ask("Use Studio to fill Project name with August")
        assert "June" not in (tmp_path/"security_audit.jsonl").read_text()
    finally:
        for w in targets:
            if w and gui.IsWindow(w.hwnd):
                gui.PostMessage(w.hwnd,con.WM_CLOSE,0,0)
        for p in processes:
            p.wait(timeout=5)



@pytest.mark.skipif(sys.platform!="win32",reason="Windows UI Automation")
@pytest.mark.parametrize("single",[False,True])
def test_real_controls_delayed_acknowledgement(monkeypatch,tmp_path,single):
    from backend import app_work, app_continuation
    import win32gui as gui
    import win32con as con
    child = subprocess.Popen([sys.executable,"-I",str(Path(__file__).with_name("control_fixture.py")),"--wait"],
                             stdout=subprocess.PIPE,creationflags=subprocess.CREATE_NO_WINDOW)
    h=None
    try:
        h=int(child.stdout.readline())
        target=desktop_context.target_for(h)
        import psutil
        family = [child.pid] + [p.pid for p in psutil.Process(child.pid).children(recursive=True)]
        assert target and target.pid in family and gui.GetClassName(h)=="AerisControlTest"
        monkeypatch.setattr(app_work,"find_windows",lambda *args:[target])
        monkeypatch.setattr(presence,"DATA",tmp_path)
        monkeypatch.setattr(presence,"confirm",lambda *_:True)
        turn=presence.routes().routes[0].endpoint
        command = "Use Editor to click Apply preview and verify Done appears then check Preview"
        if single:
            from backend import app_controls
            monkeypatch.setattr(app_controls,"WORKER_TIMEOUT",1.3)
            command = "Click Apply preview in Editor and verify Done appears"
        response=turn(presence.Conversation(text=command))
        assert response.get("choices")==["Check again","Cancel"], response
        assert gui.SendMessage(h,con.WM_APP+1,0,0)==1
        assert not gui.SendMessage(gui.GetDlgItem(h,101),con.BM_GETCHECK,0,0)
        gui.SendMessage(h,con.WM_APP+2,0,0)
        result=turn(presence.Conversation(text="Check again",choice=response["choice"]))
        assert result["verified"],result
        assert gui.SendMessage(h,con.WM_APP+1,0,0)==1
        assert gui.SendMessage(gui.GetDlgItem(h,101),con.BM_GETCHECK,0,0)==int(not single)
    finally:
        app_continuation.clear()
        if h and gui.IsWindow(h):
            gui.PostMessage(h,con.WM_CLOSE,0,0)
        try:
            child.wait(3)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()


@pytest.mark.skipif(sys.platform!="win32",reason="Windows desktop restart")
@pytest.mark.parametrize("abrupt",[False,True])
def test_real_controls_restart_recovery(tmp_path,abrupt):
    import win32gui as gui
    import win32con as con
    import psutil
    child = subprocess.Popen([sys.executable,"-I",str(Path(__file__).with_name("control_fixture.py")),"--wait"],
                             stdout=subprocess.PIPE,creationflags=subprocess.CREATE_NO_WINDOW)
    h=None
    program = """
from pathlib import Path
import sys
from backend import presence, app_work, desktop_context, live_skills, desktop_recovery
presence.DATA = Path(sys.argv[2])
live_skills.DB = presence.DATA/"test.db"
target = desktop_context.target_for(int(sys.argv[1]))
app_work.find_windows = lambda *args:[target]
presence.confirm = lambda *_:True
turn = presence.routes().routes[0].endpoint
if sys.argv[3]=="start":
    if sys.argv[4]=="crash":
        import os,threading,time,win32gui,win32con
        def lose_host():
            while not win32gui.SendMessage(target.hwnd,win32con.WM_APP+1,0,0):
                time.sleep(.01)
            os._exit(73)
        threading.Thread(target=lose_host,daemon=True).start()
    prefix = "select option Small then " if sys.argv[4]=="crash" else ""
    result=turn(presence.Conversation(text="Use Editor to "+prefix+"click Apply preview and verify Done appears then check Preview"))
    assert result.get("choice") and desktop_recovery.location().is_file(), result
    assert b"Apply preview" not in desktop_recovery.location().read_bytes()
else:
    review=turn(presence.Conversation(text="What was I doing on my PC?"))
    assert "verify the previous action" in review["reply"] and "Apply preview" not in str(review),review
    assert ("1 of 3" if sys.argv[4]=="crash" else "0 of 2") in review["reply"],review
    number=review["reply"].split()[1]
    question=turn(presence.Conversation(text="Resume desktop task "+number if sys.argv[4]=="crash" else "Continue my paused workflow"))
    assert question.get("choices")==["Check again","Cancel"], question
    if sys.argv[4]=="crash":
        assert "Step 2" in question["reply"],question
    result=turn(presence.Conversation(text="Check again",choice=question["choice"]))
    assert result.get("verified"),result
    assert "No recent" in turn(presence.Conversation(text="Resume desktop task"))["reply"]
"""
    try:
        h=int(child.stdout.readline())
        target=desktop_context.target_for(h)
        family=[child.pid]+[p.pid for p in psutil.Process(child.pid).children(recursive=True)]
        assert target and target.pid in family and gui.GetClassName(h)=="AerisControlTest"
        for phase in ("start","resume"):
            if phase=="resume":
                gui.SendMessage(h,con.WM_APP+2,0,0)
            process=subprocess.run([sys.executable,"-c",program,str(h),str(tmp_path),phase,
                                    "crash" if abrupt else "normal"],
                                   cwd=Path(__file__).resolve().parents[1],timeout=30)
            assert process.returncode==(73 if abrupt and phase=="start" else 0)
            if phase=="start":
                assert b"Apply preview" not in (tmp_path/"desktop-recovery.sqlite3").read_bytes()
                if abrupt:
                    assert gui.SendMessage(gui.GetDlgItem(h,120),con.BM_GETCHECK,0,0)==1
                    gui.SendMessage(gui.GetDlgItem(h,120),con.BM_SETCHECK,0,0)
            elif abrupt:
                assert gui.SendMessage(gui.GetDlgItem(h,120),con.BM_GETCHECK,0,0)==0
            assert gui.SendMessage(h,con.WM_APP+1,0,0)==1
            assert gui.SendMessage(gui.GetDlgItem(h,101),con.BM_GETCHECK,0,0)==int(phase=="resume")
    finally:
        if h and gui.IsWindow(h):
            gui.PostMessage(h,con.WM_CLOSE,0,0)
        try:
            child.wait(3)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()

@pytest.mark.skipif(sys.platform!="win32",reason="Windows accessibility")
@pytest.mark.parametrize("mode",["--linked","--rename"])
def test_linked_settings(mode,tmp_path,monkeypatch):
    import win32gui as gui
    import win32con as con
    import psutil
    child=subprocess.Popen([sys.executable,"-I",str(Path(__file__).with_name("control_fixture.py")),mode,"--transparent"],
                           stdout=subprocess.PIPE,creationflags=subprocess.CREATE_NO_WINDOW)
    h=None
    try:
        h=int(child.stdout.readline())
        assert gui.GetClassName(h)=="AerisControlTest"
        monkeypatch.setattr(presence,"DATA",tmp_path)
        pid=desktop_context.target_for(h).pid
        binding=dict(hwnd=h,pid=pid,born=psutil.Process(pid).create_time())
        def request(**kwargs):
            return app_controls.request_worker(dict(binding,**kwargs),lambda:None)
        ok,controls=request(verb="observe")
        assert ok,controls
        by_name={c["name"]:c for c in controls}
        plan=[("check",by_name["Preview"]),("select option",by_name["Large"]),("select tab",by_name["Details"])]
        ok,reply=request(verb="apply",plan=plan)
        assert gui.SendMessage(gui.GetDlgItem(h,101),con.BM_GETCHECK,0,0)==1
        assert gui.SendMessage(h,con.WM_APP+1,0,0)==0
        if mode=="--linked":
            assert ok and "automatically" in reply,reply
            assert gui.SendMessage(gui.GetDlgItem(h,121),con.BM_GETCHECK,0,0)==1
            assert gui.SendMessage(gui.GetDlgItem(h,110),0x130B,0,0)==1
        else:
            assert not ok and "Unable to verify" in reply and "Verified" in reply and "Still needed" in reply,reply
            assert gui.SendMessage(gui.GetDlgItem(h,110),0x130B,0,0)==0
    finally:
        if h and gui.IsWindow(h) and gui.GetClassName(h)=="AerisControlTest":
            gui.PostMessage(h,con.WM_CLOSE,0,0)
        child.wait(timeout=5)


@pytest.mark.parametrize("outcome",["delayed","lost","replaced","reset"])
def test_late_plan_result(monkeypatch,outcome):
    import time
    from backend import control_worker as worker
    original=dict(kind="checkbox",state="uncheck",id=[1],name="Preview")
    desired=dict(original,state="check")
    second=dict(original,id=[2],name="Labels")
    calls=[]
    seen=[]
    def read(*_):
        seen.append(1)
        first=original
        if len(seen)>=3 and outcome!="lost":
            first=dict(desired,id=[8]) if outcome=="replaced" else desired
        if outcome=="reset" and len(seen)>=4:
            first=original
        return [first,dict(second,state="check") if len(calls)>1 else second]
    def action(data):
        calls.append(data["label"])
        return (False,worker.UNVERIFIED) if len(calls)==1 else (True,"done")
    monkeypatch.setattr(worker,"perform",action)
    monkeypatch.setattr(worker,"scan",read)
    monkeypatch.setattr(worker,"settings",lambda rows,_:rows)
    monkeypatch.setattr(worker.time,"sleep",lambda *_:None)
    ok,reply=worker.apply_plan(dict(plan=[("check",original),("check",second)],deadline=time.monotonic()+8,pid=42),
                               None,lambda:True,None)
    assert ok==(outcome=="delayed"),reply
    assert calls==(["Preview","Labels"] if ok else ["Preview"])


@pytest.mark.skipif(sys.platform!="win32",reason="Windows desktop deferred tasks")
def test_deferred_across_new_process_and_window(tmp_path):
    import win32gui as gui
    import win32con as con
    program="""
from pathlib import Path
import sys
from backend import presence, app_work, desktop_context, live_skills
presence.DATA=Path(sys.argv[1])
live_skills.DB=presence.DATA/"test.db"
targets=[desktop_context.target_for(int(h)) for h in sys.argv[3:]]
app_work.find_windows=lambda *args:targets
confirmed=[]
presence.confirm=lambda *args:confirmed.append(args) or True
turn=presence.routes().routes[0].endpoint
if sys.argv[2]=='save':
    pick=turn(presence.Conversation(text='Use Editor to check Preview then select option Small'))
    saved=turn(presence.Conversation(text='Save this task for later',choice=pick['choice']))
    assert 'seven days' in saved['reply'],saved
    assert not confirmed
else:
    review=turn(presence.Conversation(text='Resume saved desktop task'))
    assert len(review['choices'])==1 and not confirmed,review
    reply=turn(presence.Conversation(text='1',choice=review['choice']))
    assert reply.get('verified') and confirmed,reply
    assert 'No matching' in turn(presence.Conversation(text='Show saved desktop tasks'))['reply']
"""
    for phase,count in [('save',2),('resume',1)]:
        children=[]
        try:
            for _ in range(count):
                child=subprocess.Popen([sys.executable,'-I',str(Path(__file__).with_name('control_fixture.py')),'--wait'],
                                       stdout=subprocess.PIPE,creationflags=subprocess.CREATE_NO_WINDOW)
                h=int(child.stdout.readline())
                children.append((child,h))
                assert gui.GetClassName(h)=='AerisControlTest'
            subprocess.run([sys.executable,'-c',program,str(tmp_path),phase,*[str(h) for _,h in children]],
                           cwd=Path(__file__).resolve().parents[1],timeout=40,check=True)
            for _,h in children:
                assert gui.SendMessage(gui.GetDlgItem(h,101),con.BM_GETCHECK,0,0)==int(phase=='resume')
                assert gui.SendMessage(gui.GetDlgItem(h,120),con.BM_GETCHECK,0,0)==int(phase=='resume')
        finally:
            for child,h in children:
                if gui.IsWindow(h):
                    gui.PostMessage(h,con.WM_CLOSE,0,0)
                try:
                    child.wait(3)
                except subprocess.TimeoutExpired:
                    child.terminate()
                    child.wait()


@pytest.mark.skipif(sys.platform!="win32",reason="Windows UI Automation")
def test_control_correction_across_processes(tmp_path):
    import win32gui as gui
    import win32con as con
    program="""
from pathlib import Path
import sys
from backend import presence,app_work,desktop_context,live_skills
presence.DATA=Path(sys.argv[1])
live_skills.DB=presence.DATA/'test.db'
target=desktop_context.target_for(int(sys.argv[2]))
app_work.find_windows=lambda *args:[target]
prompts=[]
presence.confirm=lambda _,text:prompts.append(text) or True
turn=presence.routes().routes[0].endpoint
result=turn(presence.Conversation(text='Use Editor to click Apply prevew and verify Done appears then check Preview'))
if sys.argv[3]=='first':
    assert result.get('choices')==['Apply preview'],result
    result=turn(presence.Conversation(text='1',choice=result['choice']))
else:
    assert len(prompts)==1 and 'previous run' in prompts[0],prompts
assert not any('image' in p for p in prompts),prompts
assert result.get('verified'),result
"""
    for phase in ('first','repeat'):
        child=subprocess.Popen([sys.executable,'-I',str(Path(__file__).with_name('control_fixture.py')),'--transparent'],
                               stdout=subprocess.PIPE,creationflags=subprocess.CREATE_NO_WINDOW)
        h=None
        try:
            h=int(child.stdout.readline())
            assert gui.GetClassName(h)=='AerisControlTest'
            subprocess.run([sys.executable,'-c',program,str(tmp_path),str(h),phase],
                           cwd=Path(__file__).resolve().parents[1],timeout=40,check=True)
            assert gui.SendMessage(h,con.WM_APP+1,0,0)==1
            assert gui.SendMessage(gui.GetDlgItem(h,101),con.BM_GETCHECK,0,0)==1
        finally:
            if h and gui.IsWindow(h):
                gui.PostMessage(h,con.WM_CLOSE,0,0)
            try:
                child.wait(3)
            except subprocess.TimeoutExpired:
                child.terminate()
                child.wait()
