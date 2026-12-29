"""Build copied React sources, render offline, and attach evidence to local chat."""
import base64
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

from .js_inspection import EXTENSIONS
from .js_project import RUNTIME
from .project_tests import snapshot, hashes
from .python_sandbox import VerificationError
from .recent_project import selected
from ..project_memory import ProjectResult


class PreviewFailure(str):
    """A failed browser check may still contain useful screenshots."""


def worker(command, data, stop, phase):
    env = {k: os.environ[k] for k in ("SystemRoot","WINDIR","TEMP","TMP","LOCALAPPDATA","USERPROFILE","ProgramFiles","ProgramFiles(x86)","ProgramW6432") if k in os.environ}
    payload = json.dumps(data,ensure_ascii=False).encode()
    stop()
    with subprocess.Popen(command, cwd=RUNTIME, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0)) as proc:
        deadline = time.monotonic()+28
        try:
            while True:
                stop()
                try:
                    raw,_ = proc.communicate(payload,timeout=.3)
                    break
                except subprocess.TimeoutExpired:
                    payload = None
                    if time.monotonic() >= deadline:
                        raise VerificationError(f"{phase} timed out. The preview was stopped.")
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
    if proc.returncode or not raw or len(raw)>6000000:
        raise VerificationError(f"{phase} failed. Check the Aeris build tools and Microsoft Edge.")
    return json.loads(raw)


def entrypoint(files):
    for name in ("main","index","App","app"):
        for prefix in ("src/",""):
            for ext in (".tsx",".jsx",".ts",".js",".mts",".mjs"):
                key = prefix+name+ext
                if key in files:
                    return key,name.lower()=="app"
    raise VerificationError("Select a React project with main, index or App in its root or src folder.")


def available():
    import sqlite3
    import pywintypes
    try:
        _,_,files = selected()
        entrypoint(files)
        return any(name.endswith((".jsx",".tsx")) for name in files)
    except (ValueError, TypeError, KeyError, OSError, sqlite3.Error, pywintypes.error):
        return False


def run(stop, approve, scenario=""):
    from . import react_history
    from ..personal_memory import SECRET
    root,binding,_=selected()
    previous=None
    if scenario.startswith("forget:"):
        if not approve(f"Remove the saved React interaction for {root}? Project files and notes stay unchanged."):
            return "Cancelled. No saved test was removed."
        if selected()[1]!=binding:
            raise VerificationError("The linked project changed. No test was removed.")
        react_history.forget(root,binding,scenario.partition(":")[2],stop)
        return ProjectResult("Removed the saved React interaction.")
    if scenario.startswith("rerun:"):
        previous=react_history.load(root,binding,scenario.partition(":")[2])
    files=snapshot(root,stop,(*EXTENSIONS,".css"))
    entry,component=entrypoint(files)
    node=shutil.which("node.exe") or shutil.which("node")
    if not node:
        raise VerificationError("Node is required to bundle React.")
    step=previous["step"] if previous else json.loads(scenario) if scenario else None
    if step and SECRET.search(json.dumps(step,ensure_ascii=False)):
        raise VerificationError("Use sample form data without passwords, tokens or private keys.")
    detail=""
    if step:
        detail="".join(f"\n{field['action'].title()} {field['label']} {field['value']}".rstrip()
                       for field in step["fields"])
        detail+=f"\nClick {step['button']} and check for {step['expected']}."
        detail+="\nReplace this project's last React test with these steps, sample values and results encrypted on this PC. Screenshots stay in chat."
    if not approve(f"Preview {root} using {entry} in an offline Edge session?\n"
                   f"Run copied browser code at desktop and phone sizes. Return screenshots in this chat.{detail}"):
        return "Cancelled. No project code ran."
    def validate():
        now,link,_=selected()
        if now!=root or link!=binding or hashes(snapshot(root,stop,(*EXTENSIONS,".css")))!=hashes(files):
            raise VerificationError("The project changed. Request a fresh React preview.")
    validate()
    bundle=worker([node,"--max-old-space-size=256","preview.cjs"],
                  dict(files={k:v.decode("utf-8-sig") for k,v in files.items()},entry=entry,component=component),
                  stop,"React build")
    if bundle.get("error"):
        message="Could not build the preview. "+str(bundle["error"])[:350]
        if not step:
            raise VerificationError(message)
        validate()
        reply=PreviewFailure(message)
        reply.replay=react_history.save(root,binding,step,hashes(files),[],stop)
        return reply
    bundle["step"]=step
    results=worker([sys.executable,"-I","-B",str(Path(__file__).with_name("preview_worker.py").resolve())],
                   bundle,stop,"Edge preview")
    validate()
    if [(r["width"],r["height"]) for r in results]!=[(1366,800),(390,844)]:
        raise VerificationError("Both preview sizes are required.")
    lines=[f"{root.name} / {entry}"]
    for r in results:
        form=r.get("form")
        if form and (not isinstance(form,dict) or not isinstance(form.get("inputs"),list)
                or not isinstance(form.get("buttons"),list) or len(form["inputs"])>8
                or len(form["buttons"])>12 or not all(isinstance(b,str) for b in form["buttons"])
                or not all(isinstance(item,dict) and isinstance(item.get("name"),str)
                           and isinstance(item.get("kind"),str) and isinstance(item.get("options"),list)
                           and all(isinstance(x,str) for x in item["options"]) for item in form["inputs"])):
            raise VerificationError("Invalid preview controls.")
        if not base64.b64decode(r["image"],validate=True).startswith(b"\xff\xd8"):
            raise VerificationError("Missing screenshot.")
        status = ", ".join(r["issues"]) or ("button and result verified" if step else "render and layout passed")
        if step and step["fields"]:
            status=f"{r['completed']} of {len(step['fields'])} fields checked, {status}"
        lines.append(f"{r['width']} px — {status}")
    passed=not any(r["issues"] for r in results)
    if previous:
        old=previous["outcomes"]
        if not old:
            lines.append("The previous build failed. The current build reached the browser.")
        for view in results:
            width=str(view["width"])
            if width in old and old[width]!= (not view["issues"]):
                lines.append(width+" px "+("now fails" if view["issues"] else "now passes"))
        lines.append("Preview sources changed since the last test." if previous["files"]!=hashes(files)
                     else "Preview sources unchanged since the last test.")
    reply=(ProjectResult if passed else PreviewFailure)("\n".join(lines))
    if step:
        reply.replay=react_history.save(root,binding,step,hashes(files),results,stop)
    reply.previews=results
    return reply
