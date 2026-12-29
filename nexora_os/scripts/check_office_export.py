"""Windows dashboard test with a real Word export and isolated picker and viewer."""
from pathlib import Path
import sys
import tempfile
from urllib.parse import urlsplit
from unittest.mock import patch

from docx import Document
from playwright.sync_api import sync_playwright,expect

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
from backend import live_skills,live_projects,live_workbench,presence

dist=root/"frontend/dist"
with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
    base=Path(tmp)
    doc=Document()
    doc.add_heading("Sample quarterly review",0)
    doc.add_page_break()
    doc.add_heading("Follow-up actions",1)
    doc.save(base/"Review.docx")
    live_workbench.picker=lambda mode:base/"Review.docx"
    live_projects.ROOT=base/"outputs"
    live_skills.DB=base/"local.db"
    presence.DATA=base/"data"
    turn=next(r.endpoint for r in presence.routes().routes if r.path.endswith("/memory-turn"))
    browser=pw.chromium.launch(channel="msedge",headless=True)
    page=browser.new_page(reduced_motion="reduce")
    page.set_default_timeout(12000)
    page.add_init_script("localStorage.setItem('aeris-auto-speak','off')")
    errors=[]
    page.on("pageerror",lambda e:errors.append(str(e)))
    opened=[]
    def route(r):
        path=urlsplit(r.request.url).path
        f=(dist/(path.lstrip("/") or "index.html")).resolve()
        if f.is_relative_to(dist) and f.is_file():
            return r.fulfill(path=f)
        if path.endswith(("/turn","/memory-turn")):
            with patch("os.startfile",opened.append):
                return r.fulfill(json=turn(presence.Conversation(**r.request.post_data_json)))
        return r.fulfill(json={})
    page.route("**/*",route)
    page.goto("http://127.0.0.1:8000/")
    field=page.get_by_label("Message Aeris",exact=True)
    field.fill("Convert my Word document to PDF")
    field.press("Enter")
    expect(page.get_by_text("Verified 2 PDF pages",exact=False)).to_be_visible(timeout=95000)
    for width in (1280,390):
        page.set_viewport_size({"width":width,"height":780})
        for index in [1,2]:
            label="PDF page "+str(index)
            image=page.get_by_alt_text(label,exact=True)
            expect(image).to_be_visible()
            assert image.evaluate("el=>el.naturalHeight>0")
            if len(sys.argv)>1 and width==1280 and index==1:
                import base64
                from io import BytesIO
                from PIL import Image
                sample=Image.open(BytesIO(base64.b64decode(image.get_attribute("src").split(",",1)[1])))
                sample.thumbnail((360,410))
                sample.save(sys.argv[1])
            page.get_by_role("button",name="Enlarge "+label).click()
            expect(page.get_by_role("dialog",name=label)).to_be_visible()
            page.keyboard.press("Escape")
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
    page.get_by_role("button",name="Open PDF",exact=True).click()
    expect(page.locator(".live-thread article").last).to_contain_text("Asked Windows to open the verified PDF.")
    assert opened==[str(next(live_projects.ROOT.rglob("*.pdf")))]
    assert not errors,errors
    browser.close()
    print("PASS Word export, two enlarging page previews at two widths and verified viewer dispatch")
