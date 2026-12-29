"""Use an isolated PDF download and real chat handler in the built dashboard."""
from pathlib import Path
import json
import sys
import tempfile
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright, expect

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
from backend import live_watch,live_skills,presence
from tests.test_live_watch import make_report

dist=root/"frontend/dist"
with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
    live_skills.DB=Path(tmp)/"local.db"
    presence.DATA=Path(tmp)/"data"
    live_watch.DOWNLOADS=Path(tmp)/"Downloads"
    live_watch.DOWNLOADS.mkdir()
    live_watch.OUTPUT=Path(tmp)/"Reports"
    live_watch.configure(live_skills.Step("watch","pdf"))
    presence.answer=lambda *a,**kw:"[1,2,3,4,5]"
    make_report(live_watch.DOWNLOADS/"Example.pdf",141)
    live_watch.tick(lambda:None,clock=lambda:0)
    assert "saved" in live_watch.tick(lambda:None,clock=lambda:9)
    turn=next(r.endpoint for r in presence.routes().routes if r.path.endswith("/memory-turn"))
    browser=pw.chromium.launch(channel="msedge",headless=True)
    page=browser.new_page(reduced_motion="reduce")
    page.set_default_timeout(5000)
    page.add_init_script("localStorage.setItem('aeris-auto-speak','off')")
    errors=[]
    page.on("pageerror",lambda e:errors.append(str(e)))
    def route(r):
        path=urlsplit(r.request.url).path
        f=(dist/(path.lstrip("/") or "index.html")).resolve()
        if f.is_relative_to(dist) and f.is_file():
            return r.fulfill(path=f)
        if path.endswith(("/turn","/memory-turn")):
            return r.fulfill(json=turn(presence.Conversation(**r.request.post_data_json)))
        return r.fulfill(json={})
    page.route("**/*",route)
    page.goto("http://127.0.0.1:8000/")
    field=page.get_by_label("Message Aeris",exact=True)

    field.fill("Show my latest PDF summary")
    field.press("Enter")
    button=page.get_by_role("button",name="Ask original PDF",exact=True)
    expect(button).to_be_visible()
    assert "Team 91 presented" not in page.locator("body").inner_text()
    button.click()
    expect(field).to_have_value("Ask original PDF ")
    field.press_sequentially("about Team 91")
    field.press("Enter")
    expect(page.get_by_text("Team 91 presented",exact=False)).to_be_visible(timeout=15000)
    assert "[Page 91]" in page.locator("body").inner_text()
    for width in (390,1280):
        page.set_viewport_size(dict(width=width,height=780))
        assert button.evaluate("el=>el.getBoundingClientRect().right<=innerWidth+1")
    assert not errors,errors
    browser.close()
    print("PASS source PDF search through chat, omitted page 91, narrow and wide layouts")
