"""Test the built background rules panel without changing installed automations."""
from pathlib import Path
import sys
import tempfile
import time
from urllib.parse import urlsplit
from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright, expect

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
from backend import live_skills,live_watch,presence,server
from tests.test_live_watch import pdf

dist=root/"frontend/dist"
out=Path(tempfile.gettempdir())/"Aeris-QA"
out.mkdir(exist_ok=True)
with sync_playwright() as pw:
    browser=pw.chromium.launch(channel="msedge",headless=True)
    for width,height,legacy in [(1440,900,False),(390,844,False),(390,844,True)]:
        with tempfile.TemporaryDirectory() as folder:
            local=Path(folder)
            presence.DATA=local
            server.EMERGENCY_STOP_FILE=local/"emergency_stop.json"
            server.SECURITY_AUDIT_FILE=local/"audit"
            live_skills.DB=local/"test.db"
            live_watch.AUTO_SETTING=local/"auto"
            live_watch.BACKGROUND_PAUSED=local/"pause"
            live_watch.DOWNLOADS=local/"Downloads"
            live_watch.DOWNLOADS.mkdir()
            live_watch.OUTPUT=local/"Reports"
            client=TestClient(server.app)
            presence.confirm=lambda *_:True
            errors=[]
            page=browser.new_page(viewport={"width":width,"height":height},reduced_motion="reduce")
            page.on("pageerror",lambda e:errors.append(str(e)))
            def route(r):
                req=r.request
                path=urlsplit(req.url).path
                if legacy and path=="/api/workflows/background":
                    return r.fulfill(status=404,json={})
                if path in ("/api/workflows","/api/workflows/background","/api/presence/turn"):
                    result=client.request(req.method,path,content=req.post_data,headers={"Content-Type":"application/json"})
                    return r.fulfill(status=result.status_code,body=result.content,content_type="application/json")
                file=(dist/("index.html" if path=="/workflows" else path.lstrip("/"))).resolve()
                if file.is_relative_to(dist) and file.is_file():
                    return r.fulfill(path=file)
                return r.fulfill(status=403,json={})
            page.route("**/*",route)
            page.goto("http://127.0.0.1:8000/workflows")
            panel=page.locator(".wf-background")
            panel.locator("summary").click()
            def click(text):
                panel.get_by_role("button",name=text,exact=True).click(timeout=8000)
            expect(panel.locator("ol li")).to_have_count(6)
            click("Enable automation")
            expect(panel).to_contain_text("Stop automation")
            assert live_watch.history()["active"]==["pdf"]
            pdf(live_watch.DOWNLOADS/"private-name.pdf")
            from unittest.mock import patch
            with patch.object(live_watch,"summarize",side_effect=ValueError("invalid")):
                live_watch.tick(lambda:None,clock=lambda:10)
                assert "could not finish" in live_watch.tick(lambda:None,clock=lambda:20)
            click("Refresh background status")
            if not legacy:
                expect(panel).to_contain_text("Check for a locked or damaged PDF")
            click("Retry failed runs" if legacy else "Retry failed runs (1)")
            expect(panel).to_contain_text("Queued 1")
            assert "saved" in live_watch.tick(lambda:None,clock=lambda:time.time()+8)
            click("Refresh background status")
            expect(panel.locator("[data-status=done]")).to_be_visible()
            assert "private-name" not in panel.inner_text()
            assert panel.evaluate("e=>e.scrollWidth<=e.clientWidth+1 && e.getBoundingClientRect().right<=innerWidth+1")
            panel.screenshot(path=out/f"background-{width}{'-legacy' if legacy else ''}.png")
            click("Stop automation")
            expect(panel).to_contain_text("Enable automation" if legacy else "Previous rule")
            assert not live_watch.history()["active"]
            panel.get_by_label("Background rule").select_option("downloads")
            expect(panel.locator("ol li")).to_have_count(3)
            live_watch.BACKGROUND_PAUSED.touch()
            click("Refresh background status")
            expect(panel).to_contain_text("Manual refresh" if legacy else "Background work is paused")
            assert not errors,errors
            page.close()
            print(width,"legacy" if legacy else "current","PASS enable, failure, retry, completion, privacy, stop, switch rule and layout")
    browser.close()
