"""Local Windows accessibility operations. Control names are always literal data."""

import json
import re
import sqlite3
import subprocess
import sys
import time
from pathlib import Path
from backend import desktop_recovery

APP = r"([\w][\w .+()-]{0,55}?)"
LIST = re.compile(r"(?:list|show|inspect) (?:the )?(?:visible )?controls (?:in|of|for) " + APP, re.I)
ACT = re.compile(
    r"(click|press|check|uncheck|select tab|select option|expand|collapse) (.{1,90}?) in "
    + APP
    + r"(?: and verify (.{1,70}?) appears)?",
    re.I,
)
EXCLUDED = {
    "cmd",
    "powershell",
    "pwsh",
    "windowsterminal",
    "conhost",
    "consent",
    "logonui",
    "credentialuibroker",
    "keepass",
    "keepassxc",
    "1password",
    "bitwarden",
}


def parse_control(text):
    match = LIST.fullmatch(text)
    if match:
        return ("list", "", match[1].strip(), "")
    match = ACT.fullmatch(text)
    if match:
        verb, name, app, expected = match.groups()
        return verb.lower(), name.strip(), app.strip(), (expected or "").strip()


def run_step(data, stop, source, confirm):
    ok, message = request_worker(data, stop)
    if ok or message!="no_accessible_button":
        return ok, message
    if source!="the local dashboard" or data["verb"] not in ("click","press"):
        return False, "No accessible button found."
    from backend.app_work import SENSITIVE
    if any(SENSITIVE.search(data[key]) for key in ("label","expected")):
        return False, "Use manual control for sensitive fields."
    stop()
    if data.get("learned_original"):
        return False,"The corrected button is no longer present. Nothing sent."
    if data.get("alternatives") and data.get("_checkpoint") and data["expected"]:
        from backend.live_pointer import rank_controls
        found,items=request_worker({k:data[k] for k in ("hwnd","pid","born","label","expected")} |
                                   {"verb":"alternatives","operation":data["verb"]},stop)
        if found and rank_controls(data["label"],data["expected"],items,[],SENSITIVE):
            return False,{"nearby":[],"native_items":items}
    if not data["expected"]:
        if not data.get("visual_approved") and not confirm(source,
                f"No accessible button. Read the app window (PID {data['pid']}) locally and click "
                f"the exact visible label “{data['label']}” once? The result cannot be verified."):
            return False,"Visual control declined."
        stop()
        return request_worker(dict(data,visual=True,verb="click_once"),stop)
    if not confirm(source, f"Windows could not find a button. Read the app window (PID {data['pid']}) locally "
                           f"from its image or visible screen area, click the exact text “{data['label']}” once and look for "
                           f"“{data['expected']}”? A text match may be a label rather than a button. "
                           "No images will be saved."):
        return False, "Visual control declined."
    stop()
    return request_worker(dict(data,visual=True),stop)


WORKER_TIMEOUT = 10


def request_worker(data, stop):
    data = dict(data)
    checkpoint = data.pop("_checkpoint",None)
    tracked = bool(data.get("track_effect"))
    if tracked and checkpoint:
        stop()
        try:
            record = desktop_recovery.dispatch_record(checkpoint,data.get("visual"))
        except (OSError,ValueError,sqlite3.Error):
            return False,"Could not protect desktop progress. Nothing sent."
        if record:
            data["recovery"] = record
    timed_out = False
    diagnostic = b""
    with subprocess.Popen(
        [sys.executable, "-I", str(Path(__file__).with_name("visual_worker.py" if data.get("visual") else "control_worker.py"))],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE if tracked else subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    ) as child:
        deadline = time.monotonic() + WORKER_TIMEOUT
        from backend.presence import DATA

        data.update(deadline=deadline, stop_file=str(DATA / "emergency_stop.json"))
        raw = json.dumps(data).encode()
        try:
            while True:
                stop()
                try:
                    out, diagnostic = child.communicate(raw, timeout=0.15)
                    break
                except subprocess.TimeoutExpired:
                    raw = None
                    if time.monotonic() > deadline:
                        timed_out = True
                        break
        finally:
            if child.poll() is None:
                import psutil

                try:
                    parent = psutil.Process(child.pid)
                    for process in parent.children(recursive=True):
                        try:
                            process.kill()
                        except psutil.NoSuchProcess:
                            pass
                except psutil.NoSuchProcess:
                    pass
                child.kill()
                out, diagnostic = child.communicate()
            elif timed_out:
                out, diagnostic = child.communicate()
    if tracked and b"AERIS_CHECK_EFFECT" in (diagnostic or b"").splitlines():
        if timed_out or child.returncode or not json.loads(out)[0]:
            return False, {"check_effect":"visual" if data.get("visual") else "accessible"}
    if timed_out:
        return False, "The application timed out. Check its current state before trying again."
    if child.returncode:
        return False, "Windows accessibility could not verify the result. Check the app before retrying."
    return json.loads(out)


@desktop_recovery.journal
def operate_control(step, source, stop, confirm):
    from backend.app_work import find_windows
    from backend.desktop_context import target_for
    import psutil

    if source != "the local dashboard":
        return False, "App controls are available only on the local desktop."
    from backend.control_goals import GOAL, bound_goal

    if step.kind == "app_goal":
        app = GOAL.fullmatch(step.value)[1]
    else:
        verb, label, app, expected = parse_control(step.value)
    targets = find_windows(app.lower())
    if len(targets) != 1:
        if step.kind == "app_goal" and 1 < len(targets) <= 10:
            from backend.app_continuation import Window, Question, Checkpoint
            if all(t.exe not in EXCLUDED and target_for(t.hwnd) == t for t in targets):
                question = Question(tuple(Window.capture(t) for t in targets), setting_request=step.value)
                return False, Checkpoint((step.value,), 0, question, time.monotonic()+120).prompt()
        if step.kind == "app_control" and 1 < len(targets) <= 10:
            from backend.app_continuation import Window, Question, Checkpoint
            from backend.app_work import parse, SENSITIVE
            if all(t.exe not in EXCLUDED and target_for(t.hwnd) == t for t in targets):
                action = "list controls" if verb == "list" else f"{verb} {label}"
                part = f"Use {app} to {action}" + (f" and verify {expected} appears" if expected else "")
                parsed = parse(part)
                if (parsed and parsed[0] == app and len(parsed[1]) == 1
                        and parsed[1][0] == dict(verb=verb,label=label,expected=expected)
                        and not SENSITIVE.search(label) and not SENSITIVE.search(expected)):
                    question = Question(tuple(Window.capture(t) for t in targets))
                    return False, Checkpoint((part,), 0, question, time.monotonic()+120).prompt()
        return False, "I need exactly one matching app window. Try List running apps."
    target = targets[0]
    if target.exe in EXCLUDED or target_for(target.hwnd) != target:
        return False, "That window is unavailable for control. Use a visible application window."
    try:
        born = psutil.Process(target.pid).create_time()
    except psutil.Error:
        return False, "The application is no longer available."
    stop()
    if step.kind == "app_goal":
        from backend.app_continuation import Window
        return bound_goal(Window.capture(target), step.value, source, stop, confirm, request_worker)
    description = "List visible control labels" if verb == "list" else f"{verb.capitalize()} “{label}”"
    allow_image=verb in {"click","press"} and not expected
    if allow_image:
        description+=" using Windows controls or, if missing, one exact visual text match in the local window image"
    if expected:
        description += f" and check for “{expected}”"
    if verb != "list" and not confirm(source, f"{description} in {app} ({target.exe}.exe, PID {target.pid})"):
        return False, "The PC owner declined the request."
    stop()
    if target_for(target.hwnd) != target:
        return False, "The approved window changed. Nothing sent."
    window=dict(hwnd=target.hwnd,pid=target.pid,born=born)
    from backend.app_continuation import Window, Question, Checkpoint
    from backend.app_work import check_effect
    tracked = verb != "list" and not allow_image
    snapshot = Window.capture(target) if tracked else None
    if snapshot and snapshot.born != born:
        return False,"The application restarted. Nothing sent."
    action = dict(verb=verb,label=label,expected=expected)
    if snapshot:
        pending = Question((snapshot,),single_action=(verb,label,expected))
        window["_checkpoint"] = Checkpoint((step.value,),0,pending,0)
    ok,result=run_step(
        dict(window,**action,visual_approved=allow_image,alternatives=True,allow_positions=True,track_effect=tracked),
        stop,source,confirm
    )
    window.pop("_checkpoint",None)
    if not ok and snapshot and isinstance(result,dict) and "check_effect" in result:
        method = result["check_effect"]
        if check_effect(snapshot,action,method,stop):
            return True,"Verified the delayed change without repeating the action."
        if not snapshot.current():
            return False,"The result was not verified because the window changed. I did not repeat the action."
        question = Question((snapshot,),effect=method,single_action=(verb,label,expected))
        return False,Checkpoint((step.value,),0,question,time.monotonic()+120).prompt()
    if not ok and isinstance(result,dict) and "positions" in result:
        from backend.live_pointer import ask
        from backend.app_work import SENSITIVE
        import win32gui
        if target_for(target.hwnd)!=target or SENSITIVE.search(win32gui.GetWindowText(target.hwnd)):
            return False,"The window changed or needs manual control. Nothing was sent."
        return False,ask((app.lower(),"label",(label,expected)),[target],
                         labels=result["positions"],stamp=result["stamp"])
    if not ok and isinstance(result,dict) and "nearby" in result:
        from backend.live_pointer import suggest_controls
        return False,suggest_controls((app.lower(),"label",(label,expected)),target,window,
                                      result["nearby"],stop,request_worker)
    if ok and verb == "list":
        from backend.live_apps import WindowResult
        snapshot = Window.capture(target)
        if snapshot.born != born or not snapshot.current():
            return False, "The window changed before I could verify the controls."
        result = WindowResult(result, app.lower(), snapshot)
        result.controls = True
    return ok,result
