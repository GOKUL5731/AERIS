"""Verify numbered window choices using a disposable Windows process and muted Edge."""

from pathlib import Path
import os
import socket
import sys
import tempfile
import threading
import time

from fastapi import FastAPI, WebSocket
from fastapi.staticfiles import StaticFiles
from playwright.sync_api import sync_playwright
import uvicorn

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


import subprocess
from contextlib import contextmanager


@contextmanager
def fixture():
    code = '''
import win32gui as gui, win32con as con
handles = []
for name in ("Fixture A", "Fixture B"):
    h = gui.CreateWindowEx(con.WS_EX_LAYERED | con.WS_EX_NOACTIVATE | con.WS_EX_TRANSPARENT,
        "STATIC", name, con.WS_OVERLAPPEDWINDOW, -20000, -20000, 360, 240, 0, 0, 0, None)
    gui.SetLayeredWindowAttributes(h, 0, 0, con.LWA_ALPHA)
    gui.ShowWindow(h, con.SW_SHOWNOACTIVATE)
    handles.append(h)
import os
print(os.getpid(), *handles, flush=True)
gui.PumpMessages()
'''
    child = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE,
                             creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        pid, *handles = map(int, child.stdout.readline().split())
        yield pid, handles
    finally:
        child.terminate()
        child.wait(5)
        child.stdout.close()


def check_controls(page):
    import win32gui
    import win32con
    from unittest.mock import patch
    from backend import live_apps, desktop_context, presence

    child = subprocess.Popen(
        [sys.executable, "-I", str(ROOT / "tests/control_fixture.py"), "--transparent"],
        stdout=subprocess.PIPE, creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        h = int(child.stdout.readline())
        assert win32gui.GetClassName(h) == "AerisControlTest"
        target = desktop_context.target_for(h)
        approved = []
        def approve(source, description):
            approved.append(description)
            return str(target.pid) in description and "check Preview" in description
        with patch.object(live_apps, "windows", lambda: [target]), patch.object(presence, "confirm", approve):
            box = page.get_by_label("Message Aeris")
            box.fill("List controls in python")
            box.press("Enter")
            page.get_by_text("checkbox · Preview", exact=False).first.wait_for()
            assert not approved
            box.fill("check the first checkbox")
            box.press("Enter")
            page.get_by_text("Verified 1 step in python.", exact=False).first.wait_for()
            assert len(approved) == 1
            assert win32gui.SendMessage(win32gui.GetDlgItem(h, 101), win32con.BM_GETCHECK, 0, 0)
            assert not page.get_by_text("checkbox · Preview", exact=False).count()
            print("PASS: dashboard control list, checkbox by order, verified state, private list cleared")
            if os.environ.get("AERIS_NATIVE_MODEL_TEST") == "1":
                check_setting_save(page, target, box)
    finally:
        child.terminate()
        child.wait(5)
        child.stdout.close()


def check_setting_save(page, target, box):
    from unittest.mock import patch
    import win32con, win32gui
    from backend import presence

    def approve(source, description):
        if "Save routine" in description or "layout demo: Settings together:" in description:
            return "layout demo: Settings together:" in description
        return f"PID {target.pid}" in description and "window image" not in description

    with patch.object(presence, "confirm", approve):
        page.set_default_timeout(60000)
        box.fill("Make the preview visible and choose the bigger size")
        box.press("Enter")
        page.get_by_role("button", name="Save as routine").click()
        page.get_by_label("Routine name").fill("layout demo")
        page.get_by_role("button", name="Review and save").click()
        page.get_by_text("Saved. Say Run routine layout demo", exact=False).first.wait_for()
        page.reload()
        box.wait_for()
        preview = win32gui.GetDlgItem(target.hwnd, 101)
        large = win32gui.GetDlgItem(target.hwnd, 121)
        assert win32gui.SendMessage(large, win32con.BM_GETCHECK, 0, 0)
        for handle in (preview, large):
            win32gui.SendMessage(handle, win32con.BM_SETCHECK, 0, 0)
            assert not win32gui.SendMessage(handle, win32con.BM_GETCHECK, 0, 0)
        with patch.object(presence, "answer", side_effect=AssertionError("Unexpected model call")):
            box.fill("Run routine layout demo")
            box.press("Enter")
            page.get_by_text("Verified all 2 proposed settings together after 2 changes.", exact=False).first.wait_for()
        assert all(win32gui.SendMessage(h, win32con.BM_GETCHECK, 0, 0) for h in (preview, large))
        print("PASS: model plan, save button, reload, replay without a model and native verification")


def check(base):
    os.environ["AERIS_DATA_ROOT"] = str(base)
    from backend import live_projects, live_skills, presence

    presence.DATA = base
    live_projects.ROOT = base / "sites"
    live_skills.DB = base / "notebook.db"
    app = FastAPI()
    app.include_router(presence.routes())

    @app.websocket("/{path:path}")
    async def no_push(socket: WebSocket):
        await socket.close()

    app.mount("/", StaticFiles(directory=ROOT / "frontend/dist", html=True))
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        url = "http://127.0.0.1:" + str(sock.getsockname()[1])
        server = uvicorn.Server(
            uvicorn.Config(app, access_log=False, log_level="error")
        )
        thread = threading.Thread(
            target=server.run, kwargs={"sockets": [sock]}, daemon=True
        )
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(0.05)
            assert server.started
            with sync_playwright() as pw:
                browser = pw.chromium.launch(
                    channel="msedge", headless=True, args=["--mute-audio"]
                )
                page = browser.new_page(viewport={"width": 1366, "height": 850})
                page.set_default_timeout(10000)
                page.goto(url)
                page.get_by_role("button", name="Speak replies").first.click()

                from backend import live_apps
                from unittest.mock import patch
                import win32gui
                with fixture() as (pid, handles):
                    discover = live_apps.windows
                    def only_fixture():
                        return [w for w in discover() if w.pid == pid and w.hwnd in handles]

                    assert len(only_fixture()) == 2
                    with patch.object(live_apps, "windows", only_fixture):
                        box = page.get_by_label("Message Aeris")
                        box.fill("minimize python")
                        box.press("Enter")
                        choices = page.get_by_role("group", name="Choose an option")
                        choices.wait_for()
                        assert "Fixture A" in choices.inner_text()
                        assert "Fixture B" in choices.inner_text()
                        assert not any(win32gui.IsIconic(h) for h in handles)
                        choices.get_by_text("Fixture B", exact=False).click()
                        page.get_by_text("Verified minimize for python.", exact=False).first.wait_for()
                        assert not win32gui.IsIconic(handles[0]) and win32gui.IsIconic(handles[1])
                        box.fill("minimize python")
                        box.press("Enter")
                        choices.wait_for()
                        box.fill("cancel")
                        box.press("Enter")
                        page.get_by_text("Cancelled the remaining steps", exact=False).first.wait_for()
                        assert not win32gui.IsIconic(handles[0]) and win32gui.IsIconic(handles[1])
                        print("PASS: two native windows, selected B minimized, A unchanged, cancel preserved state")
                        approvals = []
                        def approve_fixture(source, label):
                            approvals.append(label)
                            return "Fixture B" in label and "Fixture A" not in label and str(pid) in label
                        with patch.object(presence, "confirm", approve_fixture):
                            box.fill("minimize python then minimize it")
                            box.press("Enter")
                            choices.wait_for()
                            assert not approvals
                            box.fill("Fixture B")
                            box.press("Enter")
                            page.get_by_text("Verified minimize for python. Verified minimize for python.", exact=False).first.wait_for()
                            assert not approvals
                            # Only A is discoverable now. The follow-up must stay bound to B.
                            with patch.object(live_apps, "windows", lambda: [
                                w for w in only_fixture() if w.hwnd == handles[0]
                            ]):
                                box.fill("now close it")
                                box.press("Enter")
                                page.get_by_text("Verified the window closed.", exact=False).first.wait_for()
                            assert len(approvals) == 1
                            assert not win32gui.IsWindow(handles[1])
                            assert win32gui.IsWindow(handles[0]) and not win32gui.IsIconic(handles[0])
                            print("PASS: title answer, chained and cross-turn pronouns, simulated approval, only B closed")
                check_controls(page)
                browser.close()
        finally:
            server.should_exit = True
            thread.join(8)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as root:
        check(Path(root))
