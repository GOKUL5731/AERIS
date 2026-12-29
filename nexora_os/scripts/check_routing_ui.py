"""Test selection controls against isolated local model routing, without changing real choices."""
import sys
from pathlib import Path
import tempfile
from urllib.parse import urlsplit

from fastapi import FastAPI
from fastapi.testclient import TestClient
from playwright.sync_api import expect, sync_playwright

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from backend import live_models, live_skills, presence


def test(folder):
    app=FastAPI()
    app.include_router(presence.routes())
    app.get("/api/models/local-chat")(live_models.dashboard)
    live_skills.DB=folder/"fixtures.db"
    presence.DATA=folder
    presence.local_models=lambda *_:[dict(name="large",size=2900000000,digest="large"),
                                     dict(name="small",size=800000000,digest="small")]
    answers={prompt:expected for tasks in live_models.CASES.values() for prompt,expected in tasks}
    live_models.probe=lambda opener,name,prompt:(answers.get(prompt,"ok"),300 if name=="large" else 100,25)
    approvals=[]
    def approve(source,label):
        approvals.append(label)
        return True
    presence.confirm=approve
    with TestClient(app) as client, sync_playwright() as pw:
        browser=pw.chromium.launch(channel="msedge",args=["--mute-audio"])
        for width in (1366,390):
            page=browser.new_page(viewport=dict(width=width,height=900))
            errors=[]
            page.on("pageerror",lambda e:errors.append(str(e)))
            def intercept(route):
                req=route.request
                path=urlsplit(req.url).path
                if path in ("/api/presence/turn","/api/models/local-chat"):
                    result=client.request(req.method,path,content=req.post_data,headers={"Content-Type":"application/json"})
                    return route.fulfill(status=result.status_code,body=result.content,content_type="application/json")
                if req.method=="GET" and req.url.startswith("http://127.0.0.1:8000/"):
                    return route.continue_()
                route.abort()
            page.route("**/*",intercept)
            page.goto("http://127.0.0.1:8000/improvement")
            panel=page.get_by_role("region",name="Model selection")
            def button(name):
                return panel.get_by_role("button",name=name)
            button("Benchmark models").click(timeout=8000)
            expect(panel).to_contain_text("200 ms faster")
            button("Apply recommendations").click()
            expect(panel).to_contain_text("Active profile")
            button("Restore previous").click()
            expect(panel).to_contain_text("manual rollback")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
            assert not errors,errors
            panel.screenshot(path=Path(tempfile.gettempdir())/"Aeris-QA"/f"review-{width}.png")
            page.close()
            print(width,"benchmark comparison, apply, manual rollback and fit passed")
        browser.close()
    assert len(approvals)==4
    assert live_models.dashboard()["review"]["active"] is None


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as data:
        test(Path(data))
