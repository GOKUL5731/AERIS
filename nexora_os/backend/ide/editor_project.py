"""Build with Aeris first and open the verified project in a specific editor."""
from pathlib import Path
import re
import subprocess
import time

from backend import tool_bridge

EDITOR = r"(vs ?code|visual studio code|antigravity(?: ide)?)"
PREFIX = re.compile(r"(?:open|launch|start) "+EDITOR+r"(?:,?\s+(?:and )?(?:then )?|,)(.+)",re.I)
SUFFIX = re.compile(r"(.+?) (?:and (?:then )?open (?:it|the project) in|in) "+EDITOR,re.I)
SUPPORTED = {"python_program","auto_project_repair","js_project_repair","python_function","marks","directory_app","site","website","python_repair","python_project_repair"}


def request(text):
    from backend.live_skills import parse

    text = text.rstrip(" .?!")
    match = PREFIX.fullmatch(text)
    if match:
        tool, command = match.groups()
    else:
        match = SUFFIX.fullmatch(text)
        if not match:
            return
        command, tool = match.groups()
    if not re.match(r"(?:create|write|build|make|generate|develop|debug|repair|fix|run)\b",command,re.I):
        return
    step = parse(command,allow_editor=False)
    if step and step.kind in SUPPORTED:
        return tool_bridge.name(tool),step


def windows(exe):
    import psutil
    import win32gui
    from backend.live_apps import windows as visible
    for w in visible():
        try:
            if Path(psutil.Process(w.pid).exe())==exe:
                yield w.hwnd,win32gui.GetWindowText(w.hwnd)
        except (OSError,psutil.Error,win32gui.error):
            continue


def open_project(tool, profile, entry, stop):
    label = tool_bridge.TOOLS[tool]
    install = tool_bridge.editor(tool)
    if not install:
        return False,f"{label} is unavailable. The verified project is saved."
    folder = next((p for p in entry.parents if p.name == "source" and
                   re.fullmatch(r"(?:project|python|js)-review-[a-f0-9]{12}",p.parent.name)
                   and (p.parent/"verification.json").is_file()),entry.parent)
    if (not entry.is_file() or tool_bridge._redirected(entry) or tool_bridge._redirected(folder)
            or tool_bridge.selected(tool)!=profile):
        return False,"The project or editor profile changed. No editor command sent."
    stop()
    exe,_ = install
    before = dict(windows(exe))
    command = tool_bridge.editor_command(tool,profile,folder,False)+[str(entry)]
    env = tool_bridge.environment(tool,profile)
    env["ELECTRON_RUN_AS_NODE"]="1"
    try:
        code = tool_bridge.invoke(command,folder,env,"",stop,30)
    except (OSError,subprocess.SubprocessError):
        return False,f"Could not start {label}. The verified project is saved."
    if code:
        return False,f"{label} returned exit code {code}. The verified project is saved."
    deadline = time.monotonic()+16
    workspace_seen = False
    while time.monotonic()<deadline:
        stop()
        for hwnd,title in windows(exe):
            if hwnd in before or folder.name.casefold() not in title.casefold():
                continue
            workspace_seen = True
            if entry.name.casefold() in title.casefold():
                return True,f"Verified {folder.name} and {entry.name} in a new {label} window."
        time.sleep(.25)
    if workspace_seen:
        return False,f"Verified the project window in {label}. I could not confirm the active file."
    return False,f"I could not verify a new {label} window for this project. Check the editor."


class EditorResult(str):
    def __new__(cls,report,verified):
        value=super().__new__(cls,report)
        value.verified=verified
        return value


def perform(text,stop):
    from backend.live_projects import build_local

    parsed = request(text)
    if not parsed:
        return False,"Choose a supported local build."
    tool,step = parsed
    profile = tool_bridge.selected(tool)
    report,entry = build_local(step,stop)
    if not entry:
        return True,report
    stop()
    verified,message = open_project(tool,profile,entry,stop)
    return verified, EditorResult(f"{message}\n{report}",verified)

