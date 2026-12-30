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
            if "--page-only" in sys.argv:
                folder="Default"
                isolated([str(binary),"--profile-directory="+folder])
                time.sleep(1)
            else:
                start=time.perf_counter()
                first=ask(presence.Conversation(text="Open Chrome"))
                print("Picker prompt seconds",time.perf_counter()-start,first["reply"],flush=True)
                if not first.get("choice"):
                    import uiautomation as ui
                    for handle in handles("chrome")[0]:
                        print([(c.Name,c.AutomationId,d) for c,d in ui.WalkControl(ui.ControlFromHandle(handle),maxDepth=20) if c.ControlTypeName=="ButtonControl"][:20])
                    raise AssertionError("Missing picker")
                token=first["choice"]
                assert first["verified"] and len(first["choices"])==2 and browser_choice.pending_picker(token)
                window=browser_choice._questions[token][5]
                start=time.perf_counter()
                result=ask(presence.Conversation(text="second",choice=token))
                print("Selection seconds",time.perf_counter()-start,result["reply"],flush=True)
                assert result["verified"] and not result.get("choice"),result["reply"]
                assert not browser_choice.pending_picker(token) and not browser_choice.same_window(window)
                folder=browser_choice.preference()
                assert dict(browser_choice.profiles())[folder]==first["choices"][1]
                assert any(browser_choice.window_matches(h,folder,binary) for h in handles("chrome")[0])
                print("PASS native picker closed and selected profile still open")
            if "--click" in sys.argv:
                import win32api as api, uiautomation as ui
                from backend import app_work
                from backend.computer import native_pointer
                page=base/"test.html"
                page.write_text("""<title>Aeris Sample</title>
                <button style="margin:12vh 8vw;font:32px Arial;padding:30px"
                onclick="if(event.isTrusted && event.detail===1)document.querySelector('p').textContent='Preview ready'">Preview</button><p>Waiting</p>""")
                launch([str(binary),"--user-data-dir="+str(root),"--profile-directory="+folder,page.as_uri()]).wait(timeout=10)
                time.sleep(1)
                hwnd=next(h for h in handles("chrome")[0] if gui.GetWindowText(h).startswith("Aeris Sample"))
                def valid():
                    return (gui.GetForegroundWindow()==hwnd and hwnd in handles("chrome")[0]
                            and gui.GetWindowText(hwnd).startswith("Aeris Sample"))
                for _ in range(100):
                    if api.GetTickCount()-api.GetLastInputInfo()>1800:
                        break
                    time.sleep(.15)
                stamp=api.GetLastInputInfo()
                assert api.GetTickCount()-stamp>1800,"Input active"
                if not valid():
                    import ctypes
                    ctypes.windll.user32.SwitchToThisWindow(hwnd,True)
                    time.sleep(.35)
                assert valid() and api.GetLastInputInfo()==stamp,"Input active or test page not focused"
                cmd='Click the Preview button in Chrome named "Aeris Sample" and verify Preview ready appears'
                real=native_pointer.click_once
                def click(*args):
                    assert valid() and stamp==api.GetLastInputInfo()
                    real(*args)
                    print("Mouse seconds",time.perf_counter()-start,flush=True)
                find=app_work.find_windows
                def only_sample(*args):
                    return [t for t in find(*args) if t.hwnd==hwnd]
                with patch.object(app_work,"find_windows",only_sample),patch.object(native_pointer,"click_once",click),patch.object(
                        presence,"confirm",lambda source,prompt: valid() and "Aeris Sample" in prompt and "Preview" in prompt):
                    start=time.perf_counter()
                    answer=ask(presence.Conversation(text=cmd))
                    print("Web seconds",time.perf_counter()-start,answer["reply"],flush=True)
                    assert answer.get("verified") and ui.ControlFromHandle(hwnd).TextControl(Name="Preview ready").Exists(1)
    finally:
        cleanup()


if __name__=="__main__" and sys.argv[1:] in (["--isolated"],["--isolated","--click"],["--isolated","--click","--page-only"]):
    with TemporaryDirectory(prefix="aeris-picker-",ignore_cleanup_errors=True) as temp:
        run(Path(temp))
