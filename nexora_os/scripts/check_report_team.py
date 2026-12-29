"""Exercise the built dashboard against real report handlers and an isolated notebook."""
from pathlib import Path
import sys
import tempfile
from urllib.parse import urlsplit
from unittest.mock import patch

from playwright.sync_api import sync_playwright, expect

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
from backend import live_skills, live_reports, presence

dist=root/"frontend/dist"
with tempfile.TemporaryDirectory() as folder, sync_playwright() as pw:
    live_skills.DB=Path(folder)/"test.db"
    presence.DATA=Path(folder)
    presence.confirm=lambda *_:False
    turn=next(r.endpoint for r in presence.routes().routes if r.path.endswith("/turn"))
    live_skills.notebook(live_skills.Step("task","Check project files"))
    live_reports.agent("create","planner tasks reminders",lambda:None)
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
    with patch.object(live_skills,"health",side_effect=OSError("sensor failed")):
        field.fill("Check my tasks, reminders and PC health")
        field.press("Enter")
        retry=page.get_by_role("button",name="Retry failed checks")
        expect(retry).to_be_visible()
        expect(page.locator("body")).to_contain_text("Check project files")
        assert not results[0]["verified"]
        assert results[0]["agents"][0]["agent"]=="planner"
    live_skills.notebook(live_skills.Step("task","Later addition"))
    retry.click()
    expect(page.locator("body")).to_contain_text("RAM")
    assert results[1]["verified"] and len(results[1]["agents"])==2
    assert results[1]["agents"][1]["sources"]==["health"]
    assert "Check project files" in results[1]["reply"] and "Later addition" not in results[1]["reply"]
    from backend import office_export
    from docx import Document
    with patch.object(office_export,"exports_folder",return_value=Path(folder)):
        page.get_by_role("group",name="Agent report").get_by_role("button",name="Save as Word").click()
        expect(page.locator("body")).to_contain_text("Aeris briefing-")
        doc=Document(next(Path(folder).glob("Aeris briefing-*.docx")))
        words="\n".join(p.text for p in doc.paragraphs)
        assert "Check project files" in words and "RAM" in words and "Later addition" not in words
        assert results[-1]["verified"]
    page.get_by_role("button",name="Agent history",exact=True).click()
    expect(page.locator("body")).to_contain_text("health specialist (health) failed")
    assert "Check project files" not in results[-1]["reply"] and not errors,errors
    print("PASS dashboard delegated the report, showed partial failure, retried only PC health and reopened metadata history")
    with patch.object(office_export,"exports_folder",return_value=Path(folder)):
        field.fill("Prepare a Word report of my tasks and reminders")
        field.press("Enter")
        expect(page.locator("body")).to_contain_text("Aeris briefing-")
        assert len(list(Path(folder).glob("Aeris briefing-*.docx")))==2
        assert "Later addition" in results[-1]["reply"]
        assert results[-1]["verified"] and not errors,errors
    print("PASS dashboard saved a verified Word briefing with the requested task")
    field.fill("Show agent performance")
    field.press("Enter")
    expect(page.locator("body")).to_contain_text("Report agents · last 24 hours")
    assert results[-1]["private"] and results[-1]["silent"] and "median" in results[-1]["reply"]
    assert "Check project files" not in page.locator("body").inner_text() and not errors
    print("PASS dashboard shows timing and outcome data without report contents")
    browser.close()
