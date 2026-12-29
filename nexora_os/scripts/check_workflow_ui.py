"""Exercise the built UI and real Windows routine handlers with disposable local data."""
import tempfile,sys
from pathlib import Path
from urllib.parse import urlsplit
from unittest.mock import patch
from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from backend import live_skills,presence,server
out=Path(tempfile.gettempdir())/"Aeris-QA"
out.mkdir(exist_ok=True)

with sync_playwright() as pw:
    browser=pw.chromium.launch(channel="msedge",headless=True,chromium_sandbox=True)
    for width,height in [(1440,900),(390,844)]:
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            presence.DATA=root
            server.EMERGENCY_STOP_FILE=root/"emergency_stop.json"
            live_skills.DB=root/"test.db"
            client=TestClient(server.app)
            errors=[]
            page=browser.new_page(viewport={"width":width,"height":height},reduced_motion="reduce")
            page.on("pageerror",lambda e:errors.append(str(e)))
            def route(r):
                req=r.request
                path=urlsplit(req.url).path
                if path in ["/api/workflows","/api/presence/turn"]:
                    with patch.object(presence,"confirm",return_value=True):
                        result=client.request(req.method,path,content=req.post_data,headers={"Content-Type":"application/json"})
                    return r.fulfill(status=result.status_code,body=result.content,content_type="application/json")
                if req.method=="GET" and req.url.startswith("http://127.0.0.1:8000/"):
                    return r.continue_()
                r.fulfill(status=403,json={})
            page.route("**/*",route)
            page.set_default_timeout(6500)
            page.goto("http://127.0.0.1:8000/workflows")
            def click(label):
                page.get_by_role("button",name=label,exact=True).click()
            click("Use these steps")
            click("Add step")
            page.get_by_label("Step 3",exact=True).fill("Add task Test the editor")
            click("Move step 3 up")
            click("Remove step 1")
            assert page.get_by_label("Step 1",exact=True).input_value()=="Add task Test the editor"
            click("Review steps")
            click("Edit steps")
            click("Review steps")
            click("Save routine")
            page.get_by_text("Saved. Say",exact=False).wait_for()
            page.reload()
            click("Run routine")
            page.locator('.wf-output').filter(has_text="Test the editor").wait_for()
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
            page.screenshot(path=out/f"workflows-{width}.png")
            from backend import routine_schedule
            from datetime import datetime, timedelta
            page.get_by_role("combobox",name="Trigger",exact=True).select_option("daily")
            page.get_by_label("Local time").fill("09:30")
            click("Set schedule")
            page.locator(".wf-schedule h2").filter(has_text="daily at 09:30").wait_for()
            page.reload()
            page.locator(".wf-schedule h2").filter(has_text="daily at 09:30").wait_for()
            tomorrow = (datetime.now()+timedelta(days=1)).replace(hour=9,minute=31)
            assert "done" in routine_schedule.tick(presence.check_stop,tomorrow.timestamp())
            click("Refresh workflows")
            page.locator(".wf-schedule summary").first.click()
            page.locator(".wf-schedule details .wf-output").filter(has_text="Test the editor").wait_for()
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
            page.screenshot(path=out/f"schedules-{width}.png")
            page.get_by_role("combobox",name="Trigger",exact=True).select_option("application")
            page.get_by_role("combobox",name="Application",exact=True).select_option(label="VLC")
            click("Change schedule")
            page.locator(".wf-schedule h2").filter(has_text="when vlc opens").wait_for()
            click("Cancel schedule")
            page.locator(".wf-output").filter(has_text="Cancelled").wait_for()
            assert not client.get("/api/workflows").json()["workflows"][0].get("schedule")
            print(width,"passed schedule, reload, timed run, report, change to app event and cancel")
            click("Edit")
            assert page.get_by_label("Routine name",exact=True).is_disabled()
            assert page.get_by_label("Step 2",exact=True).input_value()=="List tasks"
            page.get_by_label("Step 1",exact=True).fill("System health")
            click("Review steps")
            click("Save changes")
            page.get_by_text("Saved. Updated",exact=False).wait_for()
            click("Duplicate")
            click("Review steps")
            click("Save routine")
            page.get_by_text("Saved. Say",exact=False).wait_for()
            assert len(client.get("/api/workflows").json()["workflows"])==2
            click("Remove")
            page.get_by_text("Removed the routine.",exact=True).wait_for()
            click("Refresh workflows")
            click("New workflow")
            page.get_by_label("Routine name",exact=True).fill("Unsupported")
            page.get_by_label("Step 1",exact=True).fill("Read all email")
            click("Review steps")
            page.locator('.wf [role="alert"]').wait_for()
            click("Close editor")
            click("New workflow")
            page.get_by_label("Routine name",exact=True).fill("Branch check")
            page.get_by_label("Run condition").select_option("a reminder is due")
            click("Remove step 2")
            page.get_by_label("Step 1",exact=True).fill("List reminders")
            page.get_by_label("Otherwise Step 1",exact=True).fill("List tasks")
            click("Add otherwise step")
            page.get_by_label("Otherwise Step 2",exact=True).fill("List reminders")
            click("Otherwise Move step 2 up")
            click("Otherwise Remove step 1")
            click("Review steps")
            page.locator(".wf-decision").wait_for()
            click("Save routine")
            page.get_by_text("Saved. Say",exact=False).wait_for()
            page.reload()
            page.locator(".wf-decision").wait_for()
            click("Run routine")
            page.locator(".wf-output").filter(has_text="No.").filter(has_text="Test the editor").wait_for()
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
            page.screenshot(path=out/f"branches-{width}.png")
            click("Edit")
            assert page.get_by_label("Otherwise Step 1",exact=True).input_value()=="List tasks"
            page.get_by_label("Run condition").select_option("there are open tasks")
            click("Review steps")
            click("Save changes")
            page.get_by_text("Saved. Updated",exact=False).wait_for()
            click("Run routine")
            page.locator(".wf-output").filter(has_text="Yes.").wait_for()
            click("Duplicate")
            assert page.get_by_label("Run condition").input_value()=="there are open tasks"
            click("Close editor")
            click("Remove")
            page.get_by_text("Removed the routine.",exact=True).wait_for()
            assert not errors,errors
            assert len(client.get("/api/workflows").json()["workflows"])==1
            click("New workflow")
            page.get_by_label("Routine name",exact=True).fill("Preview everywhere")
            page.get_by_label("Run condition").select_option("each-app")
            page.get_by_label("Applications in order").fill("Editor, Studio, Player")
            click("Add step")
            page.get_by_label("Step 2",exact=True).fill("select tab Details")
            click("Review steps")
            page.locator(".wf-track li").nth(5).wait_for()
            assert page.locator(".wf-track li small").all_text_contents()==["Editor","Editor","Studio","Studio","Player","Player"]
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
            page.screenshot(path=out/f"app-loop-{width}.png")
            click("Save routine")
            page.get_by_text("Saved. Say",exact=False).wait_for()
            click("Edit")
            assert page.get_by_label("Applications in order").input_value()=="Editor, Studio, Player"
            assert page.get_by_label("Step 2",exact=True).input_value()=="select tab Details"
            assert not errors,errors
            print(width,"passed loop review, save and edit")
            print(width,"passed create, reorder, edit, persist, run, duplicate, remove, refresh, invalid step, both conditional paths and cancel")
            page.close()
    browser.close()
