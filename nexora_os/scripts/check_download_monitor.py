"""Run the Windows dashboard's PDF trigger and real polling loop in a temporary workspace."""
from pathlib import Path
import sys
import tempfile
import threading
import time
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright, expect

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from backend import build_watch, live_skills, live_watch, presence, routine_schedule, service_watch
from tests.test_live_watch import pdf

dist = root/"frontend/dist"
with tempfile.TemporaryDirectory() as directory, sync_playwright() as pw:
    sandbox = Path(directory)
    live_skills.DB = sandbox/"local.db"
    presence.DATA = sandbox/"data"
    live_watch.DOWNLOADS = sandbox/"Downloads"
    live_watch.DOWNLOADS.mkdir()
    live_watch.OUTPUT = sandbox/"Reports"
    live_watch.BACKGROUND_PAUSED = sandbox/"pause"
    live_watch.AUTO_SETTING = sandbox/"auto"
    # Exclude unrelated workers and simulate approval only inside this process.
    build_watch.run = service_watch.run = lambda *_: None
    routine_schedule.tick = lambda *_: None
    prompts = []
    presence.confirm = lambda source,label,**kw: prompts.append(label) or True
    pdf(live_watch.DOWNLOADS/"baseline.pdf")
    turn = next(r.endpoint for r in presence.routes().routes if r.path.endswith("/turn"))
    browser = pw.chromium.launch(channel="msedge",headless=True)
    page = browser.new_page(reduced_motion="reduce")
    page.add_init_script("localStorage.setItem('aeris-auto-speak','off')")
    errors = []
    page.on("pageerror",lambda e:errors.append(str(e)))
    def route(r):
        path = urlsplit(r.request.url).path
        file = (dist/(path.lstrip("/") or "index.html")).resolve()
        if file.is_relative_to(dist) and file.is_file():
            return r.fulfill(path=file)
        if path.endswith(("/turn","/memory-turn")):
            return r.fulfill(json=turn(presence.Conversation(**r.request.post_data_json)))
        return r.fulfill(json={})
    page.route("**/*",route)
    page.goto("http://127.0.0.1:8000/")
    def send(text,expected):
        field=page.get_by_label("Message Aeris",exact=True)
        field.fill(text)
        field.press("Enter")
        expect(page.locator("body")).to_contain_text(expected,timeout=15000)
    send("G, whenever I download a PDF, summarize it and save the summary.","Enabled while")
    assert len(prompts)==1 and live_watch.history()["active"]==["pdf"]
    monitor=live_watch.Monitor()
    task=threading.Thread(target=monitor.run,args=(None,presence.check_stop,.15),daemon=True)
    task.start()
    try:
        temp=live_watch.DOWNLOADS/"agenda.pdf.crdownload"
        pdf(temp)
        time.sleep(.5)
        assert not live_watch.history()["events"]
        temp.rename(temp.with_suffix(""))
        message=monitor.messages.get(timeout=50)
        assert "saved a local PDF summary" in message and "agenda" not in message,message
        report,=live_watch.OUTPUT.glob("*.txt")
        content=report.read_text(encoding="utf-8")
        assert "agenda.pdf" in content and "Friday at noon" in content and "[Page 1]" in content
        assert live_watch.history()["events"][0]["status"]=="done"
        send("Show PDF automation history","done")
        send("Stop PDF automation","Disabled pdf automation")
        assert live_watch.history()["active"]==[]
        pdf(live_watch.DOWNLOADS/"after.pdf")
        time.sleep(.5)
        assert len(list(live_watch.OUTPUT.iterdir()))==1 and monitor.messages.empty()
        assert not errors,errors
        print("PASS dashboard trigger, pending download, source citation, one verified report, notification queue, history and stop")
    finally:
        monitor.quit.set()
        task.join(3)
        browser.close()
