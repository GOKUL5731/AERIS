"""Opt-in Windows smoke test using a fresh Chrome data directory and native UIA."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import json
import os
import subprocess
import sys
import time


def run(base):
    os.environ["AERIS_DATA_ROOT"]=str(base)
    import onnxruntime
    import win32gui as gui
    import win32process
    from backend import browser_choice,live_skills,presence
    binary=presence.executable("chrome")
    root=base/"Google"/"Chrome"/"User Data"
    root.mkdir(parents=True)
    launch=subprocess.Popen
    active=[]

    def isolated(cmd,**kwargs):
        assert cmd==[str(binary)] or cmd in ([str(binary),"--profile-directory="+name] for name in ("Default","Profile 1"))
        proc=launch([*cmd,"--user-data-dir="+str(root),"--no-first-run","--disable-background-networking",
                     "--disable-sync","--disable-background-mode"],**kwargs)
        active.append(proc)
        return proc

    def handles(name):
        assert name=="chrome"
        windows=set()
        def collect(h,_):
            if (active and active[-1].poll() is None and gui.IsWindowVisible(h)
                    and win32process.GetWindowThreadProcessId(h)[1]==active[-1].pid):
                windows.add(h)
        gui.EnumWindows(collect,None)
        return windows,gui.GetForegroundWindow()

    def cleanup():
        if active:
            for h in handles("chrome")[0]:
                if active[-1].poll() is None and win32process.GetWindowThreadProcessId(h)[1]==active[-1].pid:
                    gui.PostMessage(h,16,0,0)
            active[-1].wait(timeout=8)

    try:
        for folder in ("Default","Profile 1"):
            isolated([str(binary),"--profile-directory="+folder])
            time.sleep(2)
            cleanup()
        state=root/"Local State"
        data=json.loads(state.read_bytes())
        data["profile"]["picker_shown"]=True
        state.write_text(json.dumps(data),encoding="utf-8")
        presence.DATA=base
        live_skills.DB=base/"aeris.db"
        with patch.dict(os.environ,LOCALAPPDATA=str(base)),patch.object(presence,"app_windows",handles),patch.object(subprocess,"Popen",isolated):
            ask=presence.routes().routes[0].endpoint
            first=ask(presence.Conversation(text="Open Chrome"))
            token=first["choice"]
            assert first["verified"] and len(first["choices"])==2 and browser_choice.pending_picker(token)
            window=browser_choice._questions[token][5]
            result=ask(presence.Conversation(text="second",choice=token))
            assert result["verified"] and not result.get("choice"),result["reply"]
            assert not browser_choice.pending_picker(token) and not browser_choice.same_window(window)
            folder=browser_choice.preference()
            assert dict(browser_choice.profiles())[folder]==first["choices"][1]
            assert any(browser_choice.window_matches(h,folder,binary) for h in handles("chrome")[0])
            print("PASS native picker closed and selected profile still open")
    finally:
        cleanup()


if __name__=="__main__" and sys.argv[1:]==["--isolated"]:
    with TemporaryDirectory(prefix="aeris-picker-",ignore_cleanup_errors=True) as temp:
        run(Path(temp))
