"""Run the built briefing UI against the Windows API and a real local model."""

from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
import sys
import threading
from datetime import datetime, timedelta
from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright, expect

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from backend import server, live_skills, live_watch, briefing_schedule, presence  # noqa: E402

dist = root / "frontend/dist"
with TemporaryDirectory() as folder, sync_playwright() as pw:
    server.DATA_DIR = Path(folder)
    live_skills.DB = Path(folder) / "notes.db"
    live_skills.notebook(live_skills.Step("task", "Prepare meeting slides"))
    client = TestClient(server.app)
    browser = pw.chromium.launch(channel="msedge", headless=True)
    page = browser.new_page(viewport={"width": 1140, "height": 790})
    page.set_default_timeout(5500)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))

    def handle(r):
        path = urlsplit(r.request.url).path
        file = (
            dist
            / (
                "index.html"
                if r.request.resource_type == "document"
                else path.lstrip("/")
            )
        ).resolve()
        if file.is_relative_to(dist) and file.is_file():
            return r.fulfill(path=file)
        if path.startswith("/workflows/"):
            response = client.request(
                r.request.method,
                path,
                content=r.request.post_data,
                headers={"Content-Type": "application/json"},
            )
            return r.fulfill(status=response.status_code, json=response.json())
        if path == "/api/workflows":
            return r.fulfill(json={"workflows": [], "conditions": [], "total": 0})
        return r.fulfill(json={})

    page.route("**/*", handle)
    page.goto("http://127.0.0.1:8000/workflows")
    page.locator(".wf-brief summary").click()
    page.get_by_role("button", name="Open tasks", exact=True).click()
    page.get_by_role("button", name="Save briefing").click()
    run = page.get_by_role("button", name="Run Daily briefing")
    expect(run).to_be_visible()
    page.reload()
    page.locator(".wf-brief summary").click()
    run.click(timeout=200000)
    expect(page.locator(".wf-brief article")).to_have_count(3, timeout=200000)
    print(ascii(page.locator(".wf-brief article").all_inner_texts())[:650])
    expect(page.locator(".wf-brief [role=status]")).to_contain_text("3 steps completed")
    expect(page.locator(".wf-brief article").last).to_contain_text("Disk space:")
    page.get_by_role("button", name="Schedule", exact=True).click()
    page.get_by_role("combobox", name="Repeat", exact=True).select_option("every friday")
    page.get_by_label("PC time", exact=True).fill("09:15")
    page.get_by_role("button", name="Save schedule").click()
    expect(page.get_by_role("button", name="every friday at 09:15")).to_be_visible()
    page.reload()
    page.locator(".wf-brief summary").click()
    expect(page.get_by_role("button", name="every friday at 09:15")).to_be_visible()
    # Simulate the PC waking up after a midnight run was due, using only this test database.
    yesterday = (datetime.now() - timedelta(days=1)).timestamp()
    briefing_schedule.configure(
        server.DATA_DIR, "Daily briefing", "daily at 00:00", yesterday
    )
    monitor = live_watch.Monitor()
    worker = threading.Thread(
        target=briefing_schedule.run,
        args=(monitor, presence.check_stop, 0.1),
        daemon=True,
    )
    worker.start()
    try:
        message = monitor.messages.get(timeout=205)
        assert "ready" in message, message
    finally:
        monitor.quit.set()
        worker.join(3)
    page.reload()
    page.locator(".wf-brief summary").click()
    page.get_by_role("button", name="Reports ·").click()
    report = (
        page.locator(".briefing-timer button")
        .filter(has_text=datetime.now().strftime("%Y-%m-%d"))
        .last
    )
    expect(report).to_be_enabled()
    report.click()
    expect(page.locator(".wf-brief [role=status]")).to_contain_text("Scheduled report")
    expect(page.locator(".wf-brief article")).to_have_count(3)
    expect(page.locator(".wf-brief article").nth(1)).to_contain_text(
        "Prepare meeting slides"
    )
    page.get_by_role("button", name="daily at 00:00").click()
    for width in (1140, 390, 320):
        page.set_viewport_size({"width": width, "height": 750})
        page.wait_for_timeout(150)
        assert page.evaluate(
            "document.documentElement.scrollWidth<=innerWidth && [...document.querySelectorAll('.wf-brief button,.wf-brief input,.wf-brief article')].every(e=>e.getBoundingClientRect().right<=innerWidth+1)"
        ), width
    page.get_by_role("button", name="Turn off schedule").click()
    expect(page.get_by_role("button", name="Schedule", exact=True)).to_be_visible()
    assert len(briefing_schedule.reports(server.DATA_DIR, "Daily briefing")) == 1
    print("PASS schedule, reload, tray worker catch-up, report, disable")
    assert not errors, errors
    browser.close()
    print("PASS saved, reloaded, ran local briefing, verified at three widths")

