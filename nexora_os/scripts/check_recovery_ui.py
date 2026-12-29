"""Verify Windows desktop recovery in the built dashboard with an isolated checkpoint."""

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

                from backend import app_continuation as flow, desktop_context, desktop_recovery
                from unittest.mock import patch
                import psutil
                target = desktop_context.Target(10,os.getpid(),"editor")
                window = flow.Window(target,psutil.Process().create_time(),"Demo")
                prompt = flow.Checkpoint(("Use Editor to click Apply and verify Done appears",),0,
                    flow.Question((window,),effect="accessible"),time.monotonic()+120).prompt()
                assert prompt["choice"] in flow._persisted
                with patch.object(flow.Window,"current",return_value=True):
                    page.reload()
                    resume = page.get_by_role("button",name="Resume paused desktop task")
                    resume.wait_for()
                    assert resume.is_enabled()
                    resume.click()
                    options=page.get_by_role("group",name="Choose an option")
                    options.wait_for()
                    assert "Check again" in options.inner_text()
                    assert options.get_by_text("Cancel",exact=True).count()==1
                    options.get_by_text("Cancel",exact=True).click()
                    page.get_by_text("Earlier changes may still be present.",exact=False).wait_for()
                    assert not desktop_recovery.available()
                    page.reload()
                    page.get_by_label("Message Aeris").wait_for()
                    assert not resume.is_visible()
                    print("Recovered after refresh and cancelled once with no desktop input.")
                    from backend import app_work
                    deferred=flow.Checkpoint(("Use Editor to check Preview then check Loop",),0,
                        flow.Question((window,)),time.monotonic()+120).prompt()
                    assert deferred["can_defer"]
                    page.reload()
                    resume.click()
                    options.get_by_role("button",name="Save for later").click()
                    page.get_by_text("Saved the remaining steps",exact=False).wait_for()
                    page.reload()
                    shortcut=page.get_by_role("button",name="Saved desktop tasks",exact=True)
                    shortcut.click()
                    panel=page.get_by_role("region",name="Saved desktop tasks")
                    panel.locator("summary").click()
                    assert "check Preview then check Loop" in panel.inner_text()
                    for width,height in [(1366,850),(390,844)]:
                        page.set_viewport_size(dict(width=width,height=height))
                        page.wait_for_timeout(300)
                        assert panel.evaluate("el=>el.scrollWidth<=el.clientWidth+1 && document.documentElement.scrollWidth<=innerWidth+1")
                        panel.screenshot(path=str(base/f"review-{width}.png"))
                    with patch.object(app_work,"find_windows",return_value=[target]),patch.object(
                            flow.Window,"capture",return_value=window),patch.object(app_work,"run_step") as run:
                        panel.get_by_role("button",name="Review windows").click()
                        options.get_by_text("Cancel",exact=True).click()
                        page.get_by_text("The task is still saved",exact=False).wait_for()
                        run.assert_not_called()
                    shortcut.click()
                    panel.get_by_text("Forget",exact=True).click()
                    panel.get_by_text("Keep",exact=True).click()
                    panel.get_by_text("Forget",exact=True).click()
                    panel.get_by_text("Remove",exact=True).click()
                    page.get_by_text("Removed the saved task",exact=False).wait_for()
                    page.reload()
                    page.get_by_label("Message Aeris").wait_for()
                    assert not shortcut.is_visible()
                    print("Saved, reloaded, reviewed, cancelled, kept and removed a deferred workflow.")
                browser.close()
        finally:
            server.should_exit = True
            thread.join(8)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as root:
        check(Path(root))
