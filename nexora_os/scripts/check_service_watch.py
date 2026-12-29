"""Exercise the built UI with a temporary database and simulated owner approval."""
from pathlib import Path
import sys
import tempfile
from urllib.parse import urlsplit


from playwright.sync_api import sync_playwright, expect

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
from backend import live_skills, presence

dist=root/"frontend/dist"
with tempfile.TemporaryDirectory() as folder, sync_playwright() as pw:
    live_skills.DB=Path(folder)/"test.db"
    presence.DATA=Path(folder)
    presence.confirm=lambda *_:True
    turn=next(r.endpoint for r in presence.routes().routes if r.path.endswith("/turn"))
    from backend import live_watch, service_watch
    import threading
    live_watch.AUTO_SETTING=Path(folder)/"auto"
    live_watch.BACKGROUND_PAUSED=Path(folder)/"pause"
    monitor=live_watch.Monitor()
    def stop():
        if not live_watch.enabled():
            raise InterruptedError()
    worker=threading.Thread(target=service_watch.run,args=(monitor,stop),daemon=True)
    browser=pw.chromium.launch(channel="msedge",headless=True)
    page=browser.new_page(reduced_motion="reduce")
    page.add_init_script("localStorage.setItem('aeris-auto-speak','off')")
    results=[]
    errors=[]
    page.on("pageerror",lambda e:errors.append(str(e)))
    def route(r):
        req=r.request
        path=urlsplit(req.url).path
        if req.method=="GET":
            file=(dist/(path.lstrip("/") or "index.html")).resolve()
            if file.is_relative_to(dist) and file.is_file():
                return r.fulfill(path=file)
        if path=="/api/presence/turn":
            result=turn(presence.Conversation(**req.post_data_json))
            results.append(result)
            return r.fulfill(json=result)
        return r.fulfill(json={})
    page.route("**/*",route)
    page.goto("http://127.0.0.1:8000")
    field=page.get_by_label("Message Aeris",exact=True)
    def ask(text,expected):
        field.fill(text)
        field.press("Enter")
        expect(page.locator("body")).to_contain_text(expected,timeout=10000)
        assert expected in results[-1]["reply"],results[-1]
        assert results[-1]["private"]

    ask("Notify me when a deployment fails","Deployment alerts enabled")
    live_watch.BACKGROUND_PAUSED.touch()
    worker.start()
    try:
        assert service_watch.report_deployment("sample",17)
        page.wait_for_timeout(2300)
        assert monitor.messages.empty()
        live_watch.BACKGROUND_PAUSED.unlink()
        assert "exit 17" in monitor.messages.get(timeout=5)
        ask("Show deployment history","sample")
        ask("Stop deployment alerts","Deployment alerts disabled")
        assert not service_watch.report_deployment("sample",3)
        assert not errors
        print("PASS desktop UI, pause and resume, queued failure, history and opt-out")
    finally:
        monitor.quit.set()
        worker.join(3)
        browser.close()
