"""Verify the built drawing chat with real rendering and isolated Paint launch."""
from pathlib import Path
import sys
import tempfile
from urllib.parse import urlsplit
from unittest.mock import patch

from playwright.sync_api import sync_playwright, expect

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
from backend import live_skills, live_drawing, presence

dist=root/"frontend/dist"
with tempfile.TemporaryDirectory() as folder, sync_playwright() as pw:
    live_skills.DB=Path(folder)/"test.db"
    presence.DATA=Path(folder)
    presence.confirm=lambda *_:False
    turn=next(r.endpoint for r in presence.routes().routes if r.path.endswith("/turn"))

    live_drawing.ROOT=Path(folder)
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
    from backend import live_workbench
    with patch.object(live_drawing.subprocess,"Popen",side_effect=OSError("Paint offline")):
        field.fill("draw cycle")
        field.press("Enter")
        expect(page.get_by_alt_text("Finished drawing")).to_be_visible(timeout=12000)
        assert results[-1]["drawing"]["source"]=="Built-in bicycle geometry"
        assert not results[-1]["verified"]
        path=next(Path(folder).glob("Aeris-cycle*.png"))
        with patch.object(live_workbench,"picker",return_value=path):
            field.fill("draw from a photo")
            field.press("Enter")
            expect(page.get_by_alt_text("Finished drawing")).to_have_count(2,timeout=12000)
        assert "Local edge tracing" in results[-1]["drawing"]["source"]
        page.wait_for_function("Array.from(document.querySelectorAll('.drawing-result img')).every(el=>el.naturalWidth>0)")
        assert page.locator(".drawing-result .zoom-art img").count()==4 and not errors,errors
        preview=page.get_by_alt_text("Finished drawing").last.bounding_box()
        assert 90<=preview["width"]<=185,preview
        page.get_by_role("button",name="Enlarge Finished drawing").last.click()
        expect(page.get_by_role("dialog",name="Finished drawing")).to_be_visible()
        page.keyboard.press("Escape")
        for i in range(2):
            page.locator(".drawing-result").nth(i).screenshot(path=str(Path(folder).parent/f"aeris-drawing-test-{i}.png"))
        prior=results[-1]["drawing"]["output"]
        field.fill("make it blue")
        field.press("Enter")
        expect(page.get_by_alt_text("Finished drawing")).to_have_count(3)
        assert results[-1]["drawing"]["reference"]==prior
        assert results[-1]["drawing"]["output"]!=prior
        page.get_by_role("button",name="Undo last edit").click()
        expect(page.get_by_alt_text("Finished drawing")).to_have_count(4)
        assert results[-1]["drawing"]["output"]==prior
        page.get_by_role("button",name="Mirror it").click()
        expect(page.get_by_alt_text("Finished drawing")).to_have_count(5)
        assert results[-1]["drawing"]["output"]!=prior
        page.get_by_role("button",name="Clear conversation").click()
        expect(page.get_by_alt_text("Finished drawing")).to_have_count(0)
        assert not errors, errors
        print("PASS follow-up recoloring, undo, mirror and clear")
        print("PASS prompt, reference, final pixels and offline Paint handling in Edge")
    browser.close()
