"""Exercise browser source controls with sample captures and real local storage."""
from pathlib import Path
import sys
import tempfile
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright, expect

root = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
from backend import live_skills, live_workbench, presence

dist = root/"frontend/dist"
with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
    from backend import embedded_browser as eb, learned_documents as docs
    docs.location=lambda:Path(tmp)/"library.db"
    docs.embeddings=lambda texts,stop:[None]*len(texts)
    eb.available.set()
    def capture(req):
        assert req.verb=="capture"
        req.finish(True,(req.value,req.value,"Evidence about daylight and solar energy from "+req.value))
    eb.requests.put_nowait=capture
    def interpret(body,control_plan=None):
        if control_plan:
            return '{"findings":[{"source":1,"quote":"Evidence about daylight and solar energy","explanation":"Generated interpretation"}]}'
        return "Generated interpretation [1] [2]."
    presence.answer=interpret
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
        if path.endswith("/turn") and r.request.post_data_json["text"] not in ("Suggest a next step.","Another suggestion"):
            return r.fulfill(json=turn(presence.Conversation(**r.request.post_data_json)))
        if path.endswith("/turn"):
            return r.fulfill(json={"kind":"chat","reply":"Check the calendar." if not live_skills.DB.exists() else "Check overlaps. "*45})
        if path.endswith("/memory-turn"):
            return r.fulfill(json=turn(presence.Conversation(**r.request.post_data_json)))
        return r.fulfill(json={})
    page.route("**/*",route)
    page.goto("http://127.0.0.1:8000/")
    field=page.get_by_label("Message Aeris",exact=True)
    def send(text):
        field.fill(text)
        field.press("Enter")
    send("Compare https://one.org and https://two.org in Aeris browser")
    ask=page.get_by_role("button",name="Ask these sources")
    ask.click()
    expect(field).to_have_value("Ask these sources ")
    field.press_sequentially("what is mentioned?")
    field.press("Enter")
    expect(page.get_by_text("Local interpretation",exact=False)).to_be_visible()
    assert not docs.location().exists()
    from backend import desktop_research
    desktop_research.target_dir=lambda:Path(tmp)
    for label,extension in (("Word","docx"),("PowerPoint","pptx")):
        page.get_by_role("button",name="Save "+label+" to Desktop").click()
        expect(page.get_by_text("."+extension,exact=False).first).to_be_visible()
        assert len(list(Path(tmp).glob("*."+extension)))==1
    page.get_by_role("button",name="Save excerpts to my library").click()
    expect(page.get_by_text("Learned #1",exact=False)).to_be_visible()
    assert docs.location().exists()
    page.reload()
    send("Search my library for daylight")
    expect(page.get_by_text("https://one.org",exact=False).first).to_be_visible()
    text=page.locator("body").inner_text()
    assert "https://two.org" in text and "Generated interpretation" not in text and not errors
    print("PASS browser follow-up, encrypted library save and source retrieval after reload")
    with eb._lock:
        eb._reports.clear()
    def no_network(req):
        raise AssertionError("Resuming saved research must not navigate")
    eb.requests.put_nowait=no_network
    page.reload()
    send("Resume my last research")
    expect(page.get_by_text("Resumed #1",exact=False)).to_be_visible()
    ask.click()
    field.press_sequentially("which sources mention daylight?")
    field.press("Enter")
    expect(page.get_by_text("Local interpretation",exact=False)).to_be_visible()
    for label,extension in (("Word","docx"),("PowerPoint","pptx")):
        page.get_by_role("button",name="Save "+label+" to Desktop").click()
        expect(page.get_by_text("."+extension,exact=False).first).to_be_visible()
        assert len(list(Path(tmp).glob("*."+extension)))==2
    print("PASS restore, ask and export after clearing live research")
    eb.requests.put_nowait=capture
    page.get_by_role("button",name="Check for changes").click()
    expect(page.get_by_text("Rechecked 2 of 2",exact=False)).to_be_visible()
    assert not errors
    print("PASS refresh saved evidence from the dashboard")
    from backend import research_office
    from backend.research_sources import Source
    eb.requests.put_nowait=no_network
    for title in ("Solar energy","Solar forecast"):
        item=Source(title,"https://example.org/study",title+" measured at the Chennai campus during April.","Study")
        ref=eb.remember(eb.BrowserReport("Example",title,[item],"Unverified draft"))
        assert turn(presence.Conversation(text="Save these sources to my library",browser_ref=ref))["verified"]
        eb.discard(ref)
    page.reload()
    old=set(Path(tmp).glob("*.pptx"))
    send("Make slides from my saved research on solar")
    chooser=page.get_by_role("group",name="Choose an option")
    chooser.get_by_role("button",name="Solar forecast",exact=False).click()
    expect(page.get_by_text(".pptx",exact=False).first).to_be_visible()
    file,=set(Path(tmp).glob("*.pptx"))-old
    stored=eb.saved_report(next(reversed(eb._reports)))
    assert stored.topic=="Solar forecast" and research_office.verified(file.read_bytes(),"pptx",stored)
    print("PASS saved topic choice and offline presentation export after dashboard reload")
    from backend import browser_choice
    browser_choice.profiles=lambda:[("Default","Home"),("Profile 8","Work")]
    launches=[]
    presence.launch=lambda *args:launches.append(args) or True
    presence.confirm=lambda *_:False
    page.reload()
    send("Open Chrome then add task Review invoice")
    choices=page.get_by_role("group",name="Choose an option")
    expect(choices).to_be_visible()
    assert not launches
    choices.get_by_text("Work",exact=True).click()
    expect(page.get_by_text("Verified Chrome profile 2",exact=False)).to_be_visible()
    assert launches==[("chrome","Profile 8")]
    send("List tasks")
    expect(page.get_by_text("#1 Review invoice",exact=False)).to_be_visible()
    assert not errors
    from backend import live_watch as watch
    from datetime import datetime,timedelta
    watch.OUTPUT=Path(tmp)/"Reports"
    def quote(body,control_plan):
        import json
        line=next(row for row in body.document.splitlines() if "CPU" in row)
        return json.dumps({"line":int(line[1:line.index("]")]),"quote":"RAM 50%"})
    presence.answer=quote
    watch.configure(live_skills.Step("watch","weekly"))
    for i in range(2):
        live_skills.health=lambda:f"CPU {20+i}% · RAM 50%"
        watch.tick(lambda:None,datetime(2026,1,5)+timedelta(weeks=i),clock=lambda:100+i)
    for width in (1180,390):
        page.set_viewport_size({"width":width,"height":820})
        page.reload()
        send("Show my latest weekly system report")
        group=page.get_by_role("group",name="Automation report actions")
        group.get_by_text("Ask this report",exact=True).click()
        expect(field).to_have_value("Ask this report ")
        field.press_sequentially("CPU")
        field.press("Enter")
        expect(page.get_by_text("Matching passages",exact=False)).to_be_visible()
        group.get_by_text("Compare with previous",exact=True).click()
        expect(page.get_by_text("percentage points",exact=False)).to_be_visible()
        group.get_by_text("Previous report",exact=True).click()
        expect(page.get_by_text("CPU 20%",exact=False)).to_be_visible()
        expect(page.get_by_text("percentage points",exact=False)).to_have_count(0)
        send("How much memory was used?")
        expect(page.get_by_text("Report excerpt",exact=False)).to_be_visible()
        group.get_by_text("Close report",exact=True).click()
        expect(group).to_have_count(0)
        expect(page.get_by_text("RAM 50%",exact=False)).to_have_count(0)
        send("How much memory was used in my latest weekly report?")
        expect(page.get_by_text("Report excerpt",exact=False)).to_be_visible()
        assert not errors
    print("PASS report questions, comparisons and previous report at two widths")
    browser.close()
    print("PASS profile choice, simulated launch and verified task creation")
