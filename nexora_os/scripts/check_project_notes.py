"""Check desktop project notes in the built UI with an isolated real checkpoint store."""
from pathlib import Path
import sys
import tempfile
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright, expect

root = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
from backend import live_skills, live_workbench, live_projects, presence

dist = root/"frontend/dist"
with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
    project=Path(tmp)/"Orchid"
    project.mkdir()
    (project/"app.py").write_text("print(1)")
    live_workbench.picker=lambda mode:project
    live_skills.DB=Path(tmp)/"local.db"
    live_projects.ROOT=Path(tmp)/"guides"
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
    send("Suggest a next step.")
    expect(page.get_by_text("Check the calendar.",exact=True)).to_be_visible()
    send("Remember this for my project")
    expect(page.get_by_text("Saved a checkpoint",exact=False)).to_be_visible()
    send("Another suggestion")
    save=page.get_by_role("button",name="Save to project")
    expect(save).to_have_count(2)
    for width in (390,1200):
        page.set_viewport_size({"width":width,"height":760})
        save.last.click()
        dialog=page.get_by_role("dialog",name="Save to project")
        expect(dialog).to_be_visible()
        assert dialog.evaluate("d=>d.scrollWidth<=d.clientWidth+1")
        submit=dialog.get_by_role("button",name="Choose folder")
        expect(submit).to_be_disabled()
        dialog.get_by_role("textbox").fill("Test the slot overlap rule.")
        expect(submit).to_be_enabled()
        if width==390:
            dialog.get_by_role("button",name="Cancel").click()
        else:
            submit.click()
    expect(page.get_by_text("Saved a checkpoint",exact=False)).to_be_visible()
    reply=turn(presence.Conversation(text="Continue my previous project"))["reply"]
    assert "Test the slot overlap rule." in reply and "Check the calendar." in reply,reply
    other=project.parent/"Lotus"
    other.mkdir()
    (other/"main.py").write_text("print(2)")
    live_workbench.picker=lambda mode:other
    assert turn(presence.Conversation(text="Remember for this project: second project"))["verified"]
    page.set_viewport_size({"width":390,"height":740})
    send("Show my saved projects")
    group=page.get_by_role("group",name="Saved projects")
    expect(group.get_by_role("button")).to_have_count(2)
    group.get_by_role("button",name="Resume #2").click()
    expect(page.get_by_text("Resumed Orchid.",exact=False)).to_be_visible()
    expect(page.get_by_role("button",name="Run project tests",exact=True)).to_be_visible()
    assert "Check the calendar." in turn(presence.Conversation(text="Resume my last project"))["reply"]
    third=project.parent/"Tulip"
    third.mkdir()
    (third/"main.py").write_text("raise RuntimeError('never execute')")
    picks=[]
    def choose(mode):
        picks.append(mode)
        return project.parent
    live_workbench.picker=choose
    send("Find my Python project")
    search=page.get_by_role("group",name="Project search")
    search.get_by_role("button",name="Inspect Tulip").click()
    expect(page.get_by_text("Inspected Tulip",exact=False)).to_be_visible()
    search.get_by_role("button",name="Link this project").click()
    expect(page.get_by_text("Saved a checkpoint for Tulip",exact=False)).to_be_visible()
    expect(page.get_by_role("button",name="Run project tests",exact=True)).to_be_visible()
    assert picks==["folder"]
    assert "Tulip" in turn(presence.Conversation(text="Continue my last project"))["reply"]
    print("PASS search, inspect, link and resume with one folder selection")
    ui=project.parent/"Dashboard"
    ui.mkdir()
    (ui/"package.json").write_text('{"dependencies":{"react":"18"}}')
    (ui/"layout.tsx").write_text("export const Card=()=> <div>unfinished")
    (ui/"App.tsx").write_text("""import {useState} from 'react'
export default function App(){
 const [receipt,save]=useState('')
 return <form onSubmit={e=>{e.preventDefault();save('Saved '+new FormData(e.currentTarget).get('name'))}}>
 <h1>Dashboard</h1><label>Guest<input name="name"/></label><button>Reserve</button><p>{receipt}</p></form>
}""")
    send("Find my TypeScript project")
    search.get_by_role("button",name="Inspect Dashboard").click()
    expect(page.get_by_text("layout.tsx line 1",exact=False)).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
    search.get_by_role("button",name="Link this project").click()
    expect(page.get_by_text("Saved a checkpoint for Dashboard",exact=False)).to_be_visible()
    assert "Dashboard" in turn(presence.Conversation(text="Resume my last project"))["reply"]
    presence.confirm=lambda source,description:"offline Edge" in description
    page.get_by_role("button",name="Preview React app",exact=True).click()
    expect(page.get_by_alt_text("Desktop preview",exact=True)).to_be_visible(timeout=18000)
    page.get_by_role("button",name="Enlarge Phone preview").click()
    expect(page.get_by_role("dialog",name="Phone preview")).to_be_visible()
    page.keyboard.press("Escape")
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
    page.get_by_role("button",name="Test an interaction").click()
    editor=page.get_by_role("dialog",name="Test an interaction")
    editor.get_by_label("Guest").fill("Ada Lee")
    editor.get_by_label("Expected new text").fill("Saved Ada Lee")
    assert editor.evaluate("el=>el.scrollWidth<=el.clientWidth+1")
    editor.get_by_role("button",name="Run test").click()
    expect(page.locator(".live-thread article").last).to_contain_text("1 of 1 fields checked, button and result verified",timeout=18000)
    (ui/"layout.tsx").write_text("export const Card=()=> <div>Ready</div>")
    page.get_by_role("button",name="Rerun interaction").click()
    expect(page.locator(".live-thread article").last).to_contain_text("Preview sources changed",timeout=25000)
    expect(page.locator(".live-thread article").last).to_contain_text("1 of 1 fields checked, button and result verified")
    send("Resume my last project")
    expect(page.locator(".live-thread article").last).to_contain_text("Last React interaction")
    presence.confirm=lambda source,description:"Remove the saved React interaction" in description
    page.get_by_role("button",name="Forget test").click()
    expect(page.locator(".live-thread article").last).to_contain_text("Removed the saved React interaction")
    print("PASS interactive form test, rerun and forget through mobile-width chat")
    print("PASS React render screenshots in chat and enlarged phone preview")
    print("PASS TypeScript discovery, TSX syntax diagnostics and resuming the selected project")
    send("Resume my last project")
    page.get_by_role("button",name="Create project guide").click()
    expect(page.locator(".live-thread article").last).to_contain_text("Saved and verified the guide")
    assert "layout.tsx" in next(live_projects.ROOT.glob("*.md")).read_text("utf8")
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
    print("PASS project guide generated from chat")
    assert not errors,errors
    browser.close()
    print("PASS contextual save, edit, cancel, length constraint and encrypted checkpoint retrieval")
