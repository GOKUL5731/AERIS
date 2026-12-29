"""Exercise the shipped dashboard and local turn handler against a synthetic registration."""
from pathlib import Path
import json
import sys
import tempfile
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright, expect

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
from backend import embedded_browser,live_skills,presence

sent=[]
reviews=[]

def simulate(job):
    if job.verb=="survey":
        job.finish(True,["https://event.example.org","tok",["name","email","attendance","organization"],[],
                         {"required":["name","email","attendance"],"choices":{"attendance":["Online","In person"]}}])
    else:
        assert job.verb=="populate"
        sent.append(json.loads(job.value))
        job.finish(True,"Filled and checked. Review the form before submitting.")

embedded_browser.available.set()
embedded_browser.requests.put_nowait=simulate
presence.confirm=lambda _,msg: reviews.append(msg) or "event.example.org" in msg
dist=root/"frontend/dist"
with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
    live_skills.DB=Path(tmp)/"local.db"
    presence.DATA=Path(tmp)/"data"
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
    form=page.get_by_role("form",name="Event registration")
    for width in (390,1280):
        page.set_viewport_size({"width":width,"height":780})
        field.fill("Apply for this event")
        field.press("Enter")
        expect(form).to_be_visible()
        assert form.evaluate("el=>el.scrollWidth<=el.clientWidth+1 && el.getBoundingClientRect().right<=innerWidth")
        form.locator("input").first.fill("Alex")
        form.get_by_role("button",name="Continue").click()
        expect(form).to_contain_text("Ready for review")
        assert not sent and not reviews
        if width==390:
            form.get_by_role("button",name="Cancel").click()
            expect(page.get_by_text("Discarded",exact=False)).to_be_visible()
        else:
            form.locator("input[type=email]").fill("test@example.org")
            form.locator("select").select_option(label="Online")
            form.get_by_role("button",name="Review details").click()
            expect(page.get_by_text("Filled and checked",exact=False)).to_be_visible()
            assert len(sent)==len(reviews)==1
            for entry in ("Alex","test@example.org","Online"):
                assert entry in reviews[0] and entry in str(sent[0])
                assert entry not in page.locator("body").inner_text()
    assert not errors,errors
    browser.close()
    print("PASS registration layout, partial answers, cancel, review, private chat")
