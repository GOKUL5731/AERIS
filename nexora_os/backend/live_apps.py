"""Discover Windows applications and act on a verified, named window."""
from contextlib import contextmanager
from pathlib import Path
import ctypes
from ctypes import wintypes
import re
import time

from backend.live_skills import Step

ALIASES={"vscode":"Visual Studio Code","antigravity ide":"Antigravity IDE","devin":"Devin","word":"Microsoft Word","excel":"Microsoft Excel","powerpoint":"Microsoft PowerPoint",
         "vlc":"VLC media player","vs code":"Visual Studio Code","chrome":"Google Chrome",
         "edge":"Microsoft Edge","file explorer":"Windows Explorer","settings":"Settings"}
BLOCKED=re.compile(r"\b(?:remove|uninstall|delete|reset|cleanup|repair|setup|install|shutdown|restart|format)\b",re.I)


def parse_app(text):
    if text in ("list apps","show my apps","list installed apps","show installed applications"):
        return Step("apps","all")
    if text in ("list windows","show open windows","list running apps","show running apps"):
        return Step("windows","all")
    match=re.fullmatch(r"(find app|find installed app|switch to|focus|close|minimize|maximize|restore|open|launch|start) (?:the )?([a-z0-9][\w +()-]{0,60})",text)
    if not match:
        return
    action,name=match.groups()
    if name in ("aeris","app","window","this window","current window","it","my computer","file") or BLOCKED.search(name):
        return
    if action.startswith("find"):
        return Step("apps",name)
    if action in ("open","launch","start"):
        return Step("installed",name)
    return Step("close_window" if action=="close" else "named_window",
                ("focus" if action=="switch to" else action)+" "+name)


def window_references(text):
    """Resolve pronouns only within an explicit sequence of window operations."""
    from backend.live_skills import parse
    text = " ".join(text.casefold().split()).rstrip(".!?")
    text = re.sub(r"^(?:(?:can|could|would) you )?(?:please )?", "", text)
    launch = r"(?:open|launch|start)"
    control = r"(?:focus|switch to|minimize|maximize|restore|close)"
    verb = rf"(?:{launch}|{control})"
    if not re.match(verb + r" ", text):
        return
    parts = re.split(r",? (?:and then|then|and) (?=" + verb + r" )", text)
    if len(parts) < 2:
        return
    steps = []
    name = None
    for part in parts:
        if re.match(launch + r" ",part):
            if " then " in part or " and " in part:
                return
            step=parse(part)
            if not step or step.kind not in ("open","installed"):
                return
            name=step.value
            if name in ("it","that window","same window"):
                return
            steps.append(step)
            continue
        reference = re.fullmatch("(" + control + r") (?:it|that window|the same window)", part)
        if reference:
            if not name:
                return
            part = reference[1] + " " + name
        step = parse_app(part)
        if not step or step.kind not in ("named_window", "close_window"):
            return
        name = step.value.split(" ", 1)[1]
        if name in ("it", "that window", "same window") or " then " in name:
            return
        if step.kind == "close_window":
            name = None
        steps.append(step)
    if len(steps) > 5:
        raise ValueError("Use up to five window actions. Nothing ran.")
    return steps


def normalize(name):
    return " ".join(re.findall(r"[\w+]+",name.casefold()))


@contextmanager
def catalog():
    import pythoncom
    import win32com.client
    pythoncom.CoInitialize()
    try:
        folder=win32com.client.Dispatch("Shell.Application").NameSpace("shell:AppsFolder")
        if folder is None:
            raise OSError("Windows application list unavailable")
        yield [(item.Name,item) for item in folder.Items() if item.Name]
    finally:
        pythoncom.CoUninitialize()


def app_id(pid):
    kernel=ctypes.WinDLL("kernel32",use_last_error=True)
    kernel.OpenProcess.restype=wintypes.HANDLE
    handle=kernel.OpenProcess(0x1000,False,pid)
    if not handle:
        return ""
    try:
        buf=ctypes.create_unicode_buffer(1024)
        size=wintypes.UINT(len(buf))
        status=kernel.GetApplicationUserModelId(wintypes.HANDLE(handle),ctypes.byref(size),buf)
        return "" if status else buf.value
    finally:
        kernel.CloseHandle(wintypes.HANDLE(handle))


def windows():
    from backend.desktop_context import target_for
    import win32gui as gui
    result=[]
    def inspect(hwnd,_):
        target=target_for(hwnd,True)
        if target:
            result.append(target)
    gui.EnumWindows(inspect,None)
    return result


def match_target(target,query):
    from backend.desktop_context import APPLICATIONS
    label=APPLICATIONS.get(target.exe,(target.exe,))[0]
    labels={normalize(target.exe),normalize(label)}
    if target.exe in ("calculatorapp","win32calc"):
        labels.add("calculator")
    if target.exe=="mspaint":
        labels.add("paint")
    if target.exe=="taskmgr":
        labels.add("task manager")
    return bool(labels & {normalize(query),normalize(ALIASES.get(query,query))})


def select(items,query):
    names={normalize(query),normalize(ALIASES.get(query,query))}
    return [(name,item) for name,item in items if normalize(name) in names]


def installed_identity(query):
    """Match Start menu display names even when the executable has a different name."""
    import pywintypes
    try:
        with catalog() as items:
            exact=select(items,query)
            if len(exact)!=1 or BLOCKED.search(exact[0][0]):
                return False
            item=exact[0][1]
            expected=str(item.Path or "")
            path=str(item.ExtendedProperty("System.Link.TargetParsingPath") or "")
            if expected and (not path or path.lower().endswith(".exe")):
                return path,expected
    except (pywintypes.error,pywintypes.com_error,AttributeError,OSError):
        pass
    return False


def has_identity(window,identity):
    import psutil
    path,expected=identity
    try:
        if path:
            return Path(path)==Path(psutil.Process(window.pid).exe())
        return bool(expected) and app_id(window.pid)==expected
    except (psutil.Error,OSError):
        return False


def absent(query):
    """An unavailable catalog or partial name is never evidence of a missing app."""
    import pywintypes
    try:
        with catalog() as items:
            return bool(items) and not select(items,query) and not any(
                normalize(query) in normalize(name) for name,_ in items)
    except (OSError,pywintypes.com_error):
        return False


class MissingApp(str):
    """No installed match, distinct from an ambiguous, denied or failed launch."""


def installed(step,stop):
    import win32gui as gui
    query=step.value
    with catalog() as items:
        exact=select(items,query)
        if step.kind=="apps" or len(exact)!=1:
            matches=sorted(set(name for name,item in items if query=="all" or normalize(query) in normalize(name)))
            if not matches:
                return False,MissingApp("No matching installed app. Try List installed apps.")
            return (step.kind=="apps",f"{len(matches)} matching apps. "+", ".join(matches[:55])+
                    (" · Use Find app and part of the name to narrow the list." if len(matches)>55 else ""))
        name,item=exact[0]
        if BLOCKED.search(name):
            return False,"This action needs manual review in Windows."
        expected=str(item.Path or "")
        path=str(item.ExtendedProperty("System.Link.TargetParsingPath") or "")
        if not expected or (path and not path.lower().endswith(".exe")):
            return False,"I could not validate this application."
        def matches():
            from backend.app_work import application_windows
            return {w.hwnd for w in application_windows() if has_identity(w,(path,expected))}
        def bind(handle,message):
            if not handle:
                return False,"Multiple windows appeared for "+name+". I couldn't identify one target."
            result=launched_result(message,query,handle,(path,expected))
            if not isinstance(result,WindowResult):
                return False,"The window for "+name+" changed before I could verify it."
            return True,result
        before=matches()
        focus=gui.GetForegroundWindow()
        if focus in before:
            return bind(focus,name+" is already in front.")
        stop()
        item.InvokeVerb()
        deadline=time.monotonic()+10
        while time.monotonic()<deadline:
            stop()
            current=matches()
            active = gui.GetForegroundWindow()
            if current-before or active in current:
                handle = verified_handle(before, current, active)
                return bind(handle,"Verified a window for "+name+".")
            time.sleep(.25)
        return False,"Requested "+name+" from Windows. No matching new or focused window was verified."


def matching_windows(targets, name):
    direct = [t for t in targets if match_target(t, name)]
    if direct:
        return direct
    identity = installed_identity(name)
    return [t for t in targets if identity and has_identity(t, identity)]


class WindowResult(str):
    """Carry a verified target to the local turn handler without exposing its title."""

    def __new__(cls, reply, name, window):
        result = super().__new__(cls, reply)
        result.name = name
        result.window = window
        return result


def verified_handle(before, current, active):
    new = current - before
    if len(new) == 1:
        return next(iter(new))
    if not new and active in current:
        return active
    return None


def launched_result(message, name, handle, identity=None):
    """Capture only one unambiguous, independently validated launch result."""
    import psutil
    import pywintypes
    from backend.app_continuation import Window
    from backend.desktop_context import target_for

    if type(handle) is not int or not handle:
        return message
    try:
        target = target_for(handle, True)
        if target and (has_identity(target, identity) if identity else match_target(target, name)):
            return WindowResult(message, name, Window.capture(target))
    except (OSError, psutil.Error, pywintypes.error):
        pass
    return message


def window_plan(steps, source, stop, confirm, bindings=None, deadline=None):
    """Resolve the whole request before sending input. Never choose by z-order."""
    import psutil
    import pywintypes
    from backend.app_continuation import Window, Checkpoint, Question
    from backend.presence import audit

    if source != "the local dashboard":
        return False, "Choose windows from the local Windows dashboard."
    if deadline is None:
        deadline = time.monotonic() + 120
    bound = dict(bindings or {})
    results = []
    try:
        for index, step in enumerate(steps):
            stop()
            command, name = step.value.split(" ", 1)
            if name in bound:
                continue
            candidates = matching_windows(windows(), name)
            if not candidates:
                return False, f"I couldn't find a window for {name}. No steps ran."
            if len(candidates) > 20:
                return False, f"More than 20 windows match {name}. Narrow the selection in Windows."
            choices = tuple(Window.capture(target) for target in candidates)
            if len(choices) > 1:
                # Reserve this name until its numbered answer replaces the placeholder.
                bound[name] = None
                question = Question(choices, window_plan=tuple(bound.items()))
                return False, Checkpoint(tuple(steps), index, question, deadline).prompt()
            bound[name] = choices[0]

        def current():
            return time.monotonic() < deadline and all(
                window.current(include_minimized=True) for window in bound.values()
            )

        if not current():
            return False, "The selected window changed or the request expired. No steps ran."
        closing = [bound[s.value.split(" ", 1)[1]] for s in steps if s.kind == "close_window"]
        if closing:
            labels = [" ".join(w.title.split())[:120] + f" (PID {w.target.pid})" for w in closing]
            if not confirm(source, "Close these windows? Unsaved work may be lost.\n" + "\n".join(labels)):
                audit(source, "close_window", "denied")
                return False, "Cancelled. No windows were closed."
            stop()
            if not current():
                return False, "The window changed during approval. No steps ran."
            audit(source, "close_window", "approved")
        for step in steps:
            stop()
            if time.monotonic() >= deadline:
                return False, "\n".join(results + ["Request expired. No further steps ran."])
            target = bound[step.value.split(" ", 1)[1]]
            verified, reply = operate(step, stop, target)
            audit(source, step.kind, "verified" if verified else "unverified")
            results.append(reply)
            if not verified:
                return False, "\n".join(results)
        message = "\n".join(results)
        if step.kind == "named_window":
            return True, WindowResult(message, step.value.split(" ", 1)[1], target)
        return True, message
    except (OSError, psutil.Error, pywintypes.error, pywintypes.com_error):
        return False, "\n".join(results + ["Windows could not verify the target. No further steps ran."])


def operate(step,stop,selected=None):
    import win32gui as gui
    import win32con as con
    import pywintypes
    from backend.desktop_context import target_for,apply_window,APPLICATIONS
    try:
        if step.kind in ("apps","installed"):
            return installed(step,stop)
        targets=windows() if selected is None else []
        if step.kind=="windows":
            apps=sorted({APPLICATIONS.get(t.exe,(t.exe,))[0] for t in targets})
            return True,", ".join(apps) or "No regular application windows found."
        command,name=step.value.split(" ",1)
        if selected is None:
            candidates = matching_windows(targets, name)
            if not candidates:
                return False,"No matching window. Try List running apps."
            if len(candidates)>1:
                return False,"Several windows match. Ask for this window action on the Windows dashboard."
            target=candidates[0]
        else:
            target = selected.target
        stop()
        if selected is not None and not selected.current(include_minimized=True):
            return False,"The selected window changed. Nothing sent."
        if target_for(target.hwnd,True)!=target:
            return False,"The window changed. Nothing sent."
        h=target.hwnd
        if command=="close":
            gui.PostMessage(h,con.WM_CLOSE,0,0)
        elif command=="focus":
            if gui.IsIconic(h):
                gui.ShowWindow(h,con.SW_RESTORE)
            gui.SetForegroundWindow(h)
        else:
            apply_window(target,command)
        for _ in range(20):
            stop()
            if command=="close":
                if not gui.IsWindow(h):
                    return True,"Verified the window closed."
            elif target_for(h,True)==target:
                if command=="focus" and gui.GetForegroundWindow()==h:
                    return True,"Focused "+name+"."
                placement=gui.GetWindowPlacement(h)[1]
                if command=="minimize" and gui.IsIconic(h) or command=="maximize" and placement==con.SW_SHOWMAXIMIZED or command=="restore" and placement==con.SW_SHOWNORMAL:
                    return True,"Verified "+command+" for "+name+"."
            time.sleep(.1)
        return False,"Could not verify the change. Check Windows for a prompt."
    except (pywintypes.error,pywintypes.com_error,AttributeError):
        return False,"Windows did not complete the requested application action."

