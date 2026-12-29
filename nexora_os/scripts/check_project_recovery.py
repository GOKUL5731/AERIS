"""Exercise the built UI with picker and owner decisions simulated on temporary files."""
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
    from backend import live_projects,live_workbench
    live_projects.ROOT=Path(folder)/"output"
    project=Path(folder)/"demo"
    project.mkdir()
    source=project/"demo.py"
    source.write_text("print(1)")
    live_workbench.picker=lambda mode:project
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
        assert results[-1]["private"] and results[-1]["silent"]
    ask("Back up my important project files","Verified 1 source")
    source.write_text("print(2)")
    ask("List my project backups","Recent project backups")
    ask("Back up my project","Verified 1 source")
    archives=sorted((live_projects.ROOT/"Backups").glob("*.zip"),key=lambda p:p.stat().st_mtime_ns)
    archives[-1].write_bytes(b"corrupted")
    ask("Verify my latest project backup","The backup changed")
    ask("Restore my previous project backup","Verified and restored")
    restored=Path(results[-1]["reply"].splitlines()[1])
    assert (restored/"demo.py").read_text()=="print(1)"
    assert source.read_text()=="print(2)" and not errors
    print("PASS desktop chat, two ZIP snapshots, corruption detected, earlier version restored, original unchanged")
    browser.close()
